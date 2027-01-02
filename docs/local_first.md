# Local first: build and see a feature on your own machine

**Status: ACTIVE.** Task 5594 (DEVX-LOCAL), owner request 2026-12-08.
**Fences:** `tests/unit/test_dev_model.py` and `tests/unit/test_dev_up.py`.

This page is for a developer who has never seen this repo. Follow §1 once. It
gives you the whole app on your machine, with a working Mira, in about 15
minutes. Then use the loop in §2 for each change.

The rule is simple. **You build and see a change on your own machine first.**
Then you open a pull request. The merge and the release come after that.

---

## 1. The first run (about 15 minutes)

### 1.1 Install the tools

You need these five tools. Each one must be on your `PATH`.

| Tool | Why | Check it |
|---|---|---|
| Git, and on Windows Git Bash | The repo, and the shell that runs the scripts | `git --version` |
| Docker (Docker Desktop on Windows and macOS) | Postgres and Redis of your stack | `docker info` |
| `uv` | Python, the gateway and the model router | `uv --version` |
| Node.js 20 or later | The web app | `node --version` |
| `curl` | The health checks | `curl --version` |

On Windows, run every command in this page in **Git Bash**, not in PowerShell.

### 1.2 Get the repo and make a worktree

Each piece of work gets its own worktree. Two sessions in one checkout destroy
each other's work.

```bash
git clone https://github.com/<org>/Metorite.git && cd Metorite
bash scripts/worktree.sh new my-first-change    # then cd into the path it prints
cd workbench/control_plane && npm install && cd -
```

### 1.3 Put your model key in its file

Mira needs a model. On your machine, Mira uses **your own key**. Make the file
`~/.metorite/secrets/llm.env` with an editor. Put one line in it:

```
GEMINI_API_KEY=<your key>
```

An `ANTHROPIC_API_KEY=<your key>` line also works. With both lines, the router
uses Gemini. Then make the file private:

```bash
chmod 600 ~/.metorite/secrets/llm.env
```

⚠️ **Never type the key on a command line, and never paste it into a chat.** A
command line goes into your shell history and into the process list. The
scripts read the key from the file. Only the path of the file goes through
`dev_up.sh`.

### 1.4 Start the stack

```bash
bash scripts/dev_up.sh --model --profile studio
```

The first start takes about 10 minutes. It builds the database, seeds two
made-up companies, installs the model router and starts the web app. When it
ends, it prints `Ready.` and the URLs:

```
  App       http://127.0.0.1:34NN   signed in as dev@fracktal.in (Kite & Co. Interiors)
  Gateway   http://127.0.0.1:84NN
  Model     http://127.0.0.1:84NN   your key, from ~/.metorite/secrets/llm.env
  Profile   studio
```

### 1.5 Check that it works

1. Open the App URL in your browser. **Use `localhost`, not `127.0.0.1`.** The
   web app refuses its own scripts across those two names, and then no button
   works.
2. Open **AI Studio** (`/studio`). Type a short request, for example "A tool
   that lists my open quotes". Click **Build it**.
3. Mira answers, asks questions on cards, and asks you to approve. When Mira
   answers, your stack works.

Also run the checks of the stack:

```bash
bash scripts/dev_up.sh --check     # the gateway, the web app and the tenant isolation
bash scripts/dev_up.sh --status    # each process, its port, the model and the profile
```

If a step fails, read §5.

---

## 2. The loop for each change

1. **Make a worktree** for the change: `bash scripts/worktree.sh new <slug>`.
2. **Start the stack** in it: `bash scripts/dev_up.sh --model --profile <name>`.
   The options stay with the stack. A later `bash scripts/dev_up.sh` keeps them.
3. **Edit the code.**
   - A web app edit shows at once (`next dev`).
   - A Python edit reloads the gateway by itself on Linux and macOS. On
     Windows, run `bash scripts/dev_up.sh --restart gateway`. §4.2 tells why.
4. **See it in the browser.** Click through the change as a member does. Look
   at it in light mode, at compact density, under a changed accent and at
   phone width.
5. **Prove it with the robot** when the change is in a Mira flow (§3).
6. **Run the tests that your diff can affect:**
   `uv run python scripts/affected_tests.py --run`.
7. **Do the visual review** for a UI change. The skill `visual-review` holds the
   steps. Put a `Visual review:` line in the pull request body.
8. **Open the pull request.** GitHub `pr-check` is the gate.
9. **Merge.** Production takes the merge at the next release slot: 05:30,
   13:30 or 21:30 UTC. You do not deploy.

`CLAUDE.md` §4 holds the full loop, with the owner preview and the risk tiers.

### 2.1 A feature in several slices: the integration branch

A large feature often lands in several pull requests. Each one is small, but
you must see them work together before they merge. Use an integration branch
for that:

1. Make a branch from `origin/main`, for example `stu-local`.
2. Merge each slice branch into it **locally**. Do not open a pull request for
   the integration branch.
3. Start the stack in the worktree of the integration branch, and test the
   slices together.
4. A defect goes back to its slice branch. Fix it there, then merge the slice
   into the integration branch again.
5. Each slice merges to `main` through its own pull request. When all have
   merged, delete the integration branch.

Never merge the integration branch into `main`. It holds no review of its own.

### 2.2 What local cannot prove

Your stack has no outbound keys. It holds two made-up companies. So these
things do not work here, and you must not claim that they do:

| Not here | Why | Where it is proved |
|---|---|---|
| Mail sync and mail send | No mailbox credentials, and the switches are held off | Production, behind a flag that the owner flips |
| WhatsApp | No provider credentials | Production |
| CRM sync | No partner credentials | Production |
| Production data | The stack holds the demo seed | `dev_up.sh --data prod` (engineering_practice.md §1.3.1), on the owner's PC only |
| Cost and latency of the real tiers | Your key and your network are not production's | Production |
| Metering, stored customer keys (BYOK) and the credit cap | Production's model path goes through the gateway's `/v1`. Your router replaces it | Production |

---

## 3. The proof robot

`scripts/local_proof/proof.cjs` drives Mira in a real browser, as a member
does. It types your request and answers each question card. It approves each
approval card, waits until the page is quiet, and captures each step.

```bash
eval "$(bash scripts/dev_up.sh --env)"
node scripts/local_proof/proof.cjs \
  --request "A tool that lists my open quotes" \
  --out ~/proof/quotes
```

| Option | Default | What it does |
|---|---|---|
| `--request "<text>"` | required | The request that the robot types |
| `--out <dir>` | required | Where the captures, `log.txt` and `summary.json` go |
| `--answers recommended\|first` | `recommended` | On each question card, take the option marked Recommended, or the first option |
| `--path /studio` | `/studio` | The page that the robot opens |
| `--minutes 14` | `14` | The time limit |
| `--url <app url>` | `DEV_UP_APP_URL` | The web app. The robot changes `127.0.0.1` to `localhost` |
| `--lint "<command>"` | none | Run this command on the captures. The out folder is its last argument |
| `--headed` | off | Show the browser |

The robot exits 0 when it saw an approval and the page went quiet. It exits 3
when the time ran out, and 4 when the chat showed its error card. It exits 2 on
a bad argument. On a fresh stack, the robot skips the first-run dialog.

**The UX lint.** Task 5593 builds a UX lint for rendered screens. When it lands,
pass its command to `--lint`, so each proof run checks its own captures.

Read the captures yourself. A robot that ends with exit 0 proves that the flow
ran. It does not prove that the screens look right.

---

## 4. The options of `dev_up.sh` for local first

### 4.1 `--model`: a real model

`--model` starts a LiteLLM router for your stack, on port 8450 + the slot of
the stack. The gateway reaches it through `LITELLM_BASE_URL`. `--no-model`
turns it off. `--stop` and `--down` stop it with the stack.

- **The master key.** The router answers only a caller that sends the master
  key of your stack. `dev_up.sh` makes it from the random token of the stack,
  and gives it to the gateway. So on a shared box, no other user can spend your
  key through the port.
- **The tier map** is `scripts/dev_up/model_router.yaml` (Gemini), or
  `scripts/dev_up/model_router_anthropic.yaml` when your file has only an
  Anthropic key. The image tiers need Gemini.
- **The key.** `dev_up.sh` passes the path of your key file
  (`DEV_MODEL_KEY_FILE`), never the key. `scripts/dev_up/run_model_router.py`
  reads the key and gives it to each model of the tier map, so LiteLLM sends
  it with each call. The key goes into no environment (D58.2). It is in a temp
  file that only you can read, and the runner deletes that file when the router
  answers. Each log line shows `***` in place of the key.
  Another file: `DEV_MODEL_KEY_FILE=<path> bash scripts/dev_up.sh --model`.
- **The Gemini 4 patch.** LiteLLM 1.103.0 drops the thought signatures of
  `gemini-4-hydrogen`, and then the second tool round fails with HTTP 400. The
  runner applies the patch of task 5552
  (`apps/services/customer_console/customer_console/litellm_gemini4.py`). When
  LiteLLM fixes it, the patch reports `native` and does nothing.
- **The tier names.** LiteLLM also drops the thought signatures when it reads a
  tier name such as `tier-balanced`, because that name holds no "gemini". The
  runner tells LiteLLM which tiers point to a Gemini model. A tier of another
  vendor still loses the signatures, as it must. The model log shows
  `the signatures of the tier names: patched`.
- **Python 3.12.** LiteLLM has no wheels for Python 3.14, so the router runs on
  3.12. `uv` downloads it on the first start.
- **The log** is `.dev_up/model.log`: `bash scripts/dev_up.sh --logs model`.

### 4.2 `--restart gateway|web|model`

This stops one process and starts it again with the settings of the stack.

**Why Windows needs it.** On Windows, the reload of `uvicorn` sends Ctrl+C to
its worker, and then waits for the worker with no time limit. Git Bash starts
the worker in the background with no console, so the Ctrl+C never arrives. The
log shows `Reloading...`, and no new worker starts. So on Windows the gateway
starts with no reload, and `--restart gateway` is the fast path.
`DEV_UP_RELOAD=1` turns the reload on again, if you want to try it.

On Linux and macOS the reload stays on. A limit of 5 seconds on the shutdown
stops a worker that an open stream holds.

### 4.3 `--profile <name>`: the switches of a feature

A feature behind a flag is dark on your stack too. A profile turns on the
switches of one feature, for the two made-up companies of your stack only.
`--profile none` clears it.

The profiles are in `scripts/dev_up/profiles/`. The first one is `studio`. It
turns on the Studio switches, the Studio tool packs and the Studio screens of
the web app. It also opens the code right, so no settings row is needed.

A profile line is `root:<NAME>=<value>` for the gateway, or
`workbench:<NAME>=<value>` for the web app. `dev_up.sh` takes only three
shapes:

- `root:<NAME>_ORGS=*`
- `root:TOOL_PACKS=<slugs>`
- `workbench:NEXT_PUBLIC_<NAME>=1`

It refuses an outbound name (mail, WhatsApp, send, sync and others) and a name
with `KEY`, `SECRET` or `TOKEN`. So a profile cannot open an outbound path and
cannot hold a secret. To add a profile for your feature, copy `studio.env`.
`test_each_studio_profile_name_is_a_real_switch` shows how to fence a new one.

### 4.4 `--files`: a local object store

`--files` starts a MinIO container for your stack, on port 6500 + the slot of
the stack. It makes the bucket `metorite-dev-files`, and the gateway reaches
it with a key pair. The password comes from the random token of the stack.
`--files` also turns on the Studio file upload (`STUDIO_FILE_UPLOAD_ORGS`).
The upload also needs code-first Studio, so use it with `--profile studio`:

```bash
bash scripts/dev_up.sh --profile studio --files
```

`--files` stays with the stack until `--no-files`. `--no-files` stops the
container, and the files stay in it. `--down` removes the container and its
files.

The browser test of the whole upload path runs against this stack. It makes a
Studio app, picks a PNG and a PDF, approves the card and reads both back:

```bash
cd workbench/control_plane
E2E_APP_URL=http://localhost:<web port> npx playwright test -c playwright.devup.config.ts
```

`bash scripts/dev_up.sh --env` prints the web port. Use `localhost`, not
`127.0.0.1`.

---

## 5. When something fails

| What you see | What to do |
|---|---|
| `--model needs your key file` | Copy `scripts/dev_up/llm.env.example` to `~/.metorite/secrets/llm.env` (§1.3) |
| `the model router did not answer` | Read `bash scripts/dev_up.sh --logs model`. The first start installs LiteLLM, and a slow network can take minutes |
| Mira fails with HTTP 400 and "thought_signature" | The patch did not apply. The model log names its result: `the Gemini 4 patch: ...` |
| Mira fails with an auth error | Your key is wrong or has no quota. Change the file, then `bash scripts/dev_up.sh --restart model` |
| The page renders, and no button works | You used `127.0.0.1`. Use `localhost` |
| A Python edit does not show (Windows) | `bash scripts/dev_up.sh --restart gateway` |
| `npm ci failed` | Read `.dev_up/npm.log`. Delete `workbench/control_plane/node_modules`, then start again |
| `port ... is in use by another process` | Another stack or program holds the port. `bash scripts/dev_up.sh --status` names your ports |
| A Studio screen is missing | Start with `--profile studio` |

To stop: `bash scripts/dev_up.sh --stop`. To remove the stack and its data:
`bash scripts/dev_up.sh --down`. Do this before you remove the worktree.

---

## 6. The local database

You get one database: the **local seeded database** of your stack. It holds two
made-up companies. Production data and production credentials are **not part of
local development**. You never need them, and you must not copy them here.

| You want to | Run |
|---|---|
| Open psql on it | `bash scripts/dev_up.sh --psql` |
| Run one query | `bash scripts/dev_up.sh --psql -c "select count(*) from pm_tasks"` |
| List the tables | `bash scripts/dev_up.sh --psql -c "\dt"` |
| Print its connection string | `bash scripts/dev_up.sh --env` (the `DEV_UP_DB_URL` line) |
| Seed it again | `bash scripts/dev_up.sh --reset` (a fresh database, the same options) |
| Remove it | `bash scripts/dev_up.sh --down` |

`--psql` connects as the owner role `acb`. The gateway connects as `acb_app`, so
row level security applies to the gateway and not to your psql session. Test
tenant isolation with `bash scripts/dev_up.sh --check`.

---

## 7. Dev container

A dev container gives you the tools of §1.1 in one image. It holds `uv`, Node 22,
git, `curl`, the `psql` client, the Docker CLI and the Playwright Chromium of
the proof robot. You install only Docker and an editor. Postgres and Redis do
not run inside it. They run as sibling containers on the Docker of your
machine, through the mounted Docker socket.

### 7.1 Start it

1. Install Docker Desktop and VS Code with the Dev Containers extension.
2. Make your key file on the host (§1.3). The container mounts only that
   one file, `~/.metorite/secrets/llm.env`, read only. Other files in the
   folder stay out of the container. The container does not start without it.
3. Open the repo in VS Code, then run **Dev Containers: Reopen in Container**.
   Use a plain clone for the container, not a worktree. The `.git` file of a
   worktree names a host path, and the container cannot read that path.
4. In the terminal of the container, run:

```bash
bash scripts/dev_up.sh --model --profile studio
```

Without VS Code, use the CLI: `npx @devcontainers/cli up --workspace-folder .`
and then `npx @devcontainers/cli exec --workspace-folder . bash`.

The first start builds the Python environment, so the gateway can take up to
10 minutes to answer. Later starts take about 1 minute.

**On Windows, start VS Code or the CLI from the Start menu, PowerShell or cmd.
Do not start it from Git Bash.** The key mount reads `HOME` on Linux and macOS,
and `USERPROFILE` on Windows. Git Bash sets both, so the paths of the two homes join.
Then the container does not start, and the error shows a doubled home path.

The container sets these variables. `DEV_UP_IN_CONTAINER=1` copies the schema
files into the database container with `docker cp`, because a host path is not
a path inside the container.

`DEV_UP_DB_HOST=host.docker.internal` is the name
of the host, where the database port is published. `DEV_UP_SLOT=40` fixes the
ports: the app on 3440, the gateway on 8440 and the model on 8490. The file
`.devcontainer/devcontainer.json` forwards those three ports to your browser.
Open `http://localhost:3440`. VS Code forwards the ports. The `devcontainer` CLI does not, so use VS Code for the browser steps.

### 7.2 The fast path on Windows and macOS

A bind mount of a Windows or macOS folder is slow, and `next dev` watches many
files. Use the volume clone instead. Run **Dev Containers: Clone Repository in
Container Volume**, and give the repo URL. The repo then lives on the Linux
side, and file watching is fast. A volume clone also keeps the Linux
`node_modules` apart from any Windows `node_modules`.

⚠️ Use the host or the container for one checkout, and not both. The folder
`.dev_up` holds the state of the stack, and `node_modules` holds binaries for one
system.

### 7.3 What does not work

The container needs the Docker socket. On Linux, the socket must be readable by
the user of the container, which is `root` here. A rootless Docker has another
socket path, so edit `mounts` in `devcontainer.json`.
