#!/usr/bin/env bash
# The gateway's stop step: let the running work finish BEFORE the stop signal.
#
# acb-gateway.service runs this as ExecStop=. systemd runs it before it sends
# SIGTERM, and the old process keeps its port the whole time. So every member
# is served as normal while this waits. See gateway/routes/drain.py.
#
# First it calls POST /internal/drain/park ONCE (RESUME-5). Each run that waits
# on a person parks, where its org has the resume flags on, and its card waits
# for an answer after the restart. The call has its own bound. A 404 from a
# gateway older than the route, or any other failure, lets the drain go on.
#
# Then it polls GET /internal/drain until `runs` is 0, or until the bound
# passes. The bound starts before the park call, so the park time is inside it.
# Last, on each way out, it calls POST /internal/drain/cut ONCE (task 7069). The
# gateway then tells the Console that it stops, so an answer that is cut is free.
#
# It ALWAYS exits 0. A stop that this script cannot read goes ahead at once:
# no answer, a refused port, a 404 from a gateway older than the route, or a
# body it cannot parse. A crashed gateway is the common case of the first one.
#
# Fence: tests/unit/test_gateway_drain.py runs this file against a real local
# HTTP server.
set -u

url="${GATEWAY_DRAIN_URL:-http://127.0.0.1:8080/internal/drain}"
park_url="${GATEWAY_DRAIN_PARK_URL:-${url}/park}"
cut_url="${GATEWAY_DRAIN_CUT_URL:-${url}/cut}"
wait_s="${GATEWAY_DRAIN_WAIT_SECONDS:-60}"
poll_s="${GATEWAY_DRAIN_POLL_SECONDS:-1}"
park_s="${GATEWAY_DRAIN_PARK_SECONDS:-8}"
token="${GATEWAY_INTERNAL_TOKEN:-}"

# One call to an internal route: the method, the URL and the bound in seconds.
# Prints the body, or nothing when the call fails. The token goes to curl on
# stdin, never on the command line, so `ps` on the box cannot show it.
call() {
  local body
  body="$(printf 'header = "Authorization: Bearer %s"\nheader = "X-Gateway-Stop: 1"\n' "$token" \
    | curl -s -m "$3" -f -X "$1" -K - "$2" 2>/dev/null)" || return 0
  printf '%s' "$body"
}

# One read of the count. Prints the number, or nothing when it cannot read one.
runs_now() {
  call GET "$url" 2 | grep -o '"runs": *[0-9]*' | grep -o '[0-9]*$' | head -n 1
}

# Milliseconds since the epoch. `date +%s` counts whole seconds, so a bound read
# with it can end up to 1 s early. Bash 5 gives EPOCHREALTIME, with a point or a
# comma by locale.
now_ms() {
  local t="${EPOCHREALTIME//[.,]/}"
  echo $(( t / 1000 ))
}

last_call() {
  case "$(call POST "$cut_url" 3)" in
    *'"told":true'*) echo "gateway-drain: the Console knows that this box stops" ;;
  esac
}
trap 'last_call; exit 0' EXIT
# With `cut`, only that last call: release.sh stops the front ends first.
[ "${1:-}" != cut ] || exit 0

start=$(now_ms)

# RESUME-5: park the runs that wait on a person, once. A line only when a run
# parked or the call failed, so a stop with nothing to park logs as before.
# A bash match reads the number, so the park starts no more processes.
parked=""
park_body="$(call POST "$park_url" "$park_s")"
park_re='"parked": *([0-9]+)'
if [[ "$park_body" =~ $park_re ]]; then
  parked="${BASH_REMATCH[1]}"
fi
if [ -z "$parked" ]; then
  echo "gateway-drain: no park answer from $park_url, so the drain goes on"
elif [ "$parked" -gt 0 ]; then
  echo "gateway-drain: parked $parked run(s) that wait on a person"
fi

runs="$(runs_now)"
if [ -z "$runs" ]; then
  echo "gateway-drain: no count from $url, so the stop goes ahead now"
  exit 0
fi
if [ "$runs" -eq 0 ]; then
  echo "gateway-drain: 0 runs, so the stop goes ahead now"
  exit 0
fi
echo "gateway-drain: $runs run(s) still going, waiting up to ${wait_s}s"

misses=0
while :; do
  sleep "$poll_s"
  runs="$(runs_now)"
  waited_ms=$(( $(now_ms) - start ))
  waited=$(( waited_ms / 1000 ))
  if [ -z "$runs" ]; then
    # One slow read under load is not a dead gateway. Three in a row is.
    misses=$(( misses + 1 ))
    if [ "$misses" -ge 3 ]; then
      echo "gateway-drain: the count stopped answering after ${waited}s, so the stop goes ahead"
      exit 0
    fi
    if [ "$waited_ms" -ge $(( wait_s * 1000 )) ]; then
      echo "gateway-drain: no count at the ${wait_s}s bound, so the stop goes ahead"
      exit 0
    fi
    continue
  fi
  misses=0
  if [ "$runs" -eq 0 ]; then
    echo "gateway-drain: every run ended after ${waited}s"
    exit 0
  fi
  if [ "$waited_ms" -ge $(( wait_s * 1000 )) ]; then
    echo "gateway-drain: $runs run(s) still going after ${waited}s, so the stop goes ahead"
    exit 0
  fi
done
