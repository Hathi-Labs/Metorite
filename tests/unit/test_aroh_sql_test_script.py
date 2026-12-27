"""AROH-1 (task 4238): the fences of ``scripts/aroh/sql_test.sh``.

The script makes the Cloud SQL test instance ``aroh-sql-test`` and runs the
migration ladder and the R8 suites on it. These tests run it with fake
``gcloud``, ``curl``, ``psql`` and ``openssl`` on PATH, so they need no
Google account and no database. They prove the fences of the Aroh epic
(task 4236):

* every name starts with ``aroh-``, in ``asia-south1``, on ``aroh-vpc``,
  with the range ``10.41.0.0/16``;
* the instance gets no public IP, and a run refuses one that has one;
* a run reaches only a private address in ``10.41.0.0/16``, so it can never
  reach Supabase or Metorite production;
* the password never reaches argv, stdout, stderr or a log;
* the ladder goes through the repo's own runners, and the second pass of
  the tenant runner must apply nothing.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "aroh" / "sql_test.sh"

# What the fake openssl prints. The script keeps letters and digits, 32 of them.
FAKE_RAND = "S3cretPassw0rdS3cretPassw0rdXYZ12345abcdefgh"
PASSWORD = FAKE_RAND[:32]
PRIVATE_IPS = json.dumps([{"type": "PRIVATE", "ipAddress": "10.41.0.3"}])

# The console runner reads this variable. The name is built here, so that
# scripts/affected_tests.py does not count this hermetic file as an R8 file.
CONSOLE_VAR = "CUSTOMER_CONSOLE" + "_DATABASE_URL"

_GCLOUD = r'''#!/usr/bin/env python3
import json, os, sys
state = os.environ["FAKE_STATE"]
args = [a for a in sys.argv[1:] if not a.startswith("--project=") and a != "--quiet"]
with open(os.path.join(state, "gcloud.log"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\n")
def has(name): return os.path.exists(os.path.join(state, name))
def touch(name, text=""):
    with open(os.path.join(state, name), "w", encoding="utf-8") as fh: fh.write(text)
cmd = " ".join(a for a in args if not a.startswith("--"))
if cmd.startswith("beta "): cmd = cmd[5:]
if cmd == "beta" or cmd.startswith("beta --help") or args == ["beta", "--help"]:
    sys.exit(1 if os.environ.get("FAKE_NO_BETA") else 0)
if cmd.startswith("auth print-access-token"): print("tok-123"); sys.exit(0)
if cmd.startswith("config get-value account"): print("fake@example.test"); sys.exit(0)
if cmd.startswith("sql instances list"): sys.exit(1 if os.environ.get("FAKE_NO_SQL") else 0)
ATTACH = os.environ.get("FAKE_ATTACH", "projects/tp-123/regions/asia-south1/serviceAttachments/a-1")
if cmd.startswith("compute addresses describe"):
    if "--global" in args:
        if not has("range"): sys.exit(1)
        print(os.environ.get("FAKE_RANGE", "10.41.0.0\t16\taroh-vpc")); sys.exit(0)
    if not has("pscaddr"): sys.exit(1)
    print(os.environ.get("FAKE_PSC_ADDR", "10.41.0.10\taroh-sql")); sys.exit(0)
if cmd.startswith("compute addresses create"):
    touch("range" if "--global" in args else "pscaddr"); sys.exit(0)
if cmd.startswith("compute networks subnets describe"):
    if not has("subnet"): sys.exit(1)
    print(os.environ.get("FAKE_SUBNET", "10.41.0.0/24\taroh-vpc")); sys.exit(0)
if cmd.startswith("compute networks subnets create"): touch("subnet"); sys.exit(0)
if cmd.startswith("compute forwarding-rules describe"):
    if not has("fwd"): sys.exit(1)
    print(os.environ.get("FAKE_FWD", "10.41.0.10\thttps://www.googleapis.com/compute/v1/" + ATTACH))
    sys.exit(0)
if cmd.startswith("compute forwarding-rules create"): touch("fwd"); sys.exit(0)
if cmd.startswith("services vpc-peerings list"):
    print("aroh-sql-psa" if has("peering") else ""); sys.exit(0)
if cmd.startswith("services vpc-peerings connect"):
    if os.environ.get("FAKE_PEERING_FAIL"): sys.exit(1)
    touch("peering"); sys.exit(0)
if cmd.startswith("sql instances describe"):
    if "--format=json" in args:
        d = {"ipAddresses": json.loads(os.environ.get("FAKE_IPS", "[]"))}
        if os.environ.get("FAKE_PSC"):
            d["settings"] = {"ipConfiguration": {"ipv4Enabled": bool(os.environ.get("FAKE_V4")),
                                                 "pscConfig": {"pscEnabled": True}}}
            d["pscServiceAttachmentLink"] = ATTACH
        print(json.dumps(d))
        sys.exit(0)
    if "--format=value(pscServiceAttachmentLink)" in args:
        print(ATTACH if os.environ.get("FAKE_PSC") else ""); sys.exit(0)
    sys.exit(0 if has("instance") else 1)
if cmd.startswith("sql instances create"):
    # Real gcloud takes at most one of --region and --zone (SDK 594).
    if any(a.startswith("--region") for a in args) and any(a.startswith("--zone") for a in args):
        print("ERROR: argument --region: At most one of --region | --gce-zone | "
              "--secondary-zone --zone can be specified.", file=sys.stderr)
        sys.exit(2)
    touch("instance"); sys.exit(0)
if cmd.startswith("sql databases describe"): sys.exit(1)
if cmd.startswith("sql databases create"): sys.exit(0)
if cmd.startswith("secrets describe"): sys.exit(0 if has("secret") else 1)
if cmd.startswith("secrets create"):
    if os.environ.get("FAKE_SM_FAIL"): sys.exit(1)
    touch("secret"); sys.exit(0)
if cmd.startswith("secrets versions add"):
    touch("secret_value", sys.stdin.read()); sys.exit(0)
if cmd.startswith("secrets versions access"):
    if has("secret_value"):
        sys.stdout.write(open(os.path.join(state, "secret_value"), encoding="utf-8").read())
        sys.exit(0)
    sys.exit(1)
sys.exit(0)
'''

_CURL = r'''#!/usr/bin/env python3
import json, os, sys
state = os.environ["FAKE_STATE"]
args = sys.argv[1:]
with open(os.path.join(state, "curl.log"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\n")
deny = set(filter(None, os.environ.get("FAKE_DENY", "").split(",")))
url = args[-1]
if url.endswith(":testIamPermissions"):
    body = json.loads(args[args.index("-d") + 1])
    print(json.dumps({"permissions": [p for p in body["permissions"] if p not in deny]}))
    sys.exit(0)
if "/users?name=" in url:
    src = args[args.index("--data") + 1].lstrip("@")
    with open(src, encoding="utf-8") as fh, \
         open(os.path.join(state, "user_body"), "w", encoding="utf-8") as out:
        out.write(fh.read())
    sys.exit(0)
sys.exit(0)
'''

_PSQL = r'''#!/usr/bin/env python3
import json, os, stat, sys
state = os.environ["FAKE_STATE"]
pf = os.environ.get("PGPASSFILE", "")
mode = oct(stat.S_IMODE(os.stat(pf).st_mode)) if pf and os.path.exists(pf) else None
with open(os.path.join(state, "psql.log"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": sys.argv[1:], "PGHOST": os.environ.get("PGHOST"),
                         "PGSSLMODE": os.environ.get("PGSSLMODE"),
                         "pgpass_mode": mode}) + "\n")
if not sys.stdin.isatty():
    sys.stdin.read()
if any("information_schema.tables" in a for a in sys.argv): print("0")
sys.exit(0)
'''

_GREP = r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_STATE/grep.log"
exec /usr/bin/grep "$@"
'''

_OPENSSL = f'#!/usr/bin/env bash\nprintf "%s\\n" "{FAKE_RAND}"\n'

# The tenant runner fake: pass 1 applies files, later passes apply FAKE_PASS2.
_TENANT_RUNNER = r'''#!/usr/bin/env bash
c="$FAKE_STATE/runner_count"; n=$(( $(cat "$c" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$c"
printf '%s %s %s %s %s %s\n' "$PG_MODE" "$PG_USER" "$PG_DB" "$PGHOST" "$PGSSLMODE" \
    "$SKIP_PRE_MIGRATION_BACKUP" >> "$FAKE_STATE/runner.log"
if [ -n "${FAKE_RUNNER_LEAK:-}" ]; then cut -d: -f5 "$PGPASSFILE"; fi
if [ -n "${FAKE_RUNNER_FAIL:-}" ]; then echo "ERROR: boom"; exit 1; fi
if [ $(( n % 2 )) -eq 1 ]; then echo "Migrations complete (412 applied, 0 already recorded)"
else echo "Migrations complete (${FAKE_PASS2:-0} applied, 412 already recorded)"; fi
'''

_CONSOLE_RUNNER = r'''#!/usr/bin/env bash
printf '%s\n' "$CONSOLE_DSN_VALUE" >> "$FAKE_STATE/console.log"
echo "==> Customer Console ladder applied (38 files)."
'''


def _exe(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(0o755)


@pytest.fixture
def box(tmp_path):
    """A fake PATH, a state directory and a base environment for one run."""
    bin_dir = tmp_path / "bin"
    state = tmp_path / "state"
    lanes = tmp_path / "lanes"
    for d in (bin_dir, state, lanes):
        d.mkdir()
    _exe(bin_dir / "gcloud", _GCLOUD)
    _exe(bin_dir / "curl", _CURL)
    _exe(bin_dir / "psql", _PSQL)
    _exe(bin_dir / "openssl", _OPENSSL)
    _exe(bin_dir / "grep", _GREP)
    _exe(tmp_path / "tenant_runner.sh", _TENANT_RUNNER)
    _exe(tmp_path / "console_runner.sh",
         _CONSOLE_RUNNER.replace("$CONSOLE_DSN_VALUE", "$" + CONSOLE_VAR))
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "FAKE_STATE": str(state),
        "FAKE_IPS": PRIVATE_IPS,
        "AROH_SQL_LANES": str(lanes),
        "AROH_SQL_TENANT_RUNNER": str(tmp_path / "tenant_runner.sh"),
        "AROH_SQL_CONSOLE_RUNNER": str(tmp_path / "console_runner.sh"),
        "AROH_SQL_SHARDS": "2",
    }

    class Box:
        def __init__(self):
            self.state, self.lanes, self.env = state, lanes, env

        def run(self, *args, **extra):
            return subprocess.run(
                ["bash", str(SCRIPT), *args], env={**self.env, **extra},
                capture_output=True, text=True, encoding="utf-8", timeout=60,
            )

        def log(self, name):
            p = self.state / name
            return p.read_text(encoding="utf-8") if p.exists() else ""

        def calls(self, name="gcloud.log"):
            return [json.loads(line) for line in self.log(name).splitlines() if line]

    return Box()


# ── The fences of the configuration ─────────────────────────────────────────

@pytest.mark.parametrize("var,value,needle", [
    ("AROH_SQL_INSTANCE", "metorite-sql", "does not start with 'aroh-'"),
    ("AROH_SQL_RANGE_NAME", "sql-range", "does not start with 'aroh-'"),
    ("AROH_SQL_SECRET", "pg-password", "does not start with 'aroh-'"),
    ("AROH_REGION", "us-central1", "asia-south1 only"),
    ("AROH_ZONE", "us-central1-a", "not in asia-south1"),
    ("AROH_VPC", "default", "aroh-vpc only"),
    ("AROH_SQL_RANGE", "10.0.0.0/16", "10.41.0.0/16"),
    ("AROH_SQL_SHARDS", "12", "1 to 8"),
    ("AROH_SQL_R8_FILES", "../../etc/passwd", "tests/unit/<name>.py"),
    ("AROH_SQL_R8_FILES", "tests/unit/test_no_such_file_5228.py", "does not exist"),
    ("AROH_SQL_R8_FILES", "tests/unit/test_*.py", "glob character"),
    ("AROH_PROJECT", "other-project-1", "metorite-513907 only"),
])
def test_a_value_outside_the_fences_stops_before_any_google_call(box, var, value, needle):
    r = box.run("create", **{var: value})
    assert r.returncode == 2, r.stderr
    assert needle in r.stderr
    assert box.calls() == [], "the script called gcloud before it checked the fences"


def test_the_defaults_pass_the_fences(box):
    r = box.run("guard")
    assert r.returncode == 0, r.stderr


# ── create ──────────────────────────────────────────────────────────────────

def _create_args(box):
    return next(c for c in box.calls() if c[2:6] == ["beta", "sql", "instances", "create"])


def test_create_makes_a_private_zonal_instance_with_the_aroh_labels(box):
    r = box.run("create")
    assert r.returncode == 0, r.stderr
    args = _create_args(box)
    assert args[6] == "aroh-sql-test"
    for want in (
        "--no-assign-ip",
        "--network=projects/metorite-513907/global/networks/aroh-vpc",
        "--allocated-ip-range-name=aroh-sql-psa",
        "--zone=asia-south1-a",
        "--availability-type=zonal",
        "--database-version=POSTGRES_16",
        "--edition=enterprise",
        "--tier=db-custom-1-3840",
        "--labels=app=aroh,env=test",
        "--ssl-mode=ENCRYPTED_ONLY",
        "--deletion-protection",
    ):
        assert want in args, f"{want} missing from {args}"
    joined = " ".join(" ".join(c) for c in box.calls())
    assert "--assign-ip" not in joined.replace("--no-assign-ip", "")
    assert "authorized-networks" not in joined


def test_create_uses_the_beta_track_for_the_instance(box):
    """In SDK 594 the GA command has no --labels and no
    --allocated-ip-range-name. The fake accepts any flag, so this pins the
    track that has both."""
    assert box.run("create").returncode == 0
    assert any(c[2:6] == ["beta", "sql", "instances", "create"] for c in box.calls())
    assert not any(c[2:5] == ["sql", "instances", "create"] for c in box.calls())


def test_create_reserves_the_kept_range_and_peers_it(box):
    r = box.run("create")
    assert r.returncode == 0, r.stderr
    addr = next(c for c in box.calls() if c[2:5] == ["compute", "addresses", "create"])
    for want in ("aroh-sql-psa", "--global", "--purpose=VPC_PEERING",
                 "--addresses=10.41.0.0", "--prefix-length=16", "--network=aroh-vpc"):
        assert want in addr
    peer = next(c for c in box.calls() if c[2:5] == ["services", "vpc-peerings", "connect"])
    assert "--ranges=aroh-sql-psa" in peer and "--network=aroh-vpc" in peer


def test_create_makes_the_main_pair_and_one_pair_for_each_shard(box):
    r = box.run("create")
    assert r.returncode == 0, r.stderr
    made = [c[5] for c in box.calls() if c[2:5] == ["sql", "databases", "create"]]
    assert made == ["acb_tenant", "acb_tenant_s1", "acb_tenant_s2",
                    "cc_platform", "cc_platform_s1", "cc_platform_s2"]


def test_a_failed_peering_stops_before_the_instance(box):
    r = box.run("create", FAKE_PEERING_FAIL="1")
    assert r.returncode == 1
    assert "servicenetworking.services.addPeering" in r.stderr
    assert not any(c[3:6] == ["sql", "instances", "create"] for c in box.calls())


def test_a_missing_permission_stops_preflight_and_creates_nothing(box):
    r = box.run("create", FAKE_DENY="compute.globalAddresses.create")
    assert r.returncode == 1
    assert "MISSING  compute.globalAddresses.create" in r.stderr
    assert not any("create" in c for c in box.calls())


def test_preflight_stops_when_this_account_cannot_list_instances(box):
    r = box.run("preflight", FAKE_NO_SQL="1")
    assert r.returncode == 1
    assert "Create nothing" in r.stderr


# ── The password ────────────────────────────────────────────────────────────

def test_the_password_never_reaches_argv_stdout_stderr_or_a_log(box):
    r = box.run("create")
    assert r.returncode == 0, r.stderr
    assert PASSWORD not in r.stdout + r.stderr
    for name in ("gcloud.log", "curl.log", "psql.log"):
        assert PASSWORD not in box.log(name), f"the password is in the argv of {name}"
    # It went to Cloud SQL in a request body file, and to Secret Manager on stdin.
    assert json.loads(box.log("user_body")) == {"name": "postgres", "password": PASSWORD}
    assert box.log("secret_value") == PASSWORD
    assert not (box.lanes / "aroh-sql-test.pgpass").exists()


def test_the_access_token_goes_in_a_header_file_not_in_argv(box):
    box.run("preflight")
    assert box.calls("curl.log"), "preflight made no permission check"
    for call in box.calls("curl.log"):
        assert not any("tok-123" in a for a in call)
        assert any(a.startswith("@") for a in call), call


def test_without_secret_manager_the_password_goes_in_a_0600_file(box):
    r = box.run("create", FAKE_DENY="secretmanager.secrets.create")
    assert r.returncode == 0, r.stderr
    f = box.lanes / "aroh-sql-test.pgpass"
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert f.read_text(encoding="utf-8") == f"10.41.0.3:5432:*:postgres:{PASSWORD}\n"
    assert not any(c[2:4] == ["secrets", "create"] for c in box.calls())


def test_a_failed_secret_store_falls_back_to_the_file_and_then_sets(box):
    """Store first, then set: a store that fails never leaves the instance
    with a password that no store holds."""
    r = box.run("create", FAKE_SM_FAIL="1")
    assert r.returncode == 0, r.stderr
    f = box.lanes / "aroh-sql-test.pgpass"
    assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert json.loads(box.log("user_body"))["password"] == PASSWORD
    assert f.read_text(encoding="utf-8").endswith(f":{PASSWORD}\n")


def test_a_second_create_keeps_the_password(box):
    assert box.run("create").returncode == 0
    first = box.log("user_body")
    (box.state / "user_body").unlink()
    r = box.run("create")
    assert r.returncode == 0, r.stderr
    assert "kept (it exists)" in r.stderr
    # The kept password is set on the instance again, not a new one.
    assert box.log("user_body") == first


def test_preflight_stops_without_the_beta_component(box):
    r = box.run("create", FAKE_NO_BETA="1")
    assert r.returncode == 1
    assert "beta component is missing" in r.stderr
    assert not any("create" in c for c in box.calls())


def test_create_labels_the_range(box):
    assert box.run("create").returncode == 0
    upd = next(c for c in box.calls() if c[2:5] == ["compute", "addresses", "update"])
    assert "--update-labels=app=aroh,env=test" in upd


def test_an_old_range_with_another_cidr_is_refused(box):
    (box.state / "range").write_text("", encoding="utf-8")
    r = box.run("create", FAKE_RANGE="10.99.0.0\t20\taroh-vpc")
    assert r.returncode == 1
    assert "not '10.41.0.0/16' on aroh-vpc" in r.stderr
    assert not any(c[3:6] == ["sql", "instances", "create"] for c in box.calls())


# ── The host ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("ips", [
    [{"type": "PRIVATE", "ipAddress": "10.41.0.3"}, {"type": "PRIMARY", "ipAddress": "34.1.2.3"}],
])
def test_an_instance_with_a_public_ip_is_refused(box, ips):
    r = box.run("probe", FAKE_IPS=json.dumps(ips))
    assert r.returncode == 2
    assert "public IP" in r.stderr
    assert box.log("psql.log") == ""


@pytest.mark.parametrize("host", ["10.0.1.5", "34.47.154.167", "db.abcd.supabase.co",
                                  "aws-0-ap-south-1.pooler.supabase.com",
                                  "10.41.0.3\nevil.example.com"])
def test_a_host_outside_the_private_range_is_refused(box, host):
    r = box.run("probe", FAKE_IPS=json.dumps([{"type": "PRIVATE", "ipAddress": host}]))
    assert r.returncode == 2
    assert "10.41.0.0/16" in r.stderr
    assert box.log("psql.log") == ""


# ── The ladders ─────────────────────────────────────────────────────────────

def _created(box, **extra):
    r = box.run("create", **extra)
    assert r.returncode == 0, r.stderr


def test_the_ladder_goes_through_the_repo_runner_over_libpq(box):
    _created(box)
    r = box.run("ladder")
    assert r.returncode == 0, r.stderr
    lines = box.log("runner.log").splitlines()
    # Two passes on each of 3 tenant databases (main + 2 shards).
    assert len(lines) == 6
    for line in lines:
        mode, user, _db, host, ssl, skip = line.split()
        assert (mode, user, host, ssl, skip) == ("local", "postgres", "10.41.0.3", "require", "1")
    assert [ln.split()[2] for ln in lines[::2]] == ["acb_tenant", "acb_tenant_s1", "acb_tenant_s2"]
    for call in box.calls("psql.log"):
        assert call["PGHOST"] == "10.41.0.3" and call["PGSSLMODE"] == "require"
        assert call["pgpass_mode"] == "0o600"


def test_the_console_dsn_carries_no_password(box):
    _created(box)
    assert box.run("ladder").returncode == 0
    dsns = box.log("console.log").splitlines()
    assert dsns == [f"postgresql://postgres@10.41.0.3:5432/{db}"
                    for db in ("cc_platform", "cc_platform_s1", "cc_platform_s2")]


def test_a_second_pass_that_applies_files_fails_the_ladder(box):
    _created(box)
    r = box.run("ladder", FAKE_PASS2="3")
    assert r.returncode == 1
    assert "not idempotent" in r.stderr


def test_a_log_that_holds_the_password_is_emptied_and_fails(box):
    _created(box)
    r = box.run("ladder", FAKE_RUNNER_LEAK="1")
    assert r.returncode == 1
    assert "the password reached" in r.stderr
    assert PASSWORD not in r.stdout + r.stderr
    log = box.lanes / "aroh-sql-test" / "ladder" / "acb_tenant.log"
    assert PASSWORD not in log.read_text(encoding="utf-8")


def test_the_password_never_reaches_the_argv_of_grep(box):
    """The leak check reads its pattern from a 0600 file, not from argv."""
    _created(box)
    assert box.run("ladder").returncode == 0
    assert "-qFf" in box.log("grep.log"), "the leak check did not run"
    assert PASSWORD not in box.log("grep.log")


def test_a_failed_runner_that_leaks_prints_no_password(box):
    """The leak check runs BEFORE the tail of a failed log."""
    _created(box)
    r = box.run("ladder", FAKE_RUNNER_LEAK="1", FAKE_RUNNER_FAIL="1")
    assert r.returncode == 1
    assert PASSWORD not in r.stdout + r.stderr
    assert "the password reached" in r.stderr


def test_the_r8_shards_set_no_database_url():
    """CI sets no DATABASE_URL (pr-check.yml, deploy.yml). Neither does this run."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert "export DATABASE_URL" not in text
    assert "unset DATABASE_URL" in text


def test_the_default_runners_are_the_repo_runners():
    """No second ladder applier: the script uses the two that the repo has."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert '$REPO_ROOT/scripts/apply_migrations.sh' in text
    assert '$REPO_ROOT/scripts/apply_customer_console_migrations.sh' in text


# ── summary ─────────────────────────────────────────────────────────────────

def _junit(path: Path, passed=0, failed=(), skipped=0):
    cases = [f'<testcase classname="t" name="ok{i}" file="tests/unit/test_a.py"/>'
             for i in range(passed)]
    cases += [f'<testcase classname="t" name="bad{i}" file="tests/unit/test_b.py">'
              f'<failure message="{m}"/></testcase>' for i, m in enumerate(failed)]
    cases += [f'<testcase classname="t" name="sk{i}"><skipped message="R8"/></testcase>'
              for i in range(skipped)]
    body = "".join(cases)
    path.write_text(f'<testsuites><testsuite name="pytest">{body}</testsuite></testsuites>',
                    encoding="utf-8")


def test_summary_counts_and_names_the_cause_of_each_failure(box):
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _junit(out / "shard-1.xml", passed=5, failed=[
        "permission denied to set parameter &quot;session_replication_role&quot;"])
    _junit(out / "shard-2.xml", passed=4, failed=["must be superuser to create this"], skipped=1)
    r = box.run("summary")
    assert r.returncode == 1
    assert "total 12: passed 9, failed 2, error 0, skipped 1" in r.stdout
    assert "superuser or REPLICATION (session_replication_role): 1" in r.stdout
    assert "superuser needed: 1" in r.stdout
    failing = (out / "failing.txt").read_text(encoding="utf-8")
    assert "tests/unit/test_b.py::bad0" in failing


def test_the_cause_comes_from_the_message_not_the_test_source(box):
    """A traceback prints the fixture source, such as NOSUPERUSER. The cause
    must come from the error, here too many clients."""
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    (out / "shard-1.xml").write_text(
        '<testsuites><testsuite name="pytest">'
        '<testcase classname="t" name="ok" file="tests/unit/test_a.py"/>'
        '<testcase classname="t" name="bad" file="tests/unit/test_c.py">'
        '<error message="psycopg.OperationalError: FATAL: sorry, too many clients already">'
        '    c.execute(text("ALTER ROLE r NOSUPERUSER NOBYPASSRLS"))\n'
        '    """row level security binds the owner"""\n'
        'E   psycopg.OperationalError: FATAL: sorry, too many clients already'
        '</error></testcase></testsuite></testsuites>', encoding="utf-8")
    r = box.run("summary")
    assert "cause connections: 1" in r.stdout, r.stdout
    assert "superuser" not in r.stdout and "BYPASSRLS" not in r.stdout


def test_a_run_of_mostly_skips_is_not_a_pass(box):
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _junit(out / "shard-1.xml", passed=4, skipped=6)
    r = box.run("summary")
    assert r.returncode != 0
    assert "did not reach the database" in r.stderr


def _scale_skips(path: Path, passed: int, scale: int, other: int = 0) -> None:
    """A junit file with *scale* skips by the tier rule (task 5372)."""
    reason = "r8_scale: the R8 database has 1 vCPU (tier db-custom-1-3840), under 2."
    cases = [f'<testcase classname="t" name="ok{i}" file="tests/unit/test_a.py"/>'
             for i in range(passed)]
    cases += [f'<testcase classname="t" name="sc{i}"><skipped message="{reason}"/></testcase>'
              for i in range(scale)]
    cases += [f'<testcase classname="t" name="sk{i}"><skipped message="R8"/></testcase>'
              for i in range(other)]
    path.write_text('<testsuites><testsuite name="pytest">' + "".join(cases)
                    + "</testsuite></testsuites>", encoding="utf-8")


def test_skips_by_the_tier_rule_are_counted_apart_and_do_not_fail_the_run(box):
    """3 run and 3 skip by the tier rule: a pass, and the line names the rule.
    Mutation: count them toward "half the run skipped" -> red."""
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _scale_skips(out / "shard-1.xml", passed=3, scale=3)
    r = box.run("summary")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "skip 3: r8_scale cases, by the tier rule (task 5372)" in r.stdout
    assert "skip 3: r8_scale: the R8" not in r.stdout


def test_other_skips_still_fail_a_run_beside_tier_rule_skips(box):
    """The half-run check still reads every other skip."""
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _scale_skips(out / "shard-1.xml", passed=2, scale=5, other=2)
    r = box.run("summary")
    assert r.returncode != 0
    assert "did not reach the database" in r.stderr


def test_a_run_where_every_case_skips_by_the_tier_rule_is_not_a_pass(box):
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _scale_skips(out / "shard-1.xml", passed=0, scale=3)
    r = box.run("summary")
    assert r.returncode != 0
    assert "nothing ran" in r.stderr


@pytest.mark.parametrize(("tier", "vcpu"), [
    ("db-custom-1-3840", "1"), ("db-custom-4-15360", "4"),
    ("db-f1-micro", "0"), ("db-g1-small", "0"), ("db-perf-optimized-N-2", ""),
])
def test_tier_vcpu_reads_the_vcpu_of_the_tier(tier, vcpu):
    head = SCRIPT.read_text(encoding="utf-8").split("\n_args=()", 1)[0]
    r = subprocess.run(["bash", "-c", head + '\ntier_vcpu "$1"', "tier_vcpu", tier],
                       capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    assert r.stdout == vcpu


def test_the_r8_shards_get_the_tier_for_the_scale_rule():
    """tests/conftest.py reads R8_DB_VCPU (task 5372). Mutation: drop the
    export -> the small tier runs the scale cases again -> red."""
    text = SCRIPT.read_text(encoding="utf-8")
    assert 'export R8_DB_TIER="$TIER" R8_DB_VCPU="$(tier_vcpu "$TIER")"' in text


def test_a_clean_run_passes(box):
    out = box.lanes / "aroh-sql-test" / "r8"
    out.mkdir(parents=True)
    _junit(out / "shard-1.xml", passed=7)
    r = box.run("summary")
    assert r.returncode == 0, r.stdout + r.stderr


def test_this_file_is_not_an_r8_file():
    """It runs with no database. affected_tests.py must not count it as R8."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import affected_tests
    finally:
        sys.path.pop(0)
    assert "tests/unit/test_aroh_sql_test_script.py" not in affected_tests.r8_files()


def test_the_cost_estimate_names_a_day_figure(box):
    r = box.run("cost")
    assert r.returncode == 0, r.stderr
    assert "a day" in r.stdout and "db-custom" not in r.stderr
    assert textwrap.dedent(r.stdout).startswith("estimate: USD")


def _running(pid: int) -> bool:
    try:
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return False
    return "zombie" not in status.lower()


def test_a_stopped_r8_run_stops_its_own_shards(box, tmp_path):
    """SIGTERM to the run stops each shard by its PID (CIV-16 clean-up).

    The run gets one named file. The full list takes many seconds on a slow runner, and the
    shards then started after the wait of this test (task 6924)."""
    import signal
    import time

    _created(box)
    _exe(tmp_path / "bin" / "uv",
         '#!/usr/bin/env bash\necho $$ >> "$FAKE_STATE/uv.pids"\nexec sleep 60\n')
    env = {**box.env, "AROH_SQL_R8_FILES": "tests/unit/test_aroh_sql_test_script.py"}
    p = subprocess.Popen(["bash", str(SCRIPT), "r8"], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pids_file = box.state / "uv.pids"
    shard_pids: list[int] = []
    deadline = time.monotonic() + 60
    while len(shard_pids) != 2 and p.poll() is None and time.monotonic() < deadline:
        time.sleep(0.2)
        shard_pids = [int(x) for x in pids_file.read_text().split()] if pids_file.exists() else []
    if len(shard_pids) != 2:
        p.terminate()  # The trap of the script stops a shard that did start.
        out, err = p.communicate(timeout=20)
        pytest.fail(f"{len(shard_pids)} of 2 shards started.\nstdout: {out}\nstderr: {err}")
    p.send_signal(signal.SIGTERM)
    p.communicate(timeout=20)
    deadline = time.monotonic() + 10
    alive = shard_pids
    while alive and time.monotonic() < deadline:
        alive = [pid for pid in shard_pids if _running(pid)]
        time.sleep(0.2)
    assert not alive, f"the shards {alive} still run after the stop"


# ── --psc: Private Service Connect (AROH-1b, task 4267) ─────────────────────

PSC = {"FAKE_PSC": "1", "FAKE_IPS": "[]"}


def _verbs(box):
    """Each call as its command words, without flags: ['compute', 'addresses', 'create', ...]."""
    out = []
    for c in box.calls():
        words = [a for a in c if not a.startswith("--")]
        out.append(words[1:] if words and words[0] == "beta" else words)
    return out


def _find(box, *head):
    for c in box.calls():
        words = [a for a in c if not a.startswith("--")]
        if words[:len(head)] == list(head):
            return c
    raise AssertionError(f"no call {head} in {box.calls()}")


def test_psc_create_makes_the_subnet_the_instance_and_the_endpoint_in_order(box):
    r = box.run("--psc", "create", **PSC)
    assert r.returncode == 0, r.stderr
    kinds = [" ".join(v) for v in _verbs(box)
             if "create" in v and v[0] in ("compute", "sql")]
    order = [k for k in kinds if not k.startswith("sql databases")]
    assert order == [
        "compute networks subnets create aroh-sql",
        "sql instances create aroh-sql-test",
        "compute addresses create aroh-sql-test-psc",
        "compute forwarding-rules create aroh-sql-test-psc",
    ], order


def test_psc_makes_no_peering_and_no_global_range(box):
    r = box.run("--psc", "create", **PSC)
    assert r.returncode == 0, r.stderr
    joined = [" ".join(c) for c in box.calls()]
    assert not any("vpc-peerings" in c for c in joined)
    assert not any("--global" in c for c in joined)


def test_psc_instance_has_psc_on_and_no_ip_of_its_own(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    args = _find(box, "beta", "sql", "instances", "create")
    for want in ("--enable-private-service-connect", "--allowed-psc-projects=metorite-513907",
                 "--no-assign-ip", "--zone=asia-south1-a", "--labels=app=aroh,env=test",
                 "--ssl-mode=ENCRYPTED_ONLY", "--edition=enterprise", "--availability-type=zonal"):
        assert want in args, f"{want} missing from {args}"
    assert not any(a.startswith(("--network", "--allocated-ip-range-name")) for a in args)


def test_psc_subnet_endpoint_flags_and_labels(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    sub = _find(box, "compute", "networks", "subnets", "create")
    for want in ("aroh-sql", "--network=aroh-vpc", "--region=asia-south1", "--range=10.41.0.0/24"):
        assert want in sub
    addr = _find(box, "compute", "addresses", "create")
    for want in ("aroh-sql-test-psc", "--region=asia-south1", "--subnet=aroh-sql",
                 "--addresses=10.41.0.10"):
        assert want in addr
    fwd = _find(box, "compute", "forwarding-rules", "create")
    for want in ("aroh-sql-test-psc", "--region=asia-south1", "--network=aroh-vpc",
                 "--address=aroh-sql-test-psc",
                 "--target-service-attachment=projects/tp-123/regions/asia-south1/serviceAttachments/a-1"):
        assert want in fwd
    for kind in ("addresses", "forwarding-rules"):
        upd = _find(box, "compute", kind, "update")
        assert "--update-labels=app=aroh,env=test" in upd and "--region=asia-south1" in upd


def test_psc_preflight_needs_no_peering_role(box):
    r = box.run("--psc", "create", FAKE_DENY="servicenetworking.services.addPeering", **PSC)
    assert r.returncode == 0, r.stderr
    assert "servicenetworking" not in r.stderr


@pytest.mark.parametrize("perm", ["compute.forwardingRules.create", "compute.subnetworks.create",
                                  "compute.addresses.create", "servicedirectory.namespaces.create",
                                  "servicedirectory.services.create"])
def test_psc_preflight_stops_on_a_missing_psc_permission(box, perm):
    r = box.run("--psc", "create", FAKE_DENY=perm, **PSC)
    assert r.returncode == 1
    assert f"MISSING  {perm}" in r.stderr
    assert not any("create" in c for c in box.calls())


def test_psc_host_is_the_endpoint_address(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    r = box.run("probe", **PSC)
    assert r.returncode == 0, r.stderr
    hosts = {c["PGHOST"] for c in box.calls("psql.log")}
    assert hosts == {"10.41.0.10"}


def test_psc_password_file_names_the_endpoint_address(box):
    r = box.run("--psc", "create", FAKE_DENY="secretmanager.secrets.create", **PSC)
    assert r.returncode == 0, r.stderr
    f = box.lanes / "aroh-sql-test.pgpass"
    assert f.read_text(encoding="utf-8").startswith("10.41.0.10:5432:*:postgres:")


def test_an_endpoint_to_another_attachment_is_refused(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    r = box.run("probe", FAKE_FWD="10.41.0.10\tprojects/evil/regions/asia-south1/serviceAttachments/x",
                **PSC)
    assert r.returncode == 2
    assert "not the attachment" in r.stderr
    assert box.log("psql.log") == ""


@pytest.mark.parametrize("ip", ["10.0.0.5", "34.1.2.3", "10.41.0.10\nevil.example.com"])
def test_an_endpoint_address_outside_the_range_is_refused(box, ip):
    assert box.run("--psc", "create", **PSC).returncode == 0
    attach = "projects/tp-123/regions/asia-south1/serviceAttachments/a-1"
    r = box.run("probe", FAKE_FWD=f"{ip}\t{attach}", **PSC)
    assert r.returncode == 2
    assert box.log("psql.log") == ""


def test_a_psc_instance_with_ipv4_on_is_refused(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    r = box.run("probe", FAKE_V4="1", **PSC)
    assert r.returncode == 2
    assert "public IP" in r.stderr


def test_a_psc_instance_without_an_endpoint_says_how_to_make_it(box):
    r = box.run("probe", **PSC)
    assert r.returncode == 1
    assert "--psc create" in r.stderr


def test_an_old_subnet_with_another_range_is_refused(box):
    (box.state / "subnet").write_text("", encoding="utf-8")
    r = box.run("--psc", "create", FAKE_SUBNET="10.41.0.0/20\taroh-vpc", **PSC)
    assert r.returncode == 1
    assert "not '10.41.0.0/24' on aroh-vpc" in r.stderr
    assert not any(c[2:6] == ["beta", "sql", "instances", "create"] for c in box.calls())


@pytest.mark.parametrize("var,value", [
    ("AROH_SQL_SUBNET", "sql-subnet"),
    ("AROH_SQL_PSC_NAME", "psc-endpoint"),
    ("AROH_SQL_SUBNET_RANGE", "10.0.0.0/24"),
    ("AROH_SQL_SUBNET_RANGE", "10.41.0.0/16"),
    ("AROH_SQL_PSC_ADDRESS", "10.41.1.10"),
    ("AROH_SQL_PSC_ADDRESS", "10.41.0.0"),
])
def test_a_psc_value_outside_the_fences_stops_before_any_google_call(box, var, value):
    r = box.run("--psc", "create", **{var: value}, **PSC)
    assert r.returncode == 2, r.stderr
    assert box.calls() == []


def test_without_psc_the_peering_route_makes_no_subnet_or_endpoint(box):
    assert box.run("create").returncode == 0
    joined = [" ".join(c) for c in box.calls()]
    assert not any("subnets" in c or "forwarding-rules" in c for c in joined)


def test_psc_counts_in_any_place(box):
    r = box.run("preflight", "--psc", **PSC)
    assert "Route: Private Service Connect" in r.stderr, r.stderr
    r = box.run("create", "--psc", **PSC)
    assert r.returncode == 0, r.stderr
    assert not any("vpc-peerings" in " ".join(c) for c in box.calls())


def test_psc_create_changes_nothing_else(box):
    """Every call that changes a resource, and no other one."""
    assert box.run("--psc", "create", **PSC).returncode == 0
    writes = []
    for v in _verbs(box):
        verb = next((w for w in v if w in ("create", "update", "connect", "delete", "patch", "add")), None)
        if verb and v[0] in ("compute", "sql", "services", "secrets"):
            writes.append(" ".join(v[: v.index(verb) + 2]))
    dbs = [w for w in writes if w.startswith("sql databases create")]
    assert [w for w in writes if w not in dbs] == [
        "compute networks subnets create aroh-sql",
        "sql instances create aroh-sql-test",
        "compute addresses create aroh-sql-test-psc",
        "compute addresses update aroh-sql-test-psc",
        "compute forwarding-rules create aroh-sql-test-psc",
        "compute forwarding-rules update aroh-sql-test-psc",
        "secrets create aroh-sql-test-postgres",
        "secrets versions add aroh-sql-test-postgres",
    ], writes
    assert len(dbs) == 6


def test_psc_subnet_has_no_extra_settings(box):
    assert box.run("--psc", "create", **PSC).returncode == 0
    sub = _find(box, "compute", "networks", "subnets", "create")
    assert not any(a.startswith("--enable-private-ip-google-access") for a in sub)


@pytest.mark.parametrize("route", [[], ["--psc"]])
def test_the_instance_create_names_the_zone_and_not_the_region(box, route):
    """gcloud refuses --region with --zone. The fake refuses it the same way,
    and the zone alone sets the region."""
    env = PSC if route else {}
    r = box.run(*route, "create", **env)
    assert r.returncode == 0, r.stderr
    args = _find(box, "beta", "sql", "instances", "create")
    assert "--zone=asia-south1-a" in args
    assert not any(a.startswith("--region") for a in args)
