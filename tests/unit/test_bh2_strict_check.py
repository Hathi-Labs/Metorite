"""WS-49 BH-2 — the strict check of `vps_apply.sh`, and the watchdog WARN.

Spec: project-docs/specs/box_hardening.md §5 BH-2 items 5 and 6, and
acceptance 5 and 6 (fix round 4, B3).

There is no test box, so every test here runs real bash against stubs:

- `systemctl show <unit> -p <Name> --value` answers from a props file.
- `sudo` runs the command, but maps each argument under `/etc/` into a fake
  root. The strict check reads the rollback through the REAL
  `scripts/bh2_rollback.sh status`, and that script reads the root-only ack
  through sudo. So the stub answers the read of `/etc/acb/bh2-rollback-ack`.
- `date -u +%s` answers a fake now, so the expiry is tested in time.

The strict check is the block between `# >>> bh2 helpers` and
`# <<< bh2 helpers` of `vps_apply.sh`, which holds definitions only. The tail
test runs the end of `vps_apply.sh` itself, from the strict check to the final
line, so a failure must stop the apply BEFORE the marker.

The watchdog tests run the whole `health-watchdog.sh`, with every service
answering "up". Only the BH-2 line changes between the cases.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APPLY = ROOT / "scripts" / "vps_apply.sh"
WATCHDOG = ROOT / "deploy" / "hostinger" / "health-watchdog.sh"
ROLLBACK_CONF = ROOT / "deploy" / "hostinger" / "rollback" / "acb-gateway-90-bh2-off.conf"

DROPIN = "etc/systemd/system/acb-gateway.service.d/90-bh2-off.conf"
ACK = "etc/acb/bh2-rollback-ack"
NOW = 1_800_000_000
HOUR = 3600

SANDBOXED = {"ActiveState": "active", "NoNewPrivileges": "yes", "ProtectSystem": "strict"}
ROLLED_BACK = {"ActiveState": "active", "NoNewPrivileges": "no", "ProtectSystem": "no"}


def _bash() -> str | None:
    b = shutil.which("bash")
    if not b or "system32" in b.lower():
        return None
    return b


needs_bash = pytest.mark.skipif(_bash() is None or shutil.which("date") is None,
                                reason="needs a POSIX bash and GNU date")

STUB_SUDO = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.sudo"
args=()
for a in "$@"; do
  case "$a" in
    /etc/*) args+=("$FAKE_ROOT$a") ;;
    *) args+=("$a") ;;
  esac
done
exec "${args[@]}"
"""

STUB_DATE = r"""#!/usr/bin/env bash
if [ "$*" = "-u +%s" ]; then echo "$FAKE_NOW"; exit 0; fi
exec "$REAL_DATE" "$@"
"""

#: show <unit> -p <Name> --value. A name that the props file does not hold
#: answers an empty line, as systemd does for an unset property.
STUB_SYSTEMCTL = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.systemctl"
case "$1" in
  show)
    grep -m1 "^$4=" "$STUB_PROPS" | cut -d= -f2- ;;
  is-active)
    exit "${STUB_ACTIVE_RC:-0}" ;;
esac
exit 0
"""

STUB_OK = "#!/usr/bin/env bash\nexit 0\n"
#: The watchdog probes with `curl -w '%{http_code}'`. Every probe answers 200.
STUB_CURL = "#!/usr/bin/env bash\nprintf '200'\n"
STUB_GIT = "#!/usr/bin/env bash\necho 0123456789abcdef0123456789abcdef01234567\n"


class Box:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.root = tmp_path / "root"
        self.root.mkdir()
        self.log = tmp_path / "log"
        self.props = tmp_path / "props"
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        for name, body in (("sudo", STUB_SUDO), ("date", STUB_DATE),
                           ("systemctl", STUB_SYSTEMCTL), ("curl", STUB_CURL),
                           ("sleep", STUB_OK), ("uv", STUB_OK), ("git", STUB_GIT)):
            self.stub(name, body)
        self.env = dict(
            os.environ,
            PATH=f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            FAKE_ROOT=self.root.as_posix(),
            FAKE_NOW=str(NOW),
            REAL_DATE=shutil.which("date") or "date",
            STUB_LOG=self.log.as_posix(),
            STUB_PROPS=self.props.as_posix(),
            APP_DIR=ROOT.as_posix(),
        )
        self.set_props(SANDBOXED)

    def stub(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text(body, encoding="utf-8", newline="\n")
        p.chmod(0o755)

    def set_props(self, props: dict[str, str]) -> None:
        self.props.write_text("".join(f"{k}={v}\n" for k, v in props.items()),
                              encoding="utf-8", newline="\n")

    def rollback(self, expires: int, *, conf: bool = True, ack: bool = True) -> None:
        """A rollback on the fake box, as `bh2_rollback.sh on` leaves it."""
        if conf:
            d = self.root / DROPIN
            d.parent.mkdir(parents=True, exist_ok=True)
            d.write_text(ROLLBACK_CONF.read_text(encoding="utf-8"), encoding="utf-8")
        if ack:
            a = self.root / ACK
            a.parent.mkdir(parents=True, exist_ok=True)
            a.write_text(f"EXPIRES_EPOCH={expires}\n", encoding="utf-8", newline="\n")

    def calls(self, tool: str) -> list[str]:
        p = Path(f"{self.log.as_posix()}.{tool}")
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    def bash(self, script: str, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run([_bash(), "-c", script], env=dict(self.env, **extra),
                              capture_output=True, text=True, encoding="utf-8",
                              timeout=120, stdin=subprocess.DEVNULL)


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def _block(begin: str, end: str) -> str:
    lines = APPLY.read_text(encoding="utf-8").splitlines()
    return "\n".join(lines[lines.index(begin): lines.index(end) + 1]) + "\n"


def _helpers(tmp_path: Path) -> Path:
    out = tmp_path / "bh2_helpers.sh"
    out.write_text(_block("# >>> bh2 helpers", "# <<< bh2 helpers"), encoding="utf-8",
                   newline="\n")
    return out


def _check(box: Box) -> subprocess.CompletedProcess:
    return box.bash(f'set -e; source "{_helpers(box.tmp).as_posix()}"; bh2_strict_check')


# ── The strict check (acceptance 5) ──────────────────────────────────────


@needs_bash
def test_it_passes_a_gateway_that_is_active_and_sandboxed(box: Box) -> None:
    r = _check(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "NoNewPrivileges=yes, ProtectSystem=strict" in r.stdout
    assert "WARN BH-2" not in r.stdout
    asked = [c for c in box.calls("systemctl") if c.startswith("show ")]
    assert asked == [f"show acb-gateway -p {p} --value"
                     for p in ("ActiveState", "NoNewPrivileges", "ProtectSystem")]


@needs_bash
@pytest.mark.parametrize("props", [
    {"NoNewPrivileges": "no"},
    {"NoNewPrivileges": ""},
    {"ProtectSystem": "full"},
    {"ProtectSystem": "yes"},
    {"ProtectSystem": "no"},
    {"ProtectSystem": ""},
    {"NoNewPrivileges": "no", "ProtectSystem": "no"},
])
def test_any_other_value_fails_with_no_rollback(box: Box, props: dict[str, str]) -> None:
    box.set_props({**SANDBOXED, **props})
    r = _check(box)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "no valid rollback" in r.stdout
    assert "WARN BH-2 rolled back" not in r.stdout


@needs_bash
@pytest.mark.parametrize("state", ["inactive", "failed", "activating", ""])
def test_a_gateway_that_is_not_active_fails_even_when_sandboxed(box: Box, state: str) -> None:
    box.set_props({**SANDBOXED, "ActiveState": state})
    r = _check(box)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "not active" in r.stdout


@needs_bash
def test_a_gateway_that_is_not_active_fails_even_with_a_valid_rollback(box: Box) -> None:
    box.rollback(NOW + 10 * HOUR)
    box.set_props({**ROLLED_BACK, "ActiveState": "inactive"})
    r = _check(box)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "not active" in r.stdout


@needs_bash
def test_a_valid_rollback_passes_and_prints_the_warn(box: Box) -> None:
    box.rollback(NOW + 10 * HOUR)
    box.set_props(ROLLED_BACK)
    r = _check(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARN BH-2 rolled back until" in r.stdout
    assert "a valid rollback holds it off" in r.stdout
    # The ack is root-only, so the read went through sudo (B2-3).
    assert "cat /etc/acb/bh2-rollback-ack" in box.calls("sudo")


@needs_bash
def test_a_valid_rollback_on_a_sandboxed_gateway_still_warns(box: Box) -> None:
    """While the rollback files are there, every run prints the WARN."""
    box.rollback(NOW + 10 * HOUR)
    r = _check(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARN BH-2 rolled back until" in r.stdout


@needs_bash
@pytest.mark.parametrize("expires", [NOW - 1, NOW, NOW - 72 * HOUR])
def test_a_rollback_with_a_date_in_the_past_fails(box: Box, expires: int) -> None:
    box.rollback(expires)
    box.set_props(ROLLED_BACK)
    r = _check(box)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "WARN BH-2 rolled back" not in r.stdout
    assert "gave 3" in r.stdout, r.stdout


@needs_bash
@pytest.mark.parametrize("half", ["conf", "ack"])
def test_a_half_rollback_fails(box: Box, half: str) -> None:
    box.rollback(NOW + 10 * HOUR, conf=half == "conf", ack=half == "ack")
    box.set_props(ROLLED_BACK)
    r = _check(box)
    assert r.returncode == 1, r.stdout + r.stderr


@needs_bash
def test_a_missing_rollback_script_is_no_rollback(box: Box) -> None:
    box.set_props(ROLLED_BACK)
    r = box.bash(f'set -e; source "{_helpers(box.tmp).as_posix()}"; bh2_strict_check',
                 BH2_ROLLBACK_SCRIPT=(box.tmp / "nope.sh").as_posix())
    assert r.returncode == 1, r.stdout + r.stderr


# ── The tail of vps_apply.sh: a failure stops the apply before the marker ─


def _tail() -> str:
    text = APPLY.read_text(encoding="utf-8")
    return text[text.index('echo "==> WS-49 BH-2: the strict check of the gateway sandbox"'):]


def _run_tail(box: Box) -> subprocess.CompletedProcess:
    marker = box.tmp / "marker"
    prelude = (
        f'set -e\nsource "{_helpers(box.tmp).as_posix()}"\n'
        f'record_applied_sha() {{ echo "$1" > "{marker.as_posix()}"; }}\n'
        'VPS_APPLY_SELF_SUM=x\n'
    )
    return box.bash(prelude + _tail())


@needs_bash
def test_the_apply_fails_before_the_marker_when_the_check_fails(box: Box) -> None:
    box.set_props({**SANDBOXED, "NoNewPrivileges": "no"})
    r = _run_tail(box)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "BH-2 STRICT CHECK FAILED" in r.stdout
    assert not (box.tmp / "marker").exists(), "a failed strict check wrote the marker"
    assert "Deployment complete" not in r.stdout


@needs_bash
@pytest.mark.parametrize(("props", "rollback", "want", "never"), [
    ({**ROLLED_BACK, "ActiveState": "inactive"}, True,
     "BH-2 STRICT CHECK FAILED: acb-gateway is not active ('inactive')", "no valid rollback is on"),
    ({**SANDBOXED, "ActiveState": "failed"}, False,
     "BH-2 STRICT CHECK FAILED: acb-gateway is not active ('failed')", "no valid rollback is on"),
    ({**SANDBOXED, "ProtectSystem": "full"}, False,
     "BH-2 STRICT CHECK FAILED: acb-gateway is not sandboxed, and no valid rollback is on",
     "not active"),
])
def test_the_failure_line_names_the_case(box: Box, props: dict[str, str], rollback: bool,
                                         want: str, never: str) -> None:
    """Verifier item 1. An inactive gateway with a valid rollback is NOT "no
    valid rollback". The deploy's failure line names the real reason."""
    if rollback:
        box.rollback(NOW + 10 * HOUR)
    box.set_props(props)
    r = _run_tail(box)
    assert r.returncode == 1, r.stdout + r.stderr
    fail = next(ln for ln in r.stdout.splitlines() if ln.startswith("BH-2 STRICT CHECK FAILED"))
    assert fail.startswith(want), fail
    assert never not in fail, fail


@needs_bash
def test_the_apply_reaches_the_marker_when_the_check_passes(box: Box) -> None:
    r = _run_tail(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (box.tmp / "marker").is_file()
    assert r.stdout.rstrip().endswith("==> Deployment complete")


@needs_bash
def test_the_apply_reaches_the_marker_under_a_valid_rollback(box: Box) -> None:
    box.rollback(NOW + 10 * HOUR)
    box.set_props(ROLLED_BACK)
    r = _run_tail(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "WARN BH-2 rolled back until" in r.stdout
    assert (box.tmp / "marker").is_file()


def test_a_tenant_cannot_write_a_bh2_name_into_env() -> None:
    """Verifier item 2 (R7). The deploy and the watchdog read BH2_* names. A
    tenant route that wrote BH2_ROLLBACK_SCRIPT into .env would pick the
    script that the strict check runs. env_guard refuses the BH2_ prefix."""
    import re

    from acb_common.env_guard import EnvWriteRefused, check_env_write, is_platform_env

    names: set[str] = set()
    for p in (APPLY, WATCHDOG, ROOT / "scripts" / "bh2_rollback.sh"):
        names |= set(re.findall(r"\$\{?(BH2_[A-Z_]+)", p.read_text(encoding="utf-8")))
    assert {"BH2_ROLLBACK_SCRIPT", "BH2_UNIT", "BH2_HOME", "BH2_PYTHON",
            "BH2_LOCK_WAIT"} <= names, names
    for n in sorted(names):
        assert is_platform_env(n), f"{n} is writable by a tenant route"
    with pytest.raises(EnvWriteRefused):
        check_env_write("BH2_ROLLBACK_SCRIPT", "/tmp/evil.sh")


def test_the_check_comment_names_the_retry_cost() -> None:
    """vps_pull.sh tries a sha at most 3 times, and each try restarts the
    gateway. The comment at the check must say so (spec item 5)."""
    head = _tail()[:2000]
    assert "MAX_FAILS" in head and "3 gateway restarts" in head


# ── ensure_gateway_rw_paths ──────────────────────────────────────────────


#: A .env that holds a DATABASE_URL, so the step does not refuse it.
GOOD_ENV = "A=1\nDATABASE_URL=postgresql://x/y\n"


def _ensure(box: Box, app: Path, home: Path) -> subprocess.CompletedProcess:
    helpers = _helpers(box.tmp).as_posix()
    return box.bash(f'set -e; source "{helpers}"; '
                    f'ensure_gateway_rw_paths "{app.as_posix()}" "{home.as_posix()}"')


@needs_bash
def test_the_rw_paths_step_makes_each_path_but_env(box: Box) -> None:
    """Fix round 1, P3-1 and P3-2. data/ and the two JSON files are made when
    absent, with the shape the gateway reads. The "-" home dirs are made, so
    they bind on a fresh box. A present file is never touched."""
    app, home = box.tmp / "app", box.tmp / "home"
    (app / "infra").mkdir(parents=True)
    (app / ".env").write_text(GOOD_ENV, encoding="utf-8")
    (app / "infra/provider_models_cache.json").write_text('{"kept": 1}\n', encoding="utf-8")
    home.mkdir()
    r = _ensure(box, app, home)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (app / "data").is_dir()
    assert (app / "apps/services/gateway/agents.json").read_text(encoding="utf-8") == "[]\n"
    assert (app / "infra/provider_models_cache.json").read_text(encoding="utf-8") == '{"kept": 1}\n'
    for d in (".acb/agents", ".copilot", ".cache/copilot"):
        assert (home / d).is_dir(), d
    assert "made " in r.stdout and "agents.json as []" in r.stdout
    (app / "infra/provider_models_cache.json").unlink()
    r = _ensure(box, app, home)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (app / "infra/provider_models_cache.json").read_text(encoding="utf-8") == "{}\n"
    r = _ensure(box, app, home)
    assert r.returncode == 0 and "made " not in r.stdout, r.stdout


@needs_bash
def test_the_rw_paths_step_refuses_a_missing_env(box: Box) -> None:
    app, home = box.tmp / "app", box.tmp / "home"
    app.mkdir()
    home.mkdir()
    r = _ensure(box, app, home)
    assert r.returncode == 1, r.stdout + r.stderr
    assert ".env is missing" in r.stdout


@needs_bash
@pytest.mark.parametrize("body", ["A=1\n", "A=1\nDATABASE_URL=\n", "A=1\n# DATABASE_URL=x\n", "DATAB"])
def test_a_short_env_stops_the_restart(box: Box, body: str) -> None:
    """Fix round 2, P2. A write that a failure cut short has lost its later
    lines. With no DATABASE_URL the restart would bring up a gateway that
    serves nothing, so the step refuses it, whatever the writer was."""
    app, home = box.tmp / "app", box.tmp / "home"
    app.mkdir()
    home.mkdir()
    (app / ".env").write_text(body, encoding="utf-8")
    r = _ensure(box, app, home)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "holds no DATABASE_URL" in r.stdout
    assert not (app / "data").exists(), "the step went on after the refusal"


@needs_bash
def test_a_write_list_path_that_cannot_be_made_stops_the_restart(box: Box) -> None:
    """Fix round 2, P3. The step runs under `|| {…}`, so `set -e` is off in
    it. A mkdir that fails must still return 1."""
    app, home = box.tmp / "app", box.tmp / "home"
    app.mkdir()
    home.mkdir()
    (app / ".env").write_text(GOOD_ENV, encoding="utf-8")
    (app / "data").write_text("a file where a dir must be\n", encoding="utf-8")
    helpers = _helpers(box.tmp).as_posix()
    r = box.bash(f'source "{helpers}"; ensure_gateway_rw_paths "{app.as_posix()}" '
                 f'"{home.as_posix()}" || exit 1; echo REACHED-THE-END')
    assert r.returncode == 1, r.stdout + r.stderr
    assert "REACHED-THE-END" not in r.stdout


# ── compile_bytecode (fix round 1, P2-3) ─────────────────────────────────


def _compile(box: Box, app: Path) -> subprocess.CompletedProcess:
    helpers = _helpers(box.tmp).as_posix()
    return box.bash(f'set -e; source "{helpers}"; compile_bytecode "{app.as_posix()}"',
                    BH2_PYTHON=Path(sys.executable).as_posix())


@needs_bash
def test_the_deploy_compiles_the_bytecode_that_the_gateway_cannot_write(box: Box) -> None:
    app = box.tmp / "app"
    for rel in (".venv/lib/site/pkg.py", "apps/svc/mod.py", "packages/p/m.py"):
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_text("X = 1\n", encoding="utf-8")
    (app / "apps/svc/node_modules").mkdir()
    (app / "apps/svc/node_modules/skip.py").write_text("X = 1\n", encoding="utf-8")
    r = _compile(box, app)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "compiled the bytecode" in r.stdout
    for d in (".venv/lib/site", "apps/svc", "packages/p"):
        assert list((app / d / "__pycache__").glob("*.pyc")), d
    assert not (app / "apps/svc/node_modules/__pycache__").exists()


@needs_bash
def test_a_file_that_does_not_compile_does_not_stop_the_deploy(box: Box) -> None:
    app = box.tmp / "app"
    for rel in (".venv/lib", "apps", "packages"):
        (app / rel).mkdir(parents=True, exist_ok=True)
    (app / "apps/bad.py").write_text("def (:\n", encoding="utf-8")
    (app / "apps/good.py").write_text("X = 1\n", encoding="utf-8")
    r = _compile(box, app)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "non-fatal" in r.stdout
    assert list((app / "apps/__pycache__").glob("good*.pyc"))


def test_the_compile_runs_before_the_gateway_restart_in_timestamp_mode() -> None:
    lines = [ln for ln in APPLY.read_text(encoding="utf-8").splitlines()
             if not ln.lstrip().startswith("#")]
    comp = lines.index('compile_bytecode "$APP_DIR"')
    ensure = next(i for i, ln in enumerate(lines) if ln.startswith('ensure_gateway_rw_paths "$APP_DIR"'))
    # WS-49 BH-6: the restart sits in an if/else (step 4), so it is indented.
    restart = next(i for i, ln in enumerate(lines) if ln.strip() == "sudo systemctl restart acb-gateway")
    assert comp < ensure < restart
    block = _block("# >>> bh2 helpers", "# <<< bh2 helpers")
    fn = block[block.index("compile_bytecode() {"):]
    assert "--invalidation-mode timestamp" in fn
    assert '"$app/.venv/lib" "$app/apps" "$app/packages"' in fn
    assert 'sudo -u "$owner"' in fn, "root must not leave root-owned __pycache__"


# ── The watchdog WARN (acceptance 6) ─────────────────────────────────────

STUB_STATUS = r"""#!/usr/bin/env bash
[ "$1" = "status" ] || exit 2
printf '%s\n' "$STUB_STATUS_OUT"
exit "$STUB_STATUS_RC"
"""


def _watchdog(box: Box, **extra: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    logdir = box.tmp / "wdlog"
    env = dict(WATCHDOG_LOG_DIR=logdir.as_posix(), **extra)
    r = subprocess.run([_bash(), WATCHDOG.as_posix()], env=dict(box.env, **env),
                       capture_output=True, text=True, encoding="utf-8", timeout=120,
                       stdin=subprocess.DEVNULL)
    log = logdir / "health-watchdog.log"
    lines = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return r, lines


def _bh2_lines(lines: list[str]) -> list[str]:
    return [ln for ln in lines if "BH-2" in ln]


@needs_bash
@pytest.mark.parametrize(("rc", "out", "want"), [
    ("0", "BH-2 rollback: on, expires 2027-01-15T08:00:00Z\n"
          "WARN BH-2 rolled back until 2027-01-15T08:00:00Z",
     "WARN BH-2 rolled back until 2027-01-15T08:00:00Z"),
    ("1", "BH-2 rollback: off", None),
    ("3", "BH-2 rollback: EXPIRED (expired at 2027-01-15T08:00:00Z)",
     "WARN BH-2 rollback is not valid (status 3): BH-2 rollback: EXPIRED"),
])
def test_the_watchdog_logs_the_rollback_state(box: Box, rc: str, out: str,
                                              want: str | None) -> None:
    status = box.tmp / "bh2_status.sh"
    status.write_text(STUB_STATUS, encoding="utf-8", newline="\n")
    r, lines = _watchdog(box, BH2_ROLLBACK_SCRIPT=status.as_posix(),
                         STUB_STATUS_RC=rc, STUB_STATUS_OUT=out)
    assert r.returncode == 0, r.stdout + r.stderr
    got = _bh2_lines(lines)
    if want is None:
        assert got == [], got
    else:
        assert len(got) == 1, got
        assert want in got[0], got
    # The WARN is not a failure: every unit and probe is up.
    assert any("SUMMARY restarts=0 still_failing=0" in ln for ln in lines), lines


@needs_bash
def test_the_watchdog_reads_the_real_rollback_script_by_default(box: Box) -> None:
    """No override: the watchdog finds scripts/bh2_rollback.sh from its own
    path, and that script reads the fake root through the stub sudo."""
    r, lines = _watchdog(box)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _bh2_lines(lines) == [], lines
    box.rollback(NOW + 10 * HOUR)
    r, lines = _watchdog(box)
    assert r.returncode == 0, r.stdout + r.stderr
    got = _bh2_lines(lines)
    assert len(got) == 1 and "WARN BH-2 rolled back until" in got[0], got


def test_the_watchdog_unit_names_the_root_copy_of_the_rollback_script() -> None:
    """WS-49 BH-6. The unit runs the FLAT root copy of the watchdog, and from
    there `../../scripts/bh2_rollback.sh` is not a file. So the unit names
    the root copy of the rollback script, and the copy holds it. The checkout
    default above stays for a run from the checkout. Mutation: drop the
    Environment= line, and this goes red."""
    unit = (ROOT / "deploy/hostinger/acb-health-watchdog.service").read_text(encoding="utf-8")
    keys = [ln for ln in unit.splitlines() if ln.startswith(("ExecStart=", "Environment="))]
    assert keys == [
        "ExecStart=/bin/bash /usr/local/lib/acb/health-watchdog.sh",
        "Environment=BH2_ROLLBACK_SCRIPT=/usr/local/lib/acb/bh2_rollback.sh",
    ], keys
    copy = (ROOT / "deploy/hostinger/root_lib_files.txt").read_text(encoding="utf-8").splitlines()
    assert "scripts/bh2_rollback.sh bh2_rollback.sh" in copy
    assert "deploy/hostinger/health-watchdog.sh health-watchdog.sh" in copy


@needs_bash
def test_the_watchdog_warns_when_the_rollback_script_is_missing(box: Box) -> None:
    r, lines = _watchdog(box, BH2_ROLLBACK_SCRIPT=(box.tmp / "nope.sh").as_posix())
    assert r.returncode == 0, r.stdout + r.stderr
    got = _bh2_lines(lines)
    assert len(got) == 1 and "WARN BH-2 rollback is not valid" in got[0], got


# ── Task 5675: memory pressure and the memory alert ──────────────────────
#
# acb-customer-console grew to 5.8 GB on a 7.9 GB box, and the watchdog then
# restarted the gateway. These tests run the whole watchdog with a fake
# /proc/meminfo, a fake unit list and a fake MemoryCurrent per unit. Every
# probe answers 200, so only the memory block can restart a unit.

MEM_SYSTEMCTL = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.systemctl"
case "$1" in
  list-units)
    cat "$STUB_UNITS" ;;
  show)
    if [ "$3" = "-p" ] && [ "$4" = "MemoryCurrent" ]; then
      grep -m1 "^$2=" "$STUB_MEM" | cut -d= -f2-
    elif [ "$3" = "-p" ] && [ "$4" = "MemoryMax" ]; then
      grep -m1 "^$2=" "$STUB_MAX" 2>/dev/null | cut -d= -f2-
    elif [ "$3" = "-p" ] && [ "$4" = "Result" ]; then
      grep -m1 "^$2=" "$STUB_RESULT" 2>/dev/null | cut -d= -f2-
    elif [ "$3" = "ActiveEnterTimestamp" ] && [ "$5" = "${STUB_YOUNG:-}" ]; then
      date '+%Y-%m-%d %H:%M:%S'
    fi ;;
esac
exit 0
"""

STUB_LOGGER = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.logger"
"""

#: journalctl -u <unit> --since -<window> --no-pager -o cat. It answers the
#: lines of the fake journal that start with "<unit>: ".
STUB_JOURNALCTL = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.journalctl"
[ "$1" = "-u" ] || exit 0
# exec: a SIGPIPE kills this process as it kills a real journalctl, so the
# status is 141 and not a masked 0.
exec grep "^$2: " "$STUB_JOURNAL"
"""

KB = 1024
MIB = 1024 * 1024
#: The production box: 7.9 GB.
TOTAL_KB = 8_000_000
RUNNING = ("acb-gateway.service", "acb-customer-console.service", "acb-workbench.service",
           "acb-health-watchdog.service")


def _mem_box(box: Box, *, avail_pct: int, mem: dict[str, int],
             limits: dict[str, str] | None = None, results: dict[str, str] | None = None,
             journal: list[str] | None = None) -> dict[str, str]:
    """A box with this free memory and these MemoryCurrent values, in bytes.
    `limits` is MemoryMax, `results` is Result, and `journal` holds the lines
    that `journalctl -u <unit> -o cat` prints, each "<unit>: <text>"."""
    box.stub("systemctl", MEM_SYSTEMCTL)
    box.stub("logger", STUB_LOGGER)
    box.stub("journalctl", STUB_JOURNALCTL)
    extra = {}
    for name, data in (("STUB_MAX", limits), ("STUB_RESULT", results)):
        f = box.tmp / name.lower()
        f.write_text("".join(f"{u}={v}\n" for u, v in (data or {}).items()),
                     encoding="utf-8", newline="\n")
        extra[name] = f.as_posix()
    jf = box.tmp / "journal"
    jf.write_text("".join(f"{ln}\n" for ln in journal or []), encoding="utf-8", newline="\n")
    extra["STUB_JOURNAL"] = jf.as_posix()
    meminfo = box.tmp / "meminfo"
    meminfo.write_text(f"MemTotal:       {TOTAL_KB} kB\nMemFree:          1000 kB\n"
                       f"MemAvailable:   {TOTAL_KB * avail_pct // 100} kB\n",
                       encoding="utf-8", newline="\n")
    units = box.tmp / "units"
    units.write_text("".join(f"{u} loaded active running x\n" for u in RUNNING),
                     encoding="utf-8", newline="\n")
    current = box.tmp / "memory"
    current.write_text("".join(f"{u}={b}\n" for u, b in mem.items()),
                       encoding="utf-8", newline="\n")
    return dict(WATCHDOG_MEMINFO=meminfo.as_posix(), STUB_UNITS=units.as_posix(),
                STUB_MEM=current.as_posix(), **extra)


def _pct(p: int) -> int:
    """p % of the fake RAM, in bytes."""
    return TOTAL_KB * KB * p // 100


def _restarts(box: Box) -> list[str]:
    return [c for c in box.calls("systemctl") if c.startswith("restart ")]


#: The incident: the Console at 5.8 GB, the gateway at 986 MB.
INCIDENT = {
    "acb-gateway.service": 986 * MIB,
    "acb-customer-console.service": 5800 * MIB,
    "acb-workbench.service": 400 * MIB,
    "acb-health-watchdog.service": 9 * MIB,
}


@needs_bash
def test_pressure_restarts_the_largest_unit_and_not_the_gateway(box: Box) -> None:
    env = _mem_box(box, avail_pct=4, mem=INCIDENT)
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == ["restart acb-customer-console.service"], box.calls("systemctl")
    action = [ln for ln in lines if "ACTION  memory pressure" in ln]
    assert len(action) == 1, lines
    assert "acb-customer-console.service" in action[0]
    assert f"MemoryCurrent={5800 * MIB}" in action[0]
    # The gateway probe still runs, answers 200, and restarts nothing.
    assert any("OK      gateway responding (HTTP 200)" in ln for ln in lines), lines
    assert any("SUMMARY restarts=1 still_failing=0" in ln for ln in lines), lines
    # The act reaches journald under the fixed tag.
    tagged = box.calls("logger")
    assert any(t.startswith("-t acb-mem-alert") and "ACTION  memory pressure" in t
               for t in tagged), tagged


#: A sleep that never waits. It logs the call, and it swaps in the second
#: reading of /proc/meminfo when the test gives one.
STUB_SLEEP_SWAP = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$STUB_LOG.sleep"
[ -n "${STUB_MEMINFO_AFTER:-}" ] && cp "$STUB_MEMINFO_AFTER" "$WATCHDOG_MEMINFO"
exit 0
"""


def _second_reading(box: Box, env: dict[str, str], avail_pct: int) -> dict[str, str]:
    """The meminfo that the watchdog reads after its wait (task 6076)."""
    box.stub("sleep", STUB_SLEEP_SWAP)
    after = box.tmp / "meminfo_after"
    after.write_text(f"MemTotal:       {TOTAL_KB} kB\nMemFree:          1000 kB\n"
                     f"MemAvailable:   {TOTAL_KB * avail_pct // 100} kB\n",
                     encoding="utf-8", newline="\n")
    return dict(env, STUB_MEMINFO_AFTER=after.as_posix())


@needs_bash
def test_one_low_reading_alerts_but_does_not_restart(box: Box) -> None:
    """Task 6076. Two scans can make a short dip. The second reading is fine."""
    env = _second_reading(box, _mem_box(box, avail_pct=4, mem=INCIDENT), avail_pct=30)
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == [], box.calls("systemctl")
    assert any("PRESSURE memory available 4%" in ln for ln in lines), lines
    assert any("memory pressure was short" in ln for ln in lines), lines
    assert box.calls("sleep") == ["35"], box.calls("sleep")
    assert any(t.startswith("-t acb-mem-alert") and "PRESSURE" in t
               for t in box.calls("logger")), box.calls("logger")


@needs_bash
def test_two_low_readings_restart_the_largest_unit(box: Box) -> None:
    """Task 6076. Both readings are under the floor, so the restart runs."""
    env = _second_reading(box, _mem_box(box, avail_pct=4, mem=INCIDENT), avail_pct=5)
    r, _ = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == ["restart acb-customer-console.service"], box.calls("systemctl")
    assert box.calls("sleep")[0] == "35", box.calls("sleep")


def test_the_recheck_wait_fits_the_unit_and_the_timer() -> None:
    """Task 6076. The wait is past the 28 s OCR read, and under the unit and timer."""
    src = WATCHDOG.read_text(encoding="utf-8")
    assert 'WATCHDOG_MEM_RECHECK_SECONDS:-35' in src
    root = WATCHDOG.parent
    service = (root / "acb-health-watchdog.service").read_text(encoding="utf-8")
    timer = (root / "acb-health-watchdog.timer").read_text(encoding="utf-8")
    assert "TimeoutStartSec=600" in service
    assert "OnUnitActiveSec=10min" in timer


@needs_bash
def test_a_unit_over_60_percent_raises_the_alert_with_the_fixed_tag(box: Box) -> None:
    """Acceptance 5. The alert is a log line, never a restart: here the box
    has free memory, so nothing restarts."""
    env = _mem_box(box, avail_pct=30, mem={
        "acb-gateway.service": _pct(10), "acb-customer-console.service": _pct(61)})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    alerts = [ln for ln in lines if "MEMALERT" in ln]
    assert len(alerts) == 1, lines
    assert "unit=acb-customer-console.service" in alerts[0] and "61% of RAM" in alerts[0]
    assert any(t.startswith("-t acb-mem-alert") and "MEMALERT" in t
               for t in box.calls("logger")), box.calls("logger")
    assert _restarts(box) == []


@needs_bash
def test_a_unit_under_60_percent_raises_no_alert(box: Box) -> None:
    env = _mem_box(box, avail_pct=30, mem={"acb-customer-console.service": _pct(59)})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not [ln for ln in lines if "MEMALERT" in ln], lines
    assert box.calls("logger") == []
    assert any("OK      memory available 30%" in ln for ln in lines), lines


@needs_bash
def test_no_pressure_means_no_restart_however_large_a_unit_is(box: Box) -> None:
    env = _mem_box(box, avail_pct=11, mem=INCIDENT)
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == []
    assert any("SUMMARY restarts=0 still_failing=0" in ln for ln in lines), lines


@needs_bash
def test_pressure_from_outside_the_acb_units_restarts_nothing(box: Box) -> None:
    """The largest acb-* unit holds under 20 % of RAM, so the memory is
    elsewhere. A restart would only cut its users."""
    env = _mem_box(box, avail_pct=3, mem={
        "acb-gateway.service": _pct(19), "acb-customer-console.service": _pct(5)})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == []
    assert any("largest acb-* unit acb-gateway.service holds only 19%" in ln
               for ln in lines), lines


@needs_bash
def test_pressure_leaves_a_unit_in_its_startup_grace(box: Box) -> None:
    env = _mem_box(box, avail_pct=4, mem=INCIDENT)
    r, lines = _watchdog(box, STUB_YOUNG="acb-customer-console.service", **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == []
    assert any("WAIT    memory pressure" in ln for ln in lines), lines


@needs_bash
def test_a_dry_run_names_the_unit_and_restarts_nothing(box: Box) -> None:
    env = _mem_box(box, avail_pct=4, mem=INCIDENT)
    logdir = box.tmp / "wdlog"
    r = subprocess.run([_bash(), WATCHDOG.as_posix(), "--dry-run"],
                       env=dict(box.env, WATCHDOG_LOG_DIR=logdir.as_posix(), **env),
                       capture_output=True, text=True, encoding="utf-8", timeout=120,
                       stdin=subprocess.DEVNULL)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = (logdir / "health-watchdog.log").read_text(encoding="utf-8").splitlines()
    assert any("DRYRUN  would restart acb-customer-console.service for memory" in ln
               for ln in lines), lines
    assert _restarts(box) == []


@needs_bash
def test_the_watchdog_never_picks_itself_or_a_unit_with_no_number(box: Box) -> None:
    """The watchdog is the largest here, and the Console reports the max
    uint64 that means no accounting. Neither is a candidate."""
    env = _mem_box(box, avail_pct=4, mem={
        "acb-health-watchdog.service": _pct(70),
        "acb-customer-console.service": 18446744073709551615,
        "acb-gateway.service": _pct(30)})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _restarts(box) == ["restart acb-gateway.service"], box.calls("systemctl")
    assert not [ln for ln in lines if "MEMALERT" in ln], lines


#: The capped Console: MemoryMax=2G, about 26 % of the fake RAM.
CONSOLE_MAX = 2 * 1024 ** 3


def _alerts(lines: list[str]) -> list[str]:
    return [ln for ln in lines if "MEMALERT" in ln]


@needs_bash
def test_a_unit_at_80_percent_of_its_own_limit_raises_the_alert(box: Box) -> None:
    """Review P2 (task 5675). The capped Console never reaches 60 % of RAM, so
    the alert also reads its own MemoryMax. No pressure, so no restart."""
    env = _mem_box(box, avail_pct=40, mem={"acb-customer-console.service": CONSOLE_MAX * 81 // 100},
                   limits={"acb-customer-console.service": str(CONSOLE_MAX),
                           "acb-gateway.service": "infinity"})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    got = _alerts(lines)
    assert len(got) == 1, lines
    assert "unit=acb-customer-console.service" in got[0]
    assert f"of its MemoryMax={CONSOLE_MAX}, limit 80%" in got[0]
    assert any(t.startswith("-t acb-mem-alert") and "MemoryMax" in t
               for t in box.calls("logger")), box.calls("logger")
    assert _restarts(box) == []


@needs_bash
def test_a_unit_under_80_percent_of_its_limit_or_with_no_limit_raises_no_alert(box: Box) -> None:
    env = _mem_box(box, avail_pct=40, mem={
        "acb-customer-console.service": CONSOLE_MAX * 79 // 100,
        "acb-gateway.service": _pct(30)},
        limits={"acb-customer-console.service": str(CONSOLE_MAX),
                "acb-gateway.service": "infinity"})
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _alerts(lines) == [], lines


@needs_bash
@pytest.mark.parametrize("how", ["result", "journal"])
def test_an_oom_kill_raises_the_alert_and_never_a_restart(box: Box, how: str) -> None:
    """Review P2 (task 5675). An OOM kill at MemoryMax is the cap working, and
    Restart=always starts the unit again. The alert says it happened. The
    journal case is the one that matters: the restart resets Result."""
    unit = "acb-customer-console.service"
    env = _mem_box(
        box, avail_pct=40, mem={unit: 300 * MIB},
        results={unit: "oom-kill"} if how == "result" else {unit: "success"},
        journal=[f"{unit}: A process of this unit has been killed by the OOM killer.",
                 f"{unit}: Failed with result 'oom-kill'."] if how == "journal" else [])
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    got = _alerts(lines)
    assert len(got) == 1 and f"unit={unit} lost a process to an OOM kill" in got[0], lines
    assert any(t.startswith("-t acb-mem-alert") and "OOM kill" in t
               for t in box.calls("logger")), box.calls("logger")
    assert _restarts(box) == []
    if how == "journal":
        assert any(c.startswith(f"-u {unit} --since -10min") for c in box.calls("journalctl"))


@needs_bash
@pytest.mark.parametrize("after", [
    [],  # a child died, and the gateway serves on
    ["acb-gateway.service: Main process exited, code=killed, status=9/KILL",
     "acb-gateway.service: Failed with result 'signal'."],  # the gateway died
])
def test_an_oom_kill_under_oompolicy_continue_still_raises_the_alert(
    box: Box, after: list[str],
) -> None:
    """Task 6040. The gateway has OOMPolicy=continue, so systemd never gives it
    Result=oom-kill. These are the lines of systemd 255, as measured."""
    unit = "acb-gateway.service"
    env = _mem_box(
        box, avail_pct=40, mem={unit: 900 * MIB}, results={unit: "success"},
        journal=[f"{unit}: A process of this unit has been killed by the OOM killer.", *after])
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    got = _alerts(lines)
    assert len(got) == 1 and f"unit={unit} lost a process to an OOM kill" in got[0], lines
    assert _restarts(box) == []


@needs_bash
def test_the_words_of_a_log_line_are_no_oom_alert(box: Box) -> None:
    """Task 6040. The gateway writes to the same journal. Only the whole
    sentence of systemd counts, and not words that a log line holds."""
    unit = "acb-gateway.service"
    env = _mem_box(box, avail_pct=40, mem={unit: 900 * MIB}, results={unit: "success"},
                   journal=[f"{unit}: attachment.read text='it was killed by the OOM killer'"])
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _alerts(lines) == [], lines


@needs_bash
def test_a_clean_journal_raises_no_oom_alert(box: Box) -> None:
    unit = "acb-customer-console.service"
    env = _mem_box(box, avail_pct=40, mem={unit: 300 * MIB}, results={unit: "success"},
                   journal=[f"{unit}: Started Metorite Customer Console (FastAPI).",
                            "acb-gateway.service: Failed with result 'exit-code'."])
    r, lines = _watchdog(box, **env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _alerts(lines) == [], lines


@needs_bash
def test_an_oom_kill_in_a_long_journal_is_still_seen(box: Box) -> None:
    """Round 3 (task 5675). The OOM line comes first, and then far more than a
    pipe buffer (64 KB) of other lines. `journalctl | grep -q` under pipefail
    returned 141 here: grep stopped early, and journalctl got SIGPIPE. So the
    watchdog read a busy unit as "no OOM kill". Three runs, each must see it."""
    unit = "acb-customer-console.service"
    noise = [f"{unit}: INFO request {i} served in 12 ms " + "x" * 60 for i in range(4000)]
    assert sum(len(ln) + 1 for ln in noise) > 300_000
    env = _mem_box(box, avail_pct=40, mem={unit: 300 * MIB}, results={unit: "success"},
                   journal=[f"{unit}: Failed with result 'oom-kill'.", *noise])
    for _ in range(3):
        r, lines = _watchdog(box, **env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert any(f"unit={unit} lost a process to an OOM kill" in ln for ln in lines), lines[-5:]
        (box.tmp / "wdlog" / "health-watchdog.log").unlink()
