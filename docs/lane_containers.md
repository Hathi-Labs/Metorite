# Lane containers: one agent lane in one capped container

<!-- ste-tier: strict -->

**What this page owns:** how to build the lane image. It also owns how to
run a lane in a container with a memory cap and a CPU cap. Task 4557 wrote it on
2026-11-30, after a pilot on `aroh-dev-1`. `docs/home_box.md` §3 still owns
how a lane runs today, as a `claude --bg` session on the host.

**State:** slice 1 is a pilot. No real lane runs in a container yet. A real
lane moves only when Ishaan or the owner says so.

---

## 1. Why

A lane on the host has no cap. One lane that runs a large test can take the
memory of every other lane. A container gives each lane its own cap, and a
lane that hits its cap stops alone. The same image also runs on any cloud
machine.

## 2. The parts

| Part | File | What it does |
|---|---|---|
| The image | `scripts/lane_container/Dockerfile` | Ubuntu 24.04, git, gh, jq, `psql` 16, the Docker CLI, Node 20, uv and Python 3.12, and the Claude Code CLI at the host's version |
| The run script | `scripts/lane_container/lane.sh` | `build`, `start`, `run`, `stats`, `logs` and `stop` |
| The fence | `tests/unit/test_lane_container.py` | Fails on a secret in the image, a build flag that adds a host file, a missing cap, a mount outside the fixed list, a worktree that is not checked, or a stop that is not by id and user |

## 3. The rules

⚠️ **A lane container is a RESOURCE cap. It is NOT a security boundary.** The
container mounts the host Docker socket. So a lane can start a new container
that mounts any folder of the host user, such as `~/.ssh` or
`~/.config/gcloud`. Trust a lane in a container exactly as you trust a lane on
the host.

The rules below keep secrets out of the image and keep the default mounts
small. They do not stop a lane that sets out to read a host file.

1. **No secret goes into the image.** `lane.sh build` sends the Dockerfile on
   stdin with no build context. No file from the repo or from a home folder
   can reach a layer. Do not add a `COPY` or `ADD` from disk.
2. **The image stays on the machine, one for each user.** The tag is
   `metorite-lane-<user>:local`, because the build puts the user's uid and
   HOME into the image. `lane.sh` refuses an image of another user. Do not
   push it to a registry.
3. **The sign-ins are bind mounts, never copies of a token.** The container
   mounts the host user's `~/.claude` folder, which holds the Claude account
   and the Metorite MCP OAuth token. A copied token that refreshes spends the
   shared refresh token, and then every lane signs out (`docs/home_box.md`
   §5.3).
4. **`~/.claude.json` is a copy for each lane.** It holds settings and no
   token. Host sessions rewrite it by a rename, so a mount of the one file
   goes stale. `lane.sh` copies it once to
   `~/lanes/.lane-state/<lane>/claude.json`.
5. **The mounts are a fixed list.** The fence holds the list. The list has no
   `~/.ssh`, no `.env` file, no cloud SDK sign-in and no secrets drop folder.
   `gh` mounts read-only. `lane.sh` refuses a worktree that is not the top
   folder of a git worktree, and it refuses `$HOME`. A new mount needs a
   change to the fence in the same PR.
6. **Each container has caps.** The defaults are 6 GB of memory, no swap,
   4 CPUs and 4096 processes. `--memory` and `--cpus` change them.
7. **Stop a container by its id.** One Docker daemon serves every user of a
   box. Each container carries the labels `metorite.lane=<lane>` and
   `metorite.lane.user=<user>`, and its name is `mlane-<user>-<lane>`.
   `lane.sh stop <lane>` finds the one id with both exact labels.

## 4. The commands

Build the image once, and again after a Claude Code update:

```bash
bash scripts/lane_container/lane.sh build
```

Run one command in a capped lane container, in the foreground:

```bash
bash scripts/lane_container/lane.sh run <lane> <worktree> -- uv run pytest tests/unit/test_x.py -q
```

`run --keep` keeps the container after the command ends, so `status` can
show its exit code and whether the cap killed it. Remove it with `stop`.

Read the state of each lane container of your user:

```bash
bash scripts/lane_container/lane.sh status [<lane>]
```

`status` shows one row for each container. A row holds the lane, the id, the
state, the start time and the restarts. It also holds `OOM`, the exit code,
the memory against its cap, and the CPU cap. `OOM true` with exit code 137 means that the kernel stopped
the lane at its memory cap. Give the lane a larger `--memory`, or split the
work.

Start a lane from its start note `~/lanes/<lane>.txt`:

```bash
bash scripts/lane_container/lane.sh start <lane> <worktree> --model sonnet
bash scripts/lane_container/lane.sh stats
bash scripts/lane_container/lane.sh logs <lane>
bash scripts/lane_container/lane.sh stop <lane>
```

`start` runs `claude -p --permission-mode auto` on the note, with
`--restart on-failure:3`. A restart reads the same note again.
⚠️ The pilot did not run `start`. The Claude Code auto mode check refused to
start an autonomous session in a container. Ishaan or the owner must allow it
first (§6).

## 5. Inside the container

- The worktree mounts at the same path as on the host, with the main `.git`
  folder. So `git`, the hooks and the project memory of Claude Code all work.
- `~/lanes` mounts read-write, so `~/lanes/r8run` and its slot locks work.
- The container uses the host network and the host Docker socket. So
  `scripts/dev_db.sh` and the R8 slots work with no change. User `dev` is
  already in the `docker` group, so the socket gives the lane no right that
  the host user does not have. It does remove the boundary (§3).
- `~/.cache/uv` and `~/.npm` mount read-write and are shared. uv and npm
  lock their caches. Each worktree keeps its own `.venv` and `node_modules`.

## 6. The pilot, 2026-11-30

The pilot ran on `aroh-dev-1` (32 vCPU, 62 GB), task 4607. It used
`lane.sh run` with the default caps, in a new worktree.

| Step | Result | Time |
|---|---|---|
| `uv sync` | exit 0 | 15 s |
| `pytest tests/unit/test_worktree_remove.py` | 3 passed | 10 s |
| `~/lanes/r8run` with `test_board_stats_r8.py` | 43 passed, 0 skipped | 243 s |
| The caps in the container's cgroup | `memory.max` 6 GiB, `cpu.max` 4 CPUs, `pids.max` 4096 | — |

| Cost | Value | Source |
|---|---|---|
| Memory, highest sample | 2.47 GiB | `docker stats`, 63 samples |
| Memory, cgroup peak with the page cache | 4.3 GiB | `memory.peak` |
| CPU, highest sample | 1.27 CPUs | `docker stats` |
| Processes, highest | 23 | `docker stats` |
| Image | 1.59 GB, once for each user of a machine | `docker image ls` |
| `.venv` of the worktree | 1.2 GB | `du` |

A check of the image found no credential file:
`docker run --rm --network none metorite-lane-dev:local find / -xdev -name '.credentials*' -o -name '*.env'`.

### 6.1 A lane over its cap stops alone (2026-12-01, task 4644)

Two containers ran at once. The neighbour had a 1 GiB cap and ran `sleep`.
The victim had a 256 MiB cap and tried to allocate 1 GiB.

| Container | State | OOM | Exit | Memory |
|---|---|---|---|---|
| `oom-victim` | exited | true | 137 | — of 256 MiB |
| `oom-neighbour` | running | false | 0 | 3 MiB of 1 GiB |

The kernel stopped the victim only. The neighbour and the host did not notice.

### 6.2 R8 databases: shared slots, not a pair for each lane (task 4557 item 5)

One R8 file ran through `r8run` from a lane container, on slot 1, on
2026-12-01. It gave 43 passed and 0 skipped. `docker stats` sampled every
database container each 3 seconds.

| Measure | Value |
|---|---|
| One slot pair during the run (tenant and console, highest) | 294 MiB and 79 MiB, about 0.4 GB |
| One idle slot pair on the box (8 pairs) | 0.37 to 0.56 GB |
| The lane container during the same run (highest) | 2.6 GiB |
| Four shared slots, for any number of lanes | about 1.6 GB |
| One pair for each lane, 14 lanes | about 5.6 GB, held all day |

**Decision: keep the four shared `r8run` slots.** A pair for each lane holds
memory all day for a database that a lane uses for minutes. Each pair would
also apply the whole migration ladder again. A shared slot waits only when
four R8 runs go at once, and `r8run` then exits 75 and the lane tries again.
A database inside the lane cap needs a second Postgres design, because
`dev_db.sh` builds its databases as containers on the host Docker.

## 7. Traps

- **A PID in a shared log is a container PID.** `~/lanes/r8run.log` wrote
  `pid=259` for the pilot. The host cannot stop that PID. Stop the container
  by its id.
- **Each container that a lane starts sits outside the lane cap.** That
  covers the R8 slot databases of `r8run`, `dev_db.sh` and the whole
  `dev_up.sh` stack. They run on the host Docker. §6.2 shows why the R8
  databases stay shared.
- **A reused lane name keeps its old `claude.json` copy.** Delete
  `~/lanes/.lane-state/<lane>` to take a fresh copy.
- **The host network removes the private `localhost`.** A test that falls
  back to `localhost:5432` reaches a host database. On `aroh-dev-1` those are
  scratch and dev databases only.

## 8. What comes next

1. Ishaan or the owner allows `lane.sh start` for one real lane.
2. Two real lanes each land one PR from a container.
3. The keeper starts and restarts container lanes.
4. The keeper reads `lane.sh status` and restarts a lane that the cap stopped.
