#!/usr/bin/env python3
"""leftovers: clear the ended session records and the left test volumes of this machine (task 7233).

``maint.py`` starts it each day (task 7194). With no ``--apply`` it lists, and removes nothing.

**Session records.** ``claude rm <id>`` clears the record of a background session.
The conversation stays, and ``claude --resume`` lists it. A record stays when:
- its session is live, blocked, idle or waiting, or its state is not known
- it is the newest record of its name: the lane keeper starts a lane from it
- it changed in the last 24 hours, or its age cannot be read
- its session has a worktree, because ``claude rm`` also deletes that
It never passes ``--discard-unpushed`` or ``--force-remove-worktree``.

**Docker volumes.** Only a dangling volume that is older than 24 hours, with a proof:
- its label ``metorite.user`` names this user (task 7145), or
- it is anonymous, and each database in it has the name of a test database. This
  proof does not show WHOSE test it was. So it counts only with
  ``MAINT_DOCKER_ALONE=1`` in ``~/.config/metorite/maint.env``, on a machine where
  one person uses Docker. On aroh-dev-1 two people share it: do not set it there.
A named volume, an empty one and a Redis dump stay: nothing proves what they are.

Fence: tests/unit/test_leftovers.py.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import getpass
import json
import os
import random
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import sweep  # noqa: E402 - the path above first. The session list lives there

DAY = 86400.0
MAX_REMOVALS = 200  # of one kind in one run. The next run goes on
MAX_LOOKS = 150  # volumes that one run reads
LOOK_BATCH = 25
IMAGE = "pgvector/pgvector:pg16"  # dev_db.sh has it on each machine that has such a volume
ID_RE = re.compile(r"[0-9a-f]{8}")
ANON_RE = re.compile(r"[0-9a-f]{64}")
#: The databases of dev_db.sh, dev_up.sh and the test harness. Not `acb`: production has that name.
TEST_DB_RE = re.compile(r"(acb_(tenant|dev|fresh)|console_dev|cc_platform|tenant_ladder)(_\w+)?")
SYSTEM_DBS = {"postgres", "template0", "template1"}
#: pg_database is a table of its own file. A name has 64 bytes, with zeros at the end.
NAME_RE = re.compile(rb"([A-Za-z_][\w$-]{0,62})\0+")
LOOK = ('for d in /v/*; do echo "#$(basename "$d")"; '
        'if [ -f "$d/PG_VERSION" ] && [ -f "$d/global/1262" ]; then base64 -w0 "$d/global/1262"; echo; fi; done')


class Item(NamedTuple):
    kind: str  # session | volume
    target: str
    go: bool
    why: str


def run(argv: list[str], timeout: float = 120) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout


# --- the session records --------------------------------------------------------


def jobs_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "jobs"


def newest_ids(sessions: list[dict]) -> set[str]:
    """The id of the newest record of each name. A lane that stopped starts again from it."""
    best: dict[str, tuple[float, str]] = {}
    for s in sessions:
        name, key = str(s.get("name") or ""), (float(s.get("startedAt") or 0), str(s.get("id") or ""))
        best[name] = max(best.get(name, key), key)
    return {i for _, i in best.values()}


def is_quiet(sid: str, now: float) -> bool:
    try:
        return now - (jobs_dir() / sid / "state.json").stat().st_mtime >= DAY
    except OSError:
        return False


def session_item(s: dict, newest: set[str], live: set[str], primary: str, now: float) -> Item:
    sid = str(s.get("id") or "")

    def stay(why: str) -> Item:
        return Item("session", sid or str(s.get("sessionId") or "?"), False, why)

    if s.get("pid") or str(s.get("state") or "").lower() not in sweep.ENDED_STATES:
        return stay(f"not ended ({s.get('state') or s.get('status') or 'no state'})")
    if not ID_RE.fullmatch(sid) or not s.get("name"):
        return stay("no id or no name")
    if sid in newest:
        return stay("the newest record of its name")
    if str(s.get("sessionId") or "") in live:
        return stay("its conversation is live in another record")
    path = jobs_dir() / sid / "state.json"
    try:
        state, changed = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
    except (OSError, ValueError):
        return stay("its state file cannot be read")
    if now - changed < DAY:
        return stay("it changed in the last 24 h")
    if not isinstance(state, dict) or any("worktree" in k.lower() and v for k, v in state.items()):
        return stay("it has a worktree")
    if {sweep.norm(str(d)) for d in (s.get("cwd"), state.get("cwd"))} != {primary}:
        return stay("its folder is not the main checkout, so it can be a worktree")
    return Item("session", sid, True, f"ended, {(now - changed) / DAY:.0f} days old")


def session_items(now: float) -> list[Item] | None:
    sessions, trees = sweep.load_sessions(True), sweep.list_worktrees(os.getcwd())
    if sessions is None or not trees:
        return None
    live = {str(s.get("sessionId") or "") for s in sessions
            if s.get("pid") or str(s.get("state") or "").lower() not in sweep.ENDED_STATES}
    newest, primary = newest_ids(sessions), sweep.norm(trees[0].path)
    return [session_item(s, newest, live, primary, now) for s in sessions]


# --- the volumes ------------------------------------------------------------------


def dbs_of(raw: bytes) -> set[str]:
    return {m[1].decode() for m in NAME_RE.finditer(raw) if len(m[0]) >= 64} - SYSTEM_DBS


def is_test_server(raw: bytes) -> bool:
    names = dbs_of(raw)
    return bool(names) and all(TEST_DB_RE.fullmatch(n) for n in names)


def look(names: list[str]) -> dict[str, bytes]:
    """The pg_database file of each volume. Read-only mounts, no network, and no pull of an image."""
    out: dict[str, bytes] = {}
    for i in range(0, len(names), LOOK_BATCH):
        argv = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
                "--label", "metorite.maint=look", "--entrypoint", "sh"]
        for n in names[i:i + LOOK_BATCH]:
            argv += ["-v", f"{n}:/v/{n}:ro"]
        _, text = run([*argv, IMAGE, "-c", LOOK], timeout=900)
        cur = ""
        for line in text.splitlines():
            if line.startswith("#"):
                cur = line[1:]
            elif cur in names:
                try:
                    out[cur] = base64.b64decode(line, validate=True)
                except ValueError:
                    continue
    return out


def volume_items(now: float, user: str, alone: bool) -> list[Item] | None:
    code, text = run(["docker", "volume", "ls", "-q", "-f", "dangling=true"])
    if code != 0:
        return None
    names = text.split()
    vols: list[dict] = []
    for i in range(0, len(names), 100):
        code, text = run(["docker", "volume", "inspect", *names[i:i + 100]])
        try:
            vols += json.loads(text) if code == 0 else []
        except ValueError:
            continue
    out, ask = [Item("volume", n, False, "it cannot be read") for n in set(names) - {v.get("Name") for v in vols}], []
    for v in vols:
        name, labels = str(v.get("Name")), v.get("Labels") or {}
        owner = labels.get("metorite.user")
        try:
            made = dt.datetime.fromisoformat(str(v.get("CreatedAt")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            made = now
        if now - made < DAY:
            out.append(Item("volume", name, False, "less than 24 h old, or its age is not known"))
        elif owner:
            out.append(Item("volume", name, owner == user, f"a test volume of {'this' if owner == user else 'another'} user"))
        elif not ANON_RE.fullmatch(name):
            out.append(Item("volume", name, False, "a named volume with no Metorite label"))
        elif not alone:
            out.append(Item("volume", name, False, "no label, and other people can use this Docker"))
        else:
            ask.append(name)
    random.shuffle(ask)  # the volumes with no proof stay, and they must not hide the others each day
    seen = look(ask[:MAX_LOOKS])
    for n in ask:
        go = n in seen and is_test_server(seen[n])
        why = "only test databases in it" if go else "not proved to be a test database" if n in ask[:MAX_LOOKS] \
            else "not read yet: the next run goes on"
        out.append(Item("volume", n, go, why))
    return out


# --- the run ------------------------------------------------------------------------


def remove(item: Item) -> bool:
    # A member can open an old session again while this job runs. That writes its state file.
    if item.kind == "session" and not is_quiet(item.target, time.time()):
        return False
    # Docker refuses a volume that a container uses. `claude rm` refuses unsaved work.
    argv = ["claude", "rm", item.target] if item.kind == "session" else ["docker", "volume", "rm", item.target]
    return run(argv)[0] == 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--apply", action="store_true", help="remove the go rows")
    a = ap.parse_args(argv)
    now, bad = time.time(), 0
    alone = os.environ.get("MAINT_DOCKER_ALONE") == "1"
    for kind, items in (("session", session_items(now)), ("volume", volume_items(now, getpass.getuser(), alone))):
        if items is None:
            print(f"{kind}s: the list cannot be read, so nothing goes")
            bad = 1
            continue
        can = [i for i in items if i.go]
        go = can[:MAX_REMOVALS]
        print(f"{kind}s: {len(can)} can go, {len(items) - len(can)} stay. This run takes {len(go)}")
        failed = 0
        for i in go:
            word = "go" if not a.apply else "removed" if remove(i) else "FAILED"
            failed += word == "FAILED"
            print(f"  {word}\t{i.target}\t{i.why}", flush=True)
        if go and failed == len(go):
            bad = 1  # one refusal is normal. All of them is a broken tool, and the stalled report shows it
        for why, n in Counter(i.why for i in items if not i.go).most_common():
            print(f"  stay\t{n}\t{why}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
