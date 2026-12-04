#!/usr/bin/env bash
# The Docker daemon of the sandbox box: runsc by default, and hardening
# (task 5057, agent_sandbox.md §4.6 and §13).
#
# --apply writes /etc/docker/daemon.json through daemon_config.py with
# --runtime --hardening, installs metorite-sandbox.slice, restarts Docker,
# and runs a smoke test: the default runtime is runsc, and a container with
# the proxy's flags (default bridge, ip_forward sysctl, read-only, no caps)
# starts under it and reports the gVisor kernel.
#
# The caps of ONE container are not set here. The broker passes them on
# each `docker run` (sandbox_cpus, sandbox_memory, sandbox_pids_limit, and
# the fixed compute limits). The slice caps the sum of all containers.
#
# Usage:
#   docker_daemon.sh --print   print the daemon.json that --apply writes
#   docker_daemon.sh --check   exit 0 when the box matches
#   docker_daemon.sh --apply   write, restart, smoke (root, gate WS43-G5)
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

readonly DAEMON_JSON=/etc/docker/daemon.json
readonly SLICE_UNIT=metorite-sandbox.slice
readonly SMOKE_IMAGE="${SANDBOX_SMOKE_IMAGE:-busybox:1.36}"

render() {
  python3 "$here/daemon_config.py" --file "$DAEMON_JSON" --runtime --hardening
}

smoke() {
  local rt kernel
  rt="$(docker info --format '{{.DefaultRuntime}}')"
  [[ "$rt" == "runsc" ]] || { echo "FAIL default runtime is '$rt'" >&2; return 1; }
  # dmesg inside gVisor starts with "Starting gVisor...".
  kernel="$(docker run --rm --network bridge \
      --sysctl net.ipv4.ip_forward=0 --read-only --cap-drop ALL \
      --security-opt no-new-privileges --pids-limit 64 --memory 128m \
      --entrypoint /bin/sh "$SMOKE_IMAGE" -c 'dmesg | head -1' 2>&1 || true)"
  if [[ "$kernel" != *gVisor* ]]; then
    echo "FAIL a proxy-shaped container did not start under gVisor: $kernel" >&2
    return 1
  fi
  echo "PASS default runtime runsc; a proxy-shaped container runs under gVisor"
}

check() {
  local want have fail=0
  want="$(render | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), sort_keys=True))')"
  have="$(python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1])), sort_keys=True))' "$DAEMON_JSON")"
  [[ "$want" == "$have" ]] || { echo "FAIL $DAEMON_JSON lacks the runtime or hardening keys" >&2; fail=1; }
  systemctl is-active --quiet "$SLICE_UNIT" || systemctl cat "$SLICE_UNIT" >/dev/null 2>&1 \
    || { echo "FAIL $SLICE_UNIT is not installed" >&2; fail=1; }
  [[ "$(docker info --format '{{.DefaultRuntime}}')" == "runsc" ]] \
    || { echo "FAIL default runtime is not runsc" >&2; fail=1; }
  (( fail == 0 )) && echo "PASS docker daemon config"
  return "$fail"
}

apply() {
  need_gate WS43-G5
  need_root --apply
  local tmp
  tmp="$(mktemp)"
  render >"$tmp"
  install -m 0644 "$here/units/$SLICE_UNIT" "/etc/systemd/system/$SLICE_UNIT"
  [[ -f "$DAEMON_JSON" ]] && cp -p "$DAEMON_JSON" "$DAEMON_JSON.bak-$(date -u +%Y%m%dT%H%M%SZ)"
  install -m 0644 "$tmp" "$DAEMON_JSON"
  rm -f "$tmp"
  systemctl daemon-reload
  systemctl start "$SLICE_UNIT"
  systemctl restart docker
  smoke
}

case "${1:---print}" in
  --print) render ;;
  --check) check ;;
  --apply) apply ;;
  *) echo "usage: $0 [--print|--check|--apply]" >&2; exit 64 ;;
esac
