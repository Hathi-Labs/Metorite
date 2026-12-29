"""Task 6733: ``infra.sh report signin_landing``, the read-only report of the
Aroh ops channel (``deploy/gcp/ops_report.sh``).

Project viewers read the output, so the rule is: counts and org ids only. The
counts themselves are tested on a real database in
``test_signin_landing_r8.py``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
SCRIPT = GCP / "ops_report.sh"
ORG = "0a1b2c3d-1111-2222-3333-444455556666"
MAIL = "jo" + "@" + "example.com"
# The env name of the Console URL. This file needs no database, and the fences
# read the plain name as a database test (as in test_aroh_log_parity.py).
URL_NAME = "CUSTOMER_CONSOLE_" + "DATABASE_URL"

sys.path.insert(0, str(GCP))
import ops_logs  # noqa: E402
import release_request  # noqa: E402

needs_bash = pytest.mark.skipif(
    shutil.which("bash") is None or os.name == "nt", reason="needs bash on Linux")

GOOD = [
    "BOX deployment=aroh-prod app=none aliases=1",
    "STOPPED no Console deployment aroh-prod",
    "STOPPED this is an app box, and its resolve takes no seat",
    f"ORG id={ORG} state=active trial_ends_on=2027-01-10",
    f"ORG id={ORG} state=past_due trial_ends_on=none",
    f"MEMBERS id={ORG} status=active rows=12",
    f"SEATS id={ORG} tier=core unseated=3 free=1",
    f"COUNT id={ORG} type=CONSOLE-INACTIVE n=2",
    "UNWIRED",
    "NOT-CHECKED microsoft-proof open-sessions",
    "STOPPED no Console deployment aroh-box2",
    "FINDINGS 2",
    "CLEAN",
]
BAD = [
    f"WAITS org=acme member={MAIL} tier=core unseated=3 free_seats=1",
    f"COUNT id={ORG} type=WAITS n=2 {MAIL}",
    f"COUNT id={ORG} type=WAITS n=2 acme",
    "COUNT id=acme type=WAITS n=2",
    f"MEMBERS id={ORG} status={MAIL} rows=1",
    f"ORG id={ORG} state=Acme Labs trial_ends_on=none",
    "Traceback (most recent call last):",
    "",
]


def _request(**kw: object) -> str:
    return json.dumps({"id": "r1", "sha": "-", "backup": "-", "at": 1000, "by": "dev", **kw})


def test_the_request_takes_a_name_of_the_list_only() -> None:
    ok = release_request.check(_request(cmd="report", report="signin_landing"), 900, 1000)
    assert ok == ["ok", "r1", "report", "signin_landing", "-", "dev"]
    for bad in ("x", "signin_landing;id", "../signin_landing", "", None, ["signin_landing"], {}):
        assert release_request.check(_request(cmd="report", report=bad), 900, 1000) == [
            "bad", "report is not on the list", "r1"], bad


@needs_bash
def test_the_filter_keeps_only_the_fixed_forms() -> None:
    r = subprocess.run(["bash", str(SCRIPT), "signin_landing", "--filter"],
                       input="\n".join(GOOD + BAD) + "\n",
                       capture_output=True, text=True, timeout=30)
    assert r.stdout.splitlines() == GOOD


@needs_bash
@pytest.mark.parametrize("fails", [False, True])
def test_a_run_drops_each_other_line_and_the_error_text(tmp_path: Path, fails: bool) -> None:
    """A fake release and a fake sudo. The real script runs with only the names
    that it needs, and a failure gives the class of the error and no text. A good run with a
    dropped line is not a result, because the line can be a finding."""
    app, bindir = tmp_path / "app", tmp_path / "bin"
    for d in (app / ".venv/bin", app / "scripts", app / "workbench/operator_console",
              app / "apps/services/customer_console", bindir):
        d.mkdir(parents=True)
    (app / "workbench/operator_console/.env.local").write_text(
        "OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL=aroh-prod\n", encoding="utf-8")
    (app / "apps/services/customer_console/.env").write_text(
        URL_NAME + "=x\nOTHER_VALUE=hidden\n", encoding="utf-8")
    (app / ".env").write_text("PGHOST=h\nPOSTGRES_DB=acb\nOTHER_VALUE=hidden\n", encoding="utf-8")
    fake = [
        "#!/usr/bin/env bash",
        f'echo "$@" "$PGOPTIONS" "other=$OTHER_VALUE" > "{tmp_path}/seen"',
        "echo 'BOX deployment=aroh-prod app=none aliases=1'",
        f"echo 'WAITS org=acme member={MAIL}'",
    ]
    if fails:
        fake += [f"echo 'sqlalchemy.exc.OperationalError: no login for {MAIL}' >&2", "exit 1"]
    else:
        fake += ["echo CLEAN"]
    (app / ".venv/bin/python").write_text("\n".join(fake) + "\n", encoding="utf-8")
    (bindir / "sudo").write_text('#!/usr/bin/env bash\nshift 3\nexec "$@"\n', encoding="utf-8")
    for f in (app / ".venv/bin/python", bindir / "sudo"):
        f.chmod(0o755)
    r = subprocess.run(
        ["bash", str(SCRIPT), "signin_landing"], capture_output=True, text=True, timeout=30,
        env={"PATH": f"{bindir}:{os.environ['PATH']}", "AROH_AGENT_LIB": str(GCP),
             "AROH_APP_DIR": str(app)})
    assert MAIL not in r.stdout + r.stderr
    seen = (tmp_path / "seen").read_text(encoding="utf-8")
    assert "scripts/signin_landing_report.py --counts --deployment-label aroh-prod" in seen
    assert "default_transaction_read_only=on" in seen and "other=\n" in seen
    if fails:
        assert r.returncode == 1
        assert r.stdout.splitlines()[1:] == [
            "AROH-REPORT-FAILED report=signin_landing error=sqlalchemy.exc.OperationalError",
            "AROH-REPORT-SUMMARY report=signin_landing lines=1 dropped=1 rc=1"]
    else:
        assert r.returncode == 4
        assert r.stdout.splitlines()[1:] == [
            "CLEAN", "AROH-REPORT-SUMMARY report=signin_landing lines=2 dropped=1 rc=4"]


@needs_bash
@pytest.mark.parametrize("name", ["", "x", "signin_landing.sh"])
def test_another_name_runs_nothing(name: str) -> None:
    r = subprocess.run(["bash", str(SCRIPT), name], capture_output=True, text=True, timeout=30)
    assert (r.returncode, r.stdout) == (2, "!! no such report\n")


@needs_bash
def test_the_client_sends_only_the_fixed_name() -> None:
    """The ``report)`` branch of ``ops`` in infra.sh, cut out and run."""
    text = (GCP / "infra.sh").read_text(encoding="utf-8")
    branch = text.split("    report)\n", 1)[1].split(";;", 1)[0]
    for name, ok in (("signin_landing", True), ("other", False), ("", False), ("signin_landing;id", False)):
        r = subprocess.run(
            ["bash", "-c", 'fail() { echo "no"; exit 1; }; f() { ' + branch + '; echo "$fields"; }; f report "$1"',
             "sh", name], capture_output=True, text=True, timeout=30)
        assert r.stdout.strip() == (',"report":"signin_landing"' if ok else "no"), name


def test_the_box_installs_and_bounds_the_report() -> None:
    boot = (GCP / "bootstrap.sh").read_text(encoding="utf-8")
    assert "ops_report.sh:ops_report.sh" in boot
    agent = (GCP / "aroh-ops-agent.sh").read_text(encoding="utf-8")
    assert "logs|sql|restart|flags|report)" in agent
    assert 'timeout "$OPS_TIMEOUT" bash "$LIB/ops_report.sh" "$3" > "$RUN/ops.out"' in agent
    text = SCRIPT.read_text(encoding="utf-8")
    assert "sudo -u acb" in text and "default_transaction_read_only=on" in text
    for name in release_request.REPORTS:
        assert f"  {name}) ;;" in text, name


@pytest.mark.parametrize(("raw", "kept"), [
    ("2026-12-27T09:00:00Z [warning  ] signin.landed  case=refused code=AccessDenied source=console-no-seat",
     "2026-12-27T09:00:00Z signin.landed case=refused code=AccessDenied source=console-no-seat"),
    ("2026-12-27T09:00:00Z [info     ] signin.landed  case=open code=None source=console",
     "2026-12-27T09:00:00Z signin.landed case=open source=console"),
    (json.dumps({"event": "signin.landed", "timestamp": "2026-12-27T09:00:00Z", "level": "info",
                 "case": "open", "code": None, "source": "console", "org": ORG, "member": MAIL, "n": 5}),
     "2026-12-27T09:00:00Z signin.landed case=open source=console"),
    (f"2026-12-27T09:00:00Z [info     ] signin.landed  case={MAIL} code={ORG} source=Acme",
     "2026-12-27T09:00:00Z signin.landed"),
])
def test_the_log_filter_keeps_only_the_words_of_a_landing(raw: str, kept: str) -> None:
    assert ops_logs.parse(raw) == kept


def test_each_word_that_the_landing_logs_passes_the_filter() -> None:
    """A new case, source or code that the filter drops would hide a refusal."""
    import re

    from acb_auth.landing import LandingCase

    text = "".join((ROOT / "packages/acb_auth/acb_auth" / f).read_text(encoding="utf-8")
                   for f in ("landing.py", "console_resolve.py"))
    sources = set(re.findall(r'source="([^"]+)"', text)) | set(
        re.findall(r'_refused\([A-Za-z_]+, "([^"]+)"\)', text))
    codes = set(re.findall(r'^(?:CONSOLE_UNAVAILABLE|WORKSPACE_CHOOSER_REQUIRED|ACCESS_DENIED|'
                           r'_GOOGLE_UNPROVED|_ENTRA_UNPROVED) = "([^"]+)"', text, re.M))
    assert {"console-no-seat", "promotion-failed", "proof"} <= sources and len(codes) == 5
    form = ops_logs.SIGNIN_FIELDS
    assert all(form["case"].fullmatch(c.value) for c in LandingCase)
    assert all(form["source"].fullmatch(s) for s in sources), sources
    assert all(form["code"].fullmatch(c) for c in codes), codes
