#!/usr/bin/env bash
# Check of the whole sandbox box (task 5057). It needs no gate, and prints
# one PASS or FAIL line per item. It changes no setting of the box. When an
# image is recorded, the compute proof starts one container and removes it
# (task 5399). Run it as root on the box, or through push.sh check. Exit 0
# only when every item passes.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

fail=0
run() { "$@" || fail=1; }

# The box: no public address, no Docker port other than TLS on 2376,
# ufw on with deny incoming.
# 404 on the first access config means no external IP. A 200 with an empty
# body means the same: Google Cloud answers so when the instance has no access
# config (seen on aroh-sandbox-1, 2026-12-04). A 200 with an address means
# one. Any other answer (a timeout, 000) proves nothing, so it fails.
md="$(curl -s -w '\n%{http_code}' -m 5 -H 'Metadata-Flavor: Google' \
  'http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip' || true)"
code="${md##*$'\n'}"
ext="${md%$'\n'*}"
[[ "$md" == *$'\n'* ]] || ext=""
case "$code" in
  404) echo "PASS no external IP (no access config)" ;;
  200)
    if [[ -z "${ext//[[:space:]]/}" ]]; then echo "PASS no external IP (empty access config)"
    else echo "FAIL the box has an external IP" >&2; fail=1; fi ;;
  *) echo "FAIL the metadata server gave '$code', so the external IP is unknown" >&2; fail=1 ;;
esac
if ss -ltnH '( sport = :2375 )' | grep -q .; then echo "FAIL dockerd listens on 2375" >&2; fail=1; else echo "PASS nothing on 2375"; fi
if ufw status verbose | grep -q 'Default: deny (incoming)'; then echo "PASS ufw denies incoming by default"; else echo "FAIL ufw default is not deny incoming" >&2; fail=1; fi
docker info --format '{{json .Runtimes}}' | grep -q runsc && echo "PASS runsc registered" || { echo "FAIL runsc not registered" >&2; fail=1; }

run bash "$here/docker_daemon.sh" --check
run bash "$here/egress_firewall.sh" --check
run bash "$here/build_image.sh" --check
run bash "$here/prune.sh" --check
run bash "$here/docker_tls.sh" --check
run bash "$here/wireguard.sh" --check
# The compute proof starts one throwaway container, so it runs only when an
# image is recorded. With no image.env, build_image.sh --check above already
# fails, so this line skips and adds no second FAIL for the same cause.
if [[ -f "$SANDBOX_BOX_ETC/image.env" ]]; then
  run bash "$here/prove_compute.sh" --check
else
  echo "SKIP compute proof: no $SANDBOX_BOX_ETC/image.env yet (build_image.sh --apply, gate WS43-G2)"
fi

(( fail == 0 )) && echo "ALL PASS" || echo "SOME FAIL"
exit "$fail"
