"""Check one request of the Aroh release agent (AROH-ZDT, task 6362).

aroh-ops-agent.sh runs ``python3 -I release_request.py FILE MAX_AGE`` on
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
COMMANDS = {"release": True, "rollback": False, "status": False, "logs": False, "sql": False,
            "restart": False, "flags": False, "report": False}
# logs (task 6365): the units whose journal the agent may read, and how far
# back. The agent keeps only allow-listed events and fields (ops_logs.py).
LOG_UNITS = {
    "acb-gateway", "acb-workbench", "acb-operator-console", "acb-customer-console",
    "acb", "acb-agent-edge", "caddy",
}
SINCE = re.compile(r"([1-9][0-9]{0,3})([mhd])")
SINCE_MAX = 7 * 86400
# sql (task 6365): the fixed read-only templates, one file each in ops_sql/.
# Task 6400: the router_* templates read the Console database (ops_sql.sh).
SQL_TEMPLATES = {"agent_run_timings", "agent_run_summary", "member_changes",
                 "router_steps", "router_usage_summary"}
# report (task 6733): the fixed read-only reports of ops_report.sh. Each one is
# a script of the live release that prints counts and no address.
REPORTS = {"signin_landing"}
# restart (task 6366): the live acb-* units only. Not caddy, not the agent,
# and not acb: a restart of acb.service restarts the gateway too (Requires=),
# with no candidate (deploy.sh step 6).
RESTART_UNITS = {u for u in LOG_UNITS if u.startswith("acb-")}
# The commands that take one name of a fixed list: the key, the list, the refusal.
ONE_NAME = {
    "sql": ("template", SQL_TEMPLATES, "template is not on the list"),
    "report": ("report", REPORTS, "report is not on the list"),
    "restart": ("unit", RESTART_UNITS, "unit is not on the restart list"),
}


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
    # The two argument slots of the answer: sha and backup for a release, the
    # seconds and the unit for logs, the template for sql. "-" when unused.
    a1, a2 = sha, bk
    if cmd == "logs":
        since, unit = r.get("since"), r.get("unit")
        m = SINCE.fullmatch(since) if isinstance(since, str) else None
        if not m:
            return ["bad", "since is not like 30m, 6h or 2d", rid]
        secs = int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]
        if secs > SINCE_MAX:
            return ["bad", "since is more than 7 days", rid]
        if unit not in LOG_UNITS:
            return ["bad", "unit is not on the list", rid]
        a1, a2 = str(secs), unit
    elif cmd in ONE_NAME:
        key, allowed, why = ONE_NAME[cmd]
        name = r.get(key)
        if not isinstance(name, str) or name not in allowed:
            return ["bad", why, rid]
        a1, a2 = name, "-"
    if not isinstance(at, int) or isinstance(at, bool):
        return ["bad", "no at", rid]
    age = now - at
    if age > max_age or age < -120:
        return ["bad", f"stale request ({int(age)} s)", rid]
    by = r.get("by")
    by = by if isinstance(by, str) and BY.fullmatch(by) else "unknown"
    return ["ok", rid, cmd, a1, a2, by]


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
