#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The rehearsal of the zero-downtime switch (AROH-REL, task 6345).
#
#   bash scripts/aroh/zdr_rehearsal.sh [OUT_DIR]
#
# It runs the REAL deploy/gcp/switch.sh on this machine, as a normal user,
# in a temporary folder. Fake services stand in for the four units: each one
# answers with the sha of the release folder that it runs from, and each one
# takes 3 s to start, as a real unit takes time. A probe stands in for Caddy:
# each request goes to the first upstream of the site that answers, the live
# port first and the side port second, with a retry each 250 ms for up to
# 30 s (the lb_policy, fail_duration and lb_try_* of the Caddyfile).
#
# Three scenarios, with a 1-second probe loop over all of them:
#   1. release  old -> new,     AROH-SWITCH state=switched,
#   2. broken   new -> broken,  AROH-SWITCH state=refused, new still serves,
#   3. rollback new -> old,     AROH-SWITCH state=switched, under 30 s.
#
# What it proves: the ORDER of switch.sh and of the hooks of release.sh
# keeps an upstream up for each site at each moment. What it does not prove:
# the behaviour of Caddy itself, the build and the migrations. The test VM
# run proves those (deploy/gcp/RELEASE.md, "Prove it on the test VM").
#
# Ports: each port of the VM + 40000, so nothing here meets a real service.
# Nothing reaches Google, systemd, a database or a network host.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="${1:-$(mktemp -d)}"
mkdir -p "$OUT"
T="$(mktemp -d)"
OFF=40000
SHA_OLD=1111111111111111111111111111111111111111
SHA_NEW=2222222222222222222222222222222222222222
SHA_BAD=3333333333333333333333333333333333333333
PIDS="$T/pids"
mkdir -p "$PIDS"

for p in 8080 8090 3001 3002 18080 18090 13001 13002; do
  ! ss -Hltn "sport = :$((p + OFF))" | grep -q . || { echo "!! port $((p + OFF)) is in use" >&2; exit 1; }
done

cleanup() {
  local f
  for f in "$PIDS"/*; do if [ -f "$f" ]; then kill "$(cat "$f")" 2>/dev/null || true; fi; done
  [ -z "${LOOP_PID:-}" ] || kill "$LOOP_PID" 2>/dev/null || true
  rm -rf "$T"
}
trap cleanup EXIT

# ── The fake service ────────────────────────────────────────────────────────
cat > "$T/fake.py" <<'PY'
import http.server, json, os, sys, time
name, port, folder = sys.argv[1], int(sys.argv[2]), sys.argv[3]
sha = os.path.basename(os.path.realpath(folder))
if os.path.exists(os.path.join(folder, "BROKEN")):
    sys.exit(1)          # a build that does not start
time.sleep(3)            # a real unit takes time to start
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"service": name, "sha": sha, "port": port}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
PY

for s in "$SHA_OLD" "$SHA_NEW" "$SHA_BAD"; do mkdir -p "$T/releases/$s"; done
touch "$T/releases/$SHA_BAD/BROKEN"
ln -s "$T/releases/$SHA_OLD" "$T/app"

svc_start() {  # KEY NAME PORT FOLDER
  python3 -I "$T/fake.py" "$2" "$(( $3 + OFF ))" "$4" >/dev/null 2>&1 &
  echo $! > "$PIDS/$1"
}
svc_stop() {  # KEY [DRAIN_SECONDS]
  local f="$PIDS/$1"
  [ -f "$f" ] || return 0
  [ -z "${2:-}" ] || sleep "$2"   # the gateway drains, and serves meanwhile
  kill "$(cat "$f")" 2>/dev/null || true
  rm -f "$f"
}
code() { curl -s -o /dev/null -w '%{http_code}' -m 2 "http://127.0.0.1:$(( $1 + OFF ))/health" 2>/dev/null || true; }
wait_code() {  # NAME PORT SECONDS
  local _
  for _ in $(seq 1 $(( $3 * 4 ))); do
    [ "$(code "$2")" = 200 ] && { echo "    $1 answers 200 on $(( $2 + OFF ))"; return 0; }
    sleep 0.25
  done
  echo "    $1 did not answer on $(( $2 + OFF )) in $3 s"; return 1
}

# ── The hooks: the order of release.sh, with the fake services ─────────────
# shellcheck source=deploy/gcp/switch.sh
. "$here/deploy/gcp/switch.sh"
# shellcheck disable=SC2034  # switch.sh reads the ZDR_* names
{ ZDR_LINK="$T/app"; ZDR_RELEASES="$T/releases"; ZDR_PREVIOUS="$T/previous"; ZDR_AS=""; }
zdr_cand_start() {
  zdr_cand_stop
  svc_start cand-cc cc 18090 "$1"; svc_start cand-gw gw 18080 "$1"
  svc_start cand-wb wb 13001 "$1"; svc_start cand-op op 13002 "$1"
}
zdr_cand_health() {
  wait_code "candidate customer console" 18090 10 && wait_code "candidate gateway" 18080 10 \
    && wait_code "candidate app" 13001 10 && wait_code "candidate operator console" 13002 10
}
zdr_cand_stop() { svc_stop cand-op; svc_stop cand-wb; svc_stop cand-gw 2; svc_stop cand-cc; }
zdr_cand_keep() { :; }
zdr_live_stop() { svc_stop live-wb; svc_stop live-op; svc_stop live-gw 2; svc_stop live-cc; }
zdr_live_start() {
  svc_start live-cc cc 8090 "$ZDR_LINK"; wait_code acb-customer-console 8090 10 || return 1
  svc_start live-gw gw 8080 "$ZDR_LINK"; wait_code acb-gateway 8080 10 || return 1
  svc_start live-wb wb 3001 "$ZDR_LINK"; wait_code acb-workbench 3001 10 || return 1
  svc_start live-op op 3002 "$ZDR_LINK"; wait_code acb-operator-console 3002 10 || return 1
}
zdr_settle() { sleep 3; }

# ── The probe: Caddy's lb_policy first, with its retry ─────────────────────
probe() {  # LIVE SIDE: one request, as Caddy sends it. Prints code sha port ms.
  local t0 out _
  t0=$(date +%s%3N)
  for _ in $(seq 1 120); do
    for p in "$1" "$2"; do
      out="$(curl -s -m 2 "http://127.0.0.1:$(( p + OFF ))/" 2>/dev/null || true)"
      if [ -n "$out" ]; then
        printf '200 %s %s %s' "$(printf '%s' "$out" | sed -E 's/.*"sha": "([0-9a-f]{12}).*/\1/')" "$(( p + OFF ))" "$(( $(date +%s%3N) - t0 ))"
        return 0
      fi
    done
    sleep 0.25
  done
  printf '502 none none %s' "$(( $(date +%s%3N) - t0 ))"
}
loop() {
  while :; do
    printf '%s app=%s | api=%s | operator=%s\n' "$(date -u +%H:%M:%S)" \
      "$(probe 3001 13001)" "$(probe 8080 18080)" "$(probe 3002 13002)"
    sleep 1
  done
}

echo "==> The live release ${SHA_OLD:0:12} starts"
svc_start live-cc cc 8090 "$T/app"; svc_start live-gw gw 8080 "$T/app"
svc_start live-wb wb 3001 "$T/app"; svc_start live-op op 3002 "$T/app"
wait_code acb-workbench 3001 10; wait_code acb-gateway 8080 10; wait_code acb-operator-console 3002 10
loop > "$OUT/curl_loop.log" & LOOP_PID=$!
sleep 3

run() {  # TITLE CMD...
  local t0 rc=0
  echo; echo "==> $(date -u +%H:%M:%S) $1"; t0=$(date +%s)
  "${@:2}" || rc=$?
  echo "    exit $rc after $(( $(date +%s) - t0 )) s"
  sleep 4
}
{
  run "1. release ${SHA_OLD:0:12} -> ${SHA_NEW:0:12}" zdr_switch "$T/releases/$SHA_NEW"
  run "2. a broken build ${SHA_BAD:0:12}: no switch" zdr_switch "$T/releases/$SHA_BAD"
  run "3. rollback to the previous release" zdr_rollback
} 2>&1 | tee "$OUT/switch.log"
kill "$LOOP_PID"; LOOP_PID=""

total="$(wc -l < "$OUT/curl_loop.log")"
bad="$(grep -c '=502 ' "$OUT/curl_loop.log" || true)"
# Each probe prints "code sha port ms". The ms field is the 4th of each site.
slow="$(awk -F' [|] ' '{for (i=1;i<=NF;i++) {split($i, f, " "); if (f[length(f)]+0 > 1000) n++}} END {print n+0}' "$OUT/curl_loop.log")"
max="$(awk -F' [|] ' '{for (i=1;i<=NF;i++) {split($i, f, " "); if (f[length(f)]+0 > m) m = f[length(f)]+0}} END {print m+0}' "$OUT/curl_loop.log")"
{
  echo
  echo "==> The curl loop: $total lines, $bad lines with a 502, $slow requests over 1 s, the slowest $max ms"
  grep -h '^AROH-SWITCH' "$OUT/switch.log"
  echo "live at the end: $(basename "$(readlink "$T/app")" | cut -c1-12)"
} | tee "$OUT/summary.txt"
[ "$bad" = 0 ]
