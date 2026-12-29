#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The key pair of web push on an Aroh VM (task 7123).
#
# A push service accepts a push only when the VAPID key of the box signs it. A
# browser binds its subscription to the public half. So the pair must stay the
# same over each boot, release and rollback. The VM makes the pair itself, one
# time, and no person handles it.
#
#   web_push.sh keys   render_env.sh: make the pair when it does not exist,
#                      then print `<private> <public>` on stdout, and nothing
#                      else. Each half is base64url with no padding: the raw
#                      32-byte scalar, and the 65-byte uncompressed point
#                      (gateway/push/flags.py).
#
# The pair lives in /etc/aroh/web-push-vapid (root, 0600) on the disk of the
# VM. A file that exists is never written again. A file that holds no valid
# pair is a failure, not a reason for a new pair: a new pair ends every
# subscription. A rebuilt VM has a new disk, so it makes a new pair, and each
# member turns notifications on again (README.md section 5f).
# No note prints a key. Fence: tests/unit/test_aroh_web_push.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
umask 077

KEYS="$AROH_ETC/web-push-vapid"
PAIR='^[A-Za-z0-9_-]{43} B[A-Za-z0-9_-]{86}$'

# make_pair: one new P-256 pair. The DER of the key goes over a pipe, never on
# a command line and never to the disk. The SEC 1 form of a P-256 key has a
# fixed layout: the scalar is at byte 7, and the point is the last 65 bytes.
make_pair() {
  openssl ecparam -name prime256v1 -genkey -noout -outform DER 2>/dev/null | python3 -I -c '
import base64, sys
der = sys.stdin.buffer.read()
if len(der) != 121 or der[5:7] != b"\x04\x20" or der[-65] != 4:
    sys.exit(1)
print(*(base64.urlsafe_b64encode(p).decode().rstrip("=") for p in (der[7:39], der[-65:])))'
}

# matches PAIR: 0 when the public half belongs to the private half. openssl
# computes the point from the scalar. The gateway sends no push with two halves
# that do not match, and /version still says that push is on. So the render
# must see it here.
matches() {
  local point
  point="$(printf '%s' "${1% *}" | python3 -I -c '
import base64, sys
scalar = base64.urlsafe_b64decode(sys.stdin.read() + "=")
sys.stdout.buffer.write(bytes.fromhex("30310201010420") + scalar + bytes.fromhex("a00a06082a8648ce3d030107"))' \
    | openssl ec -inform DER -pubout -outform DER 2>/dev/null \
    | python3 -I -c '
import base64, sys
print(base64.urlsafe_b64encode(sys.stdin.buffer.read()[-65:]).decode().rstrip("="))')" || return 1
  [ "$point" = "${1#* }" ]
}

cmd_keys() {
  local tmp pair
  # The first boot of a new disk has no such folder yet.
  install -d -m 0755 "$AROH_ETC"
  [ ! -L "$KEYS" ] || fail "web_push: $KEYS is a symlink"
  if [ ! -e "$KEYS" ]; then
    tmp="$(mktemp -p "$AROH_ETC" .web-push-vapid.XXXXXX)"
    if ! make_pair > "$tmp"; then rm -f "$tmp"; fail "web_push: no key pair could be made"; fi
    chmod 0600 "$tmp"
    # A link never replaces a file, so two runs at one time keep the first pair.
    ln "$tmp" "$KEYS" 2>/dev/null || true
    rm -f "$tmp"
  fi
  pair="$(cat "$KEYS")"
  { [[ "$pair" =~ $PAIR ]] && matches "$pair"; } || fail "web_push: $KEYS holds no valid key pair. Do not delete it before you read README.md section 5f"
  printf '%s' "$pair"
}

case "${1:-}" in
  keys) require_aroh_vm; cmd_keys ;;
  *) fail "use: web_push.sh keys" ;;
esac
