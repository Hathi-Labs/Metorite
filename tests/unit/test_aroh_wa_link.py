"""AROH-WA (task 6398): the WhatsApp link service on Aroh production.

The Aroh deploy (``deploy/gcp/``) builds and runs ``apps/services/wa_group_trial``
on the VM, with no SSH, behind ONE switch: the metadata key ``aroh-wa-link``
(``AROH_WA_LINK`` of the conf file). These fences hold:

1. The switch: ``infra.sh`` always writes it, ``gcp.conf`` says ``off`` and
   ``gcp.prod.conf`` says ``on``.
2. The install step: ``deploy.sh`` calls ``wa_link.sh apply`` after the
   gateway and the edge, in the phases ``all`` and ``after``. ``wa_link.sh``
   gives the shared script the ROOT clone, writes no app env line through it,
   and installs the Aroh drop-in. Run with fakes, it starts the unit only on
   ``on``, stops a unit on ``off``, never fails the deploy, and prints one
   ``AROH-WA`` line with no secret in it.
3. The secret line: the render writes ``WA_GROUP_TRIAL_SECRET`` of the gateway
   at each render from the env file of the service, empty while ``off``. The
   shared script keeps a key and a secret that exist, so a boot and a
   release keep a paired number paired.
4. The metadata server: the drop-in denies it, and ``apply`` refuses to start
   a unit without the deny.

``tests/unit/test_wa_trial_isolation.py`` keeps the rules of Metorite
production: ``deploy.sh`` and ``bootstrap.sh`` of both deploys never name the
service, and the shared script never enables it.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
HOSTINGER = ROOT / "deploy" / "hostinger"
WA_LINK = GCP / "wa_link.sh"
SHARED = HOSTINGER / "wa_group_trial.sh"
DROPIN = GCP / "units" / "acb-wa-group-trial.service.d" / "60-aroh-wa-link.conf"
SHA = "c" * 40
# A fake secret, built at run time so that no literal reaches the secret scan.
SECRET = "ab" * 32


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _code(text: str) -> str:
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _bash4() -> str | None:
    """A bash with maps (4 or later): the render needs one. None when absent."""
    for cand in (shutil.which("bash"), "/opt/homebrew/bin/bash", "/usr/local/bin/bash", "/bin/bash"):
        if not cand or not Path(cand).exists():
            continue
        r = subprocess.run([cand, "-c", "declare -A m=()"], capture_output=True, timeout=10)
        if r.returncode == 0:
            return cand
    return None


BASH = _bash4()
needs_bash4 = pytest.mark.skipif(BASH is None, reason="needs bash 4 or later")


# ── 1. The switch ────────────────────────────────────────────────────────────


def test_infra_always_writes_the_switch_and_checks_it():
    infra = _read(GCP / "infra.sh")
    assert 'AROH_WA_LINK="${AROH_WA_LINK:-}"' in infra
    assert 'case "$AROH_WA_LINK" in ""|on|off) ;; *) fail "AROH_WA_LINK must be on or off" ;; esac' in infra
    # Always written: `configure` merges keys, so a key left out keeps an old on.
    assert 'm="$m,aroh-wa-link=${AROH_WA_LINK:-off}"' in infra


def test_the_test_stack_is_off_and_production_is_on():
    assert re.findall(r"^AROH_WA_LINK=(\S*)", _read(GCP / "gcp.conf"), re.M) == ["off"]
    assert re.findall(r"^AROH_WA_LINK=(\S*)", _read(GCP / "gcp.prod.conf"), re.M) == ["on"]


def test_the_readme_names_the_key_and_the_evidence_line():
    readme = _read(GCP / "README.md")
    assert "| `aroh-wa-link` | `off` (always written) |" in readme
    assert "## 5e. The WhatsApp link service" in readme
    # The serial grep of §12 shows the AROH-WA line.
    assert re.search(r"get-serial-port-output aroh-prod-1 [^\n]*AROH-\([^)]*\bWA\b", readme)
    assert "A rebuilt VM" in readme


# ── 2. The install step ──────────────────────────────────────────────────────


def test_deploy_runs_the_service_after_the_gateway_and_never_fails_on_it():
    deploy = _read(GCP / "deploy.sh")
    call = 'bash "$GCP_DIR/wa_link.sh" apply || printf \'AROH-WA state=failed reason=script rc=%s\\n\' "$?"'
    assert deploy.count(call) == 1, "deploy.sh lost the install step of the WhatsApp link service"
    at = deploy.index(call)
    # After the gateway (step 7), the edge and step 7b. Before the seed.
    assert deploy.index("wait_ready acb-gateway http://127.0.0.1:8080/health") < at
    assert deploy.index("printf 'AROH-EDGE state=") < at
    assert deploy.index('bash "$GCP_DIR/cc_key.sh" retire') < at < deploy.index("# ── 8. The demo seed")
    # Not inside the block of the phases all and build only, and not inside
    # the block of the phase all only: the phase after runs it too.
    for opener, closer in (('if [ "$phase" != after ]; then', "fi  # phase != after"),
                           ('if [ "$phase" = all ]; then\nsystemctl restart acb-workbench', "fi  # phase all: the two")):
        a, b = deploy.index(opener), deploy.index(closer)
        assert not (a < at < b), opener


def test_wa_link_uses_the_root_clone_and_the_aroh_dropin():
    text = _code(_read(WA_LINK))
    assert 'APP_DIR="$SRC" WA_APP_ENV=none WA_UNIT_DROPINS="$WA_DROPINS"' in text
    assert 'WA_SHARED="$HOSTINGER_DIR/wa_group_trial.sh"' in text
    assert 'WA_DROPINS="$GCP_DIR/units/acb-wa-group-trial.service.d"' in text
    assert "require_aroh_vm" in text
    # The switch comes first. The build, the enable and the restart follow it.
    apply = text[text.index("cmd_apply() {"):]
    assert apply.index("sw=\"$(switch)\"") < apply.index("shared install")
    assert apply.index("shared install") < apply.index("systemctl show -p IPAddressDeny")
    assert apply.index("systemctl show -p IPAddressDeny") < apply.index('systemctl enable "$WA_UNIT"')
    assert apply.index('systemctl enable "$WA_UNIT"') < apply.index('systemctl restart "$WA_UNIT"')
    assert 'systemctl disable --now "$WA_UNIT"' in apply


def test_the_shared_script_takes_the_two_settings_and_names_no_aroh_path():
    shared = _read(SHARED)
    code = _code(shared)
    assert 'app_env="${WA_APP_ENV:-$APP_DIR/.env}"' in code
    assert 'if [ "$app_env" != none ] && [ -f "$app_env" ]' in code
    assert 'dropins="${WA_UNIT_DROPINS:-}"' in code
    assert "  files) make_files ;;" in code
    assert "deploy/gcp" not in shared, "a Metorite deploy file names deploy/gcp/"
    # The release of Metorite production is the same: only when enabled.
    release = code[code.index("  release)"):]
    assert release.index('systemctl is-enabled --quiet "$unit"') < release.index("build_binary")


def test_the_dropin_denies_the_metadata_server_and_hides_the_aroh_paths():
    text = _read(DROPIN)
    assert "IPAddressDeny=169.254.169.254/32 fd20:ce::254/128" in text
    hidden = " ".join(re.findall(r"^InaccessiblePaths=(.*)$", text, re.M)).split()
    for p in ("-/opt/aroh", "-/etc/aroh", "-/run/aroh", "-/usr/local/lib/aroh"):
        assert p in hidden, p
    # It adds. It resets no sandbox line of the Hostinger unit.
    assert not re.search(r"^[A-Za-z]+=$", text, re.M)


def test_the_aroh_lists_of_units_stay_apart():
    """The unit is not in units.sh LIVE_UNITS or the UNITS of bootstrap.sh: a
    box with the switch off has no such unit, and both lists act on every
    name in them. It is on the status list of the ops agent only."""
    assert "wa-group-trial" not in _read(GCP / "units.sh")
    assert "wa-group-trial" not in _read(GCP / "bootstrap.sh")
    agent = _read(GCP / "aroh-ops-agent.sh")
    units = re.search(r'^UNITS="([^"]*)"', agent, re.M)
    assert units and "acb-wa-group-trial" in units.group(1).split()
    assert "acb-wa-group-trial" not in _read(GCP / "release_request.py")


# ── wa_link.sh with fakes ────────────────────────────────────────────────────

_SYSTEMCTL = r"""#!/bin/bash
printf 'systemctl %s\n' "$*" >> "$WA_LOG"
st="$WA_TMP/active"
case "$1" in
  is-enabled) [ -f "$WA_TMP/enabled" ]; exit $? ;;
  is-active)
    q=""; [ "$2" = --quiet ] && q=1
    if [ -f "$st" ]; then [ -n "$q" ] || echo active; exit 0; fi
    [ -n "$q" ] || echo inactive; exit 3 ;;
  show)
    case "$*" in
      *IPAddressDeny*) printf '%s\n' "${FAKE_DENY-169.254.169.254/32 fd20:ce::254/128}" ;;
      *ExecMainStatus*) echo 78 ;;
    esac ;;
  enable) touch "$WA_TMP/enabled" ;;
  disable) rm -f "$WA_TMP/enabled"; [ "$2" = --now ] && rm -f "$st"; exit 0 ;;
  restart) [ -n "${FAKE_START_FAIL:-}" ] && { rm -f "$st"; exit 0; }; touch "$st" ;;
  stop) rm -f "$st" ;;
esac
exit 0
"""

_SYSTEMD_RUN = r"""#!/bin/bash
printf 'systemd-run %s\n' "$*" >> "$WA_LOG"
case "$*" in
  *IPAddressDeny=169.254.169.254/32\ fd20:ce::254/128*) ;;
  *) echo "probe without the deny" >&2; exit 99 ;;
esac
case "$*" in
  *http://169.254.169.254/*) exit "${FAKE_MD_RC:-7}" ;;
  *) printf '%s' "${FAKE_HTTP:-200}" ;;
esac
"""

_TIMEOUT = r"""#!/bin/bash
# timeout [-k N] SECONDS CMD...: the fake runs CMD at once.
[ "$1" = -k ] && shift 2
shift
exec "$@"
"""

# The shared script of the test: it logs its call, and `files` writes the env.
_SHARED = r"""#!/bin/bash
printf 'shared %s APP_DIR=%s WA_APP_ENV=%s WA_UNIT_DROPINS=%s\n' "$1" "$APP_DIR" "$WA_APP_ENV" "$WA_UNIT_DROPINS" >> "$WA_LOG"
case "$1" in
  files)
    mkdir -p "$AROH_WA_ETC"
    [ -s "$AROH_WA_ETC/env" ] || printf 'WA_GROUP_TRIAL_GATEWAY=http://127.0.0.1:8080\nWA_GROUP_TRIAL_SECRET=%s\n' "$FAKE_SECRET" > "$AROH_WA_ETC/env"
    echo "notes on stdout" ;;
  install) echo "installed. Nothing runs yet."; exit "${FAKE_INSTALL_RC:-0}" ;;
esac
"""


def _exe(p: Path, text: str) -> None:
    p.write_text(text, encoding="utf-8", newline="\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _wa_box(tmp: Path) -> dict[str, Path]:
    """A fake root clone: wa_link.sh beside a lib.sh that sources the real one
    and then points every path at the temp folder."""
    src = tmp / "src"
    gcp = src / "deploy" / "gcp"
    hst = src / "deploy" / "hostinger"
    gcp.mkdir(parents=True)
    hst.mkdir(parents=True)
    shutil.copy(WA_LINK, gcp / "wa_link.sh")
    _exe(hst / "wa_group_trial.sh", _SHARED)
    app = tmp / "app"
    app.mkdir()
    etc = tmp / "etc"
    state = tmp / "state"
    bindir = tmp / "bin"
    bindir.mkdir()
    for name, text in (("systemctl", _SYSTEMCTL), ("systemd-run", _SYSTEMD_RUN), ("timeout", _TIMEOUT),
                       ("sleep", "#!/bin/bash\nexit 0\n")):
        _exe(bindir / name, text)
    (gcp / "lib.sh").write_text(
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"SRC='{src.as_posix()}'\n"
        f"GCP_DIR='{gcp.as_posix()}'\n"
        f"HOSTINGER_DIR='{hst.as_posix()}'\n"
        f"APP='{app.as_posix()}'\n"
        "require_aroh_vm() { :; }\n"
        f"src_sha() {{ printf '%s' '{SHA}'; }}\n"
        "md_key() { case \"$1\" in instance/attributes/aroh-wa-link)\n"
        "  [ \"${WA_SWITCH:-}\" != ERR ] || fail \"no clear answer\"; printf '%s' \"${WA_SWITCH:-}\" ;;\n"
        "  *) printf '' ;; esac; }\n",
        encoding="utf-8", newline="\n",
    )
    return {"gcp": gcp, "app": app, "etc": etc, "state": state, "bin": bindir, "src": src, "tmp": tmp}


def _run_wa(box: dict[str, Path], cmd: str, **env: str) -> tuple[subprocess.CompletedProcess[str], str]:
    log = box["tmp"] / "calls.log"
    log.write_text("", encoding="utf-8")
    e = {
        **os.environ,
        "PATH": f"{box['bin']}:{os.environ['PATH']}",
        "WA_LOG": str(log), "WA_TMP": str(box["tmp"]), "FAKE_SECRET": SECRET,
        "AROH_WA_ETC": str(box["etc"]), "AROH_WA_STATE": str(box["state"]),
        **env,
    }
    r = subprocess.run([BASH or "bash", str(box["gcp"] / "wa_link.sh"), cmd], capture_output=True,
                       text=True, encoding="utf-8", env=e, timeout=60)
    return r, _read(log)


def _wa_lines(r: subprocess.CompletedProcess[str]) -> list[str]:
    return [ln for ln in r.stdout.splitlines() if ln.startswith("AROH-WA ")]


def _secret_files(box: dict[str, Path]) -> None:
    box["etc"].mkdir(exist_ok=True)
    (box["etc"] / "env").write_text(f"WA_GROUP_TRIAL_SECRET={SECRET}\n", encoding="utf-8")


@needs_bash4
def test_apply_off_stops_a_unit_that_runs(tmp_path: Path):
    box = _wa_box(tmp_path)
    (tmp_path / "enabled").touch()
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH="off")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=off"]
    assert "systemctl disable --now acb-wa-group-trial" in calls
    assert "shared " not in calls and "systemctl enable" not in calls and "systemctl restart" not in calls
    assert not (tmp_path / "active").exists()


@needs_bash4
def test_apply_with_no_key_is_off_and_touches_no_unit(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=off"]
    assert "disable" not in calls and "shared " not in calls and "restart" not in calls


@needs_bash4
def test_apply_on_builds_from_the_root_clone_then_enables_and_restarts(tmp_path: Path):
    box = _wa_box(tmp_path)
    _secret_files(box)
    (box["app"] / ".env").write_text(f"X=1\nWA_GROUP_TRIAL_SECRET={SECRET}\n", encoding="utf-8")
    dev = box["state"] / "devices" / "11111111-2222-3333-4444-555555555555"
    dev.mkdir(parents=True)
    (dev / "state.json").write_text('{"connected": true, "delivered": 3}', encoding="utf-8")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [
        f"AROH-WA state=active sha={SHA[:12]} devices=1 connected=1 gateway_secret=match egress=ok metadata=denied"
    ]
    dropins = box["gcp"] / "units" / "acb-wa-group-trial.service.d"
    assert f"shared install APP_DIR={box['src']} WA_APP_ENV=none WA_UNIT_DROPINS={dropins}" in calls
    order = [calls.index(s) for s in ("shared install", "systemctl show -p IPAddressDeny",
                                      "systemctl enable acb-wa-group-trial",
                                      "systemctl restart acb-wa-group-trial")]
    assert order == sorted(order), calls
    assert SECRET not in r.stdout + r.stderr


@needs_bash4
def test_apply_on_reports_a_gateway_with_no_secret(tmp_path: Path):
    box = _wa_box(tmp_path)
    _secret_files(box)
    (box["app"] / ".env").write_text("WA_GROUP_TRIAL_SECRET=\n", encoding="utf-8")
    r, _ = _run_wa(box, "apply", WA_SWITCH="on", FAKE_HTTP="000")
    assert r.returncode == 0, r.stderr
    (line,) = _wa_lines(r)
    assert "state=active" in line and "gateway_secret=missing" in line and "egress=fail" in line


@needs_bash4
def test_a_failed_build_never_fails_the_deploy_and_starts_nothing(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_INSTALL_RC="1")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=install exit=78 sha={SHA[:12]}"]
    assert "systemctl enable" not in calls and "systemctl restart" not in calls


@needs_bash4
def test_no_start_without_the_metadata_deny(tmp_path: Path):
    box = _wa_box(tmp_path)
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_DENY="")
    assert r.returncode == 0, r.stderr
    (line,) = _wa_lines(r)
    assert line.startswith("AROH-WA state=failed reason=metadata-deny ")
    assert "systemctl enable" not in calls and "systemctl restart" not in calls
    assert "systemctl stop acb-wa-group-trial" in calls and not (tmp_path / "active").exists()


@needs_bash4
def test_a_unit_that_does_not_stay_up_is_a_failed_line(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, _ = _run_wa(box, "apply", WA_SWITCH="on", FAKE_START_FAIL="1")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=start exit=78 sha={SHA[:12]}"]


@needs_bash4
def test_a_metadata_server_that_answers_stops_the_unit(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_MD_RC="0")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=metadata-open sha={SHA[:12]}"]
    assert calls.rstrip().endswith("systemctl stop acb-wa-group-trial")


@needs_bash4
@pytest.mark.parametrize("value", ["yes", "ERR"])
def test_an_unclear_switch_changes_nothing(tmp_path: Path, value: str):
    box = _wa_box(tmp_path)
    (tmp_path / "enabled").touch()
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH=value)
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=failed reason=switch"]
    assert not re.search(r"systemctl (enable|disable|restart|stop)", calls)
    assert "shared " not in calls


@needs_bash4
def test_secret_prints_only_the_secret_and_keeps_it(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "secret")
    assert r.returncode == 0, r.stderr
    assert r.stdout == SECRET
    assert "shared files" in calls and "WA_APP_ENV=none" in calls
    # A second call (the next boot or release) gives the same secret.
    r2, _ = _run_wa(box, "secret", FAKE_SECRET="cd" * 32)
    assert r2.stdout == SECRET


@needs_bash4
def test_secret_refuses_a_bad_value(tmp_path: Path):
    box = _wa_box(tmp_path)
    box["etc"].mkdir()
    (box["etc"] / "env").write_text("WA_GROUP_TRIAL_SECRET=short\n", encoding="utf-8")
    r, _ = _run_wa(box, "secret")
    assert r.returncode != 0 and r.stdout == ""


# ── 3. The secret line of the render ─────────────────────────────────────────


def test_the_template_carries_the_secret_line_once():
    lines = [ln for ln in _read(GCP / "env" / "app.env.template").splitlines()
             if ln.startswith("WA_GROUP_TRIAL_SECRET=")]
    assert lines == ["WA_GROUP_TRIAL_SECRET={{var:WA_GROUP_TRIAL_SECRET}}"], \
        "the Aroh render lost the secret line of the WhatsApp link service"
    render = _read(GCP / "render_env.sh")
    assert '[WA_GROUP_TRIAL_SECRET]="${wa_secret:-}"' in render
    assert 'wa_link="$(md_key instance/attributes/aroh-wa-link)" || exit 1' in render
    assert 'bash "$GCP_DIR/wa_link.sh" secret' in render
    # No value goes to a log.
    assert not re.search(r"(echo|printf|note|say)[^\n]*\$\{?wa_secret", render)


def _wa_block() -> str:
    text = _read(GCP / "render_env.sh")
    return text[text.index("# The WhatsApp link service (AROH-WA, task 6398)."):
                text.index("# The deployment-key arm of the Router (task 5999).")]


def _render_tail() -> str:
    text = _read(GCP / "render_env.sh")
    return text[text.index("# The Kaveri demo playground (AROH-DEMO S7"):
                text.index('\nrender "$GCP_DIR/env/app.env.template"')]


def _render(tmp: Path, switch: str, wa_link: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    """The real WA block, the real table and the real render of the app env,
    with a fake wa_link.sh in a fake GCP_DIR (env/ is the real one)."""
    gcp = tmp / "gcp"
    gcp.mkdir()
    (gcp / "env").symlink_to(GCP / "env")
    _exe(gcp / "wa_link.sh", wa_link)
    out = tmp / "out"
    out.mkdir()
    run = tmp / "run"
    run.mkdir()
    app_call = next(ln for ln in _read(GCP / "render_env.sh").splitlines()
                    if ln.startswith('render "$GCP_DIR/env/app.env.template"'))
    script = tmp / "render.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f". '{(GCP / 'gcp.conf').as_posix()}'\n"
        f"GCP_DIR='{gcp.as_posix()}'\n"
        f"AROH_RUN='{run.as_posix()}'\n"
        f"AROH_ETC='{run.as_posix()}'\n"
        f"APP='{out.as_posix()}'\n"
        "fail() { printf 'FAIL %s\\n' \"$*\" >&2; exit 1; }\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n"
        'as_acb() { "$@"; }\n'
        "md_key() { case \"$1\" in instance/attributes/aroh-wa-link) printf '%s' \"$WA_SWITCH\" ;; "
        "*) printf '' ;; esac; }\n"
        "org_ids() { printf ''; }\n"
        "deployment_label() { printf 'aroh-prod'; }\n"
        "acb_env() { printf 'prod'; }\n"
        "declare -A cache=()\n"
        'missing=""\n'
        'load() { [ -n "${cache[$1]+x}" ] && return 0; cache[$1]="fake-$1"; }\n'
        "prefix=aroh-prod base=example.test sql_ip=10.44.0.10 sslmode=verify-ca\n"
        "demo_email='' email_otp=false ms_verified=false gmail_connect=false gmail_members=''\n"
        "self_signup=false signup_key=false signup_db=no\n"
        "email_sync=false router_serving=true seed=none cc_depl_key='' cc_router_depl=true\n"
        "parity_overlays=()\n"
        + _wa_block() + _render_tail() + "\n" + app_call + "\n",
        encoding="utf-8", newline="\n",
    )
    r = subprocess.run([BASH or "bash", str(script)], capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "WA_SWITCH": switch, "WA_MARK": str(tmp / "called")}, timeout=60)
    return r, out


def _secret_line(out: Path) -> list[str]:
    return [ln for ln in _read(out / ".env").splitlines() if ln.startswith("WA_GROUP_TRIAL_SECRET=")]


_GOOD = f"#!/bin/bash\ntouch \"$WA_MARK\"\n[ \"$1\" = secret ] && printf '%s' '{SECRET}'\n"


@needs_bash4
def test_on_renders_the_secret_of_the_service(tmp_path: Path):
    r, out = _render(tmp_path, "on", _GOOD)
    assert r.returncode == 0, r.stderr
    assert _secret_line(out) == [f"WA_GROUP_TRIAL_SECRET={SECRET}"]
    assert SECRET not in r.stdout + r.stderr
    assert (tmp_path / "called").exists()


@needs_bash4
@pytest.mark.parametrize("script", [
    "#!/bin/bash\ntouch \"$WA_MARK\"\nexit 1\n",
    "#!/bin/bash\ntouch \"$WA_MARK\"\nprintf 'not-a-secret'\n",
])
def test_a_failed_secret_read_renders_it_empty_and_goes_on(tmp_path: Path, script: str):
    r, out = _render(tmp_path, "on", script)
    assert r.returncode == 0, r.stderr
    assert _secret_line(out) == ["WA_GROUP_TRIAL_SECRET="]
    assert "wa_link.sh gave no secret" in r.stderr


@needs_bash4
@pytest.mark.parametrize("switch", ["off", ""])
def test_off_renders_an_empty_secret_and_reads_nothing(tmp_path: Path, switch: str):
    r, out = _render(tmp_path, switch, _GOOD)
    assert r.returncode == 0, r.stderr
    assert _secret_line(out) == ["WA_GROUP_TRIAL_SECRET="]
    assert not (tmp_path / "called").exists()


@needs_bash4
def test_a_bad_switch_value_stops_the_render(tmp_path: Path):
    r, _ = _render(tmp_path, "yes", _GOOD)
    assert r.returncode != 0
    assert "aroh-wa-link must be on or off" in r.stderr


# ── The key and the secret outlast a boot and a release ──────────────────────


def _make_files_fn() -> str:
    text = _read(SHARED)
    start = text.index("make_files() {")
    return text[start:text.index("\n}\n", start) + 3]


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_make_files_keeps_the_key_and_the_secret(tmp_path: Path):
    etc = tmp_path / "etc"
    script = tmp_path / "mf.sh"
    # install -o root needs root: the shim makes the folder and drops the owner.
    script.write_text(
        "set -euo pipefail\n"
        f"etc='{etc.as_posix()}'\n"
        'install() { local a; for a in "$@"; do :; done; mkdir -p "$a"; chmod 0700 "$a"; }\n'
        + _make_files_fn() + "\nmake_files\n",
        encoding="utf-8", newline="\n",
    )
    subprocess.run(["bash", str(script)], check=True, capture_output=True, timeout=30)
    key1, env1 = _read(etc / "store.key"), _read(etc / "env")
    assert re.fullmatch(r"[0-9a-f]{128}\n", key1)
    assert re.search(r"^WA_GROUP_TRIAL_SECRET=[0-9a-f]{64}$", env1, re.M)
    assert re.search(r"^WA_GROUP_TRIAL_GATEWAY=http://127\.0\.0\.1:8080$", env1, re.M)
    subprocess.run(["bash", str(script)], check=True, capture_output=True, timeout=30)
    assert _read(etc / "store.key") == key1 and _read(etc / "env") == env1
    for f in ("store.key", "env"):
        assert stat.S_IMODE((etc / f).stat().st_mode) == 0o600, f
