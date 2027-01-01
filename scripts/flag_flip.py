#!/usr/bin/env python3
"""One guarded flip of a per-org flag on the production box (task 4086).

Run it on the box as ``acb``, through ``scripts/flag_flip.sh``. Examples::

    bash scripts/flag_flip.sh TOOL_PACKS_ORGS --add <org id> --task 4086
    bash scripts/flag_flip.sh DECIDE_FEATURE_MODES --add email.cold_check=shadow --task 4086
    bash scripts/flag_flip.sh CRM_ORGS --off --task 4086 --dry-run

**Why.** Flags went on by hand edits of ``.env``. On 2026-11-27 a hand edit
wrote two edge settings into the root ``.env``, and the edge reads only its
own env file, so neither line did anything. This tool makes each flip the
same set of checked steps.

**The guards, in order.** Each one refuses before any write.

1. The name must be a field of ``acb_common.flag_registry.FlagRegistry``.
   A switch, a limit or a secret is not a per-org flag, and a reload does
   not apply it.
2. A flag in ``OWNER_ONLY_FLAGS`` (money, identity, a third party, a real
   person) needs ``--owner-approved <answer id>``, the id of the owner's
   answer on the task. The tool records the id and cannot check it. ``--off``
   and ``--remove`` need no id, because closing a flag is the safe way. For a
   list in :data:`OFF_LISTS`, only ``--add <org id>`` closes and needs no id.
3. The new value must be empty, ``*``, or org ids. A ``*_MODES`` value is
   ``<name>=<mode>`` pairs (see :func:`parse`). A flag in
   :data:`EMPTY_MEANS_ALL` is never set empty.
   (Task 6239.) A flag in ``NO_WILDCARD_FLAGS`` refuses ``*``. A flag in
   ``WILDCARD_OFF_UNDER_SIGNUP`` refuses ``*`` while the box env has
   ``SELF_SERVE_SIGNUP_ENABLED=true``. Their readers drop ``*`` or read it as
   empty, so the flip would open no org.
4. The value must be the same in each env file that holds the key, so
   ``--add`` and ``--remove`` start from one known value.
5. A key in an env file of a unit that the tool does not restart (the
   consoles) is refused.
6. The gateway must report ``flag_reload: true`` on ``/version``. A gateway
   with no reload handler ends on SIGHUP.

**The flip.** It takes the DEPLOY lock (``/opt/acb/acb-deploy.lock``), because a
release writes ``.env`` too. It backs up each env file that it changes, and it
writes each one IN PLACE, so the file keeps its inode: the gateway unit binds
the inode of the root ``.env`` (``50-hardening.conf``). The root ``.env``
always holds the key. A flag in :data:`EDGE_FLAGS` also goes into the edge env
file, because the edge reads only that file. It sends SIGHUP to the gateway
main process only, and it waits for the ``flags.reloaded`` line that names the
key. It restarts acb-agent-edge when the edge env file changed, and then checks
the new process env.

**The record.** It appends one line to ``/opt/acb/acb-flag-flips.log``, outside
the checkout, and it prints the evidence and the rollback commands. When the
chat-turn smoke is on (``SMOKE_CHAT_TURN=1``, task 4061), it runs that smoke
after the flip.

Exit codes: 0 the files and the services hold the value, 2 refused before
any write, 3 a write failed (the tool puts the files back) or the flip is not
proved (the files keep the new value, and the output names the rollback), 4
the smoke failed or checked nothing after a proved flip. The message names
which one.

Fence: ``tests/unit/test_flag_flip.py``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

APP_DIR = Path(os.environ.get("FLAG_FLIP_APP_DIR", "/opt/acb/app"))
ROOT_ENV = ".env"
EDGE_ENV = "apps/services/agent_edge/.env"
#: The per-org flags that acb-agent-edge reads. The edge reads only its own
#: env file, so a flip of one of these writes that file too and restarts the
#: edge. Fence: test_flag_flip.py scans the edge source for registry names, and
#: each function of acb_auth that the edge calls (LNK-2: LINK_CONNECTOR_ORGS is
#: read by acb_auth.connector_pairing.link_connector_any). STU-ONE-5: the edge
#: hides the three Studio folder tools through
#: acb_auth.agent_oauth.studio_folder_allowed, which reads STUDIO_FOLDER_ORGS
#: and STUDIO_ORGS. CONN-1: the playbook topic studio-app holds the part on a
#: connected server through acb_common.studio_flags.connection_reads_on.
#: SRV-2a: the trade of a one-time code of a machine reads FORGE_ENROLL_ORGS and
#: FORGE_ORGS through acb_auth.agent_oauth.forge_enroll_allowed.
EDGE_FLAGS = frozenset({
    "AGENT_ACCESS_ORGS", "AGENT_BOX_HEALTH_ORGS", "AGENT_DISPATCH_RECORD_ORGS",
    "AGENT_PROTOCOL_ORGS",
    "AGENT_RESOURCES_ORGS",
    "FLEET_PLAYBOOK_ORGS", "FOREMAN_MAP_ORGS", "FORGE_ENROLL_ORGS", "FORGE_LOG_ORGS",
    "FORGE_ORGS", "FORGE_PLAYBOOK_ORGS",
    "FORGE_STEER_ORGS", "LINK_CONNECTOR_ORGS",
    "MCP_FILE_UPLOAD_ORGS", "MCP_IMAGE_UPLOAD_ORGS", "PLAYBOOK_ORGS",
    "SEQUENCE_MARKS_ORGS",
    "STUDIO_APP_EXPORTS_ORGS", "STUDIO_CONNECTION_READS_ORGS", "STUDIO_DATA_HANDOVER_ORGS",
    "STUDIO_DATA_MIGRATE_ORGS", "STUDIO_FOLDER_ORGS",
    "STUDIO_MCP_PUBLISH_ORGS", "STUDIO_ORGS",
})
#: The env files whose units this tool does not restart. A key in one of them
#: is refused, so the tool never reports a flip that a unit does not apply.
UNMANAGED_ENVS = {
    "apps/services/customer_console/.env": "acb-customer-console",
    "workbench/control_plane/.env.local": "acb-workbench",
    "workbench/operator_console/.env.local": "acb-operator-console",
}
#: The flags whose EMPTY value means every org (the reader returns
#: ``not orgs or org in orgs``). For these, --off and a --remove that empties
#: the value turn the feature ON for every org, so the tool refuses both.
#: Fence: test_flag_flip.py reads the reader.
EMPTY_MEANS_ALL = frozenset({"ASSISTANT_PROFILE_ORGS"})
#: The owner-only lists that turn a feature OFF for an org (TC-L8, task 6174).
#: Only --add closes there: --off and --remove open the feature again, so they
#: need the answer of the owner. So does ``--add *``, which closes it for every
#: org. Fence: tests/unit/test_team_chats_off_orgs.py.
OFF_LISTS = frozenset({"TEAM_CHATS_OFF_ORGS"})
#: How long a flip waits for a deploy that holds the deploy lock.
LOCK_WAIT_S = float(os.environ.get("FLAG_FLIP_LOCK_WAIT_S", "120"))
GATEWAY = "acb-gateway"
EDGE = "acb-agent-edge"
VERSION_URL = os.environ.get("FLAG_FLIP_VERSION_URL", "http://127.0.0.1:8080/version")
RELOAD_WAIT_S = float(os.environ.get("FLAG_FLIP_RELOAD_WAIT_S", "20"))
SMOKE_TIMEOUT_S = 600

ORG_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MODE_RE = re.compile(r"[a-z][a-z0-9_]{0,30}")
#: A name of a ``*_MODES`` pair: ``*``, an org id, a feature or a kind.
MODE_NAME_RE = re.compile(r"\*|[a-z0-9][a-z0-9_.-]{0,80}")
KEY_RE = re.compile(r"[A-Z][A-Z0-9_]{0,80}")
ANSWER_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


class Refused(Exception):
    """A guard refused the flip. Nothing was written."""


# ── The registry ────────────────────────────────────────────────────────────


def star_lists() -> tuple[frozenset[str], frozenset[str]]:
    """The no-wildcard flags and the off-under-signup flags, in upper case (task 6239)."""
    from acb_common import flag_registry as fr

    return (frozenset(n.upper() for n in fr.NO_WILDCARD_FLAGS),
            frozenset(n.upper() for n in fr.WILDCARD_OFF_UNDER_SIGNUP))


def check_star(app: Path, key: str, new: list[str]) -> None:
    """Refuse ``*`` for a flag whose reader does not honour it (task 6239).

    The value check of guard 3 only knows the grammar. A reader may drop ``*``
    or read it as empty, and then the flip would report success and open
    nothing. Raises Refused.
    """
    if "*" not in new or _is_modes(key):
        return
    no_star, off_under_signup = star_lists()
    if key in no_star:
        raise Refused(f"{key}: the reader does not take * and drops it, so * lists no org. List the org ids")
    if key in off_under_signup and signup_on(app):
        raise Refused(f"{key}: while SELF_SERVE_SIGNUP_ENABLED is true the reader reads * as empty, so * opens "
                      "no org. List the org ids")


def signup_on(app: Path) -> bool:
    """True when the root .env or the process env says ``SELF_SERVE_SIGNUP_ENABLED=true``.

    The reader lets the process env win over the file. So either source that says
    true counts, and the guard errs on the side of refusing.
    """
    def _true(raw: str | None) -> bool:
        return (raw or "").strip().strip('"').strip("'").strip().lower() == "true"

    return _true(read_key(app / ROOT_ENV, "SELF_SERVE_SIGNUP_ENABLED")) or _true(
        os.environ.get("SELF_SERVE_SIGNUP_ENABLED")
    )


#: Task 6239. The readers that the proof asks, by flag: (module, function).
#: Each takes one org id and answers True or False. A flag not here has no
#: probe, and the proof is the files and the reload line only.
#: ``expects_listed`` is False where a second gate (the compute scope) can say
#: no for a listed org, so that answer is shown and not judged.
READER_PROBES = {
    "WORKFLOW_HTTP_ALLOWLIST_ORGS": ("gateway.routes.workflows.core", "http_allowlist_on", True),
    "WORKFLOW_STOP_ORGS": ("gateway.routes.workflows.stop_flag", "stop_on", True),
    "WORKFLOW_UNATTENDED_ORGS": ("gateway.routes.workflows.unattended", "org_allowed", True),
    "SANDBOX_DOOR_ORGS": ("acb_auth.sandbox_capabilities", "door_orgs", True),
    "COMPUTE_RUN_ORGS": ("orchestrator.sandbox_broker", "compute_enabled", False),
}
OTHER_ORG = "99999999-9999-4999-8999-999999999999"
SAMPLE_ORG = "88888888-8888-4888-8888-888888888888"
_PROBE_SRC = (
    "import importlib, json, sys\n"
    "mod, fn, org = sys.argv[1:4]\n"
    "f = getattr(importlib.import_module(mod), fn)\n"
    "r = f()\n"
    "print(json.dumps(org in r if isinstance(r, (set, frozenset)) else bool(f(org))))\n"
)


def _ask(app: Path, mod: str, fn: str, org: str) -> bool | None:
    """One answer of a reader for *org*, from a fresh process that reads the app .env. None: cannot call."""
    src = _PROBE_SRC.replace("r = f()\n", "r = f(org) if fn != 'door_orgs' else f()\n")
    env = {k: v for k, v in os.environ.items() if k.upper() != "PYTHONPATH"}
    env["PYTHONPATH"] = os.pathsep.join(str(app / p) for p in ("apps/services/gateway", "apps/services/orchestrator"))
    try:
        res = subprocess.run([sys.executable, "-c", src, mod, fn, org], cwd=app, env=env,
                             capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    try:
        return bool(json.loads(res.stdout.strip().splitlines()[-1]))
    except (ValueError, IndexError):
        return None


def ask_reader(app: Path, key: str, new: list[str]) -> str:
    """Ask the reader itself for one listed org and one other org. Returns the evidence line.

    Raises RuntimeError when the reader answers against the value. A reader
    that cannot be called here (no import, no settings) gives a line that
    says so, and the proof stays the files and the reload line.
    """
    probe = READER_PROBES.get(key)
    if probe is None or not new:
        return ""
    mod, fn, expects_listed = probe
    star = "*" in new
    listed = SAMPLE_ORG if star else new[0]
    other = OTHER_ORG
    a_listed = _ask(app, mod, fn, listed)
    a_other = _ask(app, mod, fn, other)
    if a_listed is None or a_other is None:
        return f"reader {mod}.{fn}: not callable from this tool, the reader was not asked"
    line = f"reader {fn}: listed org -> {a_listed}, other org -> {a_other}"
    if expects_listed and not a_listed:
        raise RuntimeError(f"the reader says the {'sample' if star else 'listed'} org is off ({line})")
    if a_other and not star:
        raise RuntimeError(f"the reader says an unlisted org is on ({line})")
    return line


def registry() -> tuple[frozenset[str], frozenset[str]]:
    """The flag names of FlagRegistry and the owner-only names, in upper case."""
    from acb_common import flag_registry as fr

    names = frozenset(n.upper() for n in fr.FlagRegistry.model_fields)
    owner = frozenset(n.upper() for n in fr.OWNER_ONLY_FLAGS)
    return names, owner


# ── Values ──────────────────────────────────────────────────────────────────


def _is_modes(key: str) -> bool:
    return key.endswith("_MODES")


def parse(key: str, raw: str) -> list[str]:
    """The items of a value. Raises Refused.

    A ``*_ORGS`` value is ``*`` alone, or org ids. A ``*_MODES`` value is
    ``<name>=<mode>`` pairs. The name is an org id or ``*``
    (``AGENT_CLAIM_SCOPE_MODES``), a feature (``DECIDE_FEATURE_MODES``:
    ``email.cold_check=shadow``) or a kind (``PROACTIVE_KIND_MODES``). Each
    reader drops a name that it does not know, so this grammar checks the
    shape, and the reader's log names an unknown name.
    """
    raw = raw.strip().strip('"').strip("'").strip()
    if raw == "":
        return []
    items = [i.strip() for i in raw.split(",") if i.strip()]
    for item in items:
        if _is_modes(key):
            name, sep, mode = item.partition("=")
            if not sep or not MODE_NAME_RE.fullmatch(name) or not MODE_RE.fullmatch(mode):
                raise Refused(f"{key}: {item!r} is not <name>=<mode>")
        elif not (item == "*" or ORG_RE.fullmatch(item)):
            raise Refused(f"{key}: {item!r} is not an org id or *")
    if not _is_modes(key) and "*" in items and len(items) > 1:
        raise Refused(f"{key}: * with org ids is ambiguous. Use * alone.")
    names = [i.partition("=")[0] for i in items]
    if len(set(names)) != len(names):
        raise Refused(f"{key}: a name is given twice")
    return items


def _one_item(key: str, arg: str | None) -> str:
    """The one normalised item of ``--add`` or ``--remove``."""
    items = parse(key, arg or "")
    if len(items) != 1:
        raise Refused(f"{key}: --add and --remove take one item. Use --set for a list.")
    return items[0]


def new_items(key: str, cur: list[str], op: str, arg: str | None) -> list[str]:
    """The items after one operation. Raises Refused for a vague operation."""
    if op == "off":
        return []
    if op == "set":
        return parse(key, arg or "")
    if op == "add":
        item = _one_item(key, arg)
        if not _is_modes(key) and item == "*":
            return ["*"]
        if not _is_modes(key) and "*" in cur:
            raise Refused(f"{key} is already * (every org)")
        name = item.partition("=")[0]
        kept = [i for i in cur if i.partition("=")[0] != name]
        return [*kept, item]
    if op == "remove":
        name = (arg or "").strip()
        if not (MODE_NAME_RE.fullmatch(name) if _is_modes(key) else (name == "*" or ORG_RE.fullmatch(name))):
            raise Refused(f"{key}: {name!r} is not a name that the value can hold")
        if not _is_modes(key) and "*" in cur and name != "*":
            raise Refused(f"{key} is * (every org). Name the orgs with --set.")
        kept = [i for i in cur if i.partition("=")[0] != name]
        if kept == cur:
            raise Refused(f"{key} does not name {name}")
        return kept
    raise Refused(f"unknown operation {op}")


# ── Env files ───────────────────────────────────────────────────────────────


#: A line that sets *key*, in each form that python-dotenv reads.
def _key_line(key: str) -> re.Pattern[str]:
    return re.compile(rf"^[ \t]*(?:export[ \t]+)?{re.escape(key)}[ \t]*=")


def read_key(path: Path, key: str) -> str | None:
    """The value of *key* as python-dotenv reads it (the gateway's reader). None when absent."""
    from dotenv import dotenv_values

    if not any(_key_line(key).match(ln) for ln in path.read_text(encoding="utf-8").splitlines()):
        return None
    val = dotenv_values(path).get(key)
    return (val or "").strip()


def rewrite(path: Path, key: str, value: str) -> bytes:
    """The new bytes of *path*: one ``KEY=value`` line, every other byte kept.

    Each line that sets *key* (also ``export KEY=`` and ``KEY = v``) goes. The
    first one becomes ``KEY=value``, so one line holds the key.
    """
    pat = _key_line(key)
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    out: list[str] = []
    done = False
    inside = ""  # the quote of a multi-line value that is open, such as a PEM
    for line in lines:
        if inside:
            out.append(line)
            if len(re.findall(rf"(?<!\\){inside}", line)) % 2 == 1:
                inside = ""  # this line closes the value
            continue
        opener = re.match(r'^[ \t]*(?:export[ \t]+)?[A-Za-z_][A-Za-z0-9_]*[ \t]*=[ \t]*(["\'])', line)
        # Multi-line only when no closing quote follows the opening one on
        # this line. A comment after a closed value (`A='x' # don't`) may hold
        # a quote of its own, so the count of quotes on the line misleads.
        if opener and not re.search(rf"(?<!\\){opener.group(1)}", line[opener.end():]):
            out.append(line)
            inside = opener.group(1)
            continue
        if pat.match(line):
            if not done:
                nl = "\n" if line.endswith("\n") else ""
                out.append(f"{key}={value}{nl}")
                done = True
            continue
        out.append(line)
    if not done:
        if out and not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(f"{key}={value}\n")
    return "".join(out).encode("utf-8")


def write_in_place(path: Path, data: bytes) -> None:
    """Write *data* INTO *path*, so the file keeps its inode.

    The gateway unit binds the inode that the root ``.env`` has at start
    (``50-hardening.conf``). A rename leaves the gateway on a dead copy, so
    this writes into the same file, as ``env_edit_in_place`` in
    ``vps_apply.sh`` does. A full copy goes first to a temp file beside it. When
    the read-back differs, the copy stays and the write fails.
    """
    # The full copy holds secrets, so it goes beside the deploy lock, outside
    # the checkout, at mode 600.
    fd, tmp = tempfile.mkstemp(prefix="acb-flagflip-", dir=str(APP_DIR.parent))
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    with open(path, "r+b") as fh:
        fh.seek(0)
        fh.write(data)
        fh.truncate()
        fh.flush()
        os.fsync(fh.fileno())
    if path.read_bytes() != data:
        raise RuntimeError(f"the write of {path} failed. The full copy is at {tmp}")
    os.unlink(tmp)


def backup(path: Path, stamp: str, task: str) -> Path:
    bak = path.with_name(f"{path.name}.bak.{stamp}.flagflip-{task}")
    shutil.copy2(path, bak)
    os.chmod(bak, 0o600)
    return bak


# ── The box ─────────────────────────────────────────────────────────────────


def run(argv: list[str], timeout: float = 60) -> subprocess.CompletedProcess[str]:
    """Run one command. A timeout becomes a RuntimeError, so each caller handles one kind."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{argv[0]} {' '.join(argv[1:3])} timed out after {timeout:.0f} s") from None


def gateway_reloads() -> bool:
    """True when /version reports ``flag_reload: true``."""
    try:
        res = run(["curl", "-s", "-m", "5", VERSION_URL], timeout=15)
    except RuntimeError:
        return False
    try:
        return json.loads(res.stdout or "{}").get("flag_reload") is True
    except ValueError:
        return False


ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


APPLIED_RE = re.compile(r"applied=\[([^\]]*)\]")


def journal_cursor() -> str:
    """The cursor of the newest gateway journal entry, before the SIGHUP."""
    out = run(["sudo", "journalctl", "-u", GATEWAY, "-n", "0", "--show-cursor", "--no-pager"]).stdout
    for line in out.splitlines():
        if line.startswith("-- cursor: "):
            return line[len("-- cursor: "):].strip()
    raise RuntimeError("journalctl gave no cursor")


def reload_gateway(key: str, cursor: str, expect_applied: bool = True) -> str:
    """SIGHUP the gateway main process and prove the reload. Returns the line.

    It reads only the entries AFTER *cursor*, so an older line never proves
    this flip. A ``flags.reload_refused`` or ``flags.reload_failed`` line
    there fails the flip. When the root .env changed (*expect_applied*), the
    proof is a ``flags.reloaded`` line whose ``applied=[...]`` names *key*.
    When it did not change, any ``flags.reloaded`` line proves it: the reload
    compares the file with the file values that the gateway loaded last (at
    start or at its last reload), so a line that does not name the key says
    that the gateway loaded this value.
    """
    res = run(["sudo", "systemctl", "kill", "-s", "HUP", "--kill-whom=main", GATEWAY])
    if res.returncode != 0:
        raise RuntimeError("the SIGHUP to the gateway failed")
    deadline = time.monotonic() + RELOAD_WAIT_S
    while True:
        log = run(["sudo", "journalctl", "-u", GATEWAY, f"--after-cursor={cursor}", "-o", "cat", "--no-pager"])
        lines = [ANSI_RE.sub("", ln).strip() for ln in log.stdout.splitlines()]
        for line in lines:
            if "flags.reload_refused" in line or "flags.reload_failed" in line:
                raise RuntimeError(f"the gateway refused the reload: {line[:300]}")
        for line in lines:
            m = APPLIED_RE.search(line) if "flags.reloaded" in line else None
            if m and (not expect_applied or re.search(rf"['\"]{key}['\"]", m.group(1), re.IGNORECASE)):
                return line[:300]
        if time.monotonic() >= deadline:
            raise RuntimeError(f"no flags.reloaded line applies {key} after {RELOAD_WAIT_S:.0f} s")
        time.sleep(1)


def _edge_env() -> tuple[str, list[str]]:
    pid = run(["systemctl", "show", "-p", "MainPID", "--value", EDGE]).stdout.strip()
    return pid, run(["sudo", "cat", f"/proc/{pid}/environ"]).stdout.split("\0")


def sync_edge(key: str, value: str) -> str:
    """Make the edge process run *value*: restart it when its env differs, then prove it."""
    pid, env = _edge_env()
    if f"{key}={value}" in env:
        return f"acb-agent-edge pid {pid} already runs {key}={value!r}"
    if run(["sudo", "systemctl", "restart", EDGE], timeout=120).returncode != 0:
        raise RuntimeError("the restart of acb-agent-edge failed")
    time.sleep(3)
    if run(["systemctl", "is-active", EDGE]).stdout.strip() != "active":
        raise RuntimeError("acb-agent-edge is not active after the restart")
    pid, env = _edge_env()
    if f"{key}={value}" not in env:
        raise RuntimeError(f"the edge process env does not hold the new {key}")
    return f"acb-agent-edge restarted, pid {pid}, env holds {key}"


def smoke_on(app: Path) -> bool:
    return read_key(app / ROOT_ENV, "SMOKE_CHAT_TURN") == "1" and (app / "deploy/smoke_chat.sh").is_file()


#: The exit code of smoke_chat.sh when a deploy holds the lock.
SMOKE_BUSY = 75
#: Its exit code when no turn ran: a spend guard skipped it, or the switch is off (smoke_chat_turn.SKIPPED).
SMOKE_SKIPPED = 3


def run_smoke(app: Path) -> int:
    """The exit code of the chat-turn smoke. A timeout reads as 1."""
    try:
        return subprocess.run(["bash", "deploy/smoke_chat.sh", "--turn-only"], cwd=app, timeout=SMOKE_TIMEOUT_S,
                              check=False).returncode
    except subprocess.TimeoutExpired:
        return 1


# ── The flip ────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="flag_flip.sh", description="Flip one per-org flag on the box.")
    ap.add_argument("key", help="the flag name, such as TOOL_PACKS_ORGS")
    op = ap.add_mutually_exclusive_group(required=True)
    op.add_argument("--add", metavar="ORG", help="add an org id, * or <org>=<mode>")
    op.add_argument("--remove", metavar="ORG", help="remove an org id or *")
    op.add_argument("--set", metavar="VALUE", help="set the whole value")
    op.add_argument("--off", action="store_true", help="set the value to empty")
    ap.add_argument("--task", required=True, help="the Metorite task number of the flip")
    ap.add_argument("--owner-approved", metavar="ANSWER_ID", help="the owner's answer id, for an owner-only flag")
    ap.add_argument("--dry-run", action="store_true", help="check and print the change, and write nothing")
    ap.add_argument("--no-smoke", action="store_true", help="skip the chat-turn smoke")
    a = ap.parse_args(argv)

    try:
        return flip(a)
    except Refused as exc:
        print(f"flag_flip: REFUSED: {exc}. Nothing was written.", file=sys.stderr)
        return 2


def flip(a: argparse.Namespace) -> int:
    key = a.key.strip().upper()
    if not KEY_RE.fullmatch(key):
        raise Refused(f"{a.key!r} is not a flag name")
    if not re.fullmatch(r"[0-9]{1,6}", a.task or ""):
        raise Refused("--task must be a task number")
    names, owner_only = registry()
    if key not in names:
        raise Refused(f"{key} is not in acb_common/flag_registry.py. This tool flips per-org flags only")
    # --off and --remove only close a flag, the fail-safe way, so they need no
    # answer. For an off list it is --add of one plain org id.
    # The answer id is recorded, not checked: the box has no Metorite token.
    closing = bool(ORG_RE.fullmatch(a.add or "")) if key in OFF_LISTS else a.off or a.remove is not None
    if key in owner_only and not closing and not (a.owner_approved and ANSWER_RE.fullmatch(a.owner_approved)):
        raise Refused(f"{key} is owner-only (money, identity or a third party). Pass --owner-approved <answer id>")

    app = APP_DIR
    root = app / ROOT_ENV
    # The deploy lock: a release (vps_pull, vps_apply) also writes .env. While
    # a flip holds it, the deploy timer finds it busy and retries.
    lock = Path(os.environ.get("FLAG_FLIP_DEPLOY_LOCK", str(app.parent / "acb-deploy.lock")))
    try:
        if not lock.exists():
            lock.touch(mode=0o644)
        lock_fd = os.open(lock, os.O_RDONLY)
    except OSError as exc:
        raise Refused(f"cannot open the deploy lock {lock} ({exc})") from None
    try:
        deadline = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                _write_holder(lock, a.task)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise Refused(f"a deploy or another flip holds {lock} after {LOCK_WAIT_S:.0f} s") from None
                time.sleep(2)
        code = _flip_locked(a, key, app, root)
    finally:
        os.close(lock_fd)
    # The smoke takes a shared hold of the deploy lock (smoke_chat.sh), so it
    # runs only after this flip let the lock go.
    if code == 0 and getattr(a, "_flipped", False):
        return _smoke_after(a, app)
    return code


def _write_holder(lock: Path, task: str) -> None:
    """The holder line that vps_pull.sh and vps_apply.sh print for a busy lock."""
    holder = lock.with_name(lock.name + ".holder")
    tmp = holder.with_name(f"{holder.name}.{os.getpid()}")
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        tmp.write_text(f"{os.getpid()} {stamp} flag_flip-task-{task}\n", encoding="utf-8")
        os.replace(tmp, holder)
    except OSError:
        tmp.unlink(missing_ok=True)


def target_files(app: Path, key: str) -> list[Path]:
    """The env files that the flip writes: the root .env, and the edge's for an edge flag."""
    for rel, unit in UNMANAGED_ENVS.items():
        if (app / rel).is_file() and read_key(app / rel, key) is not None:
            raise Refused(f"{rel} holds {key}, and this tool does not restart {unit}")
    edge = app / EDGE_ENV
    edge_held = edge.is_file() and read_key(edge, key) is not None
    if key in EDGE_FLAGS and not edge.is_file():
        raise Refused(f"{key} is read by the edge, and {EDGE_ENV} is missing")
    return [app / ROOT_ENV] + ([edge] if key in EDGE_FLAGS or edge_held else [])


def current_value(app: Path, key: str, files: list[Path], allow_drift: bool = False) -> str:
    """The one value of *key* over the *files* that hold it. Empty when none does."""
    values = {str(f.relative_to(app)): read_key(f, key) for f in files}
    seen = {v for v in values.values() if v is not None}
    if len(seen) > 1:
        if not allow_drift:
            raise Refused(f"{key} differs between env files {values}. Fix it with --set")
        print(f"flag_flip: {key} differs between env files {values}. --set makes them one.")
        return ""
    return seen.pop() if seen else ""


#: STU-ONE-5 review P1. The edge shows the three Studio folder tools only
#: for an org of STUDIO_ORGS and of STUDIO_FOLDER_ORGS, and it reads only
#: its own env file. A box that holds STUDIO_ORGS only in the root .env
#: would take a STUDIO_FOLDER_ORGS flip, exit 0 and show no tool. So a flip
#: that opens STUDIO_FOLDER_ORGS needs the same STUDIO_ORGS in both files.
#: Fence: test_flag_flip.py::test_a_studio_folder_flip_needs_studio_orgs_in_the_edge_env.
#: STU-MCP S1: STUDIO_MCP_PUBLISH_ORGS needs STUDIO_FOLDER_ORGS in the same way.
#: STU-MCP S3a: STUDIO_DATA_HANDOVER_ORGS needs STUDIO_MCP_PUBLISH_ORGS.
#: STU-MCP S3b: STUDIO_DATA_MIGRATE_ORGS needs STUDIO_DATA_HANDOVER_ORGS.
#: SRV-2a: the trade of a one-time code at the edge needs FORGE_ORGS there.
PAIRED_EDGE_FLAGS = {"STUDIO_FOLDER_ORGS": "STUDIO_ORGS",
                     "STUDIO_MCP_PUBLISH_ORGS": "STUDIO_FOLDER_ORGS",
                     "STUDIO_DATA_HANDOVER_ORGS": "STUDIO_MCP_PUBLISH_ORGS",
                     "STUDIO_DATA_MIGRATE_ORGS": "STUDIO_DATA_HANDOVER_ORGS",
                     "FORGE_ENROLL_ORGS": "FORGE_ORGS"}

#: SRV-2a: the switches that a flag needs on in BOTH env files. They are no
#: per-org flags, so this tool cannot set them. With one off in the gateway,
#: nobody can make a code. With one off at the edge, each code is refused.
NEEDED_SWITCHES = {"FORGE_ENROLL_ORGS": ("AGENT_ACCESS_WRITES_ENABLED",
                                         "AGENT_BOX_TOKENS_ENABLED",
                                         "AGENT_OAUTH_LIMIT_ENABLED")}
#: The words that pydantic reads as true.
TRUE_WORDS = frozenset({"1", "on", "t", "true", "y", "yes"})


def check_paired(app: Path, key: str, closing: bool) -> None:
    """Refuse a flip that opens *key* while the edge env does not hold the
    value of the flag that *key* needs (:data:`PAIRED_EDGE_FLAGS`) that the
    root env holds, or while a switch of :data:`NEEDED_SWITCHES` is off in one of
    the two files. A flip that only closes *key* is fail-safe, so it goes on."""
    need = PAIRED_EDGE_FLAGS.get(key)
    if need is None or closing:
        return
    for rel in (ROOT_ENV, EDGE_ENV):
        path = app / rel
        off = [s for s in NEEDED_SWITCHES.get(key, ())
               if ((read_key(path, s) if path.is_file() else None) or "").lower() not in TRUE_WORDS]
        if off:
            raise Refused(f"{key} needs {', '.join(off)} on in {rel}. Set each one to true, "
                          "restart acb-gateway and acb-agent-edge, then flip again")
    root_value = read_key(app / ROOT_ENV, need) or ""
    edge = app / EDGE_ENV
    edge_value = (read_key(edge, need) if edge.is_file() else None) or ""
    if sorted(parse(need, root_value)) != sorted(parse(need, edge_value)):
        raise Refused(
            f"{key} shows the edge tools only with {need}, and {EDGE_ENV} holds "
            f"{need}={edge_value!r} while {ROOT_ENV} holds {need}={root_value!r}. "
            f"Run first: flag_flip.py {need} --set {root_value} --task <n>")


def _flip_locked(a: argparse.Namespace, key: str, app: Path, root: Path) -> int:
    files = target_files(app, key)
    check_paired(app, key, closing=a.off or a.remove is not None)
    edge = app / EDGE_ENV
    old_raw = current_value(app, key, files, allow_drift=a.set is not None)
    cur = parse(key, old_raw)
    operation = "off" if a.off else "set" if a.set is not None else "add" if a.add is not None else "remove"
    new = new_items(key, cur, operation, a.set if a.set is not None else a.add if a.add is not None else a.remove)
    new_raw = ",".join(new)
    check_star(app, key, new)
    if key in EMPTY_MEANS_ALL and not new and any(read_key(f, key) for f in files):
        raise Refused(f"{key}: empty means EVERY org for this flag, so this would turn it on everywhere")
    # Only a file whose bytes change is backed up and written. When no file
    # changes, the tool still makes the services run the file value (a hand
    # edit with no reload, or a value that only one file lacked).
    plan = {f: rewrite(f, key, new_raw) for f in files}
    changed = [f for f in files if plan[f] != f.read_bytes()]
    if not gateway_reloads():
        raise Refused("the gateway does not report flag_reload: true on /version")

    print(f"flag_flip: {key}: {old_raw!r} -> {new_raw!r}")
    print("flag_flip: files that change: " + (", ".join(str(f.relative_to(app)) for f in changed) or "none"))
    if a.dry_run:
        print("flag_flip: dry run. Nothing was written.")
        return 0

    try:
        cursor = journal_cursor()
    except RuntimeError as exc:
        raise Refused(str(exc)) from None
    t0 = time.time()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(t0))
    baks: dict[Path, Path] = {}
    try:
        for f in changed:
            baks[f] = backup(f, stamp, a.task)
    except OSError as exc:
        for bak in baks.values():
            bak.unlink(missing_ok=True)
        raise Refused(f"the backup failed ({exc})") from None
    failed = _write_all(changed, plan, key, new_raw, baks)
    if failed is not None:
        _record(app, t0, a, key, old_raw, new_raw, changed, failed)
        return 3

    edge_used = edge in files
    evidence: list[str] = []
    result = "proved"
    code = 0
    try:
        evidence.append("gateway: " + reload_gateway(key, cursor, expect_applied=root in changed))
        if edge_used:
            evidence.append(sync_edge(key, new_raw))
        asked = ask_reader(app, key, new)
        if asked:
            evidence.append(asked)
    except RuntimeError as exc:
        result, code = f"not proved: {exc}", 3

    _record(app, t0, a, key, old_raw, new_raw, changed, result)
    _print_report(evidence, baks, edge_used)
    if code:
        print(f"flag_flip: FLIP NOT PROVED: {result[len('not proved: '):]}. The files keep the new value.",
              file=sys.stderr)
        return code
    print(f"flag_flip: OK {key} is {new_raw!r} in the files and the services, proved at {stamp}.")
    a._flipped = True
    return 0


def _write_all(changed: list[Path], plan: dict[Path, bytes], key: str, new_raw: str,
               baks: dict[Path, Path]) -> str | None:
    """Write each changed file and read it back. On a failure put each file back. None is success."""
    try:
        for f in changed:
            write_in_place(f, plan[f])
            if read_key(f, key) != new_raw:  # read back as the gateway reads it
                raise RuntimeError(f"{f} does not read back {key}={new_raw!r}")
    except (OSError, RuntimeError) as exc:
        print(f"flag_flip: WRITE FAILED: {exc}. The tool puts each file back from its backup.", file=sys.stderr)
        restored = True
        for f, bak in baks.items():
            try:
                write_in_place(f, bak.read_bytes())
            except (OSError, RuntimeError):
                restored = False
                print(f"  restore by hand: cat {bak} > {f}", file=sys.stderr)
        return "write failed" + ("" if restored else ", not restored")
    return None


def _record(app: Path, t0: float, a: argparse.Namespace, key: str, old_raw: str, new_raw: str,
            files: list[Path], result: str) -> None:
    """Append one audit line, outside the checkout."""
    audit = "\t".join([
        dt.datetime.fromtimestamp(t0, dt.UTC).isoformat(timespec="seconds"), a.task, key, old_raw or "-",
        new_raw or "-", ",".join(str(f.relative_to(app)) for f in files), result.split(":")[0],
        a.owner_approved or "-",
    ])
    audit_log = Path(os.environ.get("FLAG_FLIP_AUDIT_LOG", str(app.parent / "acb-flag-flips.log")))
    try:
        with open(audit_log, "a", encoding="utf-8") as fh:
            fh.write(audit + "\n")
    except OSError as exc:
        print(f"flag_flip: WARNING: the audit line was not written ({exc}): {audit}", file=sys.stderr)


def _print_report(evidence: list[str], baks: dict[Path, Path], edge_changed: bool) -> None:
    for line in evidence:
        print(f"flag_flip: evidence: {line}")
    print("flag_flip: rollback:")
    for f, bak in baks.items():
        print(f"  cat {bak} > {f}")
    print(f"  sudo systemctl kill -s HUP --kill-whom=main {GATEWAY}" + (f" && sudo systemctl restart {EDGE}" if edge_changed else ""))


def _smoke_after(a: argparse.Namespace, app: Path) -> int:
    if not a.no_smoke and smoke_on(app):
        print("flag_flip: the chat-turn smoke runs (task 4061).")
        rc = run_smoke(app)
        if rc == SMOKE_BUSY:
            print("flag_flip: SMOKE NOT RUN: a deploy holds the lock. Run deploy/smoke_chat.sh --turn-only later.",
                  file=sys.stderr)
            return 4
        if rc == SMOKE_SKIPPED:
            print("flag_flip: SMOKE SKIPPED: no model turn ran, so chat answers are NOT checked after this flip. "
                  "The T0 or T1 line above gives the reason. Send one chat message by hand.",
                  file=sys.stderr)
            return 4
        if rc != 0:
            print("flag_flip: SMOKE FAILED after the flip. Read the smoke output, and roll back when the flip caused it.",
                  file=sys.stderr)
            return 4
        print("flag_flip: the smoke passed. One real model turn answered.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
