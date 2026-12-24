"""The unit files of each Aroh release (AROH-ZDT follow-up 1, task 6378).

A release refused after bootstrap.sh, a switch that went back to the old
folder, and a rollback must start the live units with the unit files of the
code that they run. deploy/gcp/units.sh keeps one root-owned set of unit
files per release sha, and release.sh installs the set of the live folder
just before the live units start.

These tests run units.sh in a temp folder (no systemd, no root), and read
the order of release.sh and bootstrap.sh.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
UNITS = [
    "acb.service",
    "acb-customer-console.service",
    "acb-gateway.service",
    "acb-workbench.service",
    "acb-operator-console.service",
    "acb-agent-edge.service",
]
OLD = "a" * 40
NEW = "b" * 40


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _function(text: str, name: str) -> str:
    return text.split(f"{name}() {{", 1)[1].split("\n}", 1)[0]


def _clone(tmp: Path, tag: str, extra_dropin: bool = False) -> Path:
    """A fake root clone: deploy/hostinger units and deploy/gcp/units drop-ins."""
    root = tmp / f"clone-{tag}"
    for u in UNITS:
        (root / "deploy" / "hostinger" / f"{u}.d").mkdir(parents=True)
        (root / "deploy" / "hostinger" / u).write_text(f"[Unit]\n# {u} {tag}\n", encoding="utf-8")
        (root / "deploy" / "hostinger" / f"{u}.d" / "50-hardening.conf").write_text(f"# {tag}\n", encoding="utf-8")
    if extra_dropin:
        d = root / "deploy" / "gcp" / "units" / "acb-gateway.service.d"
        d.mkdir(parents=True)
        (d / "70-new-only.conf").write_text(f"# {tag}\n", encoding="utf-8")
    return root


def _sh(tmp: Path, script: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": "/usr/bin:/bin",
        "AROH_UNITS_STORE": str(tmp / "store"),
        "AROH_SYSTEMD_DIR": str(tmp / "etc"),
    }
    (tmp / "etc").mkdir(exist_ok=True)
    return subprocess.run(
        ["bash", "-c", f'set -euo pipefail\n. "{GCP / "units.sh"}"\n{script}'],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_a_set_of_an_older_release_puts_back_its_files_and_drops_a_newer_drop_in(tmp_path: Path) -> None:
    old = _clone(tmp_path, "old")
    new = _clone(tmp_path, "new", extra_dropin=True)
    r = _sh(
        tmp_path,
        f'units_stage {OLD} "{old}"\nunits_stage {NEW} "{new}"\n'
        f"units_install {NEW}\nunits_install {OLD}\n",
    )
    assert r.returncode == 0, r.stderr
    etc = tmp_path / "etc"
    for u in UNITS:
        assert _read(etc / u).endswith(f"# {u} old\n")
        assert _read(etc / f"{u}.d" / "50-hardening.conf") == "# old\n"
    assert not (etc / "acb-gateway.service.d" / "70-new-only.conf").exists()


def test_the_installed_units_become_the_set_of_the_live_release_once(tmp_path: Path) -> None:
    old = _clone(tmp_path, "old")
    new = _clone(tmp_path, "new")
    r = _sh(
        tmp_path,
        f'units_stage {OLD} "{old}"\nunits_install {OLD}\n'
        # The old release has its set now. A second save must not take the
        # files of a newer release that a person installed by hand.
        f'units_save_installed {OLD}\nunits_stage {NEW} "{new}"\nunits_install {NEW}\n'
        f"units_save_installed {OLD}\nunits_install {OLD}\n",
    )
    assert r.returncode == 0, r.stderr
    assert _read(tmp_path / "etc" / "acb-gateway.service").endswith("old\n")


def test_a_release_from_before_the_sets_gets_its_set_from_the_installed_files(tmp_path: Path) -> None:
    old = _clone(tmp_path, "old")
    new = _clone(tmp_path, "new")
    # The units of the old release, installed by the boot path, with no set.
    r = _sh(tmp_path, f'units_stage {OLD} "{old}"\nunits_install {OLD}\nrm -rf "$AROH_UNITS_STORE/{OLD}"\n'
                      f'units_save_installed {OLD}\nunits_stage {NEW} "{new}"\nunits_install {NEW}\nunits_install {OLD}\n')
    assert r.returncode == 0, r.stderr
    assert _read(tmp_path / "etc" / "acb.service").endswith("old\n")


def test_install_of_a_sha_with_no_set_changes_nothing(tmp_path: Path) -> None:
    old = _clone(tmp_path, "old")
    r = _sh(tmp_path, f'units_stage {OLD} "{old}"\nunits_install {OLD}\nunits_install {NEW}\n')
    assert r.returncode != 0
    assert "no unit set" in r.stderr
    assert _read(tmp_path / "etc" / "acb.service").endswith("old\n")


@pytest.mark.parametrize("sha", ["abc", "../" + "a" * 37, "A" * 40, ""])
def test_the_sets_take_only_a_full_sha(tmp_path: Path, sha: str) -> None:
    old = _clone(tmp_path, "old")
    for fn in (f'units_stage "{sha}" "{old}"', f'units_save_installed "{sha}"', f'units_install "{sha}"'):
        r = _sh(tmp_path, fn)
        assert r.returncode != 0, fn
    assert not list((tmp_path / "etc").iterdir())


def test_prune_keeps_only_the_named_sets(tmp_path: Path) -> None:
    clone = _clone(tmp_path, "x")
    third = "c" * 40
    r = _sh(tmp_path, f'for s in {OLD} {NEW} {third}; do units_stage "$s" "{clone}"; done\nunits_prune {NEW} {OLD}\n')
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in (tmp_path / "store").iterdir()) == sorted([OLD, NEW])


def test_the_store_is_root_s_folder_and_never_a_release_folder() -> None:
    text = _read(GCP / "units.sh")
    assert 'AROH_UNITS_STORE="${AROH_UNITS_STORE:-/usr/local/lib/aroh/units}"' in text
    assert "/opt/" not in text.split("AROH_UNITS_STORE=", 1)[1].split("\n", 1)[0]
    # units_stage reads root's clone only: release.sh never stages from a release folder.
    rel = _read(GCP / "release.sh")
    assert "units_stage" not in rel


def test_a_release_stores_the_new_set_and_installs_it_only_at_the_live_start() -> None:
    rel = _read(GCP / "release.sh")
    body = rel.split('say "2. bootstrap.sh', 1)[1]
    assert body.index("units_save_installed") < body.index("AROH_UNITS_STAGE_ONLY=1 bash \"$GCP_DIR/bootstrap.sh\"")
    start = _function(rel, "zdr_live_start")
    assert start.index("units_install") < start.index("systemctl daemon-reload") < start.index("systemctl start")
    boot = _read(GCP / "bootstrap.sh")
    step = boot.split('say "8. The systemd units"', 1)[1].split('say "9.', 1)[0]
    assert 'if [ "${AROH_UNITS_STAGE_ONLY:-}" = 1 ]; then' in step
    staged, installed = step.split("else", 1)
    assert "units_install" not in staged and "daemon-reload" not in staged
    assert 'install -m 0644 "$HOSTINGER_DIR/' not in staged
    # The boot path installs the files of root's clone, which units_stage
    # stored just before, so the set of the live sha and /etc agree.
    assert 'install -m 0644 "$HOSTINGER_DIR/$u" "/etc/systemd/system/$u"' in installed
    assert step.index("units_stage") < step.index("if [ \"${AROH_UNITS_STAGE_ONLY:-}\" = 1 ]")


def test_a_failed_copy_fails_closed_and_is_never_reported_as_installed(tmp_path: Path) -> None:
    """Review of PR 4647: the callers run units_install after `||`, where
    `set -e` is off. A failed copy must still return non-zero."""
    old = _clone(tmp_path, "old")
    r = _sh(tmp_path, f'units_stage {OLD} "{old}"\n')
    assert r.returncode == 0, r.stderr
    conf = tmp_path / "store" / OLD / "acb-gateway.service.d" / "50-hardening.conf"
    conf.chmod(0)
    try:
        r = _sh(tmp_path, f'rc=0; units_install {OLD} || rc=$?; echo "rc=$rc"\n')
    finally:
        conf.chmod(0o644)
    assert "rc=2" in r.stdout, (r.stdout, r.stderr)
    assert "installed the unit set" not in r.stdout
    # The same for a stage from a clone with an unreadable drop-in.
    (old / "deploy" / "hostinger" / "acb-gateway.service.d" / "50-hardening.conf").chmod(0)
    try:
        r = _sh(tmp_path, f'rc=0; units_stage {NEW} "{old}" || rc=$?; echo "rc=$rc"\n')
    finally:
        (old / "deploy" / "hostinger" / "acb-gateway.service.d" / "50-hardening.conf").chmod(0o644)
    assert "rc=1" in r.stdout, (r.stdout, r.stderr)
    assert not (tmp_path / "store" / NEW).exists()
    assert not list((tmp_path / "store").glob(".stage.*"))


def test_install_refuses_a_name_that_is_not_a_sha_even_when_a_folder_has_it(tmp_path: Path) -> None:
    clone = _clone(tmp_path, "x")
    r = _sh(tmp_path, f'units_stage {OLD} "{clone}"\ncp -r "$AROH_UNITS_STORE/{OLD}" "$AROH_UNITS_STORE/latest"\n'
                      'rc=0; units_install latest || rc=$?; echo "rc=$rc"\n')
    assert "rc=1" in r.stdout and "not a full sha" in r.stderr, (r.stdout, r.stderr)
    assert not list((tmp_path / "etc").iterdir())


def test_the_live_start_stops_when_a_set_does_not_install() -> None:
    start = _function(_read(GCP / "release.sh"), "zdr_live_start")
    assert "units_install \"$live_sha\" || rc=$?" in start
    assert "*) printf" in start and "return 1 ;;" in start


def test_the_edge_deny_is_checked_on_the_set_that_goes_live() -> None:
    dep = _read(GCP / "deploy.sh")
    check = dep.split('say "4b. The checks of the MCP edge"', 1)[1].split("probe_rc=0", 1)[0]
    assert '"$AROH_UNITS_STORE/$sha/acb-agent-edge.service.d/"*.conf' in check
    before_restart = dep.split("systemctl restart acb-agent-edge.service", 1)[0].rsplit("\n\n", 1)[1]
    assert "systemctl show -p IPAddressDeny --value acb-agent-edge.service" in before_restart
    assert "systemctl stop acb-agent-edge.service" in before_restart
