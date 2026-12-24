#!/usr/bin/env bash
# Run the pr-check suite in the preset `metorite-ci` distro, all jobs at once.
#
#   bash scripts/ci_pc/run_suite.sh [--e2e] [--no-e2e] [--shards N]
#
# SHARDS. pr-check splits the unit suite 6 ways, one runner each. Here the
# count comes from FREE MEMORY, not from cores.
#
# 🔴 2026-10-20: 12 shards (picked from 20 cores) plus e2e and the dev stack
# ran the WSL2 VM out of its 32 GB. The VM stopped answering
# (HCS_E_CONNECTION_TIMEOUT), git died with "Bus error", and Docker Desktop
# hung, for every session on the PC. A shard is a pytest process and two
# Postgres servers whose data sits in RAM (tmpfs), about 2.5 GB. So:
#   * SHARDS = (MemAvailable - 10 GB) / 2.5 GB, from 2 to 12, and at most
#     half the cores. 10 GB stays for e2e, the other jobs and the dev stack;
#   * every container has a hard memory cap, so a runaway job is killed
#     and reported FAIL instead of freezing the VM.
# Measured: 6 shards took 17.6 min and 12 took 17.0. One 10-minute test file
# (test_crm_field_studio_r8.py) is the floor, so more shards buy little.
#
# You do not call this by hand. `scripts/ci_local.sh` (from Windows) sends the
# commit here, checks it out, and runs this file FROM THAT COMMIT.
#
# Every job's commands come from .github/workflows/pr-check.yml, through
# steps.py. This file adds only what GitHub gives each job for free:
#
# ⚠️ A PRIVATE NETWORK PER JOB. All WSL2 distros on this PC share one
# network, and Docker Desktop's dev stack publishes Postgres on *:5432 and
# Redis on *:6379 there. The first local run (2026-10-19) let tests that fall
# back to localhost:5432 reach the owner's real dev database. So each job runs
# in a container (scripts/ci_pc/Dockerfile), where localhost is private:
#   * a job with database services runs in a "pod": its Postgres containers
#     share one network namespace with the job, on the EXACT ports pr-check
#     names (5433 and 5434 for a shard, 5432 for the ladder). So `localhost`
#     means what it means on GitHub, and no DSN is rewritten;
#   * every other job runs in a container of its own.
set -u
cd "$(dirname "$0")/../.."
export PATH="$HOME/.local/bin:$PATH"

E2E=no   # opt-in with --e2e: see "The browser suite" below
SELECT_FILE=""   # --select-file F: run only the test files listed in F (CIV-6)
avail_gb=$(awk '/^MemAvailable:/ {print int($2 / 1048576)}' /proc/meminfo)
# Below 8 GB free, even 2 shards plus the other jobs could stall the VM that
# Docker Desktop and every distro share. Refuse, and say why.
# Under ci_local.sh (CI_SLOT_GRANTED=1) slots.sh has already reserved the
# memory, and other runs lower MemAvailable on purpose, so this does not apply.
if [ -z "${CI_SLOT_GRANTED:-}" ] && [ "$avail_gb" -lt 8 ]; then
  echo "local CI: the WSL VM has only ${avail_gb} GB free. Something else holds it." >&2
  echo "Wait for it, or check with: bash scripts/ci_pc/doctor.sh (from Windows)" >&2
  exit 3
fi
SHARDS=$(( (avail_gb - 10) * 2 / 5 ))
[ "$SHARDS" -gt $(( $(nproc) / 2 )) ] && SHARDS=$(( $(nproc) / 2 ))
[ "$SHARDS" -gt 12 ] && SHARDS=12
[ "$SHARDS" -lt 2 ] && SHARDS=2
while [ $# -gt 0 ]; do
  case "$1" in
    --e2e) E2E=yes; shift ;;
    --no-e2e) E2E=no; shift ;;
    --shards) SHARDS="$2"; shift 2 ;;
    --select-file) SELECT_FILE="$2"; shift 2 ;;
    --full) SELECT_FILE=""; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done
[ "$SHARDS" -ge 1 ] 2>/dev/null || { echo "--shards needs a number" >&2; exit 2; }

SHA="$(git rev-parse --short HEAD)"
# $$ in both: two runs on one lane can start in the same second (CIV-6), and
# container names and the log folder must not collide.
TAG="$(date +%H%M%S)-$$"
RUN="$HOME/runs/$(date +%Y%m%d-%H%M%S)-$SHA-$$"
mkdir -p "$RUN"
T0=$(date +%s)
if [ -n "$SELECT_FILE" ]; then what="$(wc -l < "$SELECT_FILE") selected test files"; else what="every test"; fi
echo "local CI for $SHA, $what, $SHARDS unit shards (${avail_gb} GB free). Logs: $RUN"
# Keep the last 10 runs. Their logs and reports grew the distro's disk.
ls -dt "$HOME"/runs/*/ 2>/dev/null | tail -n +11 | xargs -r rm -rf

# ── The job image: rebuilt only when its Dockerfile changes ────────────────
IMAGE="metorite-ci-job:$(sha256sum scripts/ci_pc/Dockerfile | cut -c1-12)-$(id -u)-$(id -g)"
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "building $IMAGE (once per Dockerfile change)"
  docker build -q --build-arg CI_UID="$(id -u)" --build-arg CI_GID="$(id -g)" -t "$IMAGE" scripts/ci_pc >/dev/null \
    || { echo "image build failed"; exit 1; }
fi

# ── Dependencies: only when a lockfile moved ──────────────────────────────
# Each run has its own checkout (CIV-6), so its .venv is its own: uv links
# from its cache, which takes seconds. node_modules is the slow part. Under
# ci_local.sh (CI_DEPS_DIR) it comes from a store keyed by the lockfile hash:
# the first run with a new lockfile runs `npm ci`, and every other run copies
# it with hard links. `.cache` is removed from the copy, because a tool that
# rewrites a cached file in place would change the store through the link.
uv sync -q || { echo "uv sync failed"; exit 1; }
for app in control_plane operator_console; do
  lock="$(sha256sum "workbench/$app/package-lock.json" | cut -d' ' -f1)"
  if [ -n "${CI_DEPS_DIR:-}" ]; then
    mkdir -p "$CI_DEPS_DIR"
    store="$CI_DEPS_DIR/$app-${lock:0:16}"
    (
      flock -w 1200 4 || exit 1
      if [ ! -f "$store/.done" ]; then
        echo "npm ci: $app (no store for this lockfile)"
        rm -rf "$store"; rm -rf "workbench/$app/node_modules"
        (cd "workbench/$app" && npm ci --no-audit --no-fund --loglevel=error) || exit 1
        mkdir -p "$store" && cp -al "workbench/$app/node_modules" "$store/node_modules" || exit 1
        rm -rf "$store/node_modules/.cache"; touch "$store/.done"
      elif [ ! -d "workbench/$app/node_modules" ]; then
        cp -al "$store/node_modules" "workbench/$app/node_modules" || exit 1
      fi
      touch "$store/.done"
      # Keep the 3 newest stores of this app.
      ls -dt "$CI_DEPS_DIR/$app"-*/ 2>/dev/null | tail -n +4 | xargs -r rm -rf
    ) 4>"$CI_DEPS_DIR/$app.lock" || { echo "npm ci failed for $app"; exit 1; }
    continue
  fi
  if [ "$(cat "workbench/$app/node_modules/.ci-lock" 2>/dev/null)" != "$lock" ]; then
    echo "npm ci: $app (its lockfile moved)"
    (cd "workbench/$app" && npm ci --no-audit --no-fund --loglevel=error && echo "$lock" > node_modules/.ci-lock) \
      || { echo "npm ci failed for $app"; exit 1; }
  fi
done
(cd workbench/control_plane && npx playwright install chromium >/dev/null 2>&1)

# ⚠️ -w "$PWD" on every job container. The image's WORKDIR is ~/metorite, so
# without it a run in its own worktree (CIV-6) tested the shared clone, which
# holds some OTHER run's commit. The first two-run test (2026-11-04) did that.
# ── Containers, and their cleanup ─────────────────────────────────────────
CONTAINERS=()
cleanup() { [ ${#CONTAINERS[@]} -gt 0 ] && docker rm -f "${CONTAINERS[@]}" >/dev/null 2>&1; true; }
trap cleanup EXIT

# pg <name> <image> <port> <user> <password> <db> [<pod>]
# The first Postgres of a pod owns the network. The next one joins it.
pg() {
  local net=() ; [ -n "${7:-}" ] && net=(--network "container:$7")
  # Capped: the data is in RAM, so an uncapped server can grow until the VM
  # stops. A ladder database is well under 1 GB.
  docker run -d --name "$1" "${net[@]}" -e POSTGRES_USER="$4" -e POSTGRES_PASSWORD="$5" -e POSTGRES_DB="$6" \
    --memory 1536m --tmpfs /var/lib/postgresql/data:size=1g "$2" -c port="$3" >/dev/null || return 1
  CONTAINERS+=("$1")
  for _ in $(seq 1 60); do docker exec "$1" pg_isready -q -p "$3" >/dev/null 2>&1 && return 0; sleep 1; done
  echo "Postgres $1 did not start"; return 1
}

# redis <name> <pod>: a Redis 7 in the network of a pod (task 5796), on 6379.
# pr-check's `test` job starts one for the link suites. Without it the guard
# reads "LINK_R8_REDIS_URL unset" as a disarmed R8 gate.
redis() {
  docker run -d --name "$1" --network "container:$2" --memory 256m redis:7-alpine >/dev/null || return 1
  CONTAINERS+=("$1")
  for _ in $(seq 1 30); do docker exec "$1" redis-cli ping >/dev/null 2>&1 && return 0; sleep 1; done
  echo "Redis $1 did not start"; return 1
}

DOCKER_GID="$(stat -c %g /var/run/docker.sock)"
# job <label> <pod or ""> <steps.py args...>
job() {
  local label="$1" pod="$2"; shift 2
  .venv/bin/python scripts/ci_pc/steps.py "$@" > "$RUN/$label.sh" || { echo "1 0" > "$RUN/$label.rc"; return; }
  local net=(); [ -n "$pod" ] && net=(--network "container:$pod")
  # ⚠️ ONE backup-restore job at a time on the daemon (CIV-6, 2026-11-04). The
  # rehearsal (rehearse_verify_scratch.sh) counts the verify containers of the
  # WHOLE Docker daemon and fails when it sees another run's. It is about 30
  # seconds, so the lock costs little. The lock file is on the host.
  local lk=(); [ "$label" = backup-restore ] && lk=(flock "$HOME/.ci-backup-restore.lock")
  # The same for the Next app's tests: some assert a wall-clock bound
  # (bodyLook.test.ts: "under 100 ms"), and two vitest runs at once broke it
  # (110 ms, 2026-11-04). The other jobs are not timed.
  [ "$label" = frontend ] && lk=(flock "$HOME/.ci-frontend.lock")
  # Task 1304. `tsc --noEmit` of the control plane died at the default heap of
  # about 2 GB in this container, so the vitest step never ran. The container
  # has 4 GB, so the heap is 3 GB. GitHub's runner has more memory, and pr-check.yml
  # stays as it is.
  local env=()
  case "$label" in frontend|operator-console) env=(-e NODE_OPTIONS=--max-old-space-size=3072);; esac
  (
    s=$(date +%s)
    "${lk[@]}" docker run --rm --name "ci-job-$label-$TAG" -w "$PWD" "${net[@]}" --memory 4g --memory-swap 4g "${env[@]}" \
      -v "$HOME:$HOME" -v /var/run/docker.sock:/var/run/docker.sock --group-add "$DOCKER_GID" \
      "$IMAGE" bash "$RUN/$label.sh" > "$RUN/$label.log" 2>&1
    echo "$? $(( $(date +%s) - s ))" > "$RUN/$label.rc"
  ) &
}

# ── Services, in pods, on the ports pr-check uses ─────────────────────────
for i in $(seq 1 "$SHARDS"); do
  pg "ci-cc-$i-$TAG" postgres:16 5433 cc cc cc_platform || exit 1
  pg "ci-tn-$i-$TAG" pgvector/pgvector:pg16 5434 acb acb acb_tenant "ci-cc-$i-$TAG" || exit 1
  redis "ci-rd-$i-$TAG" "ci-cc-$i-$TAG" || exit 1
done
pg "ci-ladder-$TAG" pgvector/pgvector:pg16 5432 postgres ladder postgres || exit 1
pg "ci-backup-$TAG" postgres:16 5432 postgres rehearsal postgres || exit 1

# ── Jobs ──────────────────────────────────────────────────────────────────
# The local CI tests the whole commit. So it gives pr-check's `changes` job
# (CIV-3) a FULL result: every shard runs tests/unit, and the guard checks
# every --must-run file. Fence: tests/unit/test_ci_pc.py.
FULL_RUN=(--ctx needs.changes.result=success --ctx needs.changes.outputs.full=true --ctx needs.changes.outputs.files=
          --ctx steps.pick.outputs.mode=full --ctx steps.pick.outputs.paths= --ctx steps.pick.outputs.splits=6
          --ctx "needs.changes.outputs.shards=[1,2,3,4,5,6]")
rm -rf junit
# A selected run (CIV-6) gives the shard jobs a selection result in place of a
# FULL one: pr-check's own pick step then runs the listed files, and pytest-split
# still divides them over the shards. The "Unit tests" guard below needs every
# shard's report for the WHOLE suite (--must-run files), so a selected run
# skips it: each shard job already fails on a red test.
SHARD_CTX=("${FULL_RUN[@]}")
if [ -n "$SELECT_FILE" ]; then
  SHARD_CTX=(--ctx needs.changes.result=success --ctx needs.changes.outputs.full=false
             --ctx "needs.changes.outputs.files=$(tr '\n' ' ' < "$SELECT_FILE")"
             --ctx steps.pick.outputs.mode=selection --ctx steps.pick.outputs.splits=6
             --ctx "steps.pick.outputs.paths=$(tr '\n' ' ' < "$SELECT_FILE")"
             --ctx "needs.changes.outputs.shards=[1,2,3,4,5,6]")
fi
# CIV-4e-2 (task 4499). pr-check runs each shard under 4 pytest-xdist workers.
# Here a shard container has a 4 GB cap, sized for ONE pytest process, and this
# PC runs more shards instead. So `-n 0` turns the workers off: this lane is
# SERIAL, and it cannot see a failure that only xdist shows. Two are known:
#   * a test id made from a random value, so the workers collect different
#     ids. tests/conftest.py fails each collection, serial too, on such an id.
#     Fence: tests/unit/test_collection_ids_are_stable.py.
#   * a file order that only xdist makes. A cached structlog logger hid its
#     events from capture_logs. tests/conftest.py turns that cache off.
#     Fence: tests/unit/test_structlog_cache_off.py.
# Another order fault of the same kind stays possible. pr-check shows it.
for i in $(seq 1 "$SHARDS"); do
  job "shard-$i" "ci-cc-$i-$TAG" test --ctx matrix.shard=$i "${SHARD_CTX[@]}" "--replace=--splits 6=>--splits $SHARDS" \
    --set LINK_R8_REDIS_URL=redis://127.0.0.1:6379/0 \
    --set R8_REDIS_URL=redis://127.0.0.1:6379/1 \
    "--replace=-n 4 --dist loadfile=>-n 0"
done
job lint "" lint
job migrations "ci-ladder-$TAG" migrations
job backup-restore "ci-backup-$TAG" backup-restore
job frontend "" frontend
job operator-console "" frontend-operator
job secret-scan "" secret-scan --ctx "github.event.pull_request.base.sha=$(git merge-base origin/main HEAD)"
# Caddy validates in its own image through the Docker socket: no pod needed,
# and its `$PWD` mount must be a path the Docker engine sees (it is: /home/ci).
job caddy "" caddy
# The WhatsApp group trial is Go, in its own image (FO-70a). It downloads its
# modules, so only a change to it runs it, as on GitHub.
if ! git diff --quiet "$(git merge-base origin/main HEAD)" HEAD -- apps/services/wa_group_trial; then
  job wa-group-trial "" wa-group-trial
fi

wait

# CIV-22 (task 2288). A shard that failed ONLY on tests of box_known_env.txt (a
# fault of this box, each with a reason and a task) counts as "expected". The
# test still ran and its failure is in the log. Any other failure keeps the run
# RED. GitHub's pr-check never reads the list.
KNOWN_ENV=scripts/ci_pc/box_known_env.txt
for i in $(seq 1 "$SHARDS"); do
  # Only pytest exit code 1 ("tests failed") can be excused. 2 to 5 (interrupted, an
  # internal error, a usage error, no test) are not a failure of a listed test.
  if [ "$(cut -d' ' -f1 "$RUN/shard-$i.rc")" = 1 ] && [ -f "junit/shard-$i.xml" ] \
     && .venv/bin/python scripts/ci_pc/box_verdict.py shard "$KNOWN_ENV" "junit/shard-$i.xml" > "$RUN/shard-$i.expected" 2>/dev/null; then
    echo "expected" > "$RUN/shard-$i.state"
  else
    rm -f "$RUN/shard-$i.expected"
  fi
done

# The guard reads every shard's junit, so it runs after them.
shards_ok=success
for i in $(seq 1 "$SHARDS"); do
  [ "$(cut -d' ' -f1 "$RUN/shard-$i.rc")" = 0 ] || [ -f "$RUN/shard-$i.state" ] || shards_ok=failure
done
if [ -z "$SELECT_FILE" ]; then
  job unit-tests "" unit-tests --ctx "needs.test.result=$shards_ok" "${FULL_RUN[@]}"
  wait
fi

# ── The browser suite: opt-in, AFTER the unit phase, in three parts ────────
#
# 🔴 2026-10-20: one `next dev` for the whole suite grew past its 6 GB cap
# (kernel log: "Killed process next-server ... anon-rss 5.5 GB"). Every test
# after that read ERR_CONNECTION_REFUSED: 409 of 482 "failed" in four runs
# that passed on GitHub. GitHub splits the suite six ways, each on its own
# 16 GB runner. So here:
#   * three parts, one after the other. Each part starts a FRESH dev server
#     and stops it, so the memory never piles up. Three at once would fight
#     over one `.next` folder;
#   * after the unit phase, so the two never compete for memory;
#   * opt-in (`--e2e`). It adds about 20 minutes, and GitHub runs it on
#     every PR that touches workbench/control_plane.
if [ "$E2E" = yes ]; then
  printf '%s\n' 'cd workbench/control_plane' 'rc=0' \
    'for p in 1 2 3; do echo "== part $p of 3"; npx playwright test --project=ci --shard=$p/3 || rc=1; done' \
    'exit $rc' > "$RUN/e2e.sh"
  s=$(date +%s)
  docker run --rm --name "ci-job-e2e-$TAG" -w "$PWD" --memory 10g --memory-swap 10g -v "$HOME:$HOME" "$IMAGE" \
    bash "$RUN/e2e.sh" > "$RUN/e2e.log" 2>&1
  echo "$? $(( $(date +%s) - s ))" > "$RUN/e2e.rc"
fi
# Keep this run's reports with its logs. The next run cleans the checkout,
# and the reports are where the slow tests show (per-test time).
cp -r junit "$RUN/junit" 2>/dev/null || true

# ── Summary ───────────────────────────────────────────────────────────────
ADVISORY=" secret-scan "   # continue-on-error in pr-check
fail=0 expected=0 bad=()
printf '\n%-18s %-8s %s\n' JOB RESULT SECONDS
for f in "$RUN"/*.rc; do
  name="$(basename "$f" .rc)"; read -r rc secs < "$f"
  if [ "$rc" = 0 ]; then res=pass
  elif [ -f "$RUN/$name.state" ]; then res=expected; expected=$(( expected + $(wc -l < "$RUN/$name.expected") ))
  elif [[ "$ADVISORY" == *" $name "* ]]; then res=warn
  else res=FAIL; fail=1; bad+=("$name")
  fi
  printf '%-18s %-8s %s\n' "$name" "$res" "$secs"
  if [ "$res" = FAIL ]; then
    # pytest -v prints the verdict at the END of a line ("... FAILED [ 40%]").
    # A test NAME can hold the word ("pg_restore FAILED in ..."), so match
    # the verdict only where pytest puts it. Skip the RERUN lines.
    grep -hE " (FAILED|ERROR)( \[ *[0-9]+%\])?$|::error::|^ +[0-9]+ failed$" "$RUN/$name.log" 2>/dev/null \
      | grep -v RERUN | cut -c1-160 | head -4 | sed "s/^/    /"
  fi
  if [ "$res" = expected ]; then
    sed "s/^/    box-only failure (box_known_env.txt): /" "$RUN/$name.expected" | cut -c1-200
  fi
  # Advisory steps inside a job (process fences) print ::warning:: and pass.
  grep -h "^::warning::" "$RUN/$name.log" 2>/dev/null | cut -c1-160 | head -2 | sed "s/^/    /"
done
echo
echo "total $(( $(date +%s) - T0 ))s. Logs: $RUN"
# CIV-22: one verdict line, also written to the run folder. lane_handover.sh reads
# it: a hand-over needs a GREEN line for the full commit id of the PR head.
mode=full; [ -n "$SELECT_FILE" ] && mode=selection
verdict=GREEN; [ $fail = 0 ] || verdict=RED
.venv/bin/python scripts/ci_pc/box_verdict.py line "$verdict" "$(git rev-parse HEAD)" "$mode" "$expected" "${bad[@]}" | tee "$RUN/verdict"
[ $fail = 0 ] && echo "local CI: $verdict ($SHA), $expected expected box-only failure(s)" || echo "local CI: $verdict ($SHA). Read the log of each FAIL job above."
exit $fail
