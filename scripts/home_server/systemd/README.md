# Box timers

User units for the home box (user `dev`). Install one with:

    mkdir -p ~/.config/systemd/user
    cp scripts/home_server/systemd/metorite-reaper.* ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now metorite-reaper.timer

Run `python3 scripts/reaper.py --dry-run` first. It lists what the reaper would
stop or remove. Read the log with `journalctl --user -u metorite-reaper`.

## Left loops and test runs (CIV-16)

The reaper also finds the processes that an agent left behind. A shell wait
loop (`until` or `while`, with `sleep`) or a `pytest` run is a candidate. It
must belong to the user of the reaper, and it must be older than its limit.

| Process | Limit |
|---|---|
| Wait loop whose parent is init | 2 h |
| Other wait loop | 6 h |
| `pytest` run | 3 h |

It stops a candidate only when its session ended or is idle:

- **Ended.** No `claude` process is above it, and each parent up to init is a
  shell or a wrapper (`bash`, `timeout`, `uv`, `nohup`).
- **Idle.** Each `claude` session above it has no process younger than
  10 minutes, and its status is `idle`. Its last transcript write is older than
  the limit, and older than 30 minutes. The reaper reads
  `~/.claude/sessions/<pid>.json` and the transcript that it names.

When the reaper cannot tell, it keeps the process. A parent that is not a
shell (tmux, sshd, systemd, a node host) is such a case. An empty transcript
(a remote session) is one too. It never touches the reaper or its ancestors.

The timer only LISTS these processes. To stop them, add `--apply` to
`ExecStart`. A stop sends SIGTERM to that one pid and waits 10 seconds. Then
the reaper sends SIGKILL, but only to the same process (same pid, same start
time). Each stop goes to the journal as `reaper: stop pid ...`.

    python3 scripts/reaper.py --count     # bash, sleep, node, claude, pytest of this user

**The PC.** Windows has no `/proc`, and Git Bash `ps` has no `etimes`. There
the reaper prints `no /proc on this host: nothing to do` and exits 0. Under WSL
it works as on the box.

## The resource budget (BOX-RES, task 4235)

The owner keeps CPU, RAM and disk in reserve for tests on this box. Install
the two pools and the health line once:

    install -D -m 0755 scripts/home_server/box_health.sh ~/.local/lib/metorite/box_health.sh
    cp scripts/home_server/systemd/metorite-{tests,lanes}.slice \
       scripts/home_server/systemd/metorite-box-health.* ~/.config/systemd/user/
    systemctl --user daemon-reload
    systemctl --user enable --now metorite-box-health.timer

| Unit | What it does |
|---|---|
| `metorite-tests.slice` | CPUWeight 1000, MemoryLow 8G. `heavy.sh` runs each heavy job here. |
| `metorite-lanes.slice` | CPUWeight 100, MemoryHigh 9G. A lane start (box.sh, and the keeper with `KEEPER_LANE_SLICE=metorite-lanes.slice` in its env file) runs in a scope here. |
| `metorite-box-health.timer` | Each minute, one line in `~/lanes/box-health.tsv`, and the machine record (IDLE-6b). |

**The machine record (IDLE-6b, task 4496).** `box_health.sh` also sends the
idle counts of `scripts/idle_work.py` with the MCP tool `report_box_health`.
It needs a box token with the scope `box:runner` alone, in
`~/.config/metorite/box-runner.env`. The file holds the one line
`METORITE_BOX_TOKEN=<token>`, with mode 0600, and the helper
`~/.local/bin/metorite-box-headers` of `box_connect.sh` reads it. With no file,
the script writes one journal line and sends nothing. The owner mints the
token (SW-77a) and writes the file.

**One sender for each box (MCAP-5b, task 5123).** The route of
`report_box_health` sets every column from the newest report. A second sender
on the same box nulls the fields of the first each minute. So one script sends.
`scripts/machine_health_report.py` sends the capacity, the limits, `quota_state`
and the idle counts, with the token in `~/.config/metorite/machine-health.env`.

It reads `~/lanes/idle-work.tsv` as `box_health.sh` does, and sends no
`idle_counts` when the file is absent or older than 2.5 hours.

When `machine-health.env` exists, `box_health.sh` still writes its TSV line.
It sends nothing while the sent-stamp is fresh, and it logs one line.
The stamp is `~/.local/state/metorite/machine-health.sent`, and fresh means under 5 minutes old.
The skip needs that fresh stamp, so install and enable the reporter timer first.
A box with a stopped reporter falls back to `box_health.sh`.
With no `machine-health.env`, `box_health.sh` sends as before.

Do not mint a second token for one box, because the Agents map then shows two
machines. The fence is `test_one_box_sends_one_report_when_machine_health_env_exists`.

- **The weights compare only inside `user@1001.service`.** Lanes that run in
  a login session's scope (a claude daemon that a shell started) are not in
  the lanes slice. A daemon that a wrapped lane start spawns is. To move the
  lanes, stop the daemon and start a lane through box.sh or the keeper. That
  stops every lane for a moment, so plan it with the orchestrator.
- **The io controller is not delegated to the user**, so disk priority cannot
  be set per job. The slot queue of `heavy.sh` (3 slots, a 4 GB memory floor.
  With a memory limit on the user: 2 slots, a third one while 14 GB are free, and a 6 GB floor)
  limits the disk load instead.
- **dev_up on the box** starts a NEW Postgres on tmpfs, with `fsync`,
  `synchronous_commit` and `full_page_writes` off. It runs at most 2 stacks,
  and dev_db.sh runs at most 3 scratch sets. `METORITE_BOX_LIMITS=0` turns
  the limits off.
- Owner acts, not built here: `.wslconfig` (RAM and swap of the VM) and
  `vm.swappiness` need a WSL restart or the admin user.
