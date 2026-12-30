# Tally bridge

<!-- ste-tier: strict -->

An MCP server that runs on the machine with TallyPrime. It reads Tally on
`127.0.0.1:9000`, and it serves read tools to the Metorite chat.

- Build brief: `docs/tally_bridge_brief.md` (version 2).
- Spec: `project-docs/specs/integrations_console.md` §3.8. Where the two
  differ, the spec wins.
- Task: TLY-1, Metorite task 3656.
- The three-number check on a real office PC, and how to get the installer: `CHECK.md`.
- The test of the Aroh Connector by a person: `TESTING-windows.md` and
  `TESTING-macos.md`.

## The three modules

| Module | Job | It may import |
|---|---|---|
| `tally_bridge/reader/` | Talks to TallyPrime over HTTP | `settings` only |
| `tally_bridge/tools/` | The MCP tools of Tally. `tools/base.py` holds the helpers of every kind, and imports no reader (BC-D8) | `reader`, `settings` |
| `tally_bridge/transport/` | How Metorite reaches the tools (address mode now, link mode in rung 2) | `tools`, `reader`, `setup`, `settings`, `secret_store` |
| `tally_bridge/setup/` | The setup page on 127.0.0.1 (brief §6.7) | `reader`, `settings`, `secret_store` |
| `tally_bridge/bc/reader/` | Reads Business Central on-premises over HTTP (BC-OP-2, `integrations_console.md` §3.8.15) | `settings` only |
| `tally_bridge/bc/tools/` | The twelve `bc_` read tools (BC-OP-3, §3.8.15.5). `guard.py` maps each BC error to one sentence | `bc/reader/`, `settings`, `tools/base.py` |
| `tally_bridge/bc/credentials.py` | The stores of the BC user and its key or password: `bc.bin` (DPAPI) on Windows, `--dev-bc-file` (DEV ONLY) on a dev box | `transport/link/store.py` (`Blob` only) |

The BC kind is dark. The setting `BC_ENABLED` is off, and `validate` refuses
`KIND=business-central` while it is off. The program does not serve the BC
tools yet. The BC setup steps and `_serve` of the BC kind come in BC-OP-4b.

`settings.py` and `secret_store.py` each hold a store interface. A dev box
reads the environment. Step 4 of the build order adds the Windows stores
(DPAPI and the setup screen) behind the same interfaces.

## Run it on a dev box

```bash
cd apps/connectors/tally_bridge
uv run --project . python -m tally_bridge new-token   # shows the token once
export TALLY_BRIDGE_READ_TOKEN_SHA256=<the hash it printed>
uv run --project . python -m tally_bridge serve       # 127.0.0.1:8765
curl -s http://127.0.0.1:8765/health
```

Settings (environment, with the prefix `TALLY_BRIDGE_`): `TALLY_URL`,
`BIND_HOST`, `BIND_PORT`, `PUBLIC_HOST`, `ALLOWED_COMPANIES` (split by `|`),
`TALLY_TIMEOUT_S`, `CALL_DEADLINE_S`, `MAX_RANGE_DAYS`, `MAX_ROWS`,
`CALLS_PER_MINUTE` and `LOG_DIR`.

**Behind a tunnel, set `PUBLIC_HOST`.** Set it to the tunnel host name,
such as `office-pc.<tailnet>.ts.net`. The MCP layer refuses a request whose
`Host` header is not a loopback name or this name.

## What is built

| Brief item | State |
|---|---|
| §6.1 stack: FastMCP, stateless, JSON answers | Built (PR 1) |
| §6.2 `/mcp`, `/health`, and `/mcp-write` answers 404 | Built (PR 1) |
| §6.4 tool `status` | Built (PR 1). Tally up or down and the bridge version. The release and the open companies come with the envelopes (PR 2) |
| §6.5 rule 1: bind to a loopback address | Built (PR 1). The settings refuse another address |
| §6.5 rule 2: hashed token, constant-time compare | Built (PR 1) |
| §5.4 envelopes, §5.5 traps, §6.5 rules 3 and 7 | Built (PR 2). `reader/envelope.py`, `reader/parse.py`, `reader/values.py`, the queue of one in `reader/client.py` |
| §6.4 `find_ledgers`, and `status` with the allowed companies | Built (PR 3). Each tool takes the optional `company` input. The `tools/list` answer is about 1.1 KB for 2 tools (1,127 bytes over HTTP) |
| §6.5 rule 4: the company allow-list | Built (PR 3). `ALLOWED_COMPANIES`, exact names. With no allowed company, no tool reads the books |
| §6.4 read tools 3 to 9 | Built (PR 3, later commits). `tools/reports.py`. All 9 tools fit in 4,758 bytes of `tools/list` (PR 4) |
| §6.5 rule 5: 60 calls a minute for each token | Built (PR 3). `calllog.CallLimiter`, one for each MCP server, so one for each token. `CALLS_PER_MINUTE` changes it. A call past the limit never reaches Tally |
| §6.5 rule 6: one log line for each call, no token | Built (PR 3). `calllog.record`: time, tool, inputs, row count, duration and a result code. With `LOG_DIR` set, `calls.log` rotates at midnight and keeps 90 days |
| §6.7 setup page, address-mode form: find Tally, choose companies, token and address, done | Built (PR 4). `setup/`. The allow-list that it saves holds from the next tool call |
| §6.7 per-install secret and the Origin check (brief test 18) | Built (PR 4). `setup/guard.py` |
| §6.3 settings store that the setup page writes | Built (PR 4). `FileSettingsStore` (JSON, atomic write) |
| §6.3 secret store | Built (PR 4). `DevFileSecretStore` holds hashes only, mode 600, DEV ONLY |
| §6.7 installer, Windows service, DPAPI store, start-at-sign-in, keep awake | Step 4. Needs Windows |

## Brief tests at the unit level (PR 1)

`tests/unit/test_tally_bridge_address.py` covers these at the unit level. A
unit pass is not the brief test. The brief test runs on the public address.

| Brief test | Unit test |
|---|---|
| 2: no token, a wrong token, the read token on `/mcp-write` | `test_no_token_is_401`, `test_wrong_token_is_401`, `test_read_token_on_mcp_write_is_404` |
| 4: `tools/list` with TallyPrime closed, in under 2 seconds | `test_tools_list_with_tally_closed_is_fast` |
| 5: `status` with TallyPrime closed, a plain error in under 25 seconds | `test_status_with_tally_closed_is_a_plain_error`, `test_status_with_tally_hung_stops_at_the_deadline` |
| 15: one log line for each call, and no token in it | `test_brief_test_15_no_token_in_any_log_line`, `test_one_line_for_each_call_with_the_six_facts` |
| 10: `<`, `&` and a quote in an input give no Tally error | `test_every_input_stays_text_and_every_request_is_an_export`, and `test_brief_test_10_special_characters_find_nothing_and_never_reach_tally`: `find_ledgers` filters in the bridge, so the query never reaches Tally |

`tests/unit/test_tally_bridge_reader.py` holds the fence of §6.5 rule 7: no
read path can build an Import request.

## The setup page (dev box)

```bash
cd apps/connectors/tally_bridge
uv run --project . python -m tally_bridge setup-link --settings-file s.json --dev-secret-file k.json
uv run --project . python -m tally_bridge serve --settings-file s.json --dev-secret-file k.json
```

`setup-link` makes a new per-install key, stores only its hash, and prints
the address that opens the page. On Windows the installer does this (step 4).
The bridge serves the page at `/setup` on 127.0.0.1 only. Each request must
pass four checks (`setup/guard.py`):

1. The `Host` header is exactly `127.0.0.1:<port>`. A request through the
   tunnel carries the tunnel host name, so the tunnel cannot reach the page.
2. No forwarding header (`X-Forwarded-For`, `Tailscale-Funnel-Request`,
   `CF-Connecting-IP` and others).
3. The key: in the address for the page, and in `X-Setup-Key` for each API
   call. The bridge compares hashes in constant time.
4. An API call carries `Origin: http://127.0.0.1:<port>`.

The access log of the server is off, so the key in the address reaches no
log. The page writes every value as text, never as HTML.

**`--dev-secret-file` is for a dev box only.** It holds hashes, never a token,
in a file that only its owner reads. A customer's machine uses Windows DPAPI
(build step 4).

## The local copy (TLY-4)

With TallyPrime closed, `find_ledgers`, `list_vouchers` and `get_voucher`
answer from an encrypted local copy, and each answer holds a `source` with the
copy's time and age. `status` shows `copy_age_minutes` for each company. The
other tools still need TallyPrime. A write never uses the copy.

The owner answered on task 3769. The copy stays on this machine (LNK-Q8). It runs every
30 minutes, and its maximum age is 7 days (LNK-Q9).

| Setting | Default | What it does |
|---|---|---|
| `COPY_DIR` | empty | The folder of the copy. Empty turns the copy off |
| `COPY_INTERVAL_MIN` | 30 | Minutes between two copies, 5 to 1440 |
| `COPY_MAX_AGE_DAYS` | 7 | A copy older than this answers nothing, 1 to 90 |

On a dev box, pass `--dev-copy-key-file <path>` to `serve`. It holds the key
in a file with mode 600, and it is DEV ONLY. Build step 4 keeps the key with
DPAPI at machine scope. `python -m tally_bridge delete-copy` deletes every
copy. A company that leaves the allow-list loses its copy when the setup page
saves.

How it copies:

1. The first copy of the day reads the ledgers. Then it reads the vouchers of
   this financial year and the last one, one month in each request.
2. Each later copy reads the ledgers again. Then it reads only the vouchers
   with an `AlterID` above the highest one in the copy (recording R13b).
3. A voucher that someone deletes in TallyPrime moves no `AlterID`. The copy
   keeps it until the next first copy of the day. This is a known gap.
4. This slice copies the ledgers and the vouchers, because only those tools
   read the copy. Groups and stock items wait for a tool that needs them.



- The date inputs are `from_date` and `to_date`, because `from` is a reserved
  word in Python.
- `get_voucher` takes a `guid`, or a `voucher_type` and a `number` (PR 4).
  The second form sends a collection with a fixed filter formula. The type
  and the number go in only as the values of two TDL variables, so they never
  become part of the formula. Two vouchers with one number answer a request
  for the GUID. Recording R12 proves the request on a real TallyPrime.
- `ledger_statement` reads the ledger with its balance on `to_date`, then
  the vouchers of the range that touch it. The closing is Tally's balance,
  and the opening is the closing less the movement of the range. A range
  with no entries answers the note "No entries in this range." A name that
  matches no ledger answers one plain sentence. R06c and R06d prove the
  requests (`RERECORD.md`).
- TallyPrime keeps each financial year in its own company (recorded R02:
  BOOKSFROM 2026-04-01). Each dated tool reads BOOKSFROM first, and keeps
  the company list for 5 minutes. A range that ends before the books start
  answers one plain sentence that names the open companies the bridge may
  read. A range that starts before them begins at BOOKSFROM, and the answer
  holds a `range_note` that says so.
- `find_ledgers` reads the ledger list with the period of this financial
  year, and keeps it for 5 minutes. An empty `CLOSINGBALANCE` answers
  `closing` as null, never as zero.
- `trial_balance` reads from 1 April of the financial year that holds
  `as_of`.
- `profit_and_loss` takes 366 days or less.

## On Windows (TLY-5)

On a customer's machine, pass `--windows` to each command. The program then
keeps its files under `%ProgramData%\TallyBridge`:

| File | What it holds |
|---|---|
| `settings.json` | The settings. It holds no secret |
| `secrets.bin` | The read token hash and the setup secret hash, protected by DPAPI at machine scope |
| `copy.key` | The key of the local copy, protected by DPAPI at machine scope |

A file that DPAPI cannot read (a new machine, a damaged file) reads as empty.
The bridge then asks for a new setup link, and the local copy starts again.

Two settings keep Tally reachable (`integrations_console.md` §3.8.13). Each
one is off until the customer turns it on:

| Setting | What it does |
|---|---|
| `START_TALLY_AT_SIGNIN` with `TALLY_EXE` | A Task Scheduler task starts TallyPrime when any person signs in, as that person. The task names the Users group, so it does not depend on the administrator who installed it. TallyPrime loads the companies of its own start-up setting |
| `KEEP_AWAKE` | While the bridge runs, it asks Windows not to sleep. It changes no power plan |

Two commands change the machine. Run each one as an administrator:

- `python -m tally_bridge apply-windows --windows` makes the sign-in task
  match the setting. It also makes one firewall rule that blocks TCP 9000
  (Tally) and 8765 (the bridge) from the network. Windows does not filter
  loopback, so the bridge still reaches Tally.
- `python -m tally_bridge uninstall-windows --windows` removes the task, the
  firewall rule, the stored hashes, the copy key and the local copy.

### The service and the installer (TLY-5 PR B)

The program runs as the Windows service `TallyBridge`. It starts with Windows,
before anyone signs in. Windows starts it again 5 s, 15 s and 60 s after a
crash, and the count resets after a day. The service serves with the product
stores of `--windows`. It starts with no token and no setup key, and both
guards refuse every request until a key exists.

To build the installer on a Windows machine with `uv` and Inno Setup 6:

```powershell
powershell -ExecutionPolicy Bypass -File installer\build.ps1
```

The build installs only the versions in `uv.lock`, PyInstaller included (the
`build` dependency group). The version comes from `tally_bridge/__init__.py`.
Raise it for each new release build. The output is `dist\MetoriteConnectorSetup-<version>.exe`,
or `dist\ArohConnectorSetup-<version>.exe` with `-Brand aroh`. It
is not signed yet, because signing waits for the owner's certificate (brief
§10 question 8). The installer does these steps in this order:

1. Before it copies a file, it takes back `%ProgramData%\TallyBridge`. Only
   SYSTEM and the administrators have any right there. A user cannot read
   the folder, because DPAPI at machine scope lets any reader unprotect the
   link credential (TLY-2). A fresh install removes whatever was at that
   path, a link too, and makes a new folder. An upgrade refuses a folder that is a link. If this step fails,
   the setup stops. The service runs as LocalSystem and trusts its settings.
2. An upgrade then stops the running service.
3. It installs the service, which starts with Windows.
4. It sets the restart rule.
5. It runs `apply-windows`.
6. It starts the service.
7. It makes the setup key (`setup-link --wait --url-file`). That step waits
   until the service answers, and writes the address to a file in the
   installer's temporary folder.
8. It opens that address as the person who signed in, never in the
   browser of an administrator.

The uninstall stops and removes the service, then runs `uninstall-windows`.
It also deletes `%ProgramData%\TallyBridge`. A stop gives open requests 10 s,
well inside the 30 s that Windows waits.

## The brand of the words (AROH-3d)

The bridge names the product in its messages and on the setup page. The
value is `metorite` (the default) or `aroh`. An unknown value reads as
`metorite`. The bridge takes the first source that holds a value:

1. The setting `BRAND`. On a dev box, set `TALLY_BRIDGE_BRAND=aroh`. With
   `--windows`, add `"BRAND": "aroh"` to
   `%ProgramData%\TallyBridge\settings.json`, then restart the service.
2. The `BRAND` environment variable of the process.
3. The default of the build. Run `installer\build.ps1 -Brand aroh` to make an
   Aroh installer.

`tally_bridge/brand.py` holds the copy of the product names, and
`tests/unit/test_brand_backend.py` fences it.

## Link mode (TLY-2a, rung 2)

In link mode the program calls out to Metorite over HTTPS. The office opens
no port and runs no tunnel (`integrations_console.md` §3.8, D232). The
Metorite side (LNK-1 to LNK-3) is not built yet, so the tests run against a
fake link, `tests/unit/test_tally_bridge_link.py`.

Link mode is off until `LINK_URL` holds the address of Metorite. The setting
has no default.

The setup page has a link step (TLY-2b): type the domain, give the code to
your admin, then confirm the company name. The commands below do the same
from a command line.

The page also has a "Keep it running" section (TLY-2d), and it shows only
when `LINK_URL` is set. It holds two switches. One starts TallyPrime when a
person signs in. The other keeps the computer awake while the bridge runs.
Each switch saves to the settings file, and the page reloads its value.

The page shows the path of `tally.exe`, and it never changes it. The sign-in
task runs that program for each person who signs in, and the person at the
page may not be an administrator. So an administrator sets `TALLY_EXE` in the
settings file, which users cannot write. Until then, the start switch is
refused.

Before it makes the sign-in task, the bridge checks the rights of
`tally.exe`, its folder, each other file in that folder, and each folder
above it (task 3974). A person who is not an administrator must not be able
to change the program. Otherwise the program would run in the session of
each person who signs in. A junction or a symbolic link in the path is
refused too, because a user could replace it.

When a user can change the program, the bridge refuses the task and removes
an old one. The setup page shows why, and so does `apply-windows`. The
message names the folder and the three `icacls` commands that lock it. For
a folder above TallyPrime, it says to install TallyPrime under
`C:\Program Files`. The service checks again at each start, so a folder that
somebody opens later loses the task too.

Test: `tests/unit/test_tally_bridge_folder_acl.py`. The tests mock the
Windows rights. The test of the real reader runs on Windows only, in the
windows-latest job. That job comes with PR 2837 (not merged yet), so until
then nothing runs the real reader.

With `--windows`, a save also makes or removes the sign-in task, off the
event loop, and turns the keep-awake request on or off at once. When the task
call fails, the page shows a note. Test: `tests/unit/test_tally_bridge_machine.py`.

1. `pair --domain example.com` shows a code such as `WDJB-MJHT`. An admin of
   the company types it in Metorite and approves it. The program then shows
   the name of the company that approved it.
2. `confirm-link --company "<that name>"` accepts the company. The program
   serves nothing before this step (rule j).
3. `serve` runs the long poll beside the setup page. Each poll says whether
   TallyPrime is up, and the time of the oldest local copy. Each request runs against the read tools of this
   process, and only on `/mcp`.
4. `unlink` revokes the credential at Metorite and deletes it here. Use it
   to refuse a company that you do not know, or to disconnect. The uninstall
   runs it too.

On Windows (`--windows`), DPAPI keeps the link credential in
`%ProgramData%\TallyBridge\link.bin`. DPAPI at machine scope lets any local
process unprotect it, so the rights of that folder protect it. The installer
gives only SYSTEM and the administrators any right there. A user can neither
read the folder nor write to it. `test_tally_bridge_installer.py` is its
fence. On a dev box, `--dev-link-file` keeps the credential in a plain file
(DEV ONLY).

A disconnect by the admin deletes the credential at the next poll. Each
disconnect also deletes the local copy of the books (TLY-4, §3.8.13 point 6).
That is the admin's Disconnect, `unlink`, and the Refuse and Unlink buttons
of the setup page. In link mode, the copy runs only while a
confirmed link exists, so it does not come back after a disconnect. A cut
link comes back by itself, after a wait that grows to 60 s.

## Fixtures

- `fixtures/bc/`: the Business Central answers that we wrote by hand
  (BC-OP-2). Each file name starts with `SYNTHETIC_`. The fake BC server of
  the tests serves them.
- `fixtures/synthetic/`: answers that we wrote by hand. Each file name starts
  with `SYNTHETIC_`, and each first line says SYNTHETIC. A match against one is
  never a pass of brief tests 6, 7 or 8.
- `fixtures/requests/`: the requests to record, as the builders make them,
  with the placeholders `COMPANY NAME` and `LEDGER NAME`. A test keeps them
  equal to the builders.
- `fixtures/recorded/`: trimmed pieces of real TallyPrime 7.1 answers,
  recorded on 2026-12-02. Each file name starts with `RECORDED_SCRUBBED_`.
  The scrub replaced each name with a pseudonym and scaled each amount by one
  hidden factor. Tags, structure, dates, signs and counts are real. The repo
  is public, so commit only a scrubbed piece of a few records, never a whole
  answer. `test_tally_bridge_recorded.py` reads each one.

What the recorded answers changed (TLR-1 and TLR-10):

- A plug-in can add a tag with a prefix that the answer does not declare,
  such as `<UDF:ICICIBANKTRANSID>`. The parser declares that prefix on the
  root, and the readers pass over those tags.
- `DESC/CMPINFO` holds counts such as `<VOUCHER>342</VOUCHER>`. No reader
  takes a count for a record.
- The profit and loss answer pairs `DSPACCNAME` with `PLAMT`. A row with only
  `PLSUBAMT` is a detail row of the group above it. The net counts group rows
  only.
- One bill with a date that the bridge cannot read does not fail the report.
  The bill answers a null date, and `overdue_days` comes from `BILLOVERDUE`.

## Answers to record on the office PC

A synthetic fixture is not proof. Record each answer below on the office PC,
and save it under `fixtures/recorded/`. Remove the matching SYNTHETIC file
when the recorded one lands.

| # | Request | Why |
|---|---|---|
| R01 | A GET with no body | `is_up` needs the body "TallyPrime Server is Running" (recorded 2026-12-02) |
| R02 and on | The files in `fixtures/requests/` | Each tool builds on one of them. `reader/recording.py` says why for each. `RERECORD.md` lists the requests that wait for the next recording |

Run the recorder on the Tally PC, in Windows PowerShell. It needs no Python.
It fills in the names and the dates, sends each request, and keeps each
answer, its headers and a run log:

```powershell
powershell -ExecutionPolicy Bypass -File recorder\record.ps1 -Company "<exact company name>" `
  -Ledger "<a busy ledger>" -YearFrom 2026-04-01 -AsOf 2026-11-30 `
  -MonthFrom 2026-11-01 -MonthTo 2026-11-30 `
  -Guid "<a GUID from R09b>" -VoucherType "<its type>" -VoucherNumber "<its number>"
```

With Python, `python -m tally_bridge record-requests <folder>` writes the same
requests with the same inputs (`--company`, `--ledger`, `--year-from`,
`--as-of`, `--month-from`, `--month-to`).

For each answer, note the encoding in the headers. For R06c, note if the
amounts of the Dr ledger are negative. That proves the sign rule of brief §5.5.
