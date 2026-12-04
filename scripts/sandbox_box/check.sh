#!/usr/bin/env bash
# Read-only check of the whole sandbox box (task 5057). It changes nothing,
# needs no gate, and prints one PASS or FAIL line per item. Run it as root on
# the box, or through push.sh check. Exit 0 only when every item passes.
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
. "$here/common.sh"

fail=0
run() { "$@" || fail=1; }

# The box: no public address, no Docker port other than TLS on 2376,
# ufw on with deny incoming.
pub="$(curl -s -m 3 -H 'Metadata-Flavor: Google' \
  'http://169.254.169.254/computeMetadata/v1/instance/network-interfaces/0/access-configs/' || true)"
if [[ -z "$pub" ]]; then echo "PASS no external IP (no access config)"; else echo "FAIL the box has an access config" >&2; fail=1; fi
if ss -ltnH '( sport = :2375 )' | grep -q .; then echo "FAIL dockerd listens on 2375" >&2; fail=1; else echo "PASS nothing on 2375"; fi
if ufw status verbose | grep -q 'Default: deny (incoming)'; then echo "PASS ufw denies incoming by default"; else echo "FAIL ufw default is not deny incoming" >&2; fail=1; fi
docker info --format '{{json .Runtimes}}' | grep -q runsc && echo "PASS runsc registered" || { echo "FAIL runsc not registered" >&2; fail=1; }

run bash "$here/docker_daemon.sh" --check
run bash "$here/egress_firewall.sh" --check
run bash "$here/build_image.sh" --check
run bash "$here/prune.sh" --check
run bash "$here/docker_tls.sh" --check

(( fail == 0 )) && echo "ALL PASS" || echo "SOME FAIL"
exit "$fail"
