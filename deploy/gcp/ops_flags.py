#!/usr/bin/env python3
"""ops flags (AROH-OPS, task 6366): the feature flags of the app .env, by NAME.

Run by aroh-ops-agent.sh as root: python3 -I ops_flags.py [FILE]. FILE is
the app .env of the live release, /opt/acb/app/.env, unless a test names one.
Project viewers read its output on serial port 2, so it prints no value, ever.

A flag is a name that ends in _ORGS, _MODES, _ENABLED or _ENABLE. Each line is
`NAME STATE`, where STATE is:
- for _ORGS and _MODES: off (empty), all (`*` in the list), or n=<count>.
  An org id never prints, only how many there are.
- for _ENABLED and _ENABLE: on (true, 1, yes, on) or off.
Each other name, and each value, stays on the VM. Read-only: it changes no
file and flips nothing. A flip stays OWNER-GATE (docs/flag_reload.md).

Fence: tests/unit/test_aroh_release_agent.py.
"""
from __future__ import annotations

import re
import sys

NAME = re.compile(r"[A-Z][A-Z0-9_]{0,79}")
LIST = re.compile(r"_(ORGS|MODES)$")
BOOL = re.compile(r"_(ENABLED|ENABLE)$")
TRUE = {"1", "true", "yes", "on"}
APP_ENV = "/opt/acb/app/.env"


def state(name: str, value: str) -> str | None:
    value = value.strip().strip("'\"").strip()
    if LIST.search(name):
        items = [p.strip() for p in value.split(",") if p.strip()]
        if not items:
            return "off"
        if "*" in items:
            return "all"
        return f"n={len(items)}"
    if BOOL.search(name):
        return "on" if value.lower() in TRUE else "off"
    return None


def main() -> int:
    if len(sys.argv) > 2:
        print("AROH-FLAGS-SUMMARY flags=0 rc=2")
        return 2
    path = sys.argv[1] if len(sys.argv) == 2 else APP_ENV
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        print("AROH-FLAGS-SUMMARY flags=0 rc=3 (no app .env)")
        return 3
    seen: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name = name.removeprefix("export ").strip()
        if not NAME.fullmatch(name):
            continue
        st = state(name, value)
        if st is not None:
            seen[name] = st  # the last line wins, as for the app
    for name in sorted(seen):
        print(f"{name} {seen[name]}")
    on = sum(1 for s in seen.values() if s != "off")
    print(f"AROH-FLAGS-SUMMARY flags={len(seen)} on={on} rc=0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
