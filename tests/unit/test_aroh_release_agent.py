"""AROH-ZDT (task 6362): the ops agent of an Aroh VM, with no SSH.

``deploy/gcp/aroh-ops-agent.sh`` long-polls the instance metadata key
``aroh-release-request`` and runs ``release``, ``rollback`` and ``status`` as
root. These tests run the REAL agent in bash against a fake metadata server
and a fake ``remote_release.sh``. They fence:

1. the allow-list and the patterns of ``release_request.py``: a bad field, a
   stale request and an unknown command are refused and run nothing,
2. an id runs once: the same request again runs nothing,
3. the release runs the copy of ``remote_release.sh`` with the right args,
   and the state, the live sha and the AROH-* lines reach the guest
   attributes, with an AROH-OPS line for each command,
4. ⚠️ project viewers read the serial port and the guest attributes: no
   e-mail address, no token and no secret value reaches either one.
5. ``logs`` and ``sql`` (task 6365): only the allow-listed events and fields
   (``ops_logs.py``) and the fixed read-only templates (``ops_sql/``) reach
   serial port 2, through the same redact filter.

Nothing reaches Google, systemd or a VM.
"""

from __future__ import annotations

import json
import re
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
sys.path.insert(0, str(GCP))
# Write no deploy/gcp/__pycache__: other tests walk deploy/gcp and read each
# file as UTF-8, and a .pyc there fails them when they share a shard (PR 4639).
_bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
import ops_logs  # noqa: E402
import release_request  # noqa: E402

sys.dont_write_bytecode = _bytecode

SHA = "a" * 40
BAD_SHA = "f" * 40  # the fake remote_release.sh fails on this one
# Fake secrets, built at run time so that no literal reaches the secret scan.
FAKE_TOKEN = "mbt_" + "x" * 32
FAKE_SECRET = "s3cr3t" * 4
FAKE_MAIL = "person" + "@" + "example.com"

pytestmark = pytest.mark.skipif(
    not (shutil.which("bash") and shutil.which("curl") and shutil.which("sha256sum")),
    reason="needs bash, curl and sha256sum",
)


# ── release_request.py: the allow-list and the patterns ─────────────────────


def _req(**kw: object) -> str:
    base: dict[str, object] = {"id": "r1", "cmd": "release", "sha": SHA, "backup": "123", "at": 1000, "by": "dev.box"}
    base.update(kw)
    return json.dumps({k: v for k, v in base.items() if v is not None})


@pytest.mark.parametrize(
    ("raw", "first", "reason"),
    [
        (_req(), "ok", ""),
        (_req(cmd="rollback", sha="-", backup="-"), "ok", ""),
        (_req(cmd="status", sha="-", backup="-"), "ok", ""),
        (_req(cmd="reboot", sha="-", backup="-"), "bad", "unknown cmd"),
        (_req(cmd="sh -c id"), "bad", "unknown cmd"),
        (_req(sha="A" * 40), "bad", "sha is not 40 hex"),
        (_req(sha=SHA + ";id"), "bad", "sha is not 40 hex"),
        (_req(backup="1;rm"), "bad", "no backup id"),
        (_req(backup=None), "bad", "no backup id"),
        (_req(cmd="rollback"), "bad", "rollback takes sha - and backup -"),
        (_req(id="-rf"), "bad", "no valid id"),
        (_req(id="a/b"), "bad", "no valid id"),
        (_req(at="1000"), "bad", "no at"),
        (_req(at=True), "bad", "no at"),
        (_req(at=1000 - 901), "bad", "stale request"),
        ("not json", "bad", "not JSON"),
        ("[1]", "bad", "not an object"),
    ],
)
def test_request_check(raw: str, first: str, reason: str) -> None:
    out = release_request.check(raw, 900, 1000.0)
    assert out[0] == first, out
    if reason:
        assert out[1].startswith(reason), out


def test_by_never_holds_an_address() -> None:
    out = release_request.check(_req(by=FAKE_MAIL), 900, 1000.0)
    assert out[0] == "ok" and out[5] == "unknown"


# ── the agent, end to end, against a fake metadata server ───────────────────


class FakeMetadata:
    def __init__(self) -> None:
        self.cond = threading.Condition()
        self.request: str | None = None
        self.etag = 0
        self.guest: dict[str, str] = {}
        self.puts: list[str] = []

    def set_request(self, body: str) -> None:
        with self.cond:
            self.request = body
            self.etag += 1
            self.cond.notify_all()

    def wait_guest(self, key: str, want: str, timeout: float = 30.0) -> str:
        end = time.time() + timeout
        while time.time() < end:
            v = self.guest.get(key, "")
            if v.startswith(want):
                return v
            time.sleep(0.1)
        raise AssertionError(f"{key} never became {want!r}; it is {self.guest.get(key)!r}")


def _handler(md: FakeMetadata) -> type[BaseHTTPRequestHandler]:
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a: object) -> None:  # quiet
            pass

        def _ok_flavor(self) -> bool:
            if self.headers.get("Metadata-Flavor") != "Google":
                self.send_response(403)
                self.end_headers()
                return False
            return True

        def do_GET(self) -> None:  # noqa: N802
            if not self._ok_flavor():
                return
            u = urlparse(self.path)
            if u.path != "/computeMetadata/v1/instance/attributes/aroh-release-request":
                self.send_response(404)
                self.end_headers()
                return
            q = parse_qs(u.query)
            last = q.get("last_etag", ["NONE"])[0]
            with md.cond:
                if md.request is not None and last == f"e{md.etag}":
                    md.cond.wait(timeout=0.5)
                if md.request is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                body, tag = md.request.encode(), f"e{md.etag}"
            self.send_response(200)
            self.send_header("ETag", tag)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_PUT(self) -> None:  # noqa: N802
            if not self._ok_flavor():
                return
            n = int(self.headers.get("Content-Length", "0"))
            v = self.rfile.read(n).decode()
            key = self.path.split("/instance/guest-attributes/", 1)[1]
            md.guest[key] = v
            md.puts.append(f"{key}={v}")
            self.send_response(200)
            self.end_headers()

    return H


FAKE_REMOTE = f"""#!/usr/bin/env bash
echo "$1 $2 $3" >> "$AROH_TEST_CALLS"
echo "==> [aroh] build for $2"
echo "    admin {FAKE_MAIL} gets the invite"
echo "    header Authorization: Bearer {FAKE_TOKEN}"
echo "    the key {FAKE_TOKEN} in a log line"
echo "    CRM_ZOHO_CLIENT_SECRET={FAKE_SECRET}"
echo "AROH-ORG slug=default admins={FAKE_MAIL}"
[ "$2" = "{BAD_SHA}" ] && {{ echo "AROH-SWITCH from=- to=$2 state=refused seconds=0 flip_at=-"; echo "AROH-REMOTE cmd=$1 rc=1"; exit 1; }}
echo "AROH-SWITCH from=- to=$2 state=switched seconds=3 flip_at=1"
echo "AROH-LIVE sha=$2"
echo "AROH-REMOTE cmd=$1 rc=0"
"""

# The gateway journal (task 6365): allow-listed events with a number, an
# address, a token and free text, plus a line that is not on the list.
FAKE_JOURNAL = f"""#!/usr/bin/env bash
echo "$*" >> "$AROH_TEST_CALLS"
printf '%s\\n' \\
  $'\\e[2m2026-12-17T01:00:00Z\\e[0m [info     ] agent.stream_run_start agent=assistant actor={FAKE_MAIL} run_id=r1' \\
  "2026-12-17T01:00:01Z [info     ] agent.run_timing agent=assistant ms=4120 first_token_ms=900 model={FAKE_TOKEN}" \\
  "2026-12-17T01:00:02Z [info     ] chat.message text=hello {FAKE_MAIL} ms=7" \\
  '{{"event":"tool_result.size","timestamp":"2026-12-17T01:00:03Z","chars":2048,"tool":"gmail","user_id":42}}' \\
  "shell.feed provider answered provider=email_followups outcome=ok elapsed_ms=812"
"""
# The SQL helper (task 6365): one row with an address in a name.
FAKE_SQL = f"""#!/usr/bin/env bash
echo "sql $1" >> "$AROH_TEST_CALLS"
echo "started_at|ended_at|duration_ms|agent_name|model|prompt_tokens|completion_tokens|total_tokens|tool_count|status"
echo "2026-12-17T01:00:00Z|2026-12-17T01:00:04Z|4120|assistant|gpt-5|900|120|1020|3|ok"
echo "2026-12-17T01:01:00Z|2026-12-17T01:01:02Z|2010|{FAKE_MAIL}|gpt-5|10|20|30|0|ok"
"""

# restart (task 6366): a fake systemctl that logs its args. acb answers
# active; acb-agent-edge never comes up.
FAKE_AGENT_SYSTEMCTL = """#!/usr/bin/env bash
echo "systemctl $*" >> "$AROH_TEST_CALLS"
if [ "$1" = list-units ]; then
  [ -f "$AROH_TEST_BUSY" ] && echo "aroh-cand-gw.service loaded active running x"
  exit 0
fi
if [ "$1" = is-active ]; then
  [ "$2" = acb-agent-edge.service ] && { echo failed; exit 3; }
  echo active
fi
"""
# The health URLs answer 200; the edge never answers.
FAKE_CURL = """#!/usr/bin/env bash
case "$*" in *8091*) printf 000 ;; *) printf 200 ;; esac
"""
# flags (task 6366): an app .env with secrets, org ids and flags.
FAKE_ORG = "0" * 8 + "-1111-2222-3333-" + "4" * 12
FAKE_APP_ENV = f"""# app .env
POSTGRES_PASSWORD={FAKE_TOKEN}
CRM_ORGS={FAKE_ORG},{FAKE_ORG.replace("0", "9")}
TOOL_PACKS_ORGS=*
AGENT_QUESTIONS_ORGS=
DECIDE_FEATURE_MODES='{FAKE_ORG}:shadow'
AGENT_RUN_SWEEP_ENABLED=true
NATIVE_GEMINI_ENABLED=0
SMTP_FROM={FAKE_MAIL}
export DEMO_ENABLE=yes
lower_ORGS=x
"""
# The Console part (task 7073): two more env files with secrets in them.
FAKE_CONSOLE_ENV = f"""CUSTOMER_CONSOLE_OPERATOR_TOKEN={FAKE_TOKEN}
OPERATOR_BOOTSTRAP_EMAIL={FAKE_MAIL}
# CUSTOMER_CONSOLE_SPEND_GATE=1
OPERATOR_CLEAN_START=1
OPERATOR_CUSTOMER_SCOPE=report
"""
FAKE_OPERATOR_ENV = f"""OPERATOR_CONSOLE_STAFF_SECRET={FAKE_TOKEN}
OPERATOR_IDENTITY_ENABLED=yes
"""


@pytest.fixture()
def agent(tmp_path: Path):
    md = FakeMetadata()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _handler(md))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    lib = tmp_path / "lib"
    lib.mkdir()
    shutil.copy(GCP / "aroh-ops-agent.sh", lib / "ops-agent.sh")
    shutil.copy(GCP / "release_request.py", lib / "release_request.py")
    (lib / "remote_release.sh").write_text(FAKE_REMOTE, encoding="utf-8")
    shutil.copy(GCP / "ops_logs.py", lib / "ops_logs.py")
    shutil.copy(GCP / "ops_flags.py", lib / "ops_flags.py")
    shutil.copy(GCP / "ops_console_flags.py", lib / "ops_console_flags.py")
    (tmp_path / "systemctl").write_text(FAKE_AGENT_SYSTEMCTL, encoding="utf-8")
    (tmp_path / "systemctl").chmod(0o755)
    (tmp_path / "curl").write_text(FAKE_CURL, encoding="utf-8")
    (tmp_path / "curl").chmod(0o755)
    (tmp_path / "app.env").write_text(FAKE_APP_ENV, encoding="utf-8")
    (tmp_path / "console.env").write_text(FAKE_CONSOLE_ENV, encoding="utf-8")
    (tmp_path / "operator.env").write_text(FAKE_OPERATOR_ENV, encoding="utf-8")
    (lib / "ops_sql.sh").write_text(FAKE_SQL, encoding="utf-8")
    (tmp_path / "journalctl").write_text(FAKE_JOURNAL, encoding="utf-8")
    (tmp_path / "journalctl").chmod(0o755)
    (tmp_path / "releases" / SHA).mkdir(parents=True)
    (tmp_path / "app").symlink_to(tmp_path / "releases" / SHA)
    env = {
        **os.environ,
        "AROH_AGENT_MD": f"http://127.0.0.1:{srv.server_address[1]}/computeMetadata/v1",
        "AROH_AGENT_STATE": str(tmp_path / "state"),
        "AROH_AGENT_RUN": str(tmp_path / "run"),
        "AROH_AGENT_LIB": str(lib),
        "AROH_AGENT_SERIAL": str(tmp_path / "serial.log"),
        "AROH_AGENT_SERIAL2": str(tmp_path / "serial2.log"),
        "AROH_AGENT_JOURNALCTL": str(tmp_path / "journalctl"),
        "AROH_AGENT_LIVE_LINK": str(tmp_path / "app"),
        "AROH_AGENT_SYSTEMCTL": str(tmp_path / "systemctl"),
        "AROH_AGENT_APP_ENV": str(tmp_path / "app.env"),
        "AROH_AGENT_CONSOLE_ENV": str(tmp_path / "console.env"),
        "AROH_AGENT_OPERATOR_ENV": str(tmp_path / "operator.env"),
        "AROH_AGENT_RESTART_TRIES": "3",
        "AROH_AGENT_CURL": str(tmp_path / "curl"),
        "AROH_TEST_BUSY": str(tmp_path / "busy"),
        "AROH_TEST_CALLS": str(tmp_path / "calls"),
    }
    procs: list[subprocess.Popen[bytes]] = []

    def start() -> None:
        procs.append(
            subprocess.Popen(
                ["bash", str(lib / "ops-agent.sh")],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        )
        md.wait_guest("aroh-release/agent", "ready ")

    yield md, tmp_path, start
    for p in procs:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            p.wait(timeout=10)
    srv.shutdown()


def _send(md: FakeMetadata, rid: str, **kw: object) -> None:
    md.set_request(_req(id=rid, at=int(time.time()), **kw))


def _calls(tmp: Path) -> list[str]:
    p = tmp / "calls"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def test_agent_runs_a_release_once_and_reports_it(agent) -> None:
    md, tmp, start = agent
    _send(md, "rel-1")
    start()
    md.wait_guest("aroh-release/state", "rel-1 done 0")
    assert _calls(tmp) == [f"release {SHA} 123"]
    assert md.guest["aroh-release/live"] == SHA
    lines = md.guest["aroh-release/lines"]
    assert f"AROH-SWITCH from=- to={SHA} state=switched" in lines and "AROH-REMOTE cmd=release rc=0" in lines
    serial = (tmp / "serial.log").read_text(encoding="utf-8")
    assert f"aroh-release[rel-1]: AROH-LIVE sha={SHA}" in serial
    assert "AROH-OPS id=rel-1 cmd=release by=dev.box phase=start rc=-" in serial
    assert "AROH-OPS id=rel-1 cmd=release by=dev.box phase=done rc=0" in serial
    # The same id again (a new etag, the same request) runs nothing.
    md.set_request(md.request or "")
    time.sleep(2)
    assert _calls(tmp) == [f"release {SHA} 123"]
    # A failed release reports its rc.
    _send(md, "rel-2", sha=BAD_SHA)
    md.wait_guest("aroh-release/state", "rel-2 done 1")


@pytest.mark.parametrize(
    "kw",
    [
        {"sha": "A" * 40},
        {"cmd": "restart", "sha": "-", "backup": "-"},
        {"backup": "1;id"},
        {"at": 1},
    ],
)
def test_agent_refuses_a_bad_request_and_runs_nothing(agent, kw: dict[str, object]) -> None:
    md, tmp, start = agent
    md.set_request(_req(id="bad-1", **({"at": int(time.time())} | kw)))
    start()
    md.wait_guest("aroh-release/state", "bad-1 done 2")
    assert _calls(tmp) == []
    assert "AROH-OPS id=bad-1 cmd=refused" in (tmp / "serial.log").read_text(encoding="utf-8")


def test_agent_status_reports_the_box_and_runs_no_release(agent) -> None:
    md, tmp, start = agent
    # The request comes to an agent that found none, so it waits 15 s first. The
    # other tests send the request before the start, which skips that wait.
    start()
    _send(md, "st-1", cmd="status", sha="-", backup="-")
    md.wait_guest("aroh-release/state", "st-1 done 0")
    status = md.guest["aroh-ops/status"]
    assert f"live {SHA}" in status and "unit acb-gateway " in status and "disk / " in status
    assert _calls(tmp) == []


def test_nothing_secret_reaches_the_serial_port_or_a_guest_attribute(agent) -> None:
    """⚠️ Project viewers read both. The fake release prints an address, a token
    in a header and in text, and a secret value. None may come out."""
    md, tmp, start = agent
    _send(md, "sec-1")
    start()
    md.wait_guest("aroh-release/state", "sec-1 done 0")
    _send(md, "sec-2", cmd="status", sha="-", backup="-")
    md.wait_guest("aroh-release/state", "sec-2 done 0")
    out = (tmp / "serial.log").read_text(encoding="utf-8") + "\n".join(md.puts)
    assert "admin <email> gets the invite" in out  # the line came, redacted
    for leak in (FAKE_MAIL, FAKE_TOKEN, FAKE_SECRET, "@example"):
        assert leak not in out, leak
    assert "Bearer <redacted>" in out and "CRM_ZOHO_CLIENT_SECRET=<redacted>" in out


def test_agent_reads_no_env_file_and_prints_no_environment() -> None:
    text = "\n".join(
        line
        for line in (GCP / "aroh-ops-agent.sh").read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    )
    for bad in (".env", "environ", "printenv", "secrets ", "set -x", "declare -p"):
        assert bad not in text, bad
    # Every write to a guest attribute goes through redact.
    ga = text.split("ga() {", 1)[1].split("\n}", 1)[0]
    assert "redact" in ga


# ── the busy check of the REAL remote_release.sh ────────────────────────────

FAKE_SYSTEMCTL = """#!/usr/bin/env bash
# list-units ... PATTERN: print each unit of $AROH_TEST_UNITS that matches.
[ "$1" = list-units ] || exit 0
pat="${@: -1}"
for u in $AROH_TEST_UNITS; do [[ "$u" == $pat ]] && echo "$u loaded active running x"; done
exit 0
"""


@pytest.mark.parametrize(
    ("units", "busy"),
    [
        ("aroh-ops-agent.service caddy.service", False),
        ("aroh-release-agent.service", False),
        ("aroh-release-1797446050.service aroh-ops-agent.service", True),
    ],
)
def test_the_busy_check_sees_only_a_release_unit(tmp_path: Path, units: str, busy: bool) -> None:
    """Review of PR 4638, BLOCKER: the glob aroh-release-* matched the agent's
    own unit, which is always active, so every release stopped with rc 3."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "systemctl").write_text(FAKE_SYSTEMCTL, encoding="utf-8")
    (bindir / "systemctl").chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}:{os.environ['PATH']}", "AROH_TEST_UNITS": units}
    r = subprocess.run(
        ["bash", str(GCP / "remote_release.sh"), "nothing", "-", "-"],
        env=env, capture_output=True, text=True, timeout=30,
    )
    said_busy = "a release runs on this VM" in r.stderr
    assert said_busy is busy, (r.returncode, r.stderr[-300:])
    if busy:
        assert r.returncode == 3
    else:
        assert r.returncode != 3


# ── logs and sql (task 6365) ────────────────────────────────────────────────


def _ops(**kw: object) -> str:
    return _req(sha="-", backup="-", **kw)


@pytest.mark.parametrize(
    ("raw", "answer"),
    [
        (_ops(cmd="logs", since="6h", unit="acb-gateway"), ["ok", "r1", "logs", "21600", "acb-gateway", "dev.box"]),
        (_ops(cmd="logs", since="7d", unit="caddy"), ["ok", "r1", "logs", "604800", "caddy", "dev.box"]),
        (_ops(cmd="logs", since="8d", unit="acb-gateway"), ["bad", "since is more than 7 days", "r1"]),
        (_ops(cmd="logs", since="6h;id", unit="acb-gateway"), ["bad", "since is not like 30m, 6h or 2d", "r1"]),
        (_ops(cmd="logs", since="6h", unit="sshd"), ["bad", "unit is not on the list", "r1"]),
        (_ops(cmd="logs", since="6h", unit="acb-gateway;id"), ["bad", "unit is not on the list", "r1"]),
        (_ops(cmd="sql", template="agent_run_timings"), ["ok", "r1", "sql", "agent_run_timings", "-", "dev.box"]),
        (_ops(cmd="sql", template="agent_run_summary"), ["ok", "r1", "sql", "agent_run_summary", "-", "dev.box"]),
        (_ops(cmd="sql", template="../../etc/shadow"), ["bad", "template is not on the list", "r1"]),
        (_ops(cmd="sql", template="SELECT 1"), ["bad", "template is not on the list", "r1"]),
        (_req(cmd="sql", template="agent_run_timings"), ["bad", "sql takes sha - and backup -", "r1"]),
        # Task 6366: restart takes a live acb-* unit only; flags takes nothing.
        (_ops(cmd="restart", unit="acb-gateway"), ["ok", "r1", "restart", "acb-gateway", "-", "dev.box"]),
        (_ops(cmd="restart", unit="acb"), ["bad", "unit is not on the restart list", "r1"]),
        (_ops(cmd="restart", unit="caddy"), ["bad", "unit is not on the restart list", "r1"]),
        (_ops(cmd="restart", unit="aroh-ops-agent"), ["bad", "unit is not on the restart list", "r1"]),
        (_ops(cmd="restart", unit="acb-gateway;reboot"), ["bad", "unit is not on the restart list", "r1"]),
        (_ops(cmd="restart"), ["bad", "unit is not on the restart list", "r1"]),
        (_ops(cmd="flags"), ["ok", "r1", "flags", "-", "-", "dev.box"]),
        (_req(cmd="flags"), ["bad", "flags takes sha - and backup -", "r1"]),
    ],
)
def test_ops_request_check(raw: str, answer: list[str]) -> None:
    assert release_request.check(raw, 900, 1000) == answer


TENANT_WHERE = "u.organization_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
# Task 6400: the only places where a router_* template may name run_id.
RUN_ID_CLAUSES = (
    "case when u.run_id is null then 0 else dense_rank() over (order by u.run_id) end as run",
    "case when u.run_id is null then 0\n                    else row_number() over (partition by u.run_id order by u.created_at) end as step",
    "count(distinct u.run_id) as runs",
)


def test_each_sql_template_is_a_file_and_is_read_only() -> None:
    files = {p.stem for p in (GCP / "ops_sql").glob("*.sql")}
    assert files == release_request.SQL_TEMPLATES
    boot = (GCP / "bootstrap.sh").read_text(encoding="utf-8")
    for name in files:
        assert f"ops_sql/{name}.sql:ops_sql/{name}.sql" in boot, name
        sql = "\n".join(
            line for line in (GCP / "ops_sql" / f"{name}.sql").read_text(encoding="utf-8").splitlines()
            if not line.startswith("--")
        )
        # One SELECT, with the org ordinal and no transaction of its own:
        # ops_sql.sh wraps it (BEGIN READ ONLY, one tenant at a time).
        assert sql.lstrip().startswith("SELECT :org AS org,"), name
        assert sql.count(";") == 1 and sql.rstrip().endswith(";"), name
        upper = sql.upper()
        # No psql meta-command at all (\\g, \\gexec, \\o |cmd, \\set...): a
        # plain substring ban, never a word match.
        assert "\\" not in sql, (name, "backslash")
        # Statement words as whole words, so a column such as updated_at is not
        # an UPDATE (task 6395). A bare END stays legal: CASE needs it, and a
        # second statement needs a second ; or a \\g, which fail above.
        for bad in ("INSERT", "UPDATE", "DELETE", "ALTER", "DROP", "CREATE", "GRANT", "COPY", "TRUNCATE",
                    "BEGIN", "COMMIT", "ROLLBACK", "ABORT", "SAVEPOINT", "SET", "RESET", "SET_CONFIG"):
            assert not re.search(rf"(?<![A-Z_]){bad}(?![A-Z_])", upper), (name, bad)
        # Postgres folds an unquoted name to lower case, so every name check
        # reads the lower-case text, and a U& escaped name is refused (task 6395).
        low = sql.lower()
        assert "u&" not in low.replace(" ", ""), (name, "U&")
        # No person and no SQL from a string, in every template (task 6395).
        # ADVISORY (R7): a deny-list cannot name every table or function that
        # holds a person. The control for that is review of each new template.
        # The read-only part above (one statement, no backslash, no
        # transaction word) is the fence.
        for word in ("email", "display_name", "name", "phone", "avatar"):
            assert not re.search(rf"(?<![a-z_]){word}(?![a-z_])", low), (name, word)
        for fn in ("xml", "ts_stat", "dblink", "lo_", "pg_read", "||"):
            assert fn not in low, (name, fn)
        # No content and no person: these columns hold text or an id.
        # Task 6400: a router_* template groups the calls of one run, so it may
        # name run_id only in these exact clauses. Each one gives a number
        # (an ordinal, a step or a count), never the id itself.
        rest = low.replace(TENANT_WHERE, "")
        if name.startswith("router_"):
            for clause in RUN_ID_CLAUSES:
                rest = rest.replace(clause, "")
        for col in ("error_message", "error_traceback", "trace", "tool_summary", "user_id", "thread_id",
                    "run_id", "organization_id", "user_email", "request_id", "client_ref"):
            assert col not in rest, (name, col)
        # A tenant's own name shows only when it is one plain word.
        if "agent_name" in sql:
            assert "THEN agent_name ELSE '(other)'" in sql, name
        # Task 6395: a member read prints counts only, and binds its rows to the
        # bound tenant by this one clause (app_user may carry no RLS).
        if "app_user" in low:
            assert TENANT_WHERE in sql, name
            assert "user_identity" not in low, name
            # No id column in any spelling, and nothing can widen the tenant
            # WHERE (an OR would let every org's rows through).
            assert not re.search(r"(?<![A-Za-z_])\"?id\"?(?![A-Za-z_])", low.replace(TENANT_WHERE, "")), name
            assert not re.search(r"(?<![A-Z_])OR(?![A-Z_])", upper), name


def test_the_sql_script_binds_each_org_in_one_read_only_transaction() -> None:
    """Review of PR 4639, BLOCKER: agent_run is FORCE RLS and the login has no
    BYPASSRLS, so a read with no tenant bound sees 0 rows on Aroh."""
    o1, o2 = "1" * 8 + "-1111-1111-1111-" + "1" * 12, "2" * 8 + "-2222-2222-2222-" + "2" * 12
    r = subprocess.run(
        ["bash", str(GCP / "ops_sql.sh"), "--print", "agent_run_timings"],
        input=f"{o1}\nnot-an-id'; DROP TABLE x; --\n{o2}\n", capture_output=True, text=True, timeout=30,
        env={**os.environ, "AROH_AGENT_LIB": str(GCP)},
    )
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0] == "BEGIN READ ONLY;" and "ROLLBACK;" in lines and lines[-1] == "-- organizations=2"
    binds = [ln for ln in lines if "set_config" in ln]
    assert binds == [f"SELECT set_config('app.tenant_id', '{o}', true) \\g /dev/null" for o in (o1, o2)]
    assert "DROP" not in r.stdout
    assert lines.index("\\set org 1") < lines.index("\\set org 2")
    # The header line comes once: tuples only from the second org on.
    assert lines.index("\\pset tuples_only on") < lines.index("\\set org 2")
    for bad in (["--print", "../x"], ["--print", "nope"]):
        assert subprocess.run(["bash", str(GCP / "ops_sql.sh"), *bad], capture_output=True, text=True,
                              timeout=30, env={**os.environ, "AROH_AGENT_LIB": str(GCP)}).returncode == 2


def test_the_sql_helper_gives_psql_only_the_pg_names() -> None:
    text = (GCP / "ops_sql.sh").read_text(encoding="utf-8")
    assert "default_transaction_read_only=on" in text and "sudo -u acb" in text
    names = text.split("export_names", 1)[1].split("||", 1)[0]
    for bad in ("DATABASE_URL", "TOKEN", "SECRET", "KEY"):
        assert bad not in names, bad


@pytest.mark.parametrize(
    ("line", "kept"),
    [
        ("2026-12-17T01:00:01Z [info     ] agent.run_timing agent=a ms=812 tools=3",
         "2026-12-17T01:00:01Z agent.run_timing agent=a ms=812 tools=3"),
        ("\x1b[2m2026-12-17T01:00:01Z\x1b[0m [\x1b[32minfo     \x1b[0m] \x1b[1mmcp.attached\x1b[0m servers=3",
         "2026-12-17T01:00:01Z mcp.attached servers=3"),
        ("2026-12-17T01:00:01Z [info     ] mcp.schema_budget servers={'gmail': 812, 'a b': 1} total=813",
         "2026-12-17T01:00:01Z mcp.schema_budget servers_n=2 servers_sum=813 total=813"),
        # Task 6366: a name a tenant chose never leaves, only the count.
        ("2026-12-17T01:00:01Z [info     ] mcp.attached servers=['jo-console-v2', 'gmail'] "
         "always_confirm=['send_mail'] read_only_key=[]",
         "2026-12-17T01:00:01Z mcp.attached servers_n=2 always_confirm_n=1 read_only_key_n=0"),
        ("2026-12-17T01:00:01Z [info     ] mcp.attached servers=jo-console-v2,gmail",
         "2026-12-17T01:00:01Z mcp.attached servers_n=2"),
        ('{"event":"mcp.schema_budget","timestamp":"2026-12-17T01:00:01Z","servers":{"jo-console":480},"total":480}',
         "2026-12-17T01:00:01Z mcp.schema_budget servers_n=1 servers_sum=480 total=480"),
        ("2026-12-17T01:00:01Z [info     ] executor.setup_steps_ms steps={'jo-step': 5, 'b': 7}",
         "2026-12-17T01:00:01Z executor.setup_steps_ms steps=n:2,sum:12"),
        ('{"event":"decide.decided","timestamp":"2026-12-17T01:00:01Z","ms":12,"org_id":5,"reason":"x y"}',
         "2026-12-17T01:00:01Z decide.decided ms=12"),
        ("2026-12-17T01:00:01Z [info     ] chat.message ms=5", None),
        ("2026-12-17T01:00:01Z [info     ] agent.stream_run_start actor=jo@x.com user_id=7 run_id=9", None),
        ("not a log line", None),
        ('{"event":{"a":1},"ms":3}', None),
        # The two forms seen on aroh-app-test (task 6365): ANSI console, and a time with a space.
        ("\x1b[2m2026-12-16T19:22:18.882949Z\x1b[0m [\x1b[32m\x1b[1minfo     \x1b[0m] "
         "\x1b[1magent.run_timing              \x1b[0m \x1b[36mtotal_ms\x1b[0m=\x1b[35m4120\x1b[0m "
         "\x1b[36mactor\x1b[0m=\x1b[35mjo@x.com\x1b[0m",
         "2026-12-16T19:22:18.882949Z agent.run_timing total_ms=4120"),
        ("2026-12-16 19:22:17 [info     ] ai_route.chosen tier=2 kind=chat request=r-1 user_id=9",
         "2026-12-16T19:22:17 ai_route.chosen tier=2 kind=chat request=r-1"),
        ("2026-12-17T01:00:01Z [info     ] mcp.attached servers=[1,{2:3}] n=1",
         "2026-12-17T01:00:01Z mcp.attached servers_n=2 n=1"),
        # Task 6395: why a run failed. The code and the class leave, the ids go.
        ("2026-12-17T14:57:31Z [warning  ] run_error code=permission ref=ab12cd34 "
         "run_id=r-9 error_type=PermissionDeniedError where=stream user_id=4",
         "2026-12-17T14:57:31Z run_error code=permission ref=ab12cd34 "
         "error_type=PermissionDeniedError where=stream"),
        # Task 6818: the reference leaves in its one form, on three events only.
        ('{"event":"acb_llm.router_refused","timestamp":"2026-12-17T14:57:31Z","router_status":403,'
         '"router_detail":"this member holds no aroh seat","ref":"01234567"}',
         "2026-12-17T14:57:31Z acb_llm.router_refused router_status=403 refusal=app_unseated ref=01234567"),
        ("\x1b[2m2026-12-17T14:57:31Z\x1b[0m [\x1b[32m\x1b[1minfo     \x1b[0m] "
         "\x1b[1mv1.router_stream_refused      \x1b[0m \x1b[36mref\x1b[0m=\x1b[35m12345678\x1b[0m "
         "\x1b[36mstatus\x1b[0m=\x1b[35m403\x1b[0m",
         "2026-12-17T14:57:31Z v1.router_stream_refused ref=12345678 status=403"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=jo@example.com",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=6f1c2b9e-4d1a-4c55-9f0e-1a2b3c4d5e6f",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=ab12cd345",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=AB12CD34",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref='ab12cd34 jo'",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=\"'ab12cd34'\"",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        # A phone number is a number, and it is no reference.
        ("2026-12-17T14:57:31Z [warning  ] run_error code=no_seat ref=9876543210",
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ('{"event":"run_error","timestamp":"2026-12-17T14:57:31Z","code":"no_seat","ref":9876543210}',
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ('{"event":"run_error","timestamp":"2026-12-17T14:57:31Z","code":"no_seat","ref":"ab12cd34\\n"}',
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ('{"event":"run_error","timestamp":"2026-12-17T14:57:31Z","code":"no_seat","ref":["ab12cd34"]}',
         "2026-12-17T14:57:31Z run_error code=no_seat"),
        ("2026-12-17T14:57:31Z [info     ] v1.router_served ref=ab12cd34 status=403",
         "2026-12-17T14:57:31Z v1.router_served status=403"),
        # The free text of a Router refusal becomes one fixed slug.
        ("2026-12-17T14:57:31Z [warning  ] acb_llm.router_refused router_tier=chat "
         "router_status=403 router_detail='this member holds no aroh seat; take one first' stream=True",
         "2026-12-17T14:57:31Z acb_llm.router_refused refusal=app_unseated router_tier=chat router_status=403"),
        ('{"event":"acb_llm.router_refused","timestamp":"2026-12-17T14:57:31Z","router_status":403,'
         '"router_detail":"organization is suspended","router_tier":"chat"}',
         "2026-12-17T14:57:31Z acb_llm.router_refused router_status=403 refusal=org_suspended router_tier=chat"),
        ("2026-12-17T14:57:31Z [warning  ] acb_llm.router_refused router_status=403 "
         "router_detail=\"{'reason': 'run_ceiling_exceeded', 'run_id': 'r-9'}\"",
         "2026-12-17T14:57:31Z acb_llm.router_refused refusal=run_ceiling_exceeded router_status=403"),
        ("2026-12-17T14:57:31Z [warning  ] acb_llm.router_refused router_status=403 "
         "router_detail='Mail jo@x.com about invoice 42' refusal=jo",
         "2026-12-17T14:57:31Z acb_llm.router_refused refusal=other router_status=403"),
        ("2026-12-17T14:57:31Z [info     ] v1.router_stream_refused status=403 elapsed_ms=41",
         "2026-12-17T14:57:31Z v1.router_stream_refused status=403 elapsed_ms=41"),
        ("2026-12-17T14:57:31Z [error    ] v1.router_unavailable error='boom jo@x.com' stream=True elapsed_ms=9",
         "2026-12-17T14:57:31Z v1.router_unavailable elapsed_ms=9"),
        # Task 6395 review: a k=v inside quoted free text never becomes a field.
        ("2026-12-17T14:57:31Z [warning  ] v1.router_unavailable          elapsed_ms=3 "
         "error='console said: model=gpt-ishaan n=5'",
         "2026-12-17T14:57:31Z v1.router_unavailable elapsed_ms=3"),
        ("2026-12-17T14:57:31Z [warning  ] acb_llm.router_refused         "
         "router_detail='tier \"x\" can\\'t serve model=jo_smith where=ishaan' router_status=400 router_tier=fast",
         "2026-12-17T14:57:31Z acb_llm.router_refused refusal=other router_status=400 router_tier=fast"),
        ("2026-12-17T14:57:31Z [info     ] agent.run_timing agent=orchestrator note='a b model=x' total_ms=12",
         "2026-12-17T14:57:31Z agent.run_timing agent=orchestrator total_ms=12"),
        ("2026-12-17T14:57:31Z [warning  ] v1.router_unavailable          elapsed_ms=3 "
         "error=\"bad input code=['jo_smith'] tools=[1,2,3] n={'jo': 7}\"",
         "2026-12-17T14:57:31Z v1.router_unavailable elapsed_ms=3"),
        ("2026-12-17T01:00:01Z [info     ] mcp.attached n=1 servers=[\"a] code=['jo'] b\"]",
         "2026-12-17T01:00:01Z mcp.attached n=1"),
        # A quote that does not close ends the line.
        ("2026-12-17T14:57:31Z [info     ] agent.run_timing total_ms=12 note='a b model=jo where=x",
         "2026-12-17T14:57:31Z agent.run_timing total_ms=12"),
        # Task 6367: the limits of one chat answer. The chain and target go.
        ("2026-12-17T19:00:00Z [info     ] chat.handoff_refused target=orchestrator "
         "chain='orchestrator → email-assistant' depth=1 reason=cycle",
         "2026-12-17T19:00:00Z chat.handoff_refused depth=1"),
        ("2026-12-17T19:00:00Z [info     ] chat.step_limit_reached agent=email-assistant count=20 limit=20",
         "2026-12-17T19:00:00Z chat.step_limit_reached agent=email-assistant count=20 limit=20"),
        ("2026-12-17T19:00:00Z [info     ] chat.spend_limit_reached agent=orchestrator usd=0.5123 limit=0.5",
         "2026-12-17T19:00:00Z chat.spend_limit_reached agent=orchestrator usd=0.5123 limit=0.5"),
        ("2026-12-17T19:00:00Z [info     ] chat.spend_unpriced agent=orchestrator",
         "2026-12-17T19:00:00Z chat.spend_unpriced agent=orchestrator"),
        # Task 6395: a bare Console warning name leaves only from the fixed list.
        ("deployment_key.app_unseated", "- console.warning name=deployment_key.app_unseated"),
        ("deployment_key.no_organization", "- console.warning name=deployment_key.no_organization"),
        ("router.run_ceiling_tripped", "- console.warning name=router.run_ceiling_tripped"),
        ("jo.smith", None),
        ("deployment_key.app_unseated jo@x.com", None),
        # Task 6395: the status of a Router door call. No address, no id.
        ('INFO:     127.0.0.1:5012 - "POST /v1/chat/completions HTTP/1.1" 403 Forbidden',
         "- http.status method=POST path=/v1/chat/completions status=403"),
        ('INFO:     10.0.0.4:5012 - "GET /v1/orgs/1f2e/seats HTTP/1.1" 200 OK', None),
        ('INFO:     10.0.0.4:5012 - "GET /admin/x HTTP/1.1" 403 Forbidden', None),
        ('INFO:     10.0.0.4:5012 - "GET /v1/users/alice HTTP/1.1" 403 Forbidden', None),
        ('INFO:     10.0.0.4:5012 - "POST /v1/decide?who=jo@x.com HTTP/1.1" 403 Forbidden', None),
        # Task 6395: the member and seat admin doors, fixed paths only.
        ('INFO:     127.0.0.1:5012 - "POST /registry/members HTTP/1.1" 403 Forbidden',
         "- http.status method=POST path=/registry/members status=403"),
        ('INFO:     127.0.0.1:5012 - "POST /registry/members/remove HTTP/1.1" 200 OK',
         "- http.status method=POST path=/registry/members/remove status=200"),
        ('INFO:     127.0.0.1:5012 - "POST /registry/seats HTTP/1.1" 409 Conflict',
         "- http.status method=POST path=/registry/seats status=409"),
        ('INFO:     127.0.0.1:5012 - "POST /registry/members/jo@x.com HTTP/1.1" 403 Forbidden', None),
        ('INFO:     127.0.0.1:5012 - "GET /registry/members HTTP/1.1" 200 OK', None),
        # Task 6395: the gateway's member mirror onto the Console keeps only the status.
        ("2026-12-17T12:35:02Z [warning  ] member_invite_console_refused  email=jo@x.com status=403 "
         "body=\"{'detail': 'the acting member is not an admin on this deployment'}\"",
         "2026-12-17T12:35:02Z member_invite_console_refused refusal=actor_not_on_deployment status=403"),
        ("2026-12-17T12:35:02Z [warning  ] member_invite_console_unavailable email=jo@x.com error='unwired'",
         "2026-12-17T12:35:02Z member_invite_console_unavailable error_kind=unwired"),
        # Task 6395: the Console's refusal leaves as a fixed slug, never as text.
        ("2026-12-17T12:37:51Z [warning  ] member_invite_console_refused  email=jo@x.com status=403 "
         "body=\"{'detail': 'the acting member is not an active admin of this organization'}\"",
         "2026-12-17T12:37:51Z member_invite_console_refused refusal=actor_not_active status=403"),
        ("2026-12-17T12:37:51Z [warning  ] member_invite_console_refused  email=jo@x.com status=403 "
         "body=\"{'detail': 'the acting member is not an admin on this deployment'}\"",
         "2026-12-17T12:37:51Z member_invite_console_refused refusal=actor_not_on_deployment status=403"),
        ("2026-12-17T12:37:51Z [warning  ] member_remove_console_refused  email=jo@x.com status=403 "
         "body=\"{'detail': 'jo@x.com may not leave'}\"",
         "2026-12-17T12:37:51Z member_remove_console_refused refusal=other status=403"),
        ('{"event":"member_invite_console_refused","timestamp":"2026-12-17T12:37:51Z","status":403,'
         '"email":"jo@x.com","body":"{\'detail\': \'organization is suspended; membership is locked\'}"}',
         "2026-12-17T12:37:51Z member_invite_console_refused status=403 refusal=org_suspended"),
        # Task 6395 review: the real structlog ConsoleRenderer line, which escapes
        # the quotes of a detail that holds an apostrophe.
        ("2026-12-17T12:37:51Z [warning  ] member_invite_console_refused  body='{\\'detail\\': "
         "\"deployment key lacks the \\'member_admin\\' capability\"}' email=jo@x.com status=403",
         "2026-12-17T12:37:51Z member_invite_console_refused refusal=key_capability status=403"),
        # Task 6408: a gateway Router error leaves as a fixed slug, or not at all.
        ("2026-12-18T04:22:38Z [error    ] v1.router_unavailable          "
         "error='this box presents a deployment key, and the acting member is not proven; "
         "an unsigned member cannot choose the organization' elapsed_ms=0",
         "2026-12-18T04:22:38Z v1.router_unavailable error_kind=member_unproven elapsed_ms=0"),
        ("2026-12-18T04:22:38Z [error    ] v1.router_unavailable          "
         "error='this box presents a deployment key, which needs the acting member to resolve "
         "a tenant, and none was supplied' elapsed_ms=0",
         "2026-12-18T04:22:38Z v1.router_unavailable error_kind=member_missing elapsed_ms=0"),
        ("2026-12-18T04:22:38Z [error    ] v1.router_unavailable          error='HTTP 503' elapsed_ms=4",
         "2026-12-18T04:22:38Z v1.router_unavailable error_kind=http_503 elapsed_ms=4"),
        ("2026-12-18T04:22:38Z [error    ] v1.router_unavailable          "
         "error='connect to jo@x.com failed' error_kind=jo elapsed_ms=0",
         "2026-12-18T04:22:38Z v1.router_unavailable elapsed_ms=0"),
        # A free `reason` key in a Console body never leaves as a slug.
        ("2026-12-17T12:37:51Z [warning  ] member_invite_console_refused  email=jo@x.com status=403 "
         "body=\"{'detail': [{'reason': 'annlee'}]}\"",
         "2026-12-17T12:37:51Z member_invite_console_refused refusal=other status=403"),
        # Task 6420: the run line of a My Day feed provider. The journal holds
        # the stdlib message alone. The id, the outcome and the time leave.
        ("shell.feed provider answered provider=email_followups outcome=ok elapsed_ms=812",
         "- shell.feed run=answered provider=email_followups outcome=ok elapsed_ms=812"),
        ("shell.feed provider answered provider=email_followups outcome=absent elapsed_ms=4",
         "- shell.feed run=answered provider=email_followups outcome=absent elapsed_ms=4"),
        ("shell.feed provider timed out provider=email_followups elapsed_ms=760",
         "- shell.feed run=timed_out provider=email_followups elapsed_ms=760"),
        ("shell.feed provider passed the ceiling provider=email_followups started=yes elapsed_ms=2300",
         "- shell.feed run=passed_ceiling provider=email_followups started=yes elapsed_ms=2300"),
        # The class name of the error leaves as error_type. Other text goes.
        ("shell.feed provider failed provider=email_followups error=OperationalError elapsed_ms=40",
         "- shell.feed run=failed provider=email_followups error_type=OperationalError elapsed_ms=40"),
        ("shell.feed provider failed provider=email_followups error=boom elapsed_ms=40",
         "- shell.feed run=failed provider=email_followups elapsed_ms=40"),
        ("shell.feed provider failed provider=email_followups error=org_7f3a elapsed_ms=40",
         "- shell.feed run=failed provider=email_followups elapsed_ms=40"),
        ("shell.feed provider failed provider=email_followups error=jo@x.com elapsed_ms=40", None),
        ("shell.feed provider failed provider=email_followups "
         "error=6f1c2b9e-4d1a-4c55-9f0e-1a2b3c4d5e6f elapsed_ms=40", None),
        # A field that is not listed goes, and a value of another form goes.
        ("shell.feed provider answered provider=email_followups user_id=7 model=gemini elapsed_ms=3",
         "- shell.feed run=answered provider=email_followups elapsed_ms=3"),
        ("shell.feed provider answered provider=email_followups outcome=jo elapsed_ms=x3",
         "- shell.feed run=answered provider=email_followups"),
        # A provider that is not a gated source makes the whole line go: a
        # made-up id, and the ungated calendar line of each poll.
        ("shell.feed provider answered provider=jo_smith outcome=ok elapsed_ms=3", None),
        ("shell.feed provider answered provider=calendar outcome=ok elapsed_ms=3", None),
        ("shell.feed provider answered outcome=ok elapsed_ms=3", None),
        # Free text, an address or another event: the whole line goes.
        ("shell.feed provider answered provider=jo@x.com elapsed_ms=3", None),
        ("shell.feed provider answered provider=email_followups note='a b' elapsed_ms=3", None),
        ("shell.feed provider said hello to jo@x.com elapsed_ms=3", None),
        ("shell.feed mailbox failed provider=email_followups error=OperationalError", None),
        ("shell.needs provider answered provider=email outcome=ok elapsed_ms=3", None),
    ],
)
def test_the_log_filter_keeps_only_listed_events_and_fields(line: str, kept: str | None) -> None:
    out = ops_logs.parse(line)
    if kept is None:
        assert out is None or out.split()[2:] == [], out
    else:
        assert out == kept


def test_agent_logs_sends_only_listed_numbers_to_port_2(agent) -> None:
    md, tmp, start = agent
    md.set_request(_ops(id="lg-1", cmd="logs", since="2h", unit="acb-gateway", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "lg-1 done 0")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "aroh-ops[lg-1]: 2026-12-17T01:00:01Z agent.run_timing agent=assistant ms=4120 first_token_ms=900" in port2
    assert "aroh-ops[lg-1]: 2026-12-17T01:00:03Z tool_result.size chars=2048" in port2
    # Task 6420: the stdlib run line of a My Day feed provider leaves too.
    assert ("aroh-ops[lg-1]: - shell.feed run=answered provider=email_followups "
            "outcome=ok elapsed_ms=812") in port2
    assert "aroh-ops[lg-1]: AROH-LOGS-SUMMARY read=5 kept=4 printed=4" in port2
    assert "aroh-ops[lg-1]: AROH-OPS-END rc=0" in port2
    assert "chat.message" not in port2 and "hello" not in port2
    calls = _calls(tmp)
    assert calls and calls[0].startswith("-u acb-gateway.service --since @")
    assert md.guest["aroh-ops/result"] == "lg-1 lines=5 rc=0"
    serial = (tmp / "serial.log").read_text(encoding="utf-8")
    assert "AROH-OPS id=lg-1 cmd=logs by=dev.box phase=done rc=0" in serial
    assert "agent.run_timing" not in serial  # the rows go to port 2 only


def test_agent_sql_sends_the_rows_to_port_2(agent) -> None:
    md, tmp, start = agent
    md.set_request(_ops(id="sq-1", cmd="sql", template="agent_run_timings", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "sq-1 done 0")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "aroh-ops[sq-1]: 2026-12-17T01:00:00Z|2026-12-17T01:00:04Z|4120|assistant|gpt-5|900|120|1020|3|ok" in port2
    assert "aroh-ops[sq-1]: 2026-12-17T01:01:00Z|2026-12-17T01:01:02Z|2010|<email>|gpt-5" in port2
    assert "aroh-ops[sq-1]: AROH-OPS-END rc=0" in port2
    assert _calls(tmp) == ["sql agent_run_timings"]


def test_nothing_secret_reaches_port_2(agent) -> None:
    """⚠️ Project viewers read serial port 2 too."""
    md, tmp, start = agent
    md.set_request(_ops(id="lk-1", cmd="logs", since="1h", unit="acb-gateway", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "lk-1 done 0")
    md.set_request(_ops(id="lk-2", cmd="sql", template="agent_run_summary", at=int(time.time())))
    md.wait_guest("aroh-release/state", "lk-2 done 0")
    out = "\n".join(
        (tmp / f).read_text(encoding="utf-8") for f in ("serial.log", "serial2.log")
    ) + "\n".join(md.puts)
    for leak in (FAKE_MAIL, FAKE_TOKEN, "@example", "hello"):
        assert leak not in out, leak


@pytest.mark.parametrize(
    ("line", "out"),
    [
        ("first_token_ms=900 tokens=3 total_tokens=1020", "first_token_ms=900 tokens=3 total_tokens=1020"),
        ("token=123456 ACCESS_TOKEN=999 PASSWORD=1234", "token=<redacted> ACCESS_TOKEN=<redacted> PASSWORD=<redacted>"),
        ("tokens=12ab api_token=abc", "tokens=<redacted> api_token=<redacted>"),
        ("x\x1f=y SECRET=a", "x=y SECRET=<redacted>"),
        ("bot_tokens=123456789:AAHsecretvalue", "bot_tokens=<redacted>"),
        ("refresh_tokens=1.2.abcSECRET", "refresh_tokens=<redacted>"),
        ("tokens=1 total_tokens=2 first_token_ms=900", "tokens=1 total_tokens=2 first_token_ms=900"),
        # Task 6366: the count guard no longer stops at a pipe.
        ("api_tokens=12|AbCdSecret", "api_tokens=<redacted>"),
    ],
)
def test_redact_keeps_token_counts_and_nothing_else(line: str, out: str) -> None:
    """Task 6365: the counts of logs survive redact; a secret value does not."""
    text = (GCP / "aroh-ops-agent.sh").read_text(encoding="utf-8")
    fn = "redact() {" + text.split("redact() {", 1)[1].split("\n}", 1)[0] + "\n}"
    r = subprocess.run(["bash", "-c", fn + '\nprintf "%s\\n" "$1" | redact', "sh", line],
                       capture_output=True, text=True, timeout=30)
    assert r.stdout.strip() == out


def test_agent_restart_waits_for_the_unit_and_reports_it(agent) -> None:
    """Task 6366: restart one live unit; the end line holds its state."""
    md, tmp, start = agent
    md.set_request(_ops(id="rs-1", cmd="restart", unit="acb-customer-console", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "rs-1 done 0")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "aroh-ops[rs-1]: AROH-RESTART unit=acb-customer-console state=active http=200 http2=200 " in port2
    assert "aroh-ops[rs-1]: AROH-OPS-END rc=0" in port2
    calls = _calls(tmp)
    assert "systemctl restart acb-customer-console.service" in calls
    assert "AROH-OPS id=rs-1 cmd=restart by=dev.box phase=done rc=0" in (tmp / "serial.log").read_text(encoding="utf-8")


def test_agent_restart_names_a_unit_that_does_not_come_back(agent) -> None:
    md, tmp, start = agent
    md.set_request(_ops(id="rs-2", cmd="restart", unit="acb-agent-edge", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "rs-2 done 1")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "AROH-RESTART unit=acb-agent-edge state=failed http=- " in port2
    assert "aroh-ops[rs-2]: AROH-OPS-END rc=1" in port2


def test_agent_restart_refuses_while_candidates_or_a_release_run(agent) -> None:
    """Review of PR 4646: a restart in the middle of a switch serves old code."""
    import fcntl
    md, tmp, start = agent
    (tmp / "busy").write_text("1", encoding="utf-8")
    md.set_request(_ops(id="rs-3", cmd="restart", unit="acb-gateway", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "rs-3 done 2")
    (tmp / "busy").unlink()
    with open(tmp / "run" / "release.lock", "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        md.set_request(_ops(id="rs-4", cmd="restart", unit="acb-gateway", at=int(time.time())))
        md.wait_guest("aroh-release/state", "rs-4 done 2")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "AROH-RESTART unit=acb-gateway state=refused reason=a-release-or-candidate-runs rc=2" in port2
    assert "AROH-RESTART unit=acb-gateway state=refused reason=a-release-holds-the-lock rc=2" in port2
    assert not [c for c in _calls(tmp) if c.startswith("systemctl restart")]
    # The globs name the units that remote_release.sh and release.sh start.
    assert ("systemctl list-units --plain --no-legend --state=active,activating "
            "aroh-release-[0-9]* aroh-cand-*") in _calls(tmp)


def test_agent_restart_waits_for_the_gateway_health() -> None:
    text = (GCP / "aroh-ops-agent.sh").read_text(encoding="utf-8")
    body = text.split("do_restart() {", 1)[1].split("\n}", 1)[0]
    assert "acb-gateway)           url=http://127.0.0.1:8080/health; want='^200$'" in body
    assert 'timeout 150 "$SYSTEMCTL" restart' in body
    assert 'exec 8>"$RUN/release.lock"' in body


def test_agent_flags_prints_names_and_states_only(agent) -> None:
    """⚠️ Task 6366: flags prints no value, no org id, no secret."""
    md, tmp, start = agent
    md.set_request(_ops(id="fl-1", cmd="flags", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "fl-1 done 0")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    rows = [ln.split(": ", 1)[1] for ln in port2.splitlines() if ln.startswith("aroh-ops[fl-1]: ")]
    assert rows == [
        "AGENT_QUESTIONS_ORGS off",
        "AGENT_RUN_SWEEP_ENABLED on",
        "CRM_ORGS n=2",
        "DECIDE_FEATURE_MODES n=1",
        "DEMO_ENABLE on",
        "NATIVE_GEMINI_ENABLED off",
        "TOOL_PACKS_ORGS all",
        "AROH-FLAGS-SUMMARY flags=7 on=5 rc=0",
        "CUSTOMER_CONSOLE_APP_RESOLVE_ACTIVATES_INVITED off",
        "CUSTOMER_CONSOLE_PROMPT_CACHE on",
        "CUSTOMER_CONSOLE_BILL_CUT_ANSWERS off",
        "CUSTOMER_CONSOLE_SPEND_GATE off",
        "CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT off",
        "OPERATOR_CLEAN_START on",
        "OPERATOR_CUSTOMER_SCOPE report",
        "OPERATOR_SUPER_ADMIN off",
        "OPERATOR_USAGE off",
        "OPERATOR_IDENTITY_ENABLED on",
        "OPERATOR_PASSPHRASE_FALLBACK off",
        "OPERATOR_PROVISION_BOTH_PLANES off",
        "AROH-CONSOLE-FLAGS-SUMMARY settings=12 on=4 rc=0",
        "AROH-OPS-END rc=0",
    ]
    out = "\n".join((tmp / f).read_text(encoding="utf-8") for f in ("serial.log", "serial2.log")) + "\n".join(md.puts)
    for leak in (FAKE_ORG, FAKE_TOKEN, FAKE_MAIL, "POSTGRES", "SMTP", "shadow", "STAFF_SECRET", "BOOTSTRAP", "OPERATOR_TOKEN"):
        assert leak not in out, leak


def test_agent_flags_says_when_the_console_part_is_not_installed(agent) -> None:
    md, tmp, start = agent
    (tmp / "lib" / "ops_console_flags.py").unlink()
    md.set_request(_ops(id="fl-2", cmd="flags", at=int(time.time())))
    start()
    md.wait_guest("aroh-release/state", "fl-2 done 2")
    port2 = (tmp / "serial2.log").read_text(encoding="utf-8")
    assert "AROH-FLAGS-SUMMARY flags=7 on=5 rc=0" in port2
    assert "AROH-CONSOLE-FLAGS not installed" in port2 and "AROH-OPS-END rc=2" in port2


def test_flags_answers_without_an_env_file(tmp_path: Path) -> None:
    r = subprocess.run([sys.executable, "-I", str(GCP / "ops_flags.py"), str(tmp_path / "none")],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 3 and r.stdout.startswith("AROH-FLAGS-SUMMARY flags=0 rc=3")


def test_sql_output_has_one_total_cap(tmp_path: Path) -> None:
    """Task 6366: 3000 lines for all the organizations together."""
    text = (GCP / "ops_sql.sh").read_text(encoding="utf-8")
    awk = text.split("| awk -v max=3000 '", 1)[1].split("'", 1)[0]
    r = subprocess.run(["awk", "-v", "max=3000", awk], input="".join(f"{i}\n" for i in range(4500)),
                       capture_output=True, text=True, timeout=30)
    lines = r.stdout.splitlines()
    assert len(lines) == 3001 and lines[-1] == "AROH-SQL-TRUNCATED lines=4500 printed=3000"


def test_the_agent_bounds_logs_and_sql_in_time() -> None:
    text = (GCP / "aroh-ops-agent.sh").read_text(encoding="utf-8")
    assert 'timeout "$OPS_TIMEOUT" "$JOURNALCTL"' in text
    assert 'timeout "$OPS_TIMEOUT" bash "$LIB/ops_sql.sh"' in text
    boot = (GCP / "bootstrap.sh").read_text(encoding="utf-8")
    assert "ops_flags.py:ops_flags.py" in boot
