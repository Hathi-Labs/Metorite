"""Check one request of the Aroh release agent (AROH-ZDT, task 6362).

aroh-release-agent.sh runs ``python3 -I release_request.py FILE MAX_AGE`` on
the JSON of the metadata key ``aroh-release-request``. It prints one line,
with tabs between the fields:

    ok   <id> <cmd> <sha> <backup> <by>
    bad  <reason> <id or nothing>

The allow-list of commands is here and nowhere else. Each field must match
its pattern, and a request older than MAX_AGE seconds is stale.
Fence: tests/unit/test_aroh_release_agent.py.
"""

from __future__ import annotations

import json
import re
import sys
import time

ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
SHA = re.compile(r"[0-9a-f]{40}")
BACKUP = re.compile(r"[0-9]{1,32}")
BY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
# cmd -> does it take a sha and a backup id ("-" when it does not).
COMMANDS = {"release": True, "rollback": False, "status": False}


def check(raw: str, max_age: int, now: float) -> list[str]:
    try:
        r = json.loads(raw)
    except ValueError:
        return ["bad", "not JSON", ""]
    if not isinstance(r, dict):
        return ["bad", "not an object", ""]
    rid = r.get("id")
    if not (isinstance(rid, str) and ID.fullmatch(rid)):
        return ["bad", "no valid id", ""]
    cmd, sha, bk, at = r.get("cmd"), r.get("sha"), r.get("backup"), r.get("at")
    if cmd not in COMMANDS:
        return ["bad", "unknown cmd", rid]
    if COMMANDS[cmd]:
        if not (isinstance(sha, str) and SHA.fullmatch(sha)):
            return ["bad", "sha is not 40 hex", rid]
        if not (isinstance(bk, str) and BACKUP.fullmatch(bk)):
            return ["bad", "no backup id", rid]
    elif sha != "-" or bk != "-":
        return ["bad", f"{cmd} takes sha - and backup -", rid]
    if not isinstance(at, int) or isinstance(at, bool):
        return ["bad", "no at", rid]
    age = now - at
    if age > max_age or age < -120:
        return ["bad", f"stale request ({int(age)} s)", rid]
    by = r.get("by")
    by = by if isinstance(by, str) and BY.fullmatch(by) else "unknown"
    return ["ok", rid, cmd, sha, bk, by]


def main() -> int:
    path, max_age = sys.argv[1], int(sys.argv[2])
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read(65536)
    except OSError:
        raw = ""
    print("\t".join(check(raw, max_age, time.time())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
