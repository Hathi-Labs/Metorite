#!/usr/bin/env bash
# lane.sh - run one agent lane in its own container, with a memory and CPU cap.
# Task 4557. docs/lane_containers.md owns the design and the commands.
#
#   bash scripts/lane_container/lane.sh build
#   bash scripts/lane_container/lane.sh start <lane> <worktree> [--note F] [--model M] [--memory 6g] [--cpus 4]
#   bash scripts/lane_container/lane.sh run   <lane> <worktree> [caps] [--keep] -- <command...>   # one command, foreground
#       --keep leaves the exited container for `status` (OOM, exit code). `stop` removes it.
#   bash scripts/lane_container/lane.sh status [<lane>]   # state, restarts, OOM kill, memory against the cap
#   bash scripts/lane_container/lane.sh stats [<lane>]
#   bash scripts/lane_container/lane.sh logs  <lane>
#   bash scripts/lane_container/lane.sh stop  <lane>
#
# Rules (fence: tests/unit/test_lane_container.py):
# - No secret goes into the image. `build` sends NO context. The sign-ins are
#   bind mounts of the host user's own files, never a copy: a copied OAuth
#   token that refreshes spends the shared refresh token (docs/home_box.md 5.3).
# - Every container gets a memory cap, a swap cap equal to it, a CPU cap and
#   a pids cap.
# - The mounts are a fixed list. None is a folder of keys: no ssh keys, no
#   dotenv files, no cloud SDK login, no secrets drop folder.
# - A container is a RESOURCE cap, not a security boundary. The Docker socket
#   mount lets the lane do what the host user can do (docs/lane_containers.md 3).
# - The box has one Docker daemon for several users. The image tag, the
#   container name and the labels all hold the host user, and `stop` stops
#   ONE container, by the id that the exact lane and user labels give.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ME="$(id -un)"
IMAGE="${LANE_IMAGE:-metorite-lane-$ME:local}"
MEMORY="${LANE_MEMORY:-6g}"
CPUS="${LANE_CPUS:-4}"
PIDS="${LANE_PIDS:-4096}"
MODEL="${LANE_MODEL:-sonnet}"
LANES_DIR="${LANES_DIR:-$HOME/lanes}"

say() { printf 'lane.sh: %s\n' "$*" >&2; }
die() { say "$*"; exit 2; }

valid_lane() { [[ "$1" =~ ^[a-z0-9][a-z0-9-]{0,39}$ ]] || die "a lane name is 1 to 40 of a-z, 0-9 and -, not '$1'"; }

# The id of the one container of a lane, by its exact label. Empty when none.
lane_id() { docker ps -aq --filter "label=metorite.lane=$1" --filter "label=metorite.lane.user=$ME"; }

cmd_build() {
    local claude_version docker_gid
    claude_version="$( (claude --version 2>/dev/null || true) | awk '{print $1}')"
    [ -n "$claude_version" ] || die "no claude CLI on PATH: install it, so the image pins the same version"
    docker_gid="$( (getent group docker || true) | cut -d: -f3)"
    [ -n "$docker_gid" ] || die "the host has no docker group"
    # `-` with stdin = the Dockerfile and NO build context.
    docker build -t "$IMAGE" \
        --build-arg "LANE_USER=$(id -un)" --build-arg "LANE_UID=$(id -u)" \
        --build-arg "LANE_GID=$(id -g)" --build-arg "DOCKER_GID=$docker_gid" \
        --build-arg "CLAUDE_CODE_VERSION=$claude_version" \
        - < "$HERE/Dockerfile"
}

# Parse caps and options. Sets NOTE, MODEL, MEMORY, CPUS and REST (after --).
parse_opts() {
    NOTE=""; REST=(); KEEP=0
    while [ $# -gt 0 ]; do
        case "$1" in
            --note) NOTE="$2"; shift 2 ;;
            --model) MODEL="$2"; shift 2 ;;
            --memory) MEMORY="$2"; shift 2 ;;
            --cpus) CPUS="$2"; shift 2 ;;
            --keep) KEEP=1; shift ;;
            --) shift; REST=("$@"); return 0 ;;
            *) die "unknown option '$1'" ;;
        esac
    done
}

# The image must be this user's build: its uid and HOME go into the layers.
check_image() {
    local user
    user="$(docker image inspect -f '{{.Config.User}}' "$IMAGE" 2>/dev/null)" \
        || die "no image $IMAGE: run 'lane.sh build' first"
    [ "$user" = "$ME" ] || die "image $IMAGE runs as '$user', not '$ME': run 'lane.sh build'"
}

# The docker run arguments that every lane container shares.
run_args() {
    local lane="$1" wt="$2" common
    [[ "$MEMORY" =~ ^[1-9][0-9]*[mg]$ ]] || die "--memory must be like 6g or 4096m, not '$MEMORY'"
    # A zero in any spelling (0, 00, 0.0) removes the cap, so compare numbers.
    [[ "$CPUS" =~ ^[0-9]+(\.[0-9]+)?$ ]] && awk "BEGIN { exit !($CPUS > 0) }" \
        || die "--cpus must be a number above 0, not '$CPUS'"
    [[ "$PIDS" =~ ^[1-9][0-9]*$ ]] || die "LANE_PIDS must be a whole number above 0, not '$PIDS'"
    [ -d "$wt" ] || die "no worktree at $wt"
    wt="$(cd "$wt" && pwd)"
    [ "$wt" != "$HOME" ] && [ "$wt" != / ] || die "the worktree must not be $wt"
    git -C "$wt" rev-parse --is-inside-work-tree >/dev/null 2>&1 || die "$wt is not a git worktree"
    [ "$(git -C "$wt" rev-parse --show-toplevel)" = "$wt" ] || die "give the top folder of the worktree, not $wt"
    common="$(git -C "$wt" rev-parse --path-format=absolute --git-common-dir)" || die "no git dir for $wt"
    [ -d "$common" ] || die "no git dir at $common"
    for need in "$HOME/.claude" "$HOME/.claude.json" "$HOME/.config/gh" "$HOME/.gitconfig" "$LANES_DIR"; do
        # A missing source would make docker create a root-owned folder there.
        [ -e "$need" ] || die "missing $need on the host"
    done
    check_image
    mkdir -p "$HOME/.cache/uv" "$HOME/.npm"
    # ~/.claude.json is config with no token (the OAuth tokens are in
    # ~/.claude/.credentials.json, inside the mounted folder). Host sessions
    # rewrite it by rename, so a bind mount of the one file goes stale and the
    # lane's writes are lost. Each lane gets its own copy, made at start.
    STATE="$LANES_DIR/.lane-state/$lane"
    mkdir -p "$STATE"
    [ -f "$STATE/claude.json" ] || install -m 600 "$HOME/.claude.json" "$STATE/claude.json"
    ARGS=(
        --name "mlane-$ME-$lane" --label "metorite.lane=$lane" --label "metorite.lane.user=$ME"
        --memory "$MEMORY" --memory-swap "$MEMORY" --cpus "$CPUS" --pids-limit "$PIDS"
        --network host
        -v "$wt:$wt"
        -v "$common:$common"
        -v "$HOME/.claude:$HOME/.claude"
        -v "$STATE/claude.json:$HOME/.claude.json"
        -v "$HOME/.config/gh:$HOME/.config/gh:ro"
        -v "$HOME/.gitconfig:$HOME/.gitconfig:ro"
        -v "$LANES_DIR:$LANES_DIR"
        -v "$HOME/.cache/uv:$HOME/.cache/uv"
        -v "$HOME/.npm:$HOME/.npm"
        -v "/var/run/docker.sock:/var/run/docker.sock"
        -e "METORITE_LANE=$lane"
        -w "$wt"
    )
}

cmd_start() {
    local lane="$1" wt="$2"; shift 2
    valid_lane "$lane"
    parse_opts "$@"
    [ -n "$NOTE" ] || NOTE="$LANES_DIR/$lane.txt"
    [ -f "$NOTE" ] || die "no start note at $NOTE"
    [ -z "$(lane_id "$lane")" ] || die "lane $lane already has a container: $(lane_id "$lane")"
    run_args "$lane" "$wt"
    # The note is read inside the container, from the mounted lanes folder,
    # so a restart (docker restart <id>) starts again from the same note.
    docker run -d --restart on-failure:3 "${ARGS[@]}" "$IMAGE" \
        bash -c 'exec claude -p --permission-mode auto --model "$0" "$(cat "$1")"' "$MODEL" "$NOTE"
}

cmd_run() {
    local lane="$1" wt="$2"; shift 2
    valid_lane "$lane"
    parse_opts "$@"
    [ ${#REST[@]} -gt 0 ] || die "run needs -- <command...>"
    [ -z "$(lane_id "$lane")" ] || die "lane $lane already has a container: $(lane_id "$lane")"
    run_args "$lane" "$wt"
    local rm=(--rm)
    [ "$KEEP" = 1 ] && rm=()
    docker run "${rm[@]}" "${ARGS[@]}" "$IMAGE" "${REST[@]}"
}

# One row per container of this user (running or not). OOM=true means the
# kernel killed the lane at its memory cap: raise --memory or split the work.
cmd_status() {
    local ids id
    if [ $# -gt 0 ]; then
        valid_lane "$1"
        ids="$(lane_id "$1")"
    else
        ids="$(docker ps -aq --filter label=metorite.lane --filter "label=metorite.lane.user=$ME")"
    fi
    [ -n "$ids" ] || { say "no lane container of $ME"; return 0; }
    printf '%-24s %-12s %-10s %-20s %-8s %-5s %-4s %-22s %s\n' \
        LANE ID STATE STARTED RESTARTS OOM EXIT MEMORY CPUS
    for id in $ids; do
        local f mem
        f="$(docker inspect -f '{{index .Config.Labels "metorite.lane"}}|{{.State.Status}}|{{.State.StartedAt}}|{{.RestartCount}}|{{.State.OOMKilled}}|{{.State.ExitCode}}|{{.HostConfig.Memory}}|{{.HostConfig.NanoCpus}}' "$id")"
        IFS='|' read -r lane state started restarts oom code memcap nanocpus <<<"$f"
        mem="-"
        if [ "$state" = running ]; then
            mem="$(docker stats --no-stream --format '{{.MemUsage}}' "$id" | tr -d ' ')"
        else
            mem="-/$(( memcap / 1048576 ))MiB"
        fi
        printf '%-24s %-12s %-10s %-20s %-8s %-5s %-4s %-22s %s\n' \
            "$lane" "${id:0:12}" "$state" "${started:0:19}" "$restarts" "$oom" "$code" "$mem" \
            "$(awk "BEGIN { printf \"%g\", $nanocpus / 1e9 }")"
    done
}

cmd_stats() {
    local ids
    if [ $# -gt 0 ]; then
        valid_lane "$1"
        ids="$(lane_id "$1")"
        [ -n "$ids" ] || { say "lane $1 has no container"; return 0; }
        # shellcheck disable=SC2086
        docker stats --no-stream $ids
    else
        ids="$(docker ps -q --filter label=metorite.lane --filter "label=metorite.lane.user=$ME")"
        [ -n "$ids" ] || { say "no lane container runs"; return 0; }
        # shellcheck disable=SC2086
        docker stats --no-stream $ids
    fi
}

cmd_logs() { valid_lane "$1"; local id; id="$(lane_id "$1")"; [ -n "$id" ] || die "lane $1 has no container"; docker logs --tail 200 "$id"; }

cmd_stop() {
    valid_lane "$1"
    local id; id="$(lane_id "$1")"
    [ -n "$id" ] || { say "lane $1 has no container"; return 0; }
    [ "$(printf '%s\n' "$id" | wc -l)" -eq 1 ] || die "lane $1 has more than one container: $id"
    docker stop -t 30 "$id" >/dev/null
    docker rm "$id" >/dev/null
    say "stopped and removed $id (lane $1)"
}

[ $# -gt 0 ] || die "usage: lane.sh build|start|run|status|stats|logs|stop ..."
sub="$1"; shift
case "$sub" in
    build) cmd_build ;;
    start) [ $# -ge 2 ] || die "usage: lane.sh start <lane> <worktree> [options]"; cmd_start "$@" ;;
    run)   [ $# -ge 2 ] || die "usage: lane.sh run <lane> <worktree> [caps] -- <command...>"; cmd_run "$@" ;;
    status) cmd_status "$@" ;;
    stats) cmd_stats "$@" ;;
    logs)  [ $# -eq 1 ] || die "usage: lane.sh logs <lane>"; cmd_logs "$1" ;;
    stop)  [ $# -eq 1 ] || die "usage: lane.sh stop <lane>"; cmd_stop "$1" ;;
    *) die "unknown command '$sub'" ;;
esac
