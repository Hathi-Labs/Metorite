#!/usr/bin/env python3
"""limit_waker: wake each live lane whose last answer is a Claude usage limit, once that limit has reset.

limit-waker.timer runs it every 10 minutes as the user of the lanes (task 7208). One pass:

1. Read ``claude agents --json``, and keep the newest live session of each name.
2. Read the last answer of each session with ``limit_of`` of ``lane_keeper.py``. That is the one parser of a
   limit message. The two files must sit in one folder. This file holds no parser.
3. When the reset is 2 minutes old, type one note into the session with ``~/lanes/wake_box.sh`` (tmux attach,
   no resume, so no transcript is read again). Then check that the note arrived.
4. Record the wake in ``~/lanes/limit_waker.state``, so each limit wakes a session once.

A limit whose reset it cannot read wakes nothing. It gets one log line, and one only.
``--dry`` prints what it would do and wakes nothing. Fence: tests/unit/test_limit_waker.py.
"""

from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import time

import lane_keeper as keeper

HOME = pathlib.Path.home()
LANES = HOME / "lanes"
STATE = LANES / "limit_waker.state"
LOG = LANES / "limit_waker.log"
WAKE = LANES / "wake_box.sh"
MARGIN = dt.timedelta(minutes=2)
DRY = "--dry" in sys.argv
#: Backpressure (2026-12-01: waking 15 lanes at once took aroh-dev-1 to load 346 and out of the network).
#: At most this many wakes in one tick, and none while the box is busy.
MAX_WAKES = 3
MIN_FREE_GB = 6
#: 2026-12-02: when two boxes share ONE Claude account, waking every lane at a weekly reset drains it again.
#: ~/lanes/limit_waker.allow: first line "hash=<12 hex of sha256(account email)>", then one lane name per line.
#: The list applies only while this box's account has that hash; on another account it is ignored.
ALLOW = LANES / "limit_waker.allow"
#: ~/lanes/limit_waker.extra.<lane name>: text appended once to that lane's wake note, then renamed to .sent.
EXTRA_PREFIX = "limit_waker.extra."


def account_hash() -> str:
    try:
        d = json.loads((HOME / ".claude.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    email = ((d.get("oauthAccount") or {}).get("emailAddress") or "").encode()
    return hashlib.sha256(email).hexdigest()[:12] if email else ""


def allowed_names() -> set[str] | None:
    """The lanes this tick may wake, or None for all of them."""
    if not ALLOW.exists():
        return None
    lines = [
        x.strip()
        for x in ALLOW.read_text(encoding="utf-8").splitlines()
        if x.strip() and not x.startswith("#")
    ]
    if not lines or not lines[0].startswith("hash="):
        return None
    if lines[0][5:] != account_hash():
        return None
    return set(lines[1:])


def box_busy() -> tuple[bool, float, int]:
    load1 = os.getloadavg()[0]
    cpus = os.cpu_count() or 1
    free_gb = 0
    with open("/proc/meminfo", encoding="utf-8") as f:
        for line in f:
            if line.startswith("MemAvailable:"):
                free_gb = int(line.split()[1]) // (1024 * 1024)
    return (load1 > 2 * cpus or free_gb < MIN_FREE_GB), load1, free_gb


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def log(msg: str) -> None:
    line = f"{now():%Y-%m-%d %H:%M} {msg}"
    print(line)
    if not DRY:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")


def live_lanes() -> list[dict]:
    out = subprocess.run(
        ["claude", "agents", "--json"], capture_output=True, text=True, timeout=180
    )
    data = json.loads(out.stdout or "[]")
    rows = data if isinstance(data, list) else data.get("agents", [])
    newest: dict[str, dict] = {}
    for r in rows:
        name = r.get("name") or ""
        if not r.get("pid") or not name:
            continue
        if name not in newest or (r.get("startedAt") or 0) > (newest[name].get("startedAt") or 0):
            newest[name] = r
    return list(newest.values())


def due_at(
    lane: dict, path: pathlib.Path, state: dict, allow: set[str] | None
) -> dt.datetime | None:
    """The reset time of a lane that must wake now, or None. It logs why a limited lane waits."""
    sid, short, name = lane.get("sessionId", ""), lane.get("id", ""), lane.get("name", "")
    limit = keeper.limit_of(keeper.read_tail(path))
    if limit is None or limit.kind != "subscription":
        return None
    if limit.reset_at is None:
        log_once(
            state,
            f"unread:{sid}@{limit.at}",
            f"{name} {short}: a usage limit with a reset time I cannot read (left idle)",
        )
        return None
    when = dt.datetime.fromtimestamp(limit.reset_at, dt.UTC)
    key = f"{sid}@{when.isoformat()}"
    if state.get(key):
        return None
    if now() < when + MARGIN:
        if DRY:
            log(f"{name} {short}: waits for the reset at {when:%Y-%m-%d %H:%M} UTC")
        return None
    if allow is not None and name not in allow:
        log_once(
            state,
            f"held:{key}",
            f"{name} {short}: due, but not on the shared-account allow list (left idle)",
        )
        return None
    return when


def log_once(state: dict, key: str, msg: str) -> None:
    """Log one state of one limit once, not at each tick. A dry run always prints it."""
    if DRY or not state.get(key):
        log(msg)
    if not DRY:
        state[key] = now().isoformat()


def wake(name: str, short: str, path: pathlib.Path, when: dt.datetime) -> bool:
    """Type the note into the session, and read the transcript to see that it arrived."""
    extra_path = LANES / f"{EXTRA_PREFIX}{name}"
    extra = extra_path.read_text(encoding="utf-8").strip() if extra_path.exists() else ""
    marker = f"LIMITWAKE-{now():%H%M%S}-{short}"
    note = (
        f"limit waker ({now():%H:%M} UTC): the usage limit reset at {when:%H:%M} UTC. "
        "Continue your list from where you stopped: first check what you hold with get_task and your "
        "open PRs. Wait on CI with a background sleep, and do not end your turn while your list is open. "
        + (f"{' '.join(extra.split())} " if extra else "")
        + marker
    )
    tmp = LANES / f".limit_wake_{short}.txt"
    tmp.write_text(note, encoding="utf-8")
    subprocess.run(
        ["bash", str(WAKE), short, str(tmp)], capture_output=True, text=True, timeout=120
    )
    time.sleep(8)
    ok = marker in path.read_text(encoding="utf-8", errors="replace")
    said = "delivered" if ok else "NOT delivered, retry at the next tick"
    log(f"{name} {short}: woke after the reset at {when:%H:%M} UTC: {said}")
    if ok and extra:
        extra_path.rename(extra_path.with_name(extra_path.name + ".sent"))
    return ok


def main() -> int:
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    try:
        lanes = live_lanes()
    except Exception as exc:  # a slow or busy daemon: try again at the next tick
        log(f"claude agents failed: {type(exc).__name__}")
        return 0
    woke = 0
    allow = allowed_names()
    for lane in lanes:
        sid, short, name = lane.get("sessionId", ""), lane.get("id", ""), lane.get("name", "")
        paths = glob.glob(str(HOME / ".claude" / "projects" / "*" / f"{sid}.jsonl"))
        when = due_at(lane, pathlib.Path(paths[0]), state, allow) if paths else None
        if when is None:
            continue
        if DRY:
            log(f"{name} {short}: WOULD WAKE (reset {when:%H:%M} UTC)")
            continue
        busy, load1, free_gb = box_busy()
        if busy or woke >= MAX_WAKES:
            log(
                f"{name} {short}: due, but held this tick (woken {woke}, load {load1:.0f}, free {free_gb} GB)"
            )
            break
        if wake(name, short, pathlib.Path(paths[0]), when):
            state[f"{sid}@{when.isoformat()}"] = now().isoformat()
            woke += 1
    if not DRY:
        STATE.write_text(json.dumps(state, indent=0), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
