#!/usr/bin/env bash
# zdt_probe.sh: the downtime probe of an Aroh release (AROH-ZDT, task 6362).
#
# It reads the three public sites of an Aroh stack once a second, and writes
# one line for each second. It only reads. It needs no gcloud and no SSH, so
# any machine can run it, also while a person runs the release elsewhere.
#
#   bash scripts/aroh/zdt_probe.sh <base host> <log file> [seconds]
#   bash scripts/aroh/zdt_probe.sh 34-180-1-64.sslip.io zdt_probe.log 900
#
# The probe stops after <seconds> (default 900), or when the file
# <log file>.stop exists. Then it prints the summary and writes it to
# <log file>.summary. The exit code is 0 only when the run has lines, no line
# failed, and no second is missing (gaps=0).
#
# Each line:  <UTC time> api=<code> <sha12> app=<code> operator=<code> ms=<slowest>
#   api      GET https://api.<base>/version    pass: 200 and a sha
#   app      GET https://app.<base>/signin     pass: 200
#   operator GET https://operator.<base>/      pass: 2xx or 3xx
# A line also fails when curl reports an error (a cut body, a reset, a timeout
# of ZDT_PROBE_TIMEOUT seconds, default 10), or when the slowest request takes
# more than ZDT_PROBE_SLOW_MS (default 2000). Caddy can hold a request for up
# to 30 s while no upstream is up, so a slow 200 is downtime too.
# A gap is a step of more than 2 s between two lines. It means that some
# seconds have no line.
#
# ZDT_PROBE_SCHEME (default https), ZDT_PROBE_HOSTS (default
# "api app operator") and ZDT_PROBE_CONNECT_TO (curl --connect-to, such as
# "::127.0.0.1:8080") exist for the unit test, which serves plain http.
# Fence: tests/unit/test_aroh_zdt_probe.py.
set -uo pipefail

base="${1:?usage: zdt_probe.sh <base host> <log file> [seconds]}"
log="${2:?usage: zdt_probe.sh <base host> <log file> [seconds]}"
secs="${3:-900}"
[[ "$base" =~ ^[A-Za-z0-9.:-]+$ ]] || { echo "!! the base host '$base' holds a character that is not allowed" >&2; exit 2; }
[[ "$secs" =~ ^[0-9]+$ ]] || { echo "!! seconds must be a number" >&2; exit 2; }
scheme="${ZDT_PROBE_SCHEME:-https}"
tmo="${ZDT_PROBE_TIMEOUT:-10}"
slow_ms="${ZDT_PROBE_SLOW_MS:-2000}"
[[ "$slow_ms" =~ ^[0-9]+$ ]] || { echo "!! ZDT_PROBE_SLOW_MS must be a number" >&2; exit 2; }
conn=()
[ -n "${ZDT_PROBE_CONNECT_TO:-}" ] && conn=(--connect-to "$ZDT_PROBE_CONNECT_TO")
read -r -a hosts <<<"${ZDT_PROBE_HOSTS:-api app operator}"
[ "${#hosts[@]}" = 3 ] || { echo "!! ZDT_PROBE_HOSTS needs three names" >&2; exit 2; }

url_api="$scheme://${hosts[0]}.$base/version"
url_app="$scheme://${hosts[1]}.$base/signin"
url_op="$scheme://${hosts[2]}.$base/"

: > "$log"
rm -f "$log.stop" "$log.summary"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# probe URL OUTFILE: write "<code> <seconds>" to OUTFILE, and the body to
# OUTFILE.body. Any curl error writes the code 000, also when the headers
# came first: a restart cuts the body of a 200, and that is a failure.
probe() {
  local out rc
  rm -f "$2.body"
  out="$(curl -s "${conn[@]}" -m "$tmo" -o "$2.body" -w '%{http_code} %{time_total}' "$1" 2>/dev/null)"
  rc=$?
  if [ "$rc" = 0 ] && [ -n "$out" ]; then
    printf '%s' "$out" > "$2"
  else
    local t="$tmo"
    [[ "$out" =~ ^[0-9]{3}\ ([0-9.]+)$ ]] && t="${BASH_REMATCH[1]}"
    printf '000 %s' "$t" > "$2"
  fi
}

ms() { awk -v t="$1" 'BEGIN { printf "%d", t * 1000 }'; }

end=$(( $(date +%s) + secs ))
while [ "$(date +%s)" -lt "$end" ] && [ ! -e "$log.stop" ]; do
  tick=$(date +%s)
  probe "$url_api" "$work/api" & p1=$!
  probe "$url_app" "$work/app" & p2=$!
  probe "$url_op" "$work/op" & p3=$!
  wait "$p1" "$p2" "$p3"
  read -r c_api t_api < "$work/api"
  read -r c_app t_app < "$work/app"
  read -r c_op t_op < "$work/op"
  sha="$(sed -nE 's/.*"sha" *: *"([0-9a-f]{7,40})".*/\1/p' "$work/api.body" 2>/dev/null | head -1)"
  sha="${sha:0:12}"
  slow=$(( $(ms "$t_api") > $(ms "$t_app") ? $(ms "$t_api") : $(ms "$t_app") ))
  [ "$(ms "$t_op")" -gt "$slow" ] && slow=$(ms "$t_op")
  printf '%s api=%s %s app=%s operator=%s ms=%s\n' \
    "$(date -u +%T)" "$c_api" "${sha:--}" "$c_app" "$c_op" "$slow" | tee -a "$log"
  # One line a second: sleep the rest of this second.
  while [ "$(date +%s)" -le "$tick" ]; do sleep 0.1; done
done

# The summary. A line fails when api is not 200 with a sha, app is not 200,
# operator is not 2xx or 3xx, or the slowest request took over slow_ms.
awk -v slowms="$slow_ms" '
  {
    split($1, hms, ":"); t = hms[1] * 3600 + hms[2] * 60 + hms[3]
    if (n > 0) { dt = t - lastt; if (dt < 0) dt += 86400; if (dt > 2) gaps++ }
    lastt = t
    n++
    split($2, a, "="); split($4, b, "="); split($5, c, "="); split($6, d, "=")
    bad = (a[2] != "200" || $3 == "-" || b[2] != "200" || c[2] !~ /^[23][0-9][0-9]$/ || d[2] + 0 > slowms)
    if (bad) { fail++; if (first == "") first = $1; last = $1 }
    if (d[2] + 0 > slow) slow = d[2] + 0
    if ($3 != "-" && $3 != prev) {
      if (prev != "") switches = switches sprintf("ZDT-SWITCH at=%s from=%s to=%s\n", $1, prev, $3)
      else firstsha = $3
      prev = $3
    }
  }
  END {
    printf "ZDT-PROBE lines=%d failed=%d gaps=%d slowest_ms=%d slow_limit_ms=%d first_sha=%s last_sha=%s", n, fail + 0, gaps + 0, slow, slowms, firstsha, prev
    if (fail) printf " first_fail=%s last_fail=%s", first, last
    printf "\n%s", switches
  }' "$log" | tee "$log.summary"

grep -qE '^ZDT-PROBE lines=[1-9][0-9]* failed=0 gaps=0 ' "$log.summary"
