# Connectors

<!-- ste-tier: strict -->

## Purpose

A connector is a program that runs on the **customer's machine**, not on ours.
Metorite never deploys it. The customer installs it, and it reads a local
system for the chat, such as TallyPrime. Spec: `integrations_console.md` §3.8.
Build brief of the first one: `docs/tally_bridge_brief.md`.

## Rules

1. **A connector imports nothing from `apps/services/` or `packages/`.** It
   ships alone, with its own bundled Python. Fence:
   `tests/unit/test_tally_bridge_fences.py`.
2. **A connector is not a uv workspace member.** Its `pyproject.toml` names its
   own dependencies. The root workspace globs do not match `apps/connectors/*`.
3. **Three modules, kept apart:** the reader of the local system, the MCP
   tools, and the transport. The reader does not import the tools or the
   transport. The tools do not import the transport. A later connector, such
   as one for Busy, reuses the transport and writes a new reader and new tools.
   Fence: `tests/unit/test_tally_bridge_fences.py`.
   The setup page (`setup/`) is a fourth module. The reader and the tools
   never import it.
4. **No name, domain, ledger or address of ours** in the program or its
   defaults (brief test 17). Fence: `tests/unit/test_tally_bridge_fences.py`.
5. **Put SYNTHETIC in the file name of a fixture that we wrote by hand.** A
   synthetic match never counts as a pass of brief tests 6, 7 or 8.
6. **The version has one home,** `tally_bridge/tally_bridge/__init__.py`.
   Raise it for each new release build. Fence:
   `tests/unit/test_tally_bridge_link_host.py`.

## Folders

- `tally_bridge/`: the Tally bridge (TLY-1, task 3656). Its README lists what
  is built, and the Tally answers to record on a real TallyPrime.
- `tally_bridge/tally_bridge/bc/`: Business Central on-premises, one more
  connector kind of the same program (BC-OP, `integrations_console.md`
  §3.8.15). `bc/reader/` reads BC and imports only `settings`.
  `bc/tools/` holds the `bc_` read tools. It imports only `bc/reader/`,
  `settings` and `tools/base.py`, and `bc/tools/guard.py` maps the BC
  errors to sentences. `tools/base.py` holds the tool helpers of every
  kind and imports no reader (BC-D8). `bc/credentials.py` holds the BC
  credential stores. The BC kind stays off
  until `bc_enabled` is on. Fence: `tests/unit/test_tally_bridge_fences.py`.
- `tally_bridge/fixtures/bc/`: the SYNTHETIC answers of Business Central that
  the fake BC server (`tests/unit/bc_fake_server.py`) serves.
- `tally_bridge/update/`: the signed update (LNK-5, task 3662). `verify.py` is pure: Ed25519 over the exact manifest bytes, the version rules and the sha256 of the installer. `check.py` is the once-a-day check, with the clock, the HTTP client, the state and the install step behind seams. `pinned.py` holds the public key and ships EMPTY, so updates are off. The package imports nothing else of the program, and it holds no private key. Fence: `tests/unit/test_tally_bridge_update.py`.
- `foreman/src/selfupdate/`: the signed update of the Foreman (APP-4a, APP-4c-1, APP-4c-2 and APP-4d). `check.mjs` is pure. `state.mjs` holds `update/state.json`, and one function writes it. `get.mjs` downloads a checked program to `app.new`. `swap.mjs` puts it in the place of `app` between two syncs, when no agent works. `guard.mjs` runs beside it as a process of its own, and it puts the old program back when the new one gives no proof. It is one file and loads only modules of Node, so give it no other import. `first.mjs` is the first import of `foreman.mjs`: in a trial with no guard, it starts one before a later module can crash. So keep it first, and give it no import but guard.mjs. `lock.mjs` is `update/lock`: whoever moves a folder takes it, and `startJob` and `tellJob` read it inside the store lock. The guard of the version before runs in a trial, so its five arguments never change. `window.mjs` gives the line of the window, and it saves the press of "Update now" in `press.json`. That press skips two waits and no check. Only the watcher of the installed service swaps. It ships with no key, so it makes no request. No function there has a default base folder, so a test cannot reach the Foreman of a person. The app and the Foreman have one version. Fences: `tests/unit/test_foreman_release.py`, `foreman/test/selfupdate.test.mjs`, `foreman/test/selfupdate-get.test.mjs`, `foreman/test/selfupdate-swap.test.mjs` and `foreman/test/selfupdate-window.test.mjs`.
- **A release of Foreman** (APP-5a, task 7455, `metorite_forge.md` §22.5, U27 to U30). `scripts/foreman_release.mjs` builds the files of the update door from one commit and one built app. It is not in `foreman/`, because a customer gets each file of `foreman/src`. It uses the checks of `selfupdate/`, so write no second check there. ⚠️ It reads no key: a caller gives `signRelease` a key object, and until APP-5b only tests do that. `.github/workflows/foreman-build.yml` builds and tests both parts, and `scripts/foreman_start_check.mjs` starts them, on GitHub only. Keep each secret and each write right out of that workflow. A tag names no action there, only a full commit SHA. Fences: `tests/unit/test_foreman_release.py`, `tests/unit/test_foreman_update_door.py` and `foreman/test/release.test.mjs`.
- `foreman_app/`: the Foreman app for Windows (FORGE-APP, task 7337). It is a Tauri 2 program with one window and one tray icon. It holds no rule of the Foreman, and its one line to it is `foreman follow`. **It has no Tauri command, no capability and no code that reads `screen.json`,** so the page and an add-on reach nothing of it. `src/gate.rs` says which address the window may show. After an update, the app starts itself again when its window is closed. Fences: `tests/unit/test_foreman_app_fences.py`, `cargo test`, and `test/drive.mjs` on a real PC.
- `foreman/`: the Foreman (FORGE-1, task 5930). It is a Node program with no dependency. It starts and controls other coding agents on one PC. Only `foreman/src/metorite.mjs` uses the network (FORGE-W2, task 5945). It reads Metorite, and it sends the one sync of FORGE-7 (task 5960). `foreman watch` runs that sync when a runner token is saved (FORGE-7b), and `sync.mjs` alone starts the loop of `forge.mjs`. The first token reports the link of a session, beside that loop, because the runner token cannot (FORGE-7c, task 6745). Its inputs are in `connection.mjs` (the runner token), `bindings.mjs` and `machine.mjs`. No code prints, saves or sends the raw number of `machine.mjs`. `blockedOf` in `forge.mjs` says why a CLI cannot start a job now, for the report. It takes `account` and `room` from `heldBy`, and the check of an order asks `heldBy` too (READY-1b, task 7330). `limits.mjs` reads the account limits from the job folders, and there is no second store. A limit counts only for the account that this Foreman uses now. `login.mjs` compares two digests, and the adapter says what identifies its account. `dailyupdate.mjs` starts the daily update of Claude Code, only with the local setting `dailyCliUpdate` (CLI-2b, task 6663). `cliorder.mjs` holds the update orders of Metorite, only with the local setting `cliUpdates` (CLI-3c, task 6654). An order sends back one closed word, and never a text or an error. `foreman agents update` runs in its own process, because it takes the signals of that process. Both paths start it through `runUpdateCommand`. `service.mjs` starts `foreman watch` at sign-in, through systemd, launchd or the Windows Task Scheduler (FORGE-8a, task 6828). A stop of that service never ends a job, and no unit holds a token. A test gives `service.mjs` its own command runner, and it never calls a real service manager. `setup.mjs` installs the program from the served command and removes it (FORGE-8b, task 6829). `install/` holds the two installers and their shared part. The build of the workbench bakes them (`workbench/control_plane/src/lib/foremanInstallBuild.mjs`), so a change here changes a public file. Keep `install/` in ASCII, and use no quote and no backslash in `boot.mjs`. Fences: `foreman/test/setup.test.mjs`, `tests/unit/test_foreman_install_served.py` and `foremanInstallFiles.test.ts`. `server.mjs` sets up a server from a PC over the `ssh` program, and `serverscript.mjs` holds the fixed texts that run there (SRV-1a, task 7387). No free word is a part of such a text. The setup code reaches `ssh` from the terminal, and no code of ours reads it. Fence: `foreman/test/server-add.test.mjs`. `clipboard.mjs` connects a Windows PC with the setup code that a person copied, for the Foreman app alone (APP-3b, task 7339). The app never gets the code. Nothing is saved before the person says yes to a question that names them. A test gives its own clipboard, and no test reads the real one. Fence: `foreman/test/connect-clipboard.test.mjs`. `worklog.mjs` holds the work log (SRV-5b, task 7394). Its collector runs in the supervisor, and its sender runs beside the sync. It takes only `said` and `steps` of an adapter, and it never names another output of a job. `worklogmask.mjs` masks each text before a write. It is a port of `secret_shapes.py`, so a change of one needs the other and a case in `tests/fixtures/work_log_mask_cases.json`. Fences: `foreman/test/worklog.test.mjs` and `worklogmask.test.mjs`. A private repository gets one deploy key, and the server makes it (SRV-1b, task 7392). No script prints, copies or sends the private half. Only the script `contact` lets `ssh` ask about the key of a git host, and a person answers there. Each script that changes something takes the lock of the setup, but not the three where a person types (`contact`, `claude` and `install`). No program of the ordinary user gets that open lock. Fences: `foreman/test/server-add.test.mjs` and `foreman/test/server-repo.test.mjs`. Fence: `foreman/test/*.test.mjs`, run by pr-check. Its state folder is `~/.metorite/foreman`, so rule 4 does not apply to it.
