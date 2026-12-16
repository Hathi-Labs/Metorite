"""AROH-REL (task 6345): a release of the Aroh VM with no downtime.

``deploy/gcp/RELEASE.md`` is the runbook. ``infra.sh release <sha>`` builds the
new commit in its own folder beside the live one, then ``switch.sh`` moves the
live path. These tests are the four fences of the task:

1. no VM restart: ``infra.sh release`` and ``rollback`` call no
   ``instances reset``, ``stop`` or ``start``,
2. build before switch: ``release.sh`` runs the render and the build phase,
   with the migrations, before ``zdr_switch``,
3. no switch on a failed health check: ``switch.sh`` with fake hooks keeps the
   live path when a candidate fails,
4. rollback keeps the previous folder: a switch and a rollback remove no
   release folder, and the leaving folder becomes the previous one.

The behaviour tests run ``switch.sh`` in bash, in a temporary folder, with
fake hooks. Nothing reaches Google, systemd or a database.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _function(text: str, name: str) -> str:
    """The body of the bash function NAME, up to the first line that is '}'."""
    m = re.search(rf"^{re.escape(name)}\(\) \{{\n(.*?)^\}}\n", text, re.S | re.M)
    assert m, f"no function {name}"
    return m.group(1)


def _code(text: str) -> str:
    """The text with each comment line taken out."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


# ── 1. No VM restart ────────────────────────────────────────────────────────


def test_release_and_rollback_never_restart_the_vm() -> None:
    infra = _read(GCP / "infra.sh")
    for name in ("release", "rollback", "vm_release", "vm_release_md", "ref_follows_live", "status"):
        body = _code(_function(infra, name))
        for verb in ("reset", "stop", "start", "delete"):
            assert not re.search(rf"instances\s+{verb}\b", body), f"{name} calls instances {verb}"
    remote = _code(_read(GCP / "remote_release.sh"))
    assert remote.strip().endswith('echo "AROH-REMOTE cmd=$cmd rc=$rc"\nexit "$rc"'), remote[-200:]
    assert "reboot" not in remote and "shutdown" not in remote and "poweroff" not in remote


def test_release_takes_the_backup_before_the_vm_step() -> None:
    body = _code(_function(_read(GCP / "infra.sh"), "release"))
    backup = body.index("gcloud sql backups create")
    successful = body.index("SUCCESSFUL")
    remote = body.index("vm_release release")
    assert backup < successful < remote
    # release.sh refuses to start with no backup id.
    rel = _code(_read(GCP / "release.sh"))
    assert rel.index("AROH_BACKUP_ID") < rel.index('bash "$GCP_DIR/deploy.sh"')


def test_aroh_ref_follows_the_live_folder_only_after_the_vm_step() -> None:
    """A refused release must not leave aroh-ref at the refused sha (review B2)."""
    infra = _read(GCP / "infra.sh")
    for name in ("release", "rollback"):
        body = _code(_function(infra, name))
        assert "aroh-ref=" not in body, name
        assert body.index("vm_release ") < body.index("ref_follows_live"), name
        # ref_follows_live runs on failure too: rc is kept, not fatal at once.
        assert "|| rc=$?" in body, name
    follow = _code(_function(infra, "ref_follows_live"))
    assert "AROH-LIVE sha=" in follow and "readlink /opt/acb/app" in follow
    remote = _read(GCP / "remote_release.sh")
    assert 'src_before="$(git -C "$src" rev-parse HEAD)"' in remote
    assert 'checkout -q --detach --force "$src_before"' in remote
    assert "echo 99 > \"$rcf\"" in remote  # no endless wait on a dead unit
    assert "inactive|failed)" in remote and "|| { sleep 2; continue; }" in remote
    # A second release never moves the root clone under one that runs.
    assert remote.index('"aroh-release-[0-9]*"') < remote.index('git -C "$src" fetch')
    # After an SSH drop, the live folder is read only once no release runs.
    assert "aroh-release-[0-9]*" in follow and "busy" in follow


def test_release_pins_a_sha_on_every_stack() -> None:
    body = _code(_function(_read(GCP / "infra.sh"), "release"))
    assert 'sha="$(pin_ref "$ref")"' in body
    assert "ref_for_conf" not in body


# ── 2. Build before switch ──────────────────────────────────────────────────


def test_release_builds_and_migrates_before_the_switch() -> None:
    rel = _code(_read(GCP / "release.sh"))
    main = rel[rel.index("# ── release <sha>") if "# ── release <sha>" in rel else rel.index('sha="${2:-}"'):]
    order = [
        'bash "$GCP_DIR/release_dir.sh" prepare',
        'bash "$GCP_DIR/bootstrap.sh"',
        'AROH_APP_DIR="$dir" bash "$GCP_DIR/render_env.sh"',
        'AROH_APP_DIR="$dir" AROH_DEPLOY_PHASE=build bash "$GCP_DIR/deploy.sh"',
        'zdr_switch "$dir"',
        'AROH_DEPLOY_PHASE=after bash "$GCP_DIR/deploy.sh"',
    ]
    at = [main.index(step) for step in order]
    assert at == sorted(at), order
    # A failed build ends the script before the switch.
    assert 'deploy.sh" || refuse' in main


def test_deploy_build_phase_runs_the_migrations_and_no_restart_of_a_live_unit() -> None:
    deploy = _read(GCP / "deploy.sh")
    build_end = deploy.index('fi  # phase != after: steps 1 to 6')
    build = _code(deploy[:build_end])
    assert 'bash "$GCP_DIR/db_init.sh"' in build
    for unit in ("acb-gateway", "acb-workbench", "acb-operator-console", "acb-customer-console"):
        assert f"systemctl restart {unit}" not in build, unit
    # The four live units restart only in phase all.
    step7 = deploy[deploy.index('if [ "$phase" = all ]; then'):]
    assert step7.index("systemctl restart acb-gateway.service") < step7.index("fi  # phase all")
    # The build phase never restarts Redis: acb.service is Required by the gateway.
    redis = deploy[deploy.index('say "3. Redis"'):deploy.index("# ── 4. Python")]
    build_branch = redis[redis.index('if [ "$phase" = build ]; then'):redis.index("else")]
    assert "systemctl restart acb.service" not in build_branch


@needs_bash
def test_deploy_refuses_an_unknown_phase() -> None:
    r = subprocess.run(["bash", str(GCP / "deploy.sh")], env={"PATH": "/usr/bin:/bin", "AROH_DEPLOY_PHASE": "x"},
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 1 and "AROH_DEPLOY_PHASE" in r.stderr


@needs_bash
@pytest.mark.parametrize("value,ok", [
    ("", True),
    ("/opt/acb/app", True),
    (f"/opt/aroh/releases/{SHA_A}", True),
    ("/opt/aroh/releases/abc", False),
    ("/etc", False),
    (f"/opt/aroh/releases/{SHA_A}/../../etc", False),
])
def test_lib_takes_only_a_release_folder_as_app(value: str, ok: bool) -> None:
    env = {"PATH": "/usr/bin:/bin"}
    if value:
        env["AROH_APP_DIR"] = value
    r = subprocess.run(["bash", "-c", f'. "{GCP / "lib.sh"}" && printf %s "$APP"'], env=env,
                       capture_output=True, text=True, timeout=30)
    assert (r.returncode == 0) is ok, r.stderr
    if ok:
        assert r.stdout == (value or "/opt/acb/app")


# ── The Caddy side ports ────────────────────────────────────────────────────


def test_caddy_falls_back_to_the_side_port_of_each_public_site() -> None:
    caddy = _read(GCP / "caddy" / "Caddyfile.template")
    for host, live, side in (("api", 8080, 18080), ("app", 3001, 13001), ("operator", 3002, 13002)):
        block = caddy[caddy.index(f"{host}.{{{{BASE}}}} {{"):]
        block = block[:block.index("\n}\n")]
        assert f"reverse_proxy 127.0.0.1:{live} 127.0.0.1:{side} {{" in block, host
        assert "lb_policy first" in block and "fail_duration 2s" in block, host
        assert "lb_try_duration 30s" in block, host
    # The forms host keeps one upstream (test_forms_host.py owns its block).
    forms = caddy[caddy.index("forms.{{BASE}} {"):]
    forms = forms[:forms.index("\n}\n")]
    assert "18080" not in forms


def test_the_candidates_use_the_side_ports_and_run_no_timed_loop() -> None:
    rel = _read(GCP / "release.sh")
    start = _function(rel, "zdr_cand_start")
    for port in ("18090", "18080", "13001", "13002"):
        assert f"--port {port}" in start or f"-p {port}" in start, port
    for flag in ("EMAIL_SYNC_ENABLED=false", "WORKFLOW_SCHEDULER_ENABLED=false", "CONSOLE_BOOTSTRAP_ENABLED=false",
                 "MY_DAY_LOOP_ENABLED=false", "GATEWAY_DRAIN_URL=http://127.0.0.1:18080/internal/drain"):
        assert flag in start, flag
    assert "--host 127.0.0.1 --port 18080" in start
    # The candidate gateway's agents call the candidate, not the closed 8080.
    assert "LITELLM_BASE_URL=http://127.0.0.1:18080" in start and "GATEWAY_URL=http://127.0.0.1:18080" in start
    # No time limit: systemd 255 cannot lift it when only the candidates serve.
    assert "RuntimeMaxSec" not in _code(_function(rel, "cand_unit"))
    assert "a release left its candidates serving" in rel


def test_the_candidate_gateway_has_the_sandbox_and_the_drain_of_the_live_one() -> None:
    props = _function(_read(GCP / "release.sh"), "cand_gw_props")
    live = _read(ROOT / "deploy" / "hostinger" / "acb-gateway.service.d" / "50-hardening.conf")
    for key in ("ProtectSystem=strict", "ProtectHome=read-only", "ProtectProc=invisible", "CapabilityBoundingSet=",
                "LockPersonality=yes", "RestrictRealtime=yes", "ProtectKernelModules=yes"):
        assert key in live and key in props, key
    assert "/etc/acb" in props and "/run/docker.sock" in props
    assert "gateway-drain.sh" in props and "TimeoutStopSec=75" in props


def test_the_live_units_stop_before_the_flip() -> None:
    sw = _code(_read(GCP / "switch.sh"))
    body = sw[sw.index("zdr_switch() {"):sw.index("zdr_rollback() {")]
    assert body.index("zdr_live_stop") < body.index('zdr_point "$ZDR_LINK" "$new"') < body.index("zdr_live_start")


def test_adopt_rewrites_the_venv_paths() -> None:
    rd = _read(GCP / "release_dir.sh")
    # It runs at each call, after adopt, so a failed run is repaired by the next one.
    assert rd.index("AROH-ADOPT sha=") < rd.index("# ── The venv of a folder that was /opt/acb/app")
    part = rd[rd.index("# ── The venv of a folder that was /opt/acb/app"):rd.index("# ── Prune")]
    assert 'b"/opt/acb/app/"' in part and "*.pth" in part and '"bin"' in part
    assert '|| fail "the venv paths' in part


# ── 3 and 4. switch.sh with fake hooks ──────────────────────────────────────

HARNESS = r"""
set -euo pipefail
. "$GCP/switch.sh"
ZDR_LINK="$T/app"
ZDR_RELEASES="$T/releases"
ZDR_PREVIOUS="$T/previous"
ZDR_AS=""
log() { printf '%s\n' "$*" >> "$T/calls"; }
zdr_cand_start() { log "cand_start $(basename "$1")"; [ "${FAIL:-}" != cand_start ]; }
zdr_cand_health() { log "cand_health $(basename "$1") live=$(basename "$(readlink "$ZDR_LINK")")"; [ "${FAIL:-}" != health ]; }
zdr_cand_stop() { log "cand_stop"; }
zdr_cand_keep() { log "cand_keep"; }
zdr_live_stop() { log "live_stop $(basename "$(readlink "$ZDR_LINK")")"; [ "${FAIL:-}" != stop ]; }
zdr_live_start() {
  local now; now="$(basename "$(readlink "$ZDR_LINK")")"
  log "live_start $now"
  [ "${FAIL:-}" != live ] || [ "$now" != "${FAIL_ON:-}" ]
}
zdr_settle() { log settle; }
"""


def _tree(tmp: Path, live: str, previous: str | None = None, extra: tuple[str, ...] = ()) -> None:
    rel = tmp / "releases"
    for sha in {live, *(previous and [previous] or []), *extra}:
        (rel / sha).mkdir(parents=True, exist_ok=True)
        (rel / sha / "marker").write_text(sha, encoding="utf-8")
    (tmp / "app").symlink_to(rel / live)
    if previous:
        (tmp / "previous").symlink_to(rel / previous)


def _run(tmp: Path, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    full = {"PATH": "/usr/bin:/bin", "GCP": str(GCP), "T": str(tmp), **env}
    return subprocess.run(["bash", "-c", HARNESS + script], env=full, capture_output=True, text=True, timeout=60)


def _live(tmp: Path) -> str:
    return Path(str((tmp / "app").readlink())).name


def _calls(tmp: Path) -> list[str]:
    p = tmp / "calls"
    return p.read_text(encoding="utf-8").splitlines() if p.exists() else []


def _switch_line(out: str) -> str:
    lines = [line for line in out.splitlines() if line.startswith("AROH-SWITCH ")]
    assert len(lines) == 1, out
    return lines[0]


@needs_bash
def test_switch_moves_the_live_path_after_the_health_check(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A, extra=(SHA_B,))
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_B}"')
    assert r.returncode == 0, r.stderr
    assert _live(tmp_path) == SHA_B
    assert Path(str((tmp_path / "previous").readlink())).name == SHA_A
    assert (tmp_path / "releases" / SHA_A / "marker").exists()
    line = _switch_line(r.stdout)
    assert line.startswith(f"AROH-SWITCH from={SHA_A} to={SHA_B} state=switched seconds=")
    calls = _calls(tmp_path)
    # The health check ran while the OLD folder was live, before the flip.
    assert calls[:2] == [f"cand_start {SHA_B}", f"cand_health {SHA_B} live={SHA_A}"]
    assert calls[2:] == [f"live_stop {SHA_A}", f"live_start {SHA_B}", "settle", "cand_stop"]


@needs_bash
@pytest.mark.parametrize("fail", ["health", "cand_start"])
def test_no_switch_when_a_candidate_fails(tmp_path: Path, fail: str) -> None:
    _tree(tmp_path, SHA_A, previous=SHA_C, extra=(SHA_B,))
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_B}"', FAIL=fail)
    assert r.returncode == 1
    assert _live(tmp_path) == SHA_A
    assert Path(str((tmp_path / "previous").readlink())).name == SHA_C
    assert "state=refused" in _switch_line(r.stdout)
    calls = _calls(tmp_path)
    assert not any(c.startswith("live_") for c in calls), calls
    assert calls[-1] == "cand_stop"


@needs_bash
def test_a_live_unit_that_fails_on_the_new_folder_goes_back(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A, extra=(SHA_B,))
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_B}"', FAIL="live", FAIL_ON=SHA_B)
    assert r.returncode == 1
    assert _live(tmp_path) == SHA_A
    assert "state=rolled-back" in _switch_line(r.stdout)
    assert _calls(tmp_path)[-6:] == [f"live_stop {SHA_A}", f"live_start {SHA_B}", f"live_stop {SHA_B}",
                                     f"live_start {SHA_A}", "settle", "cand_stop"]


@needs_bash
def test_a_live_unit_that_does_not_stop_keeps_the_old_folder(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A, extra=(SHA_B,))
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_B}"', FAIL="stop")
    assert r.returncode == 1 and _live(tmp_path) == SHA_A
    assert "state=refused" in _switch_line(r.stdout)
    assert _calls(tmp_path)[-3:] == [f"live_start {SHA_A}", "settle", "cand_stop"]


@needs_bash
def test_candidates_keep_serving_when_neither_folder_comes_up(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A, extra=(SHA_B,))
    script = f'''zdr_live_start() {{ log "live_start $(basename "$(readlink "$ZDR_LINK")")"; return 1; }}
zdr_switch "$T/releases/{SHA_B}"'''
    r = _run(tmp_path, script)
    assert r.returncode == 1
    assert "state=failed-candidates-serve" in _switch_line(r.stdout)
    calls = _calls(tmp_path)
    assert "cand_stop" not in calls[2:] and calls[-1] == "cand_keep"
    assert _live(tmp_path) == SHA_A


@needs_bash
def test_rollback_keeps_both_folders_and_a_second_rollback_goes_forward(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A, extra=(SHA_B,))
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_B}"; zdr_rollback')
    assert r.returncode == 0, r.stderr
    assert _live(tmp_path) == SHA_A
    assert Path(str((tmp_path / "previous").readlink())).name == SHA_B
    assert (tmp_path / "releases" / SHA_A).is_dir() and (tmp_path / "releases" / SHA_B).is_dir()
    lines = [line for line in r.stdout.splitlines() if line.startswith("AROH-SWITCH ")]
    assert lines[1].startswith(f"AROH-SWITCH from={SHA_B} to={SHA_A} state=switched")
    r2 = _run(tmp_path, "zdr_rollback")
    assert r2.returncode == 0 and _live(tmp_path) == SHA_B


@needs_bash
def test_rollback_with_a_failed_health_check_stays(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_B, previous=SHA_A)
    r = _run(tmp_path, "zdr_rollback", FAIL="health")
    assert r.returncode == 1 and _live(tmp_path) == SHA_B
    assert "state=refused" in _switch_line(r.stdout)


@needs_bash
def test_rollback_with_no_previous_release_refuses(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A)
    r = _run(tmp_path, "zdr_rollback")
    assert r.returncode == 1 and _live(tmp_path) == SHA_A
    assert _calls(tmp_path) == []


@needs_bash
def test_switch_to_the_live_folder_changes_nothing(tmp_path: Path) -> None:
    _tree(tmp_path, SHA_A)
    r = _run(tmp_path, f'zdr_switch "$T/releases/{SHA_A}"')
    assert r.returncode == 0 and "state=unchanged" in _switch_line(r.stdout)
    assert _calls(tmp_path) == []


@needs_bash
@pytest.mark.parametrize("target", ["/etc", "$T/releases/abc", "$T/elsewhere/" + SHA_B])
def test_switch_refuses_a_folder_that_is_not_a_release(tmp_path: Path, target: str) -> None:
    _tree(tmp_path, SHA_A)
    (tmp_path / "elsewhere" / SHA_B).mkdir(parents=True)
    r = _run(tmp_path, f'zdr_switch "{target}"')
    assert r.returncode == 1 and _live(tmp_path) == SHA_A
    assert _calls(tmp_path) == []


@needs_bash
def test_prune_keeps_the_live_the_previous_and_the_new_folder(tmp_path: Path) -> None:
    sha_d, sha_e = "d" * 40, "e" * 40
    _tree(tmp_path, SHA_B, previous=SHA_A, extra=(SHA_C, sha_d))
    (tmp_path / "releases" / "not-a-release").mkdir()
    r = _run(tmp_path, f'zdr_prune "$T/releases/{sha_d}"')
    assert r.returncode == 0, r.stderr
    left = sorted(p.name for p in (tmp_path / "releases").iterdir())
    assert left == sorted([SHA_A, SHA_B, sha_d, "not-a-release"])
    assert sha_e not in left


def test_the_channel_can_come_from_the_environment() -> None:
    """infra.sh unsets each inherited AROH_* name. AROH_RELEASE_VIA must stay,
    or `AROH_RELEASE_VIA=metadata infra.sh release` goes over ssh (task 6362,
    the test-VM rehearsal)."""
    import subprocess
    script = (
        'AROH_RELEASE_VIA=metadata; AROH_OTHER=x; '
        + next(l for l in _read(GCP / "infra.sh").splitlines() if l.startswith("for v in $(compgen -v AROH_)"))
        + '; echo "${AROH_RELEASE_VIA:-gone} ${AROH_OTHER:-gone}"'
    )
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30).stdout.strip()
    assert out == "metadata gone"
