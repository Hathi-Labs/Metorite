#!/usr/bin/env bash
# The Docker daemon of the sandbox box: hardening, and a proof that runsc
# runs (task 5057, agent_sandbox.md §4.6 and §13).
#
# The default runtime stays runc ON PURPOSE. The only container that the
# broker starts without --runtime is the egress proxy (build_proxy_argv),
# which runs our own egress_proxy.py and no member code, and the broker
# attaches it to each egress network with `docker network connect` while it
# runs. gVisor's support for that is not proven. Every member container gets
# --runtime runsc from sandbox_runtime, and on docker-remote the broker
# refuses runc outside dev (SBX-F21, SBX-F26).
#
# --apply installs metorite-sandbox.slice, then probes a runsc container
# with --cgroup-parent on that slice. Only when the probe passes does
# daemon.json put every container under the slice. Then it writes
# daemon.json (daemon_config.py --hardening [--slice]), restarts Docker, and
# runs a smoke test: a runsc container reports the gVisor kernel.
#
# The caps of ONE container are not set here. The broker passes them on
# each `docker run` (sandbox_cpus, sandbox_memory, sandbox_pids_limit, and
# the fixed compute limits). The slice caps the sum of all containers.
#
# Usage:
#   docker_daemon.sh --print   print the daemon.json that --apply writes
#                              (without the slice, which needs the probe)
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
  local slice=()
  [[ "${1:-}" == slice ]] && slice=(--slice)
  python3 "$here/daemon_config.py" --file "$DAEMON_JSON" --hardening "${slice[@]}"
}

# runsc with --cgroup-parent on a systemd slice can need --systemd-cgroup,
# which `runsc install` does not add. Prove it before daemon.json uses it.
slice_probe() {
  docker run --rm --runtime runsc --network none --cgroup-parent "$SLICE_UNIT" \
    "$SMOKE_IMAGE" true >/dev/null 2>&1
}

smoke() {
  local kernel
  # dmesg inside gVisor starts with "Starting gVisor...".
  kernel="$(docker run --rm --runtime runsc --network none --read-only \
      --cap-drop ALL --security-opt no-new-privileges --pids-limit 64 \
      --memory 1g --memory-swap 1g --user 4242:4242 \
      --entrypoint /bin/sh "$SMOKE_IMAGE" -c 'dmesg | head -1' 2>&1 || true)"
  if [[ "$kernel" != *gVisor* ]]; then
    echo "FAIL a sandbox-shaped runsc container did not start under gVisor: $kernel" >&2
    return 1
  fi
  echo "PASS a sandbox-shaped container runs under gVisor (runsc)"
}

check() {
  local fail=0
  python3 "$here/daemon_config.py" --file "$DAEMON_JSON" --verify \
    || { echo "FAIL $DAEMON_JSON lacks a hardening key" >&2; fail=1; }
  docker info --format '{{json .Runtimes}}' | grep -q '"runsc"' \
    || { echo "FAIL runsc is not registered" >&2; fail=1; }
  if grep -q '"cgroup-parent"' "$DAEMON_JSON"; then
    echo "INFO every container runs under $SLICE_UNIT"
  else
    echo "INFO no slice: the runsc probe failed at apply, so only the broker caps bound containers"
  fi
  (( fail == 0 )) && echo "PASS docker daemon config"
  return "$fail"
}

apply() {
  need_gate WS43-G5
  need_root --apply
  local tmp use=""
  docker info --format '{{json .Runtimes}}' | grep -q '"runsc"' \
    || { echo "refused: runsc is not registered (WS43-G5 install first)" >&2; exit 6; }
  install -m 0644 "$here/units/$SLICE_UNIT" "/etc/systemd/system/$SLICE_UNIT"
  systemctl daemon-reload
  systemctl start "$SLICE_UNIT"
  if slice_probe; then
    use=slice; echo "PASS runsc runs under $SLICE_UNIT"
  else
    echo "WARN runsc does not run under $SLICE_UNIT; daemon.json gets no cgroup-parent" >&2
  fi
  tmp="$(mktemp)"
  render "$use" >"$tmp"
  [[ -f "$DAEMON_JSON" ]] && cp -p "$DAEMON_JSON" "$DAEMON_JSON.bak-$(date -u +%Y%m%dT%H%M%SZ)"
  install -m 0644 "$tmp" "$DAEMON_JSON"
  rm -f "$tmp"
  systemctl restart docker
  smoke
}

case "${1:---print}" in
  --print) render ;;
  --check) check ;;
  --apply) apply ;;
  *) echo "usage: $0 [--print|--check|--apply]" >&2; exit 64 ;;
esac
