#!/usr/bin/env python3
"""leftovers: clear the ended session records and the left test volumes of this machine (task 7233).

``maint.py`` starts it each day (task 7194). With no ``--apply`` it lists, and removes nothing.

**Session records.** ``claude rm <id>`` clears the record of a background session.
The conversation stays, and ``claude --resume`` lists it. The timeline of the record goes. A record stays when:
- its session is live, blocked, idle or waiting, or its state is not known
- it is the newest record of its name: the lane keeper starts a lane from it
- it changed in the last 24 hours, or its age cannot be read
- a live session is a copy of it, or of a copy of it
- its session has a worktree, because ``claude rm`` also deletes that
- Foreman has not closed its session: ``job.json`` names the record, and Foreman reads its state
- its job folder holds a file of the session. ``claude rm`` deletes that folder, and a
  session keeps clones, worktrees and notes in its ``tmp``
It never passes ``--discard-unpushed`` or ``--force-remove-worktree``.

**Docker volumes.** Only a dangling volume that was made more than 24 hours ago, with a proof:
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
LOOK_S = 900.0
ROOM_S = 300.0  # before the time limit of maint.py, so no removal stops in the middle
VOLUMES_S = 3000.0  # the records stop this long before the end, so the volumes get a turn
#: What Claude writes in the job folder of a session. ``tmp`` must be empty.
OWN_FILES = {"state.json", "timeline.jsonl", "tmp"}
IMAGE = "pgvector/pgvector:pg16"  # dev_db.sh has it on each machine that has such a volume
ID_RE = re.compile(r"[0-9a-f]{8}")
ANON_RE = re.compile(r"[0-9a-f]{64}")
#: The databases of dev_db.sh, dev_up.sh and the test harness. Not `acb`: production has that name.
TEST_DB_RE = re.compile(r"(acb_(tenant|dev|fresh)|console_dev|cc_platform|tenant_ladder)(_\w+)?")
SYSTEM_DBS = {"postgres", "template0", "template1"}
#: The first OID of a database that a person made. `initdb` makes the three below it.
FIRST_OID = 16384
#: A row of pg_database (PostgreSQL 12 and later) starts with the OID and the name: 64 bytes, zeros at the end.
NAME_RE = re.compile(rb"([A-Za-z_][\w$-]{0,62})\0+")
#: For each volume: its name, the folders of base/, the number of tablespaces and the
#: size of the pg_database file, then that file.
LOOK = ('for d in /v/*; do echo "#$(basename "$d")"; if [ -f "$d/PG_VERSION" ] && [ -f "$d/global/1262" ]; then '
        'echo "$(ls "$d/base" | tr "\\n" " ")/$(ls "$d/pg_tblspc" | wc -l)/$(wc -c < "$d/global/1262")"; base64 -w0 "$d/global/1262"; echo; fi; done')

class Item(NamedTuple):
    kind: str  # session | volume
    target: str
    go: bool
    why: str


def run(argv: list[str], timeout: float = 120) -> tuple[int, str]:
    try:
        r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, type(exc).__name__
    return r.returncode, r.stdout if r.returncode == 0 else (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]


def time_left() -> float:
    """The seconds until a removal must not start. ``maint.py`` gives the end time."""
    end = os.environ.get("METORITE_DEADLINE", "")
    return (float(end) if end.isdigit() else time.time() + 7200) - ROOM_S - time.time()


# --- the session records --------------------------------------------------------


def jobs_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "jobs"


def foreman_ids() -> set[str] | None:
    """The records of the Foreman jobs with no `closed` file. None when a job cannot be read."""
    out, home = set(), Path(os.environ.get("FOREMAN_HOME") or Path.home() / ".metorite" / "foreman")
    try:
        for f in home.rglob("job.json"):
            if not (f.parent / "closed").exists():
                out.add(str(json.loads(f.read_text(encoding="utf-8")).get("bgId") or ""))
    except (OSError, ValueError, AttributeError):
        return None
    return out


def newest_ids(sessions: list[dict]) -> set[str]:
    """The id of the newest record of each name. A lane that stopped starts again from it."""
    best: dict[str, tuple[float, str]] = {}
    for s in sessions:
        name, key = str(s.get("name") or ""), (float(s.get("startedAt") or 0), str(s.get("id") or ""))
        best[name] = max(best.get(name, key), key)
    return {i for _, i in best.values()}


def folder_keeps(sid: str, now: float) -> str:
    """Why the job folder of a session must stay, or an empty text."""
    folder = jobs_dir() / sid
    try:
        if now - (folder / "state.json").stat().st_mtime < DAY:
            return "it changed in the last 24 h"
        if {p.name for p in folder.iterdir()} - OWN_FILES:
            return "its job folder holds other files"
        tmp = folder / "tmp"
        if tmp.is_symlink() or (tmp.exists() and any(tmp.iterdir())):
            return "its job folder holds files in tmp"
    except OSError:
        return "its job folder cannot be read"
    return ""


def session_item(s: dict, newest: set[str], live: set[str], foreman: set[str], primary: str, now: float) -> Item:
    sid = str(s.get("id") or "")

    def stay(why: str) -> Item:
        return Item("session", sid or str(s.get("sessionId") or "?"), False, why)

    if s.get("pid") or str(s.get("state") or "").lower() not in sweep.ENDED_STATES:
        return stay(f"not ended ({s.get('state') or s.get('status') or 'no state'})")
    if not ID_RE.fullmatch(sid) or not s.get("name"):
        return stay("no id or no name")
    if sid in newest:
        return stay("the newest record of its name")
    if sid in foreman:
        return stay("a Foreman job that is not closed names it")
    if str(s.get("sessionId") or "") in live:
        return stay("another record that stays has its conversation, or a copy of it")
    path = jobs_dir() / sid / "state.json"
    try:
        state, changed = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
    except (OSError, ValueError):
        return stay("its state file cannot be read")
    if why := folder_keeps(sid, now):
        return stay(why)
    if not isinstance(state, dict) or any("worktree" in k.lower() and v for k, v in state.items()):
        return stay("it has a worktree")
    if {sweep.norm(str(d)) for d in (s.get("cwd"), state.get("cwd"))} != {primary}:
        return stay("its folder is not the main checkout, so it can be a worktree")
    return Item("session", sid, True, f"ended, {(now - changed) / DAY:.0f} days old")


def session_items(now: float) -> list[Item] | None:
    sessions, trees = sweep.load_sessions(True), sweep.list_worktrees(os.getcwd())
    foreman = foreman_ids()
    if sessions is None or not trees or foreman is None:
        return None
    newest, primary = newest_ids(sessions), sweep.norm(trees[0].path)
    try:  # the sweep follows a copy to its origin through these records. A stopped lane starts again from its newest one
        live = {o for s in sessions
                if s.get("pid") or str(s.get("state") or "").lower() not in sweep.ENDED_STATES or str(s.get("id") or "") in newest
                for o in sweep.origins(str(s.get("sessionId") or "?"))}
    except OSError:
        return None
    return [session_item(s, newest, live, foreman, primary, now) for s in sessions]


# --- the volumes ------------------------------------------------------------------


def dbs_of(raw: bytes) -> set[str]:
    return {m[1].decode() for m in NAME_RE.finditer(raw) if len(m[0]) >= 64} - SYSTEM_DBS


def is_test_server(folders: str, raw: bytes) -> bool:
    """Is each database of this server a test database?

    A name that the pattern cannot read is not enough to see a database. So the proof starts at the
    folders: each database has one, with its OID as the name. Each folder needs its row in
    pg_database, and each row with that OID needs the name of a test database."""
    oids, spaces, size = [*folders.split("/"), "", "", ""][:3]
    mine = [int(x) for x in oids.split() if x.isdigit() and int(x) >= FIRST_OID]
    if spaces.strip() != "0" or size.strip() != str(len(raw)) or not mine:
        return False  # a database in a tablespace, a file that is cut, or no database at all
    for oid in mine:
        key = oid.to_bytes(4, "little")
        at = [i + 4 for i in range(len(raw)) if raw.startswith(key, i)]
        fields = [raw[i:i + 64] for i in at]
        if not fields or not all(len(f) == 64 and is_test_name(f) for f in fields):
            return False
    return all(TEST_DB_RE.fullmatch(n) for n in dbs_of(raw))


def is_test_name(field: bytes) -> bool:
    name, _, rest = field.partition(b"\0")
    return not rest.strip(b"\0") and name.isascii() and bool(TEST_DB_RE.fullmatch(name.decode()))


def look(names: list[str]) -> dict[str, tuple[str, bytes]]:
    """The database folders and the pg_database file of each volume. Read-only mounts, no network, and no pull of an image."""
    out: dict[str, tuple[str, bytes]] = {}
    for i in range(0, len(names), LOOK_BATCH):
        if time_left() < LOOK_S:
            break
        probe = f"metorite-maint-look-{os.getpid()}-{i}"
        argv = ["docker", "run", "--name", probe, "--rm", "--pull", "never", "--network", "none", "--read-only",
                "--label", "metorite.maint=look", "--entrypoint", "sh"]
        for n in names[i:i + LOOK_BATCH]:
            argv += ["-v", f"{n}:/v/{n}:ro"]
        code, text = run([*argv, IMAGE, "-c", LOOK], timeout=LOOK_S)
        if code != 0:  # a timeout stops only the client, so the container can still hold its volumes
            run(["docker", "rm", "-f", probe])
            continue
        cur = folders = ""
        for line in text.splitlines():
            if line.startswith("#"):
                cur, folders = line[1:], ""
            elif cur in names and not folders:
                folders = line
            elif cur in names:
                try:
                    out[cur] = folders, base64.b64decode(line, validate=True)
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
        go = n in seen and is_test_server(*seen[n])
        why = "only test databases in it" if go else "not proved to be a test database" if n in ask[:MAX_LOOKS] \
            else "not read yet: the next run goes on"
        out.append(Item("volume", n, go, why))
    return out


# --- the run ------------------------------------------------------------------------


def remove(item: Item) -> str:
    """Remove it, and return why that failed, or an empty text."""
    # A member can open an old session again while this job runs. That writes in its job folder.
    if item.kind == "session" and (why := folder_keeps(item.target, time.time())):
        return why
    # Docker refuses a volume that a container uses. `claude rm` refuses unsaved work.
    argv = ["claude", "rm", item.target] if item.kind == "session" else ["docker", "volume", "rm", item.target]
    code, said = run(argv)
    return "" if code == 0 else said[:200] or "no reason given"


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
        tried, failed, room = 0, 0, VOLUMES_S if kind == "session" else 0
        for n, i in enumerate(go):
            if a.apply and time_left() < room:
                print(f"  the time ends, so {len(go) - n} wait for the next run")
                break
            error = remove(i) if a.apply else ""
            tried, failed = tried + 1, failed + bool(error)
            word = "go" if not a.apply else "FAILED" if error else "removed"
            print(f"  {word}\t{i.target}\t{error or i.why}", flush=True)
        if tried and failed == tried:
            bad = 1  # one refusal is normal. All of them is a broken tool, and the stalled report shows it
        for why, n in Counter(i.why for i in items if not i.go).most_common():
            print(f"  stay\t{n}\t{why}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
