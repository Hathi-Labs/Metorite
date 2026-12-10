#!/usr/bin/env bash
# Prove one `compute` run on the sandbox box (task 5399, agent_sandbox.md
# §4.6, rung 6a').
#
# It starts ONE container the way the broker starts a compute run
# (sandbox_broker.build_run_argv with the compute target): runsc, no network,
# a read-only root, no caps, no-new-privileges, --init, 1 CPU, 1 GB with no
# swap, 64 pids, the /tmp and /workspace tmpfs, and a uid with no passwd
# entry. It runs the image by the id in /etc/metorite-sandbox/image.env, never
# by the tag. Then it prints one PASS or FAIL line for each of five items:
#   (a) gVisor: the kernel line inside is not the kernel of the box. A runc
#       container shows the box kernel, the same as `uname -r` on the box.
#   (b) pandas and duckdb give the exact sum over a small generated frame.
#   (c) no network: the only interface is lo, and a connect to
#       169.254.169.254:80 and 1.1.1.1:53 is refused. A timeout fails (c).
#   (d) the root is read-only, and a write to /tmp stays in the tmpfs.
#   (e) the limits, the runtime, the caps and the uid are the compute ones.
# The container has no broker label and a name of its own, so the sweep of
# the broker never takes it. A trap removes it on every exit. Nothing here
# reads or prints a key.
#
# Usage:
#   prove_compute.sh --print    print the run and the probes (default)
#   prove_compute.sh --check    run the proof, change nothing on the box
#   prove_compute.sh --apply    run the proof, then record the result in
#                               /etc/metorite-sandbox/compute_proof.env
#                               (root, gate WS43-G2)
#   prove_compute.sh --client   print the read-only probes for the PRODUCTION
#                               gateway. It runs nothing
# Fence: tests/unit/test_sandbox_box_scripts.py (SBX-F34).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

# The record can move for the fence test only (stub tools, no root).
readonly IMAGE_ENV="${SANDBOX_BOX_IMAGE_ENV:-$SANDBOX_BOX_ETC/image.env}"
readonly PROOF_ENV="${SANDBOX_BOX_PROOF_ENV:-$SANDBOX_BOX_ETC/compute_proof.env}"
# The compute limits of sandbox_broker.py (COMPUTE_CPUS, COMPUTE_MEMORY,
# COMPUTE_PIDS) and the /tmp size of the default sandbox_tmpfs_mb.
readonly CPUS=1
readonly MEMORY=1g
readonly PIDS=64
readonly TMP_MB=256
# A uid with no passwd entry in the image, as in the build smoke. The broker
# uses the uid of the gateway process, which the image does not list either.
readonly UID_GID=4242:4242
# sum(i * (i % 7) for i in range(1000) if i % 7 > 2)
readonly WANT_SUM=1285576
readonly REMOTE_HOST=tcp://10.40.32.2:2376
# SYSTEM_PATH of sandbox_broker.py, the PATH of a compute container.
readonly SYSTEM_PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
# The broker keeps its container with `sleep infinity` (KEEPALIVE) and
# removes it itself. This proof sleeps 300 s only: when a SIGKILL stops the
# script before its trap, the sleep ends and --rm removes the container.
readonly PROOF_SLEEP=300

image_id() {
  local id=""
  [[ -f "$IMAGE_ENV" ]] && id="$(sed -n 's/^SANDBOX_IMAGE=//p' "$IMAGE_ENV" | head -1)"
  if [[ ! "$id" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    echo "refused: $IMAGE_ENV has no image id sha256:<64 hex> (build_image.sh --apply, gate WS43-G2)" >&2
    exit 4
  fi
  printf '%s\n' "$id"
}

# The docker run arguments of a compute start, with no `docker` in front.
run_args() {
  printf '%s\n' run -d --rm --name "$1" --label metorite.prove=compute \
    --runtime=runsc --network none --read-only \
    --tmpfs "/tmp:rw,nosuid,nodev,size=${TMP_MB}m" \
    --tmpfs "/workspace:rw,nosuid,size=192m,uid=${UID_GID%%:*},gid=${UID_GID##*:},mode=0700" \
    --user "$UID_GID" --cap-drop ALL --security-opt no-new-privileges --init \
    --cpus "$CPUS" --memory "$MEMORY" --memory-swap "$MEMORY" --pids-limit "$PIDS" \
    --workdir /workspace \
    --env HOME=/tmp --env "PATH=$SYSTEM_PATH" --env MPLBACKEND=Agg \
    --env PYTHONNOUSERSITE=1 --env PYTHONSAFEPATH=1 \
    "$2" sleep "$PROOF_SLEEP"
}

# The probe runs inside the container and prints key=value lines only.
read -r -d '' PROBE <<'PY' || true
import os, pwd, socket
def out(k, v):
    print(f"{k}={v}")
out("kernel", open("/proc/version").read().strip())
try:
    import duckdb, pandas as pd
    df = pd.DataFrame({"k": [i % 7 for i in range(1000)], "v": list(range(1000))})
    con = duckdb.connect()
    con.register("df", df)
    out("sum_duckdb", con.execute("SELECT SUM(v * k) FROM df WHERE k > 2").fetchone()[0])
    out("sum_pandas", int((df.v * df.k)[df.k > 2].sum()))
except Exception as e:
    out("sum_duckdb", type(e).__name__)
def connect(host, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(3)
    try:
        s.connect((host, port))
        return "open"
    except socket.timeout:
        return "timeout"
    except OSError as e:
        return f"refused-{e.errno}"
    finally:
        s.close()
out("net_metadata", connect("169.254.169.254", 80))
out("net_dns", connect("1.1.1.1", 53))
# gVisor may not serve /sys/class/net, so /proc/net/dev is the second source.
try:
    ifaces = os.listdir("/sys/class/net")
except OSError:
    try:
        ifaces = [line.split(":")[0].strip() for line in open("/proc/net/dev").readlines()[2:]]
    except OSError as e:
        ifaces = [f"unreadable-{e.errno}"]
out("net_ifaces", ",".join(sorted(i for i in ifaces if i)) or "none")
try:
    open("/compute-proof", "w").close()
    out("root_write", "open")
except OSError as e:
    out("root_write", f"refused-{e.errno}")
try:
    with open("/tmp/compute-proof", "w") as f:
        f.write("ok")
    out("tmp_write", open("/tmp/compute-proof").read())
except OSError as e:
    out("tmp_write", f"refused-{e.errno}")
mounts = {m[1]: m for m in (line.split() for line in open("/proc/mounts"))}
out("root_opts", mounts["/"][3] if "/" in mounts else "none")
out("tmp_fs", mounts["/tmp"][2] if "/tmp" in mounts else "none")
out("uid", os.getuid())
try:
    pwd.getpwuid(os.getuid())
    out("passwd", "listed")
except KeyError:
    out("passwd", "none")
caps = [line.split()[1] for line in open("/proc/self/status") if line.startswith("CapEff:")]
out("cap_eff", caps[0] if caps else "unknown")
PY

# The docker inspect format of item (e), and the one answer it must give.
readonly INSPECT_FORMAT='{{.HostConfig.Runtime}} {{.HostConfig.NetworkMode}} {{.HostConfig.ReadonlyRootfs}} {{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{.HostConfig.PidsLimit}} {{json .HostConfig.CapDrop}} {{json .HostConfig.SecurityOpt}} {{.Config.User}}'
readonly WANT_INSPECT="runsc none true 1000000000 1073741824 1073741824 $PIDS [\"ALL\"] [\"no-new-privileges\"] $UID_GID"

print_plan() {
  local id="<SANDBOX_IMAGE of $IMAGE_ENV>"
  local ph="metorite-prove-compute-<random>"
  if [[ -f "$IMAGE_ENV" ]]; then id="$( (image_id) 2>/dev/null || echo "$id")"; fi
  echo "docker $(run_args "$ph" "$id" | tr '\n' ' ')"
  echo "docker exec metorite-prove-compute-<random> python3 -I -c <probe: /proc/version, pandas+duckdb sum, two connects, root and /tmp writes, uid, CapEff>"
  echo "docker inspect --format '$INSPECT_FORMAT' metorite-prove-compute-<random>"
  echo "want: $WANT_INSPECT"
  echo "docker diff metorite-prove-compute-<random>   (want: no path)"
  echo "docker rm -f metorite-prove-compute-<random>  (always, by trap)"
  echo "want sum: $WANT_SUM"
}

print_client() {
  cat <<CLIENT
# Run on the PRODUCTION gateway as acb, read-only. <cert dir> is SANDBOX_DOCKER_CERT_PATH.
docker --tlsverify --tlscacert <cert dir>/ca.pem --tlscert <cert dir>/cert.pem --tlskey <cert dir>/key.pem -H $REMOTE_HOST version
docker --tlsverify --tlscacert <cert dir>/ca.pem --tlscert <cert dir>/cert.pem --tlskey <cert dir>/key.pem -H $REMOTE_HOST info --format '{{json .Runtimes}}'
# want: version shows a Server block; info lists "runsc".
CLIENT
}

# The value of one key=value line of the probe output.
val() { sed -n "s/^$1=//p" <<<"$2" | head -1; }

prove() {
  local id name out host_kernel kernel s_duck s_pandas fail=0 got diff_out
  id="$(image_id)"
  name="metorite-prove-compute-$(od -An -N4 -tx1 /dev/urandom | tr -d ' \n')"
  # shellcheck disable=SC2064  # the name is fixed now, on purpose
  trap "docker rm -f '$name' >/dev/null 2>&1 || true" EXIT
  mapfile -t args < <(run_args "$name" "$id")
  docker "${args[@]}" >/dev/null
  out="$(docker exec "$name" python3 -I -c "$PROBE")"

  host_kernel="$(uname -r)"
  kernel="$(val kernel "$out")"
  if [[ -n "$kernel" && "$kernel" != *"$host_kernel"* ]]; then
    echo "PASS (a) gVisor: the kernel inside is '$kernel', not the box kernel $host_kernel (runc would show $host_kernel)"
  else
    echo "FAIL (a) the kernel inside is '$kernel': a runc container shows the box kernel $host_kernel" >&2; fail=1
  fi

  s_duck="$(val sum_duckdb "$out")"; s_pandas="$(val sum_pandas "$out")"
  if [[ "$s_duck" == "$WANT_SUM" && "$s_pandas" == "$WANT_SUM" ]]; then
    echo "PASS (b) pandas and duckdb sum = $WANT_SUM"
  else
    echo "FAIL (b) duckdb '$s_duck', pandas '$s_pandas', want $WANT_SUM" >&2; fail=1
  fi

  # A timeout alone proves nothing: a firewall can drop a packet on a
  # network that exists. So the only interface must be lo too.
  if [[ "$(val net_ifaces "$out")" == lo && "$(val net_metadata "$out")" == refused-* \
        && "$(val net_dns "$out")" == refused-* ]]; then
    echo "PASS (c) no network: only lo, 169.254.169.254:80 $(val net_metadata "$out"), 1.1.1.1:53 $(val net_dns "$out")"
  else
    echo "FAIL (c) interfaces '$(val net_ifaces "$out")', metadata '$(val net_metadata "$out")', dns '$(val net_dns "$out")'; want only lo and two refused connects" >&2; fail=1
  fi

  # `--init` makes Docker add its own mount point for docker-init in the
  # container layer before the process starts. Those three exact lines are
  # not a write by the container, so (d) drops them and nothing else.
  # A failed `docker diff` gives no list, so it fails (d). Only the exit of
  # grep is ignored: it is 1 when no line is left.
  local diff_raw
  if diff_raw="$(docker diff "$name")"; then
    diff_out="$(grep -vxE 'C /usr|C /usr/sbin|A /usr/sbin/docker-init' <<<"$diff_raw" || true)"
  else
    diff_out="docker diff failed"
  fi
  # A non-root write to / can refuse with EACCES on a writable root too, so
  # the refusal counts only with EROFS (30) or an "ro" root mount.
  local rw ro=0
  rw="$(val root_write "$out")"
  [[ "$rw" == refused-30 || ",$(val root_opts "$out")," == *",ro,"* ]] && ro=1
  if [[ "$rw" == refused-* && "$ro" == 1 \
        && "$(val tmp_write "$out")" == ok && "$(val tmp_fs "$out")" == tmpfs && -z "$diff_out" ]]; then
    echo "PASS (d) the root is read-only ($(val root_write "$out")), /tmp is tmpfs, docker diff lists no path"
  else
    echo "FAIL (d) root write '$(val root_write "$out")', root '$(val root_opts "$out")', /tmp '$(val tmp_write "$out")' on '$(val tmp_fs "$out")', diff '${diff_out//$'\n'/ }'" >&2; fail=1
  fi

  got="$(docker inspect --format "$INSPECT_FORMAT" "$name")"
  if [[ "$got" == "$WANT_INSPECT" && "$(val uid "$out")" == "${UID_GID%%:*}" \
        && "$(val passwd "$out")" == none && "$(val cap_eff "$out")" =~ ^0+$ ]]; then
    echo "PASS (e) limits: runsc, 1 CPU, 1 GiB, no swap, $PIDS pids, caps ALL dropped, uid ${UID_GID%%:*} with no passwd entry"
  else
    echo "FAIL (e) inspect '$got', want '$WANT_INSPECT'; uid '$(val uid "$out")', passwd '$(val passwd "$out")', CapEff '$(val cap_eff "$out")'" >&2; fail=1
  fi

  docker rm -f "$name" >/dev/null 2>&1 || true
  trap - EXIT
  (( fail == 0 )) && echo "PASS compute proof on $id"
  return "$fail"
}

apply() {
  need_gate WS43-G2
  need_root --apply
  local id
  id="$(image_id)"
  prove
  install -d -m 0755 "$(dirname "$PROOF_ENV")"
  printf 'COMPUTE_PROOF_IMAGE=%s\nCOMPUTE_PROOF_AT=%s\n' "$id" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" >"$PROOF_ENV"
  chmod 0644 "$PROOF_ENV"
  echo "recorded $PROOF_ENV"
}

case "${1:---print}" in
  --print) print_plan ;;
  --check) prove ;;
  --apply) apply ;;
  --client) print_client ;;
  *) echo "usage: $0 [--print|--check|--apply|--client]" >&2; exit 64 ;;
esac
