#!/usr/bin/env python3
"""ops flags, the Console part (task 7073): fixed settings by NAME, on or off.

Run by aroh-ops-agent.sh as root, after ops_flags.py:
python3 -I ops_console_flags.py [CONSOLE_ENV OPERATOR_ENV]. With no argument
it reads the two env files of the live release. Project viewers read its
output on serial port 2, so it prints no value, ever.

⚠️ SETTINGS is the whole list. A name that is not in it never prints, and
nobody can ask for one: the agent passes no name. A new row needs a name with
no secret word in it, and the test holds that.

Each line is `NAME STATE`. STATE is a word of this file, never text of the env
file: on, off, or report and enforce for the customer scope. It is what the
service does with the value, so an absent setting prints its real default.

⚠️ It reads the FILE. A service reads its file when it starts, so an edit by
hand shows here before the service has it. A release starts each service again.
It reads one file for each service. A name of the Console list in the app .env
(litellm loads that file) does not show here, and no template puts one there.

Read-only: it changes no file and flips nothing.
Fence: tests/unit/test_aroh_console_flags.py.
"""
from __future__ import annotations

import sys

CONSOLE_ENV = "/opt/acb/app/apps/services/customer_console/.env"
OPERATOR_ENV = "/opt/acb/app/workbench/operator_console/.env.local"

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


def off_unless_true(value: str) -> str:
    return "on" if value in TRUE else "off"


def on_unless_false(value: str) -> str:
    return "off" if value in FALSE else "on"


def scope(value: str) -> str:
    """As customer_scope_mode: a word that nobody knows is enforce."""
    if not value or value in FALSE:
        return "off"
    return "report" if value == "report" else "enforce"


#: (file, NAME, reader). "console" is the Customer Console, and "operator" is
#: the operator console app.
SETTINGS = (
    ("console", "CUSTOMER_CONSOLE_APP_RESOLVE_ACTIVATES_INVITED", off_unless_true),
    ("console", "CUSTOMER_CONSOLE_PROMPT_CACHE", on_unless_false),
    ("console", "CUSTOMER_CONSOLE_BILL_CUT_ANSWERS", off_unless_true),
    ("console", "CUSTOMER_CONSOLE_SPEND_GATE", off_unless_true),
    ("console", "CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT", off_unless_true),
    ("console", "OPERATOR_CLEAN_START", off_unless_true),
    ("console", "OPERATOR_CUSTOMER_SCOPE", scope),
    ("console", "OPERATOR_SUPER_ADMIN", off_unless_true),
    ("console", "OPERATOR_USAGE", off_unless_true),
    ("operator", "OPERATOR_IDENTITY_ENABLED", off_unless_true),
    ("operator", "OPERATOR_PASSPHRASE_FALLBACK", off_unless_true),
    ("operator", "OPERATOR_PROVISION_BOTH_PLANES", off_unless_true),
)


def read(path: str, names: set[str], export: bool = False) -> dict[str, str]:
    """The listed names of one env file, as systemd EnvironmentFile reads them.

    systemd takes a space round the `=`, and it ignores an `export` line. Next
    also loads .env.local itself, and it takes that line: export=True. A plain
    line still wins, because Next keeps what systemd gave it.
    """
    found: dict[str, str] = {}
    exported: dict[str, str] = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            name, eq, value = line.strip().partition("=")
            name = name.strip()
            into = found
            if export and name.startswith("export "):
                name, into = name[7:].strip(), exported
            if eq and name in names:
                value = value.strip()
                if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
                    value = value[1:-1]
                into[name] = value.strip().lower()  # the last line wins
    return {**exported, **found}


def main() -> int:
    if len(sys.argv) not in (1, 3):
        print("AROH-CONSOLE-FLAGS-SUMMARY settings=0 rc=2")
        return 2
    paths = dict(zip(("console", "operator"), sys.argv[1:] or (CONSOLE_ENV, OPERATOR_ENV), strict=True))
    shown = on = rc = 0
    for part, path in paths.items():
        rows = [(name, reader) for p, name, reader in SETTINGS if p == part]
        try:
            found = read(path, {name for name, _ in rows}, export=part == "operator")
        except OSError:
            # Never "off": a file that nobody can read proves nothing.
            print(f"AROH-CONSOLE-FLAGS {part}: no env file")
            rc = 3
            continue
        for name, reader in rows:
            state = reader(found.get(name, ""))
            print(f"{name} {state}")
            shown += 1
            on += state != "off"
    print(f"AROH-CONSOLE-FLAGS-SUMMARY settings={shown} on={on} rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
