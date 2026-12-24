"""AROH-WA (task 6398): the WhatsApp link service on Aroh production.

The Aroh deploy (``deploy/gcp/``) builds and runs ``apps/services/wa_group_trial``
on the VM, with no SSH, behind ONE switch: the metadata key ``aroh-wa-link``
(``AROH_WA_LINK`` of the conf file). These fences hold:

1. The switch: ``infra.sh`` always writes it, refuses it with parity off,
   ``gcp.conf`` says ``off`` and ``gcp.prod.conf`` says ``on``.
2. The install step: ``deploy.sh`` calls ``wa_link.sh apply`` after the
   gateway and the edge, in the phases ``all`` and ``after``. ``wa_link.sh``
   gives the shared script the ROOT clone, writes no app env line through it,
   and installs the Aroh drop-in. Run with fakes, it starts the unit only on
   ``on``, restarts it only when the binary, a unit file or the env file changed, stops a
   unit on ``off`` or with no metadata deny, never fails the deploy, and
   prints one ``AROH-WA`` line that the redact filter of the ops agent keeps.
3. The secret line: the render writes ``WA_GROUP_TRIAL_SECRET`` of the gateway
   at each render, and ONLY when the final env opens both connect flags.
   Else a signed 404 of the gateway would make the service drop a message.
4. The real shared script, on a temp root: the files, their modes, the
   drop-in, the build stamp, and a failed drop-in copy that keeps the old one.
5. Team chats off for one org stays off after a render (task 6472), Aroh pins
   the Go image by digest (task 6404), and the cap fits the unit (task 6406).

``tests/unit/test_wa_trial_isolation.py`` keeps the TR10 rule: ``wa_link.sh``
is the one Aroh script that enables or starts the unit.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

from tests.unit._shell_text import shell_code

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
HOSTINGER = ROOT / "deploy" / "hostinger"
WA_LINK = GCP / "wa_link.sh"
SHARED = HOSTINGER / "wa_group_trial.sh"
DROPIN_DIR = GCP / "units" / "acb-wa-group-trial.service.d"
DROPIN = DROPIN_DIR / "60-aroh-wa-link.conf"
UNIT_NAME = "acb-wa-group-trial"
SHA = "c" * 40
# A fake secret, built at run time so that no literal reaches the secret scan.
SECRET = "ab" * 32


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _code(text: str) -> str:
    """The text with no comment line: a commented-out step does not count."""
    return "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))


def _bash4() -> str | None:
    """A bash with maps (4 or later): the render needs one. None when absent."""
    for cand in (
        shutil.which("bash"),
        "/opt/homebrew/bin/bash",
        "/usr/local/bin/bash",
        "/bin/bash",
    ):
        if not cand or not Path(cand).exists():
            continue
        r = subprocess.run([cand, "-c", "declare -A m=()"], capture_output=True, timeout=10)
        if r.returncode == 0:
            return cand
    return None


BASH = _bash4()
needs_bash4 = pytest.mark.skipif(BASH is None, reason="needs bash 4 or later")


def _exe(p: Path, text: str) -> None:
    p.write_text(text, encoding="utf-8", newline="\n")
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


# ── 1. The switch ────────────────────────────────────────────────────────────


def test_infra_always_writes_the_switch_and_checks_it():
    infra = _code(_read(GCP / "infra.sh"))
    assert 'AROH_WA_LINK="${AROH_WA_LINK:-}"' in infra
    assert (
        'case "$AROH_WA_LINK" in ""|on|off) ;; *) fail "AROH_WA_LINK must be on or off" ;; esac'
        in infra
    )
    # Always written: `configure` merges keys, so a key left out keeps an old on.
    assert 'm="$m,aroh-wa-link=${AROH_WA_LINK:-off}"' in infra


@pytest.mark.parametrize(("parity", "refused"), [("", True), ("off", True), ("on", False)])
def test_infra_refuses_the_link_with_parity_off(tmp_path: Path, parity: str, refused: bool):
    """Only the parity overlay opens TEAM_CHATS_CONNECT_ORGS on Aroh."""
    shutil.copy(GCP / "infra.sh", tmp_path / "infra.sh")
    conf = _read(GCP / "gcp.conf").replace("AROH_WA_LINK=off", "AROH_WA_LINK=on")
    if parity:
        conf += f"\nAROH_METORITE_PARITY={parity}\n"
    (tmp_path / "gcp.conf").write_text(conf, encoding="utf-8", newline="\n")
    r = subprocess.run(
        ["bash", str(tmp_path / "infra.sh"), "no-such-command"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "PATH": "/usr/bin:/bin"},
        timeout=60,
    )
    said = "AROH_WA_LINK=on needs AROH_METORITE_PARITY=on" in r.stderr
    assert said is refused, r.stderr
    if refused:
        assert r.returncode != 0


def test_the_test_stack_is_off_and_production_is_on():
    assert re.findall(r"^AROH_WA_LINK=(\S*)", _read(GCP / "gcp.conf"), re.M) == ["off"]
    prod = _read(GCP / "gcp.prod.conf")
    assert re.findall(r"^AROH_WA_LINK=(\S*)", prod, re.M) == ["on"]
    # The pair that infra.sh asks for.
    assert re.findall(r"^AROH_METORITE_PARITY=(\S*)", prod, re.M) == ["on"]


def test_the_readme_names_the_key_and_the_evidence_line():
    readme = _read(GCP / "README.md")
    assert "| `aroh-wa-link` | `off` (always written) |" in readme
    assert "## 5e. The WhatsApp link service" in readme
    # The serial grep of §12 shows the AROH-WA line.
    assert re.search(r"get-serial-port-output aroh-prod-1 [^\n]*AROH-\([^)]*\bWA\b", readme)
    assert "A rebuilt VM" in readme
    assert "door=open" in readme and "gateway_secret" not in readme
    assert "test_the_test_stack_is_off_and_production_is_on" in readme
    assert "AROH-WA state=failed reason=script rc=" in readme


# ── 2. The install step ──────────────────────────────────────────────────────


def _line_at(text: str, line: str) -> tuple[int, int]:
    """The start and the end of the first line of ``text`` that is ``line``.
    The test ignores the whitespace at each end of a line. The end includes
    the newline."""
    rows = text.split("\n")
    n = [r.strip() for r in rows].index(line)
    start = sum(len(r) + 1 for r in rows[:n])
    return start, start + len(rows[n]) + 1


def _bash_n(text: str) -> subprocess.CompletedProcess[str]:
    """``bash -n`` on ``text``, with extglob on. The C locale makes the
    messages English, so the check for "warning" reads them."""
    return subprocess.run(
        ["bash", "-O", "extglob", "-n"],
        input=text,
        capture_output=True,
        encoding="utf-8",
        env={**os.environ, "LC_ALL": "C", "LANGUAGE": ""},
        timeout=30,
        check=False,
    )


def test_deploy_runs_the_service_after_the_gateway_and_never_fails_on_it():
    """``deploy.sh`` calls ``wa_link.sh apply`` once, at the top level, after
    the gateway, the edge and step 7b, and before the seed.

    The fence catches a block around the call on one line (the exact line
    check). It catches an open block around the call on more lines: an if,
    a loop, a case, a function or a ``{ }`` group. Bash itself finds that
    block, so the test parses no shell grammar. The fence also catches a line
    before the call that carries on into it (``&&``, ``||``, ``|`` or ``\\``).

    Bash also finds a ``: <<'X'`` heredoc and a ``f() (`` subshell body that
    are still open at the call. Bash reads with extglob on, so an extglob
    pattern in the file parses.

    ADVISORY: an act at run time before the call is not caught. Examples are
    an ``exit``, a ``set -n`` and a function with the name ``bash``. Review
    catches those."""
    deploy = _code(_read(GCP / "deploy.sh"))
    call = 'bash "$GCP_DIR/wa_link.sh" apply || printf \'AROH-WA state=failed reason=script rc=%s\\n\' "$?"'
    # The exact line, not a count of a substring: `false && <call>` or
    # `if false; then <call>` on one line must fail.
    lines = [ln.strip() for ln in deploy.splitlines()]
    assert lines.count(call) == 1, "deploy.sh lost the install step of the WhatsApp link service"
    assert sum(call in ln for ln in lines) == 1
    at, _ = _line_at(deploy, call)
    # After the gateway (step 7), the edge and step 7b. Before the seed.
    assert deploy.index("wait_ready acb-gateway http://127.0.0.1:8080/health") < at
    assert deploy.index("printf 'AROH-EDGE state=") < at
    assert deploy.index('bash "$GCP_DIR/cc_key.sh" retire') < at < deploy.index("seeded_count() {")
    # No block holds the call. Bash reads the file from line 1 to the line
    # of the call. A block that is still open there gives "unexpected end
    # of file". A heredoc that is still open gives a warning.
    if shutil.which("bash") is None:
        pytest.skip("needs bash for bash -n (the Windows dev box). pr-check runs on Linux")
    raw = _read(GCP / "deploy.sh")
    cut, end = _line_at(raw, call)
    line = raw.count("\n", 0, cut) + 1
    head = raw[:end]
    where = f"deploy/gcp/deploy.sh:{line}"
    # The whole file must parse first. Else a broken file would look like a
    # block around the call.
    whole = _bash_n(raw)
    assert whole.returncode == 0, f"deploy/gcp/deploy.sh does not parse: {whole.stderr.strip()}"
    cut_run = _bash_n(head)
    assert cut_run.returncode == 0 and "warning" not in cut_run.stderr, (
        f"{where}: a block or a heredoc that is still open holds the install step. "
        f"bash -n on lines 1 to {line}: {cut_run.stderr.strip()}"
    )
    # No line before it carries on into it (`false &&`, `||`, `|` or `\`).
    # A comment at the end of that line does not hide the operator.
    before = [ln for ln in shell_code(raw[:cut], strings=False).splitlines() if ln.strip()]
    assert not re.search(r"(?:&&|\|\||\||\\)\s*$", before[-1]), (
        f"{where}: the line before the install step carries on into it: {before[-1].strip()}"
    )


def test_the_shell_strip_keeps_the_code_after_a_quoted_hash():
    text = 'note "step #2"; systemctl start "$WA_UNIT"  # it\'s on\n'
    assert shell_code(text) == 'note "step #2"; systemctl start "$WA_UNIT"  \n'
    assert shell_code(text, strings=False) == "note ''; systemctl start ''  \n"
    assert shell_code("false && # skip\n") == "false && \n"


def test_wa_link_uses_the_root_clone_and_the_aroh_dropin():
    text = _code(_read(WA_LINK))
    assert (
        'APP_DIR="$SRC" WA_APP_ENV=none WA_UNIT_DROPINS="$WA_DROPINS" WA_BUILD=if-changed' in text
    )
    assert 'WA_SHARED="$HOSTINGER_DIR/wa_group_trial.sh"' in text
    assert 'WA_DROPINS="$GCP_DIR/units/acb-wa-group-trial.service.d"' in text
    assert "require_aroh_vm" in text
    # The switch comes first. The build, the deny check and the enable follow.
    apply = text[text.index("cmd_apply() {") :]
    assert apply.index('sw="$(switch)"') < apply.index("shared install")
    assert apply.index("shared install") < apply.index("systemctl show -p IPAddressDeny")
    assert apply.index("systemctl show -p IPAddressDeny") < apply.index(
        'systemctl enable "$WA_UNIT"'
    )
    # The deny check does not wait for a good install: it comes first.
    assert apply.index("systemctl show -p IPAddressDeny") < apply.index('if [ "$install_rc" != 0 ]')
    assert 'systemctl disable --now "$WA_UNIT"' in apply


def test_the_shared_script_keeps_the_hostinger_defaults_and_names_no_aroh_path():
    shared = _read(SHARED)
    code = _code(shared)
    assert 'app_env="${WA_APP_ENV:-$APP_DIR/.env}"' in code
    assert 'if [ "$app_env" != none ] && [ -f "$app_env" ]' in code
    assert 'dropins="${WA_UNIT_DROPINS:-}"' in code
    assert 'build_mode="${WA_BUILD:-always}"' in code
    assert 'root="${WA_ROOT:-}"' in code
    for path in (
        'bin_dir="$root/usr/local/lib/acb-wa-group-trial"',
        'etc="$root/etc/acb-wa-group-trial"',
        'state="$root/var/lib/acb-wa-group-trial"',
        'systemd_dir="$root/etc/systemd/system"',
    ):
        assert path in code, path
    assert "  files) make_files ;;" in code
    assert "deploy/gcp" not in shared, "a Metorite deploy file names deploy/gcp/"
    # The release of Metorite production is the same: only when enabled.
    release = code[code.index("  release)") :]
    assert release.index('systemctl is-enabled --quiet "$unit"') < release.index("build_binary")
    # vps_apply.sh passes none of the new settings.
    apply = _read(ROOT / "scripts" / "vps_apply.sh")
    assert (
        'sudo env APP_DIR="$APP_DIR" bash "$APP_DIR/deploy/hostinger/wa_group_trial.sh" release'
        in apply
    )
    assert not re.search(r"WA_(APP_ENV|UNIT_DROPINS|BUILD|ROOT)=", apply)


def test_the_dropin_denies_the_metadata_server_and_hides_the_aroh_paths():
    text = _read(DROPIN)
    assert re.findall(r"^IPAddressDeny=(.*)$", text, re.M) == [
        "169.254.169.254/32 fd20:ce::254/128"
    ]
    hidden = " ".join(re.findall(r"^InaccessiblePaths=(.*)$", text, re.M)).split()
    for p in ("-/opt/aroh", "-/etc/aroh", "-/run/aroh", "-/usr/local/lib/aroh", "-/var/lib/aroh"):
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
    assert units and UNIT_NAME in units.group(1).split()
    assert UNIT_NAME not in _read(GCP / "release_request.py")


# ── The evidence line survives the redact filter of the ops agent ───────────


def _redact(lines: list[str]) -> list[str]:
    agent = _read(GCP / "aroh-ops-agent.sh")
    start = agent.index("redact() {")
    fn = agent[start : agent.index("\n}\n", start) + 3]
    r = subprocess.run(
        ["bash", "-c", fn + "\nredact"],
        input="\n".join(lines) + "\n",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.splitlines()


def _fields(line: str) -> dict[str, str]:
    return dict(f.split("=", 1) for f in line.split()[1:])


def test_each_form_of_the_line_keeps_each_field_through_redact():
    sha = SHA[:12]
    lines = [
        f"AROH-WA state=active sha={sha} action=kept devices=2 connected=1 door=open egress=ok metadata=denied",
        f"AROH-WA state=degraded reason=door-closed sha={sha} action=started devices=0 connected=0 "
        "door=closed egress=fail metadata=denied",
        "AROH-WA state=off",
        f"AROH-WA state=failed reason=install rc=1 sha={sha}",
        f"AROH-WA state=failed reason=start exit=78 sha={sha}",
        f"AROH-WA state=failed reason=metadata-deny sha={sha}",
        # deploy.sh step 7c, when wa_link.sh itself fails.
        "AROH-WA state=failed reason=script rc=1",
    ]
    out = _redact(lines)
    assert out == lines
    for line in out:
        assert "<redacted>" not in line and "<token>" not in line
    assert _fields(out[0])["door"] == "open" and _fields(out[1])["reason"] == "door-closed"
    # Each field that wa_link.sh prints is in a form above. A field name with
    # SECRET, TOKEN or KEY in it would lose its value.
    printed = set(re.findall(r"\b([a-z_]+)=[<%]", _code(_read(WA_LINK))))
    printed |= set(re.findall(r"AROH-WA [^'\"]*?\b([a-z_]+)=", _code(_read(WA_LINK))))
    assert printed <= {
        "state",
        "reason",
        "sha",
        "action",
        "devices",
        "connected",
        "door",
        "egress",
        "metadata",
        "rc",
        "exit",
    }, printed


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
      *ExecMainStatus*) echo "${FAKE_EXIT:-0}" ;;
      *ActiveEnterTimestamp*)
        [ -f "$st" ] && printf '@%s\n' "${FAKE_STARTED:-$(cat "$WA_TMP/started" 2>/dev/null)}" ;;
    esac ;;
  enable) touch "$WA_TMP/enabled" ;;
  disable) rm -f "$WA_TMP/enabled"; [ "$2" = --now ] && rm -f "$st"; exit 0 ;;
  restart|start) [ -n "${FAKE_START_FAIL:-}" ] && { rm -f "$st"; exit 0; }; touch "$st"; date +%s > "$WA_TMP/started" ;;
  stop) rm -f "$st" ;;
esac
exit 0
"""

# stat -c %Z FILE on Linux. The fake gives the ctime on any host.
_STAT = r"""#!/bin/bash
exec python3 -c 'import os, sys; print(int(os.stat(sys.argv[1]).st_ctime))' "${@: -1}"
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

# The shared script of the test: it logs its call. `files` writes the env, and
# `install` writes the binary ($FAKE_BIN), the unit file and the drop-ins.
_SHARED = r"""#!/bin/bash
printf 'shared %s APP_DIR=%s WA_APP_ENV=%s WA_UNIT_DROPINS=%s WA_BUILD=%s\n' \
  "$1" "$APP_DIR" "$WA_APP_ENV" "$WA_UNIT_DROPINS" "$WA_BUILD" >> "$WA_LOG"
case "$1" in
  files)
    mkdir -p "$AROH_WA_ETC"
    [ -s "$AROH_WA_ETC/env" ] || printf 'WA_GROUP_TRIAL_GATEWAY=http://127.0.0.1:8080\nWA_GROUP_TRIAL_SECRET=%s\n' "$FAKE_SECRET" > "$AROH_WA_ETC/env"
    echo "notes on stdout" ;;
  install)
    [ "${FAKE_INSTALL_RC:-0}" = 0 ] || exit "$FAKE_INSTALL_RC"
    mkdir -p "$(dirname "$AROH_WA_BIN")" "$AROH_WA_SYSTEMD/acb-wa-group-trial.service.d"
    # As the real script: a file that did not change stays as it is.
    put() { [ "$(cat "$1" 2>/dev/null)" = "$2" ] || printf '%s\n' "$2" > "$1"; }
    put "$AROH_WA_BIN" "${FAKE_BIN:-v1}"
    put "$AROH_WA_SYSTEMD/acb-wa-group-trial.service" "[Service]"
    put "$AROH_WA_SYSTEMD/acb-wa-group-trial.service.d/60-aroh-wa-link.conf" \
      "[Service] # ${FAKE_DROPIN:-v1}"
    echo "installed. Nothing runs yet." ;;
esac
"""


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
    bindir = tmp / "bin"
    bindir.mkdir()
    for name, text in (
        ("systemctl", _SYSTEMCTL),
        ("systemd-run", _SYSTEMD_RUN),
        ("timeout", _TIMEOUT),
        ("sleep", "#!/bin/bash\nexit 0\n"),
        ("stat", _STAT),
    ):
        _exe(bindir / name, text)
    (gcp / "lib.sh").write_text(
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        f"SRC='{src.as_posix()}'\n"
        f"GCP_DIR='{gcp.as_posix()}'\n"
        f"HOSTINGER_DIR='{hst.as_posix()}'\n"
        f"APP='{app.as_posix()}'\n"
        "require_aroh_vm() { :; }\n"
        f"src_sha() {{ printf '%s' '{SHA}'; }}\n"
        'md_key() { case "$1" in instance/attributes/aroh-wa-link)\n'
        '  [ "${WA_SWITCH:-}" != ERR ] || fail "no clear answer"; printf \'%s\' "${WA_SWITCH:-}" ;;\n'
        "  *) printf '' ;; esac; }\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "gcp": gcp, "app": app, "etc": tmp / "etc", "state": tmp / "state", "bin": bindir, "src": src,
        "tmp": tmp, "systemd": tmp / "systemd", "binary": tmp / "lib" / "wa_group_trial",
        "applied": tmp / "aroh" / "wa-link.applied",
    }  # fmt: skip


def _run_wa(
    box: dict[str, Path], cmd: str, **env: str
) -> tuple[subprocess.CompletedProcess[str], str]:
    log = box["tmp"] / "calls.log"
    log.write_text("", encoding="utf-8")
    e = {
        **os.environ,
        "PATH": f"{box['bin']}:{os.environ['PATH']}",
        "WA_LOG": str(log),
        "WA_TMP": str(box["tmp"]),
        "FAKE_SECRET": SECRET,
        "AROH_WA_ETC": str(box["etc"]),
        "AROH_WA_STATE": str(box["state"]),
        "AROH_WA_SYSTEMD": str(box["systemd"]),
        "AROH_WA_BIN": str(box["binary"]),
        "AROH_WA_APPLIED": str(box["applied"]),
        **env,
    }
    r = subprocess.run([BASH or "bash", str(box["gcp"] / "wa_link.sh"), cmd], capture_output=True,
                       text=True, encoding="utf-8", env=e, timeout=60)  # fmt: skip
    return r, _read(log)


def _wa_lines(r: subprocess.CompletedProcess[str]) -> list[str]:
    return [ln for ln in r.stdout.splitlines() if ln.startswith("AROH-WA ")]


def _open_door(
    box: dict[str, Path], gateway_secret: str = SECRET, flags: bool | str = True
) -> None:
    box["etc"].mkdir(exist_ok=True)
    (box["etc"] / "env").write_text(f"WA_GROUP_TRIAL_SECRET={SECRET}\n", encoding="utf-8")
    if isinstance(flags, str):
        f = flags
    else:
        f = "TEAM_CHATS_CONNECT_ORGS=*\nTEAM_CHATS_ORGS=*\n" if flags else "TEAM_CHATS_ORGS=\n"
    (box["app"] / ".env").write_text(
        f"X=1\n{f}WA_GROUP_TRIAL_SECRET={gateway_secret}\n", encoding="utf-8"
    )


def _starts(calls: str) -> list[str]:
    return re.findall(r"^systemctl (?:start|restart) .*$", calls, re.M)


@needs_bash4
def test_apply_off_stops_a_unit_that_runs(tmp_path: Path):
    box = _wa_box(tmp_path)
    (tmp_path / "enabled").touch()
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH="off")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=off"]
    assert f"systemctl disable --now {UNIT_NAME}" in calls
    assert "shared " not in calls and "systemctl enable" not in calls and not _starts(calls)
    assert not (tmp_path / "active").exists()


@needs_bash4
def test_apply_with_no_key_is_off_and_touches_no_unit(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=off"]
    assert "disable" not in calls and "shared " not in calls and not _starts(calls)


@needs_bash4
def test_apply_on_builds_from_the_root_clone_then_enables_and_starts(tmp_path: Path):
    box = _wa_box(tmp_path)
    _open_door(box)
    dev = box["state"] / "devices" / "11111111-2222-3333-4444-555555555555"
    dev.mkdir(parents=True)
    (dev / "state.json").write_text('{"connected": true, "delivered": 3}', encoding="utf-8")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [
        f"AROH-WA state=active sha={SHA[:12]} action=started devices=1 connected=1 door=open egress=ok "
        "metadata=denied"
    ]
    dropins = box["gcp"] / "units" / "acb-wa-group-trial.service.d"
    assert (
        f"shared install APP_DIR={box['src']} WA_APP_ENV=none WA_UNIT_DROPINS={dropins} WA_BUILD=if-changed"
    ) in calls
    order = [
        calls.index(s)
        for s in (
            "shared install",
            "systemctl show -p IPAddressDeny",
            f"systemctl enable {UNIT_NAME}",
            f"systemctl start {UNIT_NAME}",
        )
    ]
    assert order == sorted(order), calls
    assert _starts(calls) == [f"systemctl start {UNIT_NAME}"]
    assert SECRET not in r.stdout + r.stderr
    assert box["applied"].is_file()


@needs_bash4
def test_no_change_means_no_restart(tmp_path: Path):
    """S5: each restart makes each device reconnect (TR8), and the unit allows
    five starts in one hour. A deploy with the same binary leaves it."""
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on")
    assert r.returncode == 0, r.stderr
    assert _starts(calls) == [], calls
    (line,) = _wa_lines(r)
    assert line.startswith("AROH-WA state=active ") and " action=kept " in line


@needs_bash4
def test_a_changed_binary_means_one_restart(tmp_path: Path):
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on", FAKE_BIN="v1")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_BIN="v2")
    assert r.returncode == 0, r.stderr
    assert _starts(calls) == [f"systemctl restart {UNIT_NAME}"]
    assert " action=restarted " in _wa_lines(r)[0]
    # And the next deploy with v2 keeps it.
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_BIN="v2")
    assert _starts(calls) == []


@needs_bash4
def test_a_changed_unit_file_means_one_restart(tmp_path: Path):
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_DROPIN="v2")
    assert _starts(calls) == [f"systemctl restart {UNIT_NAME}"]
    assert " action=restarted " in _wa_lines(r)[0]


@needs_bash4
def test_a_new_secret_means_one_restart(tmp_path: Path):
    """The env file of the service is in the fingerprint: a unit that runs
    with an old env file restarts once, and reads the new one."""
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    (box["etc"] / "env").write_text(f"WA_GROUP_TRIAL_SECRET={'ef' * 32}\n", encoding="utf-8")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on")
    assert _starts(calls) == [f"systemctl restart {UNIT_NAME}"]
    assert "ef" * 32 not in r.stdout + r.stderr


@needs_bash4
def test_a_unit_that_started_before_its_dropin_restarts(tmp_path: Path):
    """R4: a boot can start the unit while a drop-in is away. Then the next
    install puts the same drop-in back, and the fingerprint is the same. The
    start time of the unit is older than the ctime of the drop-in."""
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_STARTED="1000")
    assert _starts(calls) == [f"systemctl restart {UNIT_NAME}"]
    assert " action=restarted " in _wa_lines(r)[0]
    # A unit with no start time that systemd can give is kept.
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_STARTED="n/a")
    assert _starts(calls) == [] and " action=kept " in _wa_lines(r)[0]


@needs_bash4
def test_a_stopped_unit_means_one_start(tmp_path: Path):
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    (tmp_path / "active").unlink()
    r, calls = _run_wa(box, "apply", WA_SWITCH="on")
    assert _starts(calls) == [f"systemctl start {UNIT_NAME}"]
    assert " action=started " in _wa_lines(r)[0]


@needs_bash4
@pytest.mark.parametrize(
    ("gateway_secret", "flags", "door"),
    [
        ("", False, "closed"),
        ("", "TEAM_CHATS_CONNECT_ORGS=,\nTEAM_CHATS_ORGS=*\n", "closed"),
        ("", True, "missing"),
        ("cd" * 32, True, "differs"),
    ],
)
def test_a_door_that_is_not_open_is_degraded(
    tmp_path: Path, gateway_secret: str, flags: bool | str, door: str
):
    """S4 (b): the service runs, and it holds each message. It is not active."""
    box = _wa_box(tmp_path)
    _open_door(box, gateway_secret=gateway_secret, flags=flags)
    r, _ = _run_wa(box, "apply", WA_SWITCH="on", FAKE_HTTP="000")
    assert r.returncode == 0, r.stderr
    (line,) = _wa_lines(r)
    assert line.startswith(f"AROH-WA state=degraded reason=door-{door} "), line
    assert f" door={door} " in line and " egress=fail " in line
    assert SECRET not in r.stdout + r.stderr


@needs_bash4
def test_a_failed_build_never_fails_the_deploy_and_starts_nothing(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_INSTALL_RC="3")
    assert r.returncode == 0, r.stderr
    # The real return code of the shared script, not a stale exit of the unit.
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=install rc=3 sha={SHA[:12]}"]
    assert "systemctl enable" not in calls and not _starts(calls)


@needs_bash4
def test_a_failed_install_with_no_deny_stops_and_disables_the_unit(tmp_path: Path):
    """S2: an install that failed half way must not leave a running unit with
    no metadata deny, now or at the next boot."""
    box = _wa_box(tmp_path)
    _open_door(box)
    _run_wa(box, "apply", WA_SWITCH="on")
    assert (tmp_path / "active").exists() and (tmp_path / "enabled").exists()
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_INSTALL_RC="1", FAKE_DENY="")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=metadata-deny sha={SHA[:12]}"]
    assert calls.index("systemctl daemon-reload") < calls.index("systemctl show -p IPAddressDeny")
    assert f"systemctl disable --now {UNIT_NAME}" in calls
    assert not (tmp_path / "active").exists() and not (tmp_path / "enabled").exists()


@needs_bash4
def test_no_start_without_the_metadata_deny(tmp_path: Path):
    box = _wa_box(tmp_path)
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_DENY="")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=metadata-deny sha={SHA[:12]}"]
    assert "systemctl enable" not in calls and not _starts(calls)
    assert f"systemctl disable --now {UNIT_NAME}" in calls and not (tmp_path / "active").exists()


@needs_bash4
def test_a_unit_that_does_not_stay_up_is_a_failed_line(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, _ = _run_wa(box, "apply", WA_SWITCH="on", FAKE_START_FAIL="1", FAKE_EXIT="78")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=start exit=78 sha={SHA[:12]}"]
    assert not box["applied"].exists()


@needs_bash4
def test_a_metadata_server_that_answers_stops_the_unit(tmp_path: Path):
    box = _wa_box(tmp_path)
    r, calls = _run_wa(box, "apply", WA_SWITCH="on", FAKE_MD_RC="0")
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == [f"AROH-WA state=failed reason=metadata-open sha={SHA[:12]}"]
    assert calls.rstrip().endswith(f"systemctl disable --now {UNIT_NAME}")


@needs_bash4
@pytest.mark.parametrize("value", ["yes", "ERR"])
def test_an_unclear_switch_changes_nothing(tmp_path: Path, value: str):
    box = _wa_box(tmp_path)
    (tmp_path / "enabled").touch()
    (tmp_path / "active").touch()
    r, calls = _run_wa(box, "apply", WA_SWITCH=value)
    assert r.returncode == 0, r.stderr
    assert _wa_lines(r) == ["AROH-WA state=failed reason=switch"]
    assert not re.search(r"systemctl (enable|disable|restart|start|stop)", calls)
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
    lines = [
        ln
        for ln in _read(GCP / "env" / "app.env.template").splitlines()
        if ln.startswith("WA_GROUP_TRIAL_SECRET=")
    ]
    assert lines == ["WA_GROUP_TRIAL_SECRET={{var:WA_GROUP_TRIAL_SECRET}}"], (
        "the Aroh render lost the secret line of the WhatsApp link service"
    )
    render = _code(_read(GCP / "render_env.sh"))
    assert '[WA_GROUP_TRIAL_SECRET]="${wa_secret:-}"' in render
    assert 'wa_link="$(md_key instance/attributes/aroh-wa-link)" || exit 1' in render
    assert 'bash "$GCP_DIR/wa_link.sh" secret' in render
    # The gate runs on the merged file, before the write.
    body = render[render.index("render() {") :]
    body = body[: body.index("\n}\n")]
    assert (
        body.index('overlay "$out" "$ov"')
        < body.index('wa_door_gate "$out"')
        < body.index("as_acb sh -c")
    )
    # No value goes to a log.
    assert not re.search(r"(echo|printf|note|say)[^\n]*\$\{?wa_secret", render)


def _wa_block() -> str:
    """The parity loop and the WA block of the real render."""
    text = _read(GCP / "render_env.sh")
    return text[
        text.index("# Metorite parity (task 6346, Ishaan 2026-12-15).") : text.index(
            "# The deployment-key arm of the Router (task 5999)."
        )
    ]


def _render_tail() -> str:
    text = _read(GCP / "render_env.sh")
    return text[
        text.index("# The Kaveri demo playground (AROH-DEMO S7") : text.index(
            '\nrender "$GCP_DIR/env/app.env.template"'
        )
    ]


def _render(
    tmp: Path, switch: str, wa_link: str, parity: str = "on", armed: bool = True, off_orgs: str = "",
    bc_orgs: str = "",
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """The real parity loop and WA block, the real table, the real parity
    guard and the real render of the app env, with a fake wa_link.sh in a
    fake GCP_DIR (env/ and parity/ are the real ones)."""
    gcp = tmp / "gcp"
    gcp.mkdir()
    (gcp / "env").symlink_to(GCP / "env")
    (gcp / "parity").symlink_to(GCP / "parity")
    _exe(gcp / "wa_link.sh", wa_link)
    out = tmp / "out"
    out.mkdir()
    run = tmp / "run"
    run.mkdir()
    app_call = next(
        ln
        for ln in _read(GCP / "render_env.sh").splitlines()
        if ln.startswith('render "$GCP_DIR/env/app.env.template"')
    )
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
        'md_key() { case "$1" in instance/attributes/aroh-wa-link) printf \'%s\' "$WA_SWITCH" ;; '
        "instance/attributes/aroh-metorite-parity) printf '%s' \"$PARITY\" ;; "
        "instance/attributes/aroh-team-chats-off-orgs) printf '%s' \"$OFF_ORGS\" ;; "
        "instance/attributes/aroh-bc-connector-orgs) printf '%s' \"$BC_ORGS\" ;; "
        "*) printf '' ;; esac; }\n"
        "org_aliases() { printf ''; }\n"  # task 6417
        "deployment_label() { printf 'aroh-prod'; }\n"
        "acb_env() { printf 'prod'; }\n"
        "declare -A cache=()\n"
        'missing=""\n'
        'load() { [ -n "${cache[$1]+x}" ] && return 0; cache[$1]="fake-$1"; }\n'
        "prefix=aroh-prod base=example.test sql_ip=10.44.0.10 sslmode=verify-ca\n"
        "demo_email='' email_otp=false ms_verified=false gmail_connect=false gmail_members=''\n"
        "self_signup=false signup_key=false signup_db=no\n"
        "email_sync=false router_serving=true seed=none cc_depl_key=''\n"
        f"cc_router_depl={'true' if armed else 'false'}\n"
        + _wa_block()
        + _render_tail()
        + "\n"
        + app_call
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    r = subprocess.run(
        [BASH or "bash", str(script)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env={**os.environ, "WA_SWITCH": switch, "PARITY": parity, "OFF_ORGS": off_orgs, "BC_ORGS": bc_orgs,
             "WA_MARK": str(tmp / "called")},
        timeout=60,
    )
    return r, out


def _secret_line(out: Path) -> list[str]:
    return [
        ln for ln in _read(out / ".env").splitlines() if ln.startswith("WA_GROUP_TRIAL_SECRET=")
    ]


_GOOD = f"#!/bin/bash\ntouch \"$WA_MARK\"\n[ \"$1\" = secret ] && printf '%s' '{SECRET}'\n"


@needs_bash4
def test_on_with_the_flags_open_renders_the_secret_of_the_service(tmp_path: Path):
    r, out = _render(tmp_path, "on", _GOOD)
    assert r.returncode == 0, r.stderr
    assert _secret_line(out) == [f"WA_GROUP_TRIAL_SECRET={SECRET}"]
    env = _read(out / ".env")
    assert "TEAM_CHATS_CONNECT_ORGS=*" in env.splitlines()
    assert SECRET not in r.stdout + r.stderr
    assert (tmp_path / "called").exists()


@needs_bash4
@pytest.mark.parametrize(("parity", "armed"), [("on", False), ("off", True), ("", True)])
def test_a_closed_connect_flag_renders_no_secret(tmp_path: Path, parity: str, armed: bool):
    """B1: with the overlay held back (no deployment arm) or parity off, the
    gateway opens no connect flag. A secret then gives a SIGNED 404, and the
    service lets WhatsApp forget the message. So the secret goes empty."""
    r, out = _render(tmp_path, "on", _GOOD, parity=parity, armed=armed)
    assert r.returncode == 0, r.stderr
    assert _secret_line(out) == ["WA_GROUP_TRIAL_SECRET="]
    assert "the env opens no connect flag of Team chats" in r.stderr
    assert SECRET not in _read(out / ".env")


ORG_A = "11111111-2222-3333-4444-555555555555"
ORG_B = "99999999-2222-3333-4444-555555555555"


# ── Team chats off for one org stays off (task 6472) ───────────────────────


def _team_chats_env(out: Path) -> dict[str, str]:
    lines = [ln for ln in _read(out / ".env").splitlines() if ln.startswith("TEAM_CHATS_")]
    names = [ln.partition("=")[0] for ln in lines]
    assert len(names) == len(set(names)), names
    return dict(ln.split("=", 1) for ln in lines)


@needs_bash4
@pytest.mark.parametrize(
    ("listed", "off"),
    [("none", set()), ("", set()), (ORG_A, {ORG_A}), (f"{ORG_A};{ORG_B}", {ORG_A, ORG_B})],
)
def test_an_org_that_support_took_off_stays_off_after_a_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listed: str, off: set[str]
):
    """The render writes a new env each time, with the ``*`` of the parity
    overlay. The gateway then still closes the orgs of the metadata key."""
    from acb_common import get_settings
    from gateway.team_channels import flags

    r, out = _render(tmp_path, "on", _GOOD, off_orgs=listed)
    assert r.returncode == 0, r.stderr
    env = _team_chats_env(out)
    assert env["TEAM_CHATS_ORGS"] == env["TEAM_CHATS_CONNECT_ORGS"] == "*"
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        for org in (ORG_A, ORG_B):
            assert flags.team_chats_allowed(org) is (org not in off)
            assert flags.team_chats_connect_allowed(org) is (org not in off)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


@needs_bash4
@pytest.mark.parametrize("value", ["*", "not-an-org", f"{ORG_A};*"])
def test_a_bad_off_list_stops_the_render_and_writes_no_env(tmp_path: Path, value: str):
    r, out = _render(tmp_path, "on", _GOOD, off_orgs=value)
    assert r.returncode != 0
    assert "aroh-team-chats-off-orgs holds" in r.stderr
    assert not (out / ".env").exists()


def _infra_plan(tmp: Path, conf: str, line: str = "") -> subprocess.CompletedProcess[str]:
    """``infra.sh plan`` on a copy of deploy/gcp whose CONF ends with LINE."""
    gcp = tmp / "infra"
    shutil.copytree(GCP, gcp)
    with (gcp / conf).open("a", encoding="utf-8", newline="\n") as f:
        f.write(f"\n{line}\n")
    bindir = tmp / "infra-bin"
    bindir.mkdir()
    _exe(bindir / "gcloud", "#!/usr/bin/env bash\nexit 1\n")
    env = {**os.environ, "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}", "AROH_CONF": conf}
    return subprocess.run([BASH or "bash", str(gcp / "infra.sh"), "plan"], capture_output=True, text=True,
                          encoding="utf-8", env=env, timeout=60)  # fmt: skip


@needs_bash4
@pytest.mark.parametrize("conf", ["gcp.conf", "gcp.prod.conf"])
def test_infra_always_writes_the_off_list(tmp_path: Path, conf: str):
    r = _infra_plan(tmp_path, conf)
    assert r.returncode == 0, r.stderr
    assert "aroh-team-chats-off-orgs=none" in r.stdout


@needs_bash4
def test_infra_writes_each_org_of_the_off_list(tmp_path: Path):
    r = _infra_plan(tmp_path, "gcp.prod.conf", f"AROH_TEAM_CHATS_OFF_ORGS='{ORG_A};{ORG_B}'")
    assert r.returncode == 0, r.stderr
    assert f"aroh-team-chats-off-orgs={ORG_A};{ORG_B}" in r.stdout.replace("\\", "")


@needs_bash4
@pytest.mark.parametrize("value", ["*", "not-an-org", f"{ORG_A};*", f"{ORG_A},{ORG_B}"])
def test_infra_refuses_a_bad_off_list(tmp_path: Path, value: str):
    r = _infra_plan(tmp_path, "gcp.prod.conf", f"AROH_TEAM_CHATS_OFF_ORGS='{value}'")
    assert r.returncode != 0
    assert "AROH_TEAM_CHATS_OFF_ORGS holds" in r.stderr or "holds a comma" in r.stderr


# ── The Business Central connector, one org at a time (task 6632) ──────────


@needs_bash4
@pytest.mark.parametrize(
    ("listed", "on"),
    [("none", set()), ("", set()), (ORG_A, {ORG_A}), (f"{ORG_A};{ORG_B}", {ORG_A, ORG_B})],
)
def test_only_a_listed_org_pairs_business_central_after_a_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, listed: str, on: set[str]
):
    from acb_auth import connector_pairing as cp
    from acb_common import get_settings

    r, out = _render(tmp_path, "on", _GOOD, bc_orgs=listed)
    assert r.returncode == 0, r.stderr
    env = dict(ln.split("=", 1) for ln in _read(out / ".env").splitlines()
               if ln.startswith(("BC_CONNECTOR_ORGS=", "LINK_CONNECTOR_ORGS=")))
    assert env["LINK_CONNECTOR_ORGS"] == "*"
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        for org in (ORG_A, ORG_B):
            assert cp.bc_connector_allowed(org) is (org in on)
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()


@needs_bash4
@pytest.mark.parametrize("value", ["*", "not-an-org", f"{ORG_A};*"])
def test_a_bad_bc_list_stops_the_render_and_infra(tmp_path: Path, value: str):
    r, out = _render(tmp_path, "on", _GOOD, bc_orgs=value)
    assert r.returncode != 0
    assert "aroh-bc-connector-orgs holds" in r.stderr
    assert not (out / ".env").exists()
    r = _infra_plan(tmp_path, "gcp.prod.conf", f"AROH_BC_CONNECTOR_ORGS='{value}'")
    assert r.returncode != 0
    assert "AROH_BC_CONNECTOR_ORGS holds" in r.stderr


@needs_bash4
@pytest.mark.parametrize(("line", "want"), [("", "none"), (ORG_A, ORG_A), (f"{ORG_A};{ORG_B}", f"{ORG_A};{ORG_B}")])
def test_infra_always_writes_the_bc_list(tmp_path: Path, line: str, want: str):
    r = _infra_plan(tmp_path, "gcp.prod.conf", f"AROH_BC_CONNECTOR_ORGS='{line}'")
    assert r.returncode == 0, r.stderr
    assert f"aroh-bc-connector-orgs={want}" in r.stdout.replace("\\", "")


def test_no_overlay_writes_the_bc_list():
    """An overlay line wins over the template, so it would open another org."""
    from scripts import aroh_parity_snapshot as snapshot

    assert snapshot.classify("BC_CONNECTOR_ORGS", "*")[0] == "skip"
    for overlay in (GCP / "parity").glob("*.env"):
        assert "BC_CONNECTOR_ORGS" not in _code(_read(overlay)), overlay.name


def test_the_parity_snapshot_never_writes_the_off_list():
    """An overlay line wins over the template, so it would open an org again."""
    from scripts import aroh_parity_snapshot as snapshot

    assert snapshot.classify("TEAM_CHATS_OFF_ORGS", "*")[0] == "skip"
    for overlay in (GCP / "parity").glob("*.env"):
        assert "TEAM_CHATS_OFF_ORGS" not in _code(_read(overlay)), overlay.name


@needs_bash4
@pytest.mark.parametrize(
    ("connect", "orgs", "kept"),
    [
        ("*", "*", True),
        (ORG_A, f"{ORG_A},", True),
        ("*,", ORG_A.upper(), True),
        # Only one of the two flags opens no org: half of the condition each.
        ("*", "", False),
        ("", "*", False),
        # Not empty, and still no org: the gateway reads each as closed.
        (",", "*", False),
        ("*", ",,", False),
        ("not-an-org", "*", False),
    ],
)
def test_the_gate_asks_for_an_org_in_both_flags(
    tmp_path: Path, connect: str, orgs: str, kept: bool
):
    """R5: the gate of the render opens only for `*` or an org id in BOTH
    flags, as ``team_channels/flags.py`` reads them."""
    render = _read(GCP / "render_env.sh")
    start = render.index("wa_door_gate() {")
    fn = render[start : render.index("\n}\n", start) + 3]
    env = tmp_path / "env"
    env.write_text(
        f"X=1\nTEAM_CHATS_CONNECT_ORGS={connect}\nTEAM_CHATS_ORGS={orgs}\nWA_GROUP_TRIAL_SECRET={SECRET}\n",
        encoding="utf-8",
    )
    script = (
        "set -euo pipefail\n"
        f". '{(GCP / 'lib.sh').as_posix()}'\n"
        "note() { printf 'NOTE %s\\n' \"$*\" >&2; }\n" + fn + '\nwa_door_gate "$1"\n'
    )
    r = subprocess.run([BASH or "bash", "-c", script, "gate", str(env)], capture_output=True,
                       text=True, encoding="utf-8", timeout=30)  # fmt: skip
    assert r.returncode == 0, r.stderr
    want = f"WA_GROUP_TRIAL_SECRET={SECRET}" if kept else "WA_GROUP_TRIAL_SECRET="
    assert _read(env).splitlines()[-1] == want
    assert SECRET not in r.stdout + r.stderr


@needs_bash4
@pytest.mark.parametrize(
    "script",
    [
        '#!/bin/bash\ntouch "$WA_MARK"\nexit 1\n',
        "#!/bin/bash\ntouch \"$WA_MARK\"\nprintf 'not-a-secret'\n",
    ],
)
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


# ── 4. The REAL shared script on a temp root ─────────────────────────────────

_ID = r"""#!/bin/bash
[ "$1" = -u ] && { echo 0; exit 0; }
[ -f "$WA_TMP/user" ]
"""
_USERADD = '#!/bin/bash\nprintf "useradd %s\\n" "$*" >> "$WA_LOG"; touch "$WA_TMP/user"\n'
# install -o root -g root needs root: the fake drops the owner and runs the real one.
_INSTALL = r"""#!/bin/bash
a=()
while [ $# -gt 0 ]; do
  case "$1" in -o|-g) shift 2 ;; *) a+=("$1"); shift ;; esac
done
exec /usr/bin/install "${a[@]}"
"""
# docker run ... -v BUILD:/out ...: the fake writes the binary into BUILD.
_DOCKER = r"""#!/bin/bash
printf 'docker %s\n' "$*" >> "$WA_LOG"
out=""
for a in "$@"; do case "$a" in *:/out) out="${a%:/out}" ;; esac; done
printf 'binary-%s\n' "${FAKE_BUILD:-1}" > "$out/wa_group_trial"
"""
# mv that fails on the stamp of the build only, as a run that dies there.
_MV_DIES_ON_THE_STAMP = r"""#!/bin/bash
case "${@: -1}" in */source.tree) exit 1 ;; esac
exec /bin/mv "$@"
"""
_SYSTEMCTL_LOG = '#!/bin/bash\nprintf "systemctl %s\\n" "$*" >> "$WA_LOG"\n'
# install that dies half way through the copy of the binary, as a full disk
# or a power loss does. It writes half a file and fails.
_INSTALL_DIES_ON_THE_BINARY = r"""#!/bin/bash
case "${@: -1}" in
  */wa_group_trial|*/wa_group_trial.new) printf 'half' > "${@: -1}"; exit 1 ;;
esac
a=()
while [ $# -gt 0 ]; do
  case "$1" in -o|-g) shift 2 ;; *) a+=("$1"); shift ;; esac
done
exec /usr/bin/install "${a[@]}"
"""


def _shared_box(tmp: Path) -> tuple[Path, dict[str, str]]:
    bindir = tmp / "bin"
    bindir.mkdir()
    for name, text in (
        ("id", _ID),
        ("useradd", _USERADD),
        ("install", _INSTALL),
        ("docker", _DOCKER),
        ("systemctl", _SYSTEMCTL_LOG),
    ):
        _exe(bindir / name, text)
    root = tmp / "root"
    for d in ("etc/systemd/system", "usr/local/lib", "var/lib"):
        (root / d).mkdir(parents=True)
    env = {
        **os.environ,
        "PATH": f"{bindir}:{os.environ['PATH']}",
        "WA_LOG": str(tmp / "calls.log"),
        "WA_TMP": str(tmp),
        "WA_ROOT": str(root),
        "APP_DIR": str(ROOT),
        "WA_APP_ENV": "none",
        "WA_UNIT_DROPINS": str(DROPIN_DIR),
        "WA_BUILD": "if-changed",
    }
    (tmp / "calls.log").write_text("", encoding="utf-8")
    return root, env


def _shared(env: dict[str, str], *args: str, **more: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", str(SHARED), *args], capture_output=True, text=True, encoding="utf-8",
                          env={**env, **more}, timeout=60)  # fmt: skip


def _mode(p: Path) -> int:
    return stat.S_IMODE(p.stat().st_mode)


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_the_real_install_writes_the_files_the_unit_and_the_dropin(tmp_path: Path):
    root, env = _shared_box(tmp_path)
    r = _shared(env, "install")
    assert r.returncode == 0, r.stderr
    etc = root / "etc/acb-wa-group-trial"
    key, envf = etc / "store.key", etc / "env"
    assert re.fullmatch(r"[0-9a-f]{128}\n", _read(key))
    assert re.search(r"^WA_GROUP_TRIAL_SECRET=[0-9a-f]{64}$", _read(envf), re.M)
    assert re.search(r"^WA_GROUP_TRIAL_GATEWAY=http://127\.0\.0\.1:8080$", _read(envf), re.M)
    assert (_mode(etc), _mode(key), _mode(envf)) == (0o700, 0o600, 0o600)
    binary = root / "usr/local/lib/acb-wa-group-trial/wa_group_trial"
    assert _read(binary) == "binary-1\n" and _mode(binary) == 0o755
    tree = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD:apps/services/wa_group_trial"],
                          capture_output=True, text=True, check=True).stdout  # fmt: skip
    image = _DEFAULT_IMAGE.search(_read(SHARED))
    assert image and _read(binary.parent / "source.tree") == f"{tree.strip()} {image.group(1)}\n"
    assert not (binary.parent / "wa_group_trial.new").exists()
    assert not (binary.parent / "source.tree.new").exists()
    systemd = root / "etc/systemd/system"
    assert _read(systemd / f"{UNIT_NAME}.service") == _read(HOSTINGER / f"{UNIT_NAME}.service")
    d = systemd / f"{UNIT_NAME}.service.d"
    assert sorted(p.name for p in d.iterdir()) == sorted(p.name for p in DROPIN_DIR.glob("*.conf"))
    assert _read(d / DROPIN.name) == _read(DROPIN)
    assert not (systemd / f"{UNIT_NAME}.service.d.new").exists()
    assert not (systemd / f"{UNIT_NAME}.service.d.old").exists()
    calls = _read(tmp_path / "calls.log")
    assert calls.count("docker run") == 1 and "useradd --system" in calls
    assert "systemctl daemon-reload" in calls
    assert not re.search(r"systemctl (enable|start|restart)", calls), "install starts nothing"
    assert key.read_bytes() not in (r.stdout + r.stderr).encode()

    # A second install (a boot, a release): the same key and secret, and no
    # build of the same source.
    k1, e1 = _read(key), _read(envf)
    r = _shared(env, "install", FAKE_BUILD="2")
    assert r.returncode == 0, r.stderr
    assert (_read(key), _read(envf)) == (k1, e1)
    assert _read(binary) == "binary-1\n" and _read(tmp_path / "calls.log").count("docker run") == 1
    # A changed source tree builds again.
    (binary.parent / "source.tree").write_text("0" * 40 + "\n", encoding="utf-8")
    r = _shared(env, "install", FAKE_BUILD="3")
    assert r.returncode == 0, r.stderr
    assert _read(binary) == "binary-3\n"


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_the_default_build_builds_each_time_as_on_hostinger(tmp_path: Path):
    _, env = _shared_box(tmp_path)
    env.pop("WA_BUILD")
    for _ in range(2):
        assert _shared(env, "install").returncode == 0
    assert _read(tmp_path / "calls.log").count("docker run") == 2


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_the_hostinger_app_env_gets_the_line_once_and_none_writes_none(tmp_path: Path):
    root, env = _shared_box(tmp_path)
    app_env = tmp_path / "app.env"
    app_env.write_text("X=1\n", encoding="utf-8")
    env.pop("WA_BUILD")
    assert _shared(env, "install", WA_APP_ENV=str(app_env)).returncode == 0
    assert _shared(env, "install", WA_APP_ENV=str(app_env)).returncode == 0
    lines = [ln for ln in _read(app_env).splitlines() if ln.startswith("WA_GROUP_TRIAL_SECRET=")]
    secret = re.search(
        r"^WA_GROUP_TRIAL_SECRET=(.*)$", _read(root / "etc/acb-wa-group-trial/env"), re.M
    )
    assert secret and lines == [f"WA_GROUP_TRIAL_SECRET={secret.group(1)}"]


@pytest.mark.skipif(
    os.geteuid() == 0 or not shutil.which("openssl"), reason="needs openssl, and not root"
)
def test_a_failed_dropin_copy_keeps_the_old_dropins(tmp_path: Path):
    """S2: the old drop-ins go only after each new one copied."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    d = root / "etc/systemd/system" / f"{UNIT_NAME}.service.d"
    before = _read(d / DROPIN.name)
    bad = tmp_path / "bad-dropins"
    bad.mkdir()
    (bad / "60-aroh-a.conf").write_text("[Service]\n", encoding="utf-8")
    unreadable = bad / "60-aroh-b.conf"
    unreadable.write_text("[Service]\n", encoding="utf-8")
    unreadable.chmod(0)
    try:
        r = _shared(env, "install", WA_UNIT_DROPINS=str(bad))
    finally:
        unreadable.chmod(0o644)
    assert r.returncode != 0
    assert "The old drop-ins stay" in r.stderr
    assert sorted(p.name for p in d.iterdir()) == [DROPIN.name] and _read(d / DROPIN.name) == before
    assert not (d.parent / f"{UNIT_NAME}.service.d.new").exists()


@pytest.mark.skipif(
    os.geteuid() == 0 or not shutil.which("openssl"), reason="needs openssl, and not root"
)
def test_a_stranded_old_dropin_folder_comes_back_before_a_failed_copy(tmp_path: Path):
    """S2: a run that stopped between its two moves left the only copy in
    ``.old``. The next run puts it back, and a failed copy keeps it."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    d = root / "etc/systemd/system" / f"{UNIT_NAME}.service.d"
    before = _read(d / DROPIN.name)
    d.rename(d.parent / f"{UNIT_NAME}.service.d.old")
    bad = tmp_path / "bad-dropins"
    bad.mkdir()
    unreadable = bad / "60-aroh-b.conf"
    unreadable.write_text("[Service]\n", encoding="utf-8")
    unreadable.chmod(0)
    try:
        r = _shared(env, "install", WA_UNIT_DROPINS=str(bad))
    finally:
        unreadable.chmod(0o644)
    assert r.returncode != 0
    assert sorted(p.name for p in d.iterdir()) == [DROPIN.name] and _read(d / DROPIN.name) == before


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_a_new_go_image_builds_again(tmp_path: Path):
    """R3 (a): the stamp holds the image too, so a bump of go_image builds."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    bumped = tmp_path / "wa_group_trial.sh"
    text = _read(SHARED)
    assert text.count('go_image="${WA_GO_IMAGE:-golang:') == 1
    bumped.write_text(
        re.sub(r'go_image="[^"]+"', 'go_image="golang:9.9.9"', text), encoding="utf-8"
    )
    r = subprocess.run(["bash", str(bumped), "install"], capture_output=True, text=True,
                       encoding="utf-8", env={**env, "FAKE_BUILD": "2"}, timeout=60)  # fmt: skip
    assert r.returncode == 0, r.stderr
    binary = root / "usr/local/lib/acb-wa-group-trial/wa_group_trial"
    assert _read(binary) == "binary-2\n"
    assert _read(binary.parent / "source.tree").endswith(" golang:9.9.9\n")


# ── The Go image by digest (task 6404) ─────────────────────────────────────

_DEFAULT_IMAGE = re.compile(r'^go_image="\$\{WA_GO_IMAGE:-(golang:[0-9.]+)\}"$', re.M)
_PINNED_IMAGE = re.compile(r'^WA_GO_IMAGE="(golang:[0-9]+\.[0-9]+\.[0-9]+)@sha256:[0-9a-f]{64}"$', re.M)


def test_aroh_pins_the_go_image_by_digest_and_metorite_keeps_its_tag():
    """A tag can move, so a tag alone fails here. Both hosts name one Go
    version, and the Go job of pr-check tests that version."""
    wa_link = _code(_read(WA_LINK))
    pinned = _PINNED_IMAGE.findall(wa_link)
    assert len(pinned) == 1, "wa_link.sh must name one Go image, with its sha256 digest"
    assert len(re.findall(r"golang:", wa_link)) == 1
    # One line sets it, and one line passes it. A later line could cut the digest.
    assert len(re.findall(r"\bWA_GO_IMAGE=", wa_link)) == 2
    shared = wa_link[wa_link.index("shared() {") :]
    assert 'WA_GO_IMAGE="$WA_GO_IMAGE"' in shared[: shared.index("\n}")]
    assert _DEFAULT_IMAGE.findall(_code(_read(SHARED))) == pinned
    assert f"-w /src {pinned[0]} " in _read(ROOT / ".github/workflows/pr-check.yml")
    assert "WA_GO_IMAGE" not in _read(ROOT / "scripts" / "vps_apply.sh")


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_the_build_uses_the_image_that_the_host_gives(tmp_path: Path):
    root, env = _shared_box(tmp_path)
    image = f"golang:1.2.3@sha256:{'d' * 64}"
    r = _shared(env, "install", WA_GO_IMAGE=image)
    assert r.returncode == 0, r.stderr
    assert f" {image} go build " in _read(tmp_path / "calls.log")
    stamp = root / "usr/local/lib/acb-wa-group-trial/source.tree"
    assert _read(stamp).endswith(f" {image}\n")


# ── The cap of numbers (task 6406) ─────────────────────────────────────────


def test_the_unit_holds_the_memory_of_the_cap_and_the_runbook_names_both():
    """The default cap needs 20 MB for each number under GOMEMLIMIT. A higher
    default with the same unit fails here."""
    config = _read(ROOT / "apps/services/wa_group_trial/config.go")
    cap = int(re.search(r"defaultMaxDevices = (\d+)", config).group(1))
    unit = _code(_read(HOSTINGER / f"{UNIT_NAME}.service"))
    # The unit can raise the cap (runbook §6c). Its own memory must follow.
    raised = re.search(r"^Environment=WA_GROUP_TRIAL_MAX_DEVICES=(\d+)$", unit, re.M)
    cap = int(raised.group(1)) if raised else cap
    wall = int(re.search(r"^MemoryMax=(\d+)M$", unit, re.M).group(1))
    limit = int(re.search(r"^Environment=GOMEMLIMIT=(\d+)MiB$", unit, re.M).group(1))
    assert cap * 20 <= limit < wall
    # One place holds the cap and its memory. The Aroh drop-in sets neither.
    dropin = _code(_read(ROOT / "deploy/gcp/units" / f"{UNIT_NAME}.service.d/60-aroh-wa-link.conf"))
    assert not re.search(r"MAX_DEVICES|MemoryMax|GOMEMLIMIT", dropin)
    runbook = _read(ROOT / "docs" / "team_chats_runbook.md")
    section = runbook[runbook.index("## 6c. ") : runbook.index("## 7. ")]
    assert f"holds {cap} numbers at most" in section
    assert f"`MemoryMax` is {wall} MB, for {cap} numbers" in section
    assert "WA_GROUP_TRIAL_MAX_DEVICES" in section
    # The words that the admin reads at the cap.
    words = _read(ROOT / "workbench/control_plane/src/app/team-chats/lib/words.ts")
    said = re.search(r'^  full: "([^"]+)",$', words, re.M).group(1)
    assert f'"{said}"' in section


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_a_run_that_dies_before_the_stamp_builds_again(tmp_path: Path):
    """R3 (b): the old stamp goes before the binary changes, and the new one
    comes last. A run that stops between them leaves no stamp."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    binary = root / "usr/local/lib/acb-wa-group-trial/wa_group_trial"
    stamp = binary.parent / "source.tree"
    good = _read(stamp)
    # The same stamp, and a binary that cannot run: this run builds.
    binary.chmod(0o644)
    _exe(tmp_path / "bin" / "mv", _MV_DIES_ON_THE_STAMP)
    r = _shared(env, "install", FAKE_BUILD="2")
    assert r.returncode != 0
    assert _read(binary) == "binary-2\n" and not stamp.exists(), (
        "a stale stamp would skip the next build"
    )
    (tmp_path / "bin" / "mv").unlink()
    r = _shared(env, "install", FAKE_BUILD="3")
    assert r.returncode == 0, r.stderr
    assert _read(binary) == "binary-3\n" and _read(stamp) == good


#: The final path of the binary, in each spelling: $bin, ${bin},
#: $bin_dir/wa_group_trial or ${bin_dir}/wa_group_trial. A name with .new
#: after it is the copy, not the final path. This form reads the raw text.
_FINAL_BIN = r"\$(?:\{bin\}|bin)(?![\w.])|\$(?:\{bin_dir\}|bin_dir)\"?/wa_group_trial(?![\w.])"
#: The same path as one shell word, after the quotes go.
_FINAL_WORD = re.compile(r"\$(?:\{bin\}|bin)|\$(?:\{bin_dir\}|bin_dir)/+wa_group_trial")
#: The folder of the binary as one shell word.
_BIN_DIR_WORD = re.compile(r"\$(?:\{bin_dir\}|bin_dir)/*")
#: A redirection onto the final path, read from the character after a ">".
_ONTO_BIN = re.compile(r"[>|&\s]*\"?(?:" + _FINAL_BIN + ")")
#: A redirection word, such as ">", "2>", ">>x" or "2>&1".
_REDIRECT_WORD = re.compile(r"(?:\d*|&)(?:>>|>\||>&|>|<<<|<<|<&|<>|<)|&>>?")
#: A variable assignment before a command, such as X=1.
_ASSIGN_WORD = re.compile(r"[A-Za-z_]\w*=.*")
#: The shell keywords that can come before a command.
_KEYWORDS = frozenset({"if", "then", "else", "elif", "do", "while", "until", "!", "{", "("})
#: A command that runs the next command, and its options that take a value.
_WRAPPERS = {
    "sudo": frozenset({"-u", "-g", "-p", "-C", "-D", "-h", "-r", "-t", "-U", "-T"}),
    "command": frozenset(),
    "env": frozenset({"-u", "-C", "-S"}),
    "time": frozenset({"-f", "-o"}),
}
#: The copy commands. The letters are the short options that take a value.
#: The last operand, or the folder of -t, is the destination.
_COPIERS = {"cp": "tS", "install": "mogtS", "mv": "tS", "ln": "tS", "rsync": "efTBM"}
#: The long options of the copy commands that take the next word as a value.
_LONG_VALUE = frozenset(
    {"--mode", "--owner", "--group", "--target-directory", "--suffix", "--rsh", "--filter"}
)


def _shell_words(cmd: str) -> list[str]:
    """The words of one command, with no quotes and no redirection."""
    try:
        words = shlex.split(cmd)
    except ValueError:
        words = [w.strip("'\"") for w in cmd.split()]
    out: list[str] = []
    skip = False
    for w in words:
        if skip:
            skip = False
            continue
        m = _REDIRECT_WORD.match(w)
        if m:
            # A bare ">" takes the next word as its file.
            skip = m.end() == len(w)
            continue
        out.append(w)
    return out


def _verb(words: list[str]) -> tuple[str, list[str]] | None:
    """The command name and its arguments. The keywords, the assignments and
    the wrappers sudo, command, env and time go first. A path such as
    /usr/bin/install gives the name install."""
    opts: frozenset[str] | None = None
    i = 0
    while i < len(words):
        w = words[i]
        if opts is not None and w.startswith("-") and w != "-":
            if opts is _WRAPPERS["command"] and w in ("-v", "-V"):
                return None  # "command -v" finds a command and does not run it.
            i += 2 if w in opts else 1
        elif w in _KEYWORDS or _ASSIGN_WORD.fullmatch(w):
            i += 1
        elif w.rsplit("/", 1)[-1] in _WRAPPERS:
            opts = _WRAPPERS[w.rsplit("/", 1)[-1]]
            i += 1
        else:
            return w.rsplit("/", 1)[-1], words[i + 1 :]
    return None


def _option_values(args: list[str], shorts: str, longs: tuple[str, ...]) -> list[str]:
    """The value of each option in shorts (one letter each) or longs."""
    values = []
    for j, a in enumerate(args):
        nxt = args[j + 1] if j + 1 < len(args) else ""
        for name in longs:
            if a == name:
                values.append(nxt)
            elif a.startswith(name + "="):
                values.append(a[len(name) + 1 :])
        if a.startswith("-") and not a.startswith("--"):
            # A cluster such as -fsSo: the first letter in shorts takes the
            # rest of the word, or the next word.
            for k, ch in enumerate(a[1:], start=1):
                if ch in shorts:
                    values.append(a[k + 1 :] or nxt)
                    break
    return values


def _copy_destinations(verb: str, args: list[str]) -> list[str]:
    """The paths that a cp, install, mv, ln or rsync writes."""
    letters = _COPIERS[verb]
    operands: list[str] = []
    target = None
    j, end = 0, False
    while j < len(args):
        a = args[j]
        nxt = args[j + 1] if j + 1 < len(args) else None
        if end or not a.startswith("-") or a == "-":
            operands.append(a)
        elif a == "--":
            end = True
        elif a.startswith("--"):
            name, eq, value = a.partition("=")
            if name in _LONG_VALUE and not eq:
                value, j = nxt or "", j + 1
            if name == "--target-directory":
                target = value
        else:
            for k, ch in enumerate(a[1:], start=1):
                if ch in letters:
                    value = a[k + 1 :]
                    if not value:
                        value, j = nxt or "", j + 1
                    if ch == "t" and verb != "rsync":
                        target = value
                    break
        j += 1

    def into(folder: str, source: str) -> str:
        return folder.rstrip("/") + "/" + source.rstrip("/").rsplit("/", 1)[-1]

    if target is not None:
        return [into(target, s) for s in operands]
    if len(operands) < 2:
        return []
    dest = operands[-1]
    if _BIN_DIR_WORD.fullmatch(dest):
        # A copy into the folder keeps the name of the source.
        return [into(dest, s) for s in operands[:-1]]
    return [dest]


def _command_writes(cmd: str) -> bool:
    """True when the words of one command write the final path. A copy
    counts by its destination only, so a copy FROM the binary is a read."""
    found = _verb(_shell_words(cmd))
    if found is None:
        return False
    verb, args = found
    if verb in _COPIERS:
        paths = _copy_destinations(verb, args)
    elif verb == "tee":
        paths = [a for a in args if not a.startswith("-")]
    elif verb == "dd":
        paths = [a[3:] for a in args if a.startswith("of=")]
    elif verb == "curl":
        paths = _option_values(args, "o", ("--output",))
    elif verb == "wget":
        paths = _option_values(args, "O", ("--output-document",))
    elif verb == "go" and "build" in args:
        paths = _option_values(args, "o", ())
    else:
        return False
    return any(_FINAL_WORD.fullmatch(p) for p in paths)


def _binary_writes(line: str) -> list[str]:
    """Each command of one shell line that writes the final path of the
    binary. That is a writer command whose destination is the path, or a
    ">", ">>" or ">|" onto it.

    The scan splits the line into commands at each ";", "&", "|", "(", ")"
    and "$(" that is not in quotes. A ">" in quotes is not a redirection.
    The words of each command then lose the shell keywords (if, then, else,
    elif, do, while, until, "!", "{"), the assignments and the wrappers
    sudo, command, env and time. What is left starts with the command name.

    The writers are cp, install, mv, ln and rsync by their destination, tee
    by a file argument, dd by "of=", curl by "-o", wget by "-O" and
    "go build" by "-o".

    ADVISORY: this is not a shell parser. It does not read an alias, a
    variable that holds the path, a write by a command in another function,
    or a wrapper such as nice, nohup, exec, timeout or xargs. A move or a
    removal of the binary to another path is not a write of the path."""
    parts: list[str] = []
    redirects: list[tuple[int, int]] = []
    stack: list[str] = []
    start = i = 0
    while i < len(line):
        c, top = line[i], (stack[-1] if stack else "")
        if top == "'":
            if c == "'":
                stack.pop()
        elif c == "\\":
            i += 1
        elif top == '"' and c == '"':
            stack.pop()
        elif line.startswith("$(", i):
            stack.append("(")
            parts.append(line[start:i])
            start = i + 2
            i += 1
        elif top == '"':
            pass
        elif c in "'\"":
            stack.append(c)
        elif c == "&" and (line[i - 1 : i] in ("<", ">") or line[i + 1 : i + 2] == ">"):
            pass  # The "&" of ">&", "<&" or "&>" is part of a redirection.
        elif c in ";&|()":
            if c == "(":
                stack.append("(")
            elif c == ")" and top == "(":
                stack.pop()
            parts.append(line[start:i])
            start = i + 1
        elif c == ">":
            redirects.append((len(parts), i + 1))
        i += 1
    parts.append(line[start:])
    hits = {n for n, at in redirects if _ONTO_BIN.match(line, at)}
    return [cmd.strip() for n, cmd in enumerate(parts) if n in hits or _command_writes(cmd)]


def _writes_the_binary(line: str) -> bool:
    """True when one shell line writes the final path of the binary."""
    return bool(_binary_writes(line))


@pytest.mark.parametrize(
    ("line", "writes"),
    [
        ('if ! install -m 0755 "$build/wa_group_trial" "${bin}"; then die "x"; fi', True),
        ('if [ -n "$build" ]; then cp "$build/wa_group_trial" "$bin"; fi', True),
        ('else cp x "$bin"', True),
        ('do cp x "$bin"; done', True),
        ('while cp x "$bin"; do :; done', True),
        ('until cp x "$bin"; do :; done', True),
        ('time cp a "$bin"', True),
        ('/usr/bin/install -m 0755 a "$bin"', True),
        ('sudo -u root cp a "$bin"', True),
        ('command -p cp a "$bin"', True),
        ('env X=1 cp a "$bin"', True),
        ('cat a > "$bin"', True),
        ('cat a >| "$bin"', True),
        ('a | tee "$bin"', True),
        ('dd if=a of="$bin"', True),
        ('cp a "$bin_dir/wa_group_trial"', True),
        ('cp -t "$bin_dir" "$build/wa_group_trial"', True),
        ('install -m 0755 "$build/wa_group_trial" "$bin_dir"', True),
        ('rsync -a "$build/wa_group_trial" "$bin"', True),
        ('curl -fsSo "$bin" https://example.invalid/x', True),
        ('go build -o "$bin" .', True),
        ('mv -f "$bin.new" "$bin" || die "x"', True),
        ('echo "the binary is in $bin"', False),
        ('sha256sum "$bin"', False),
        ('cp "$bin" "$bin_dir/wa_group_trial.prev"', False),
        ('install -m 0755 a "$bin.new"', False),
        ('echo "> $bin"', False),
        ('[ -x "$bin" ] || die "x: $bin"', False),
        ("command -v install >/dev/null", False),
        ('install -d -o root -g root -m 0755 "$bin_dir"', False),
        ('cp a "$bin" 2>&1 >/dev/null', True),
        ('printf "%s" "$stamp" > "$bin_dir/source.tree.new"', False),
    ],
)
def test_the_binary_write_check_reads_each_form(line: str, writes: bool):
    """A self-test of ``_writes_the_binary`` on each form it must read."""
    assert _writes_the_binary(line) is writes, line


def test_the_binary_write_check_names_the_writer_command_only():
    """A guard after the rename stays out of the command that writes."""
    assert _binary_writes('mv -f "$bin.new" "$bin" || die "x"') == ['mv -f "$bin.new" "$bin"']


@pytest.mark.skipif(
    not (shutil.which("openssl") and shutil.which("git")), reason="needs openssl and git"
)
def test_a_failed_binary_copy_keeps_the_old_binary(tmp_path: Path):
    """The binary goes to ``$bin.new`` first, and only a rename puts it on
    ``$bin``. So a copy that dies half way leaves the old binary whole, and
    leaves no ``.new``. An install straight onto ``$bin`` fails here."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    binary = root / "usr/local/lib/acb-wa-group-trial/wa_group_trial"
    assert _read(binary) == "binary-1\n"
    # A binary that cannot run: this run builds again.
    binary.chmod(0o644)
    _exe(tmp_path / "bin" / "install", _INSTALL_DIES_ON_THE_BINARY)
    r = _shared(env, "install", FAKE_BUILD="2")
    assert r.returncode != 0 and "the binary did not copy" in r.stderr, r.stderr
    assert _read(binary) == "binary-1\n", "a failed copy left half a binary in place"
    assert not (binary.parent / "wa_group_trial.new").exists()
    # The text says the same: one install onto .new, then one rename onto $bin.
    code = shell_code(_read(SHARED))
    body = code[
        code.index("build_binary() {") : code.index("\n}\n", code.index("build_binary() {"))
    ]
    copy = body.index('"$build/wa_group_trial" "$bin.new"')
    move = body.index('mv -f "$bin.new" "$bin"')
    assert copy < move
    # Each command that WRITES the final path. Only the rename may write it,
    # so a second write onto it fails here. A command that only reads it or
    # names it in a message does not count. A "\" at the end of a line joins
    # it to the next line.
    rows = [ln.strip() for ln in body.replace("\\\n", " ").splitlines()]
    writes = [cmd for ln in rows for cmd in _binary_writes(ln)]
    assert writes == ['mv -f "$bin.new" "$bin"'], f"only the rename may write $bin: {writes}"
    assert any(ln.startswith('if [ -x "$bin" ] &&') for ln in rows), "the -x check is gone"


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_the_dropin_folder_never_goes_away(tmp_path: Path):
    """R4: a power loss at any point leaves the folder with the deny. The
    install writes each changed drop-in under a hidden name and renames it.
    It keeps the folder, it leaves a drop-in that did not change, and it
    takes out a drop-in that is not in the source folder."""
    root, env = _shared_box(tmp_path)
    assert _shared(env, "install").returncode == 0
    d = root / "etc/systemd/system" / f"{UNIT_NAME}.service.d"
    folder = d.stat().st_ino
    deny = (d / DROPIN.name).stat().st_ino
    (d / "99-old.conf").write_text("[Service]\n", encoding="utf-8")
    src = tmp_path / "dropins"
    src.mkdir()
    shutil.copy(DROPIN, src / DROPIN.name)
    (src / "70-more.conf").write_text("[Service]\n", encoding="utf-8")
    r = _shared(env, "install", WA_UNIT_DROPINS=str(src))
    assert r.returncode == 0, r.stderr
    assert d.stat().st_ino == folder
    assert (d / DROPIN.name).stat().st_ino == deny, "an unchanged drop-in stays as it is"
    assert sorted(p.name for p in d.iterdir()) == sorted([DROPIN.name, "70-more.conf"])
    code = _code(_read(SHARED))
    body = code[
        code.index("install_unit() {") : code.index("\n}\n", code.index("install_unit() {"))
    ]
    assert not re.search(r'mv -f "\$d"|rm -rf -- "\$d"(?:\s|$)', body)


@pytest.mark.skipif(not shutil.which("openssl"), reason="needs openssl")
def test_files_makes_the_key_and_the_secret_once(tmp_path: Path):
    root, env = _shared_box(tmp_path)
    assert _shared(env, "files").returncode == 0
    etc = root / "etc/acb-wa-group-trial"
    k1, e1 = _read(etc / "store.key"), _read(etc / "env")
    assert _shared(env, "files").returncode == 0
    assert (_read(etc / "store.key"), _read(etc / "env")) == (k1, e1)
    assert "docker" not in _read(tmp_path / "calls.log")
