"""SBX-F34: the scripts of the sandbox box (task 5057, agent_sandbox.md §4.6).

Spec: ``docs/gcp_aroh.md`` §4a ("Make the box ready") and
``scripts/sandbox_box/``.

What breaks this fence:

* a step under an owner gate runs without ``SANDBOX_BOX_GATE_OK`` naming it,
* the egress firewall lets the proxy reach a private range, the metadata
  server on a port other than 53, or a door upstream that is a public address,
* ``daemon.json`` gets a TCP host without TLS, on every address, on 2375, or on
  a public address, or loses the ``runsc`` runtime,
* Docker TLS opens 2376 to a wide or a public source, or the script prints a
  key,
* the prune timer can remove a running container, a tagged image or a named
  volume,
* the image build takes a tag that does not name a full commit,
* the WireGuard link (SBX-G10) carries more than its two addresses, puts a
  private key in a config, prints one, takes a private endpoint, or opens the
  gateway port to more than the box's one NAT address, or Docker TLS on the
  tunnel is not bound to the tunnel interface,
* the compute proof (task 5399) runs the image by a tag, starts a container
  that is not the broker's compute start, passes a box that fails one of its
  five items, leaves its container behind, or its client probe changes the
  production daemon.

Every test runs the scripts in their read-only modes or up to the refusal,
so no test needs root, Docker or the box.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
BOX = REPO / "scripts" / "sandbox_box"
UNITS = BOX / "units"
GATEWAY = REPO / "deploy" / "hostinger" / "sandbox_wireguard.sh"
SCRIPTS = [*sorted(BOX.glob("*.sh")), GATEWAY]

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def _run(args: list[str], env: dict[str, str] | None = None, **kw) -> subprocess.CompletedProcess:
    full = {k: v for k, v in os.environ.items() if not k.startswith("SANDBOX_")}
    full.update(env or {})
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", timeout=60, env=full, **kw
    )


def _sh(script: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return _run(["bash", str(BOX / script), *args], env=env)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# ── Every script parses ───────────────────────────────────────────────────────


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_script_parses(script: Path) -> None:
    res = _run(["bash", "-n", str(script)])
    assert res.returncode == 0, res.stderr


# ── The gate guard ────────────────────────────────────────────────────────────

GATED = [
    ("egress_firewall.sh", "--apply", "WS43-G1"),
    ("egress_firewall.sh", "--remove", "WS43-G1"),
    ("docker_daemon.sh", "--apply", "WS43-G5"),
    ("build_image.sh", "--apply", "WS43-G2"),
    ("prove_compute.sh", "--apply", "WS43-G2"),
    ("docker_tls.sh", "--apply", "WS43-G1"),
    ("docker_tls.sh", "--rotate", "WS43-G1"),
    ("wireguard.sh", "--keygen", "SBX-G10"),
    ("wireguard.sh", "--apply", "SBX-G10"),
    ("wireguard.sh", "--remove", "SBX-G10"),
    (str(GATEWAY), "--keygen", "SBX-G10"),
    (str(GATEWAY), "--apply", "SBX-G10"),
    (str(GATEWAY), "--remove", "SBX-G10"),
]


@pytest.mark.parametrize(("script", "mode", "gate"), GATED)
def test_gated_step_refuses_without_its_gate(script: str, mode: str, gate: str) -> None:
    res = _sh(script, mode)
    assert res.returncode == 3, (res.stdout, res.stderr)
    assert f"owner gate {gate}" in res.stderr


@pytest.mark.parametrize(("script", "mode", "gate"), GATED)
def test_another_gate_does_not_open_a_step(script: str, mode: str, gate: str) -> None:
    res = _sh(script, mode, env={"SANDBOX_BOX_GATE_OK": "SBX-G13,WS43-G3,deploy"})
    assert res.returncode == 3, (res.stdout, res.stderr)


def test_firewall_needs_both_of_its_gates() -> None:
    res = _sh("egress_firewall.sh", "--apply", env={"SANDBOX_BOX_GATE_OK": "WS43-G1"})
    assert res.returncode == 3
    assert "owner gate WS43-G4" in res.stderr


def test_tls_needs_the_network_gate_too() -> None:
    res = _sh("docker_tls.sh", "--apply", env={"SANDBOX_BOX_GATE_OK": "WS43-G1"})
    assert res.returncode == 3
    assert "owner gate SBX-G10" in res.stderr


def test_a_gate_prefix_does_not_match() -> None:
    res = _sh("build_image.sh", "--apply", env={"SANDBOX_BOX_GATE_OK": "WS43-G22"})
    assert res.returncode == 3


@pytest.mark.parametrize("script", [p for p in SCRIPTS if p.name not in {"common.sh", "push.sh", "check.sh"}], ids=lambda p: p.name)
def test_default_mode_is_print(script: Path) -> None:
    text = _read(script)
    assert 'case "${1:---print}" in' in text


# ── The private-address rule ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("addr", "ok"),
    [
        ("10.40.32.2", True),
        ("172.16.0.1", True),
        ("172.31.255.1", True),
        ("192.168.1.1", True),
        ("100.64.118.14", True),
        ("172.32.0.1", False),
        ("8.8.8.8", False),
        ("187.127.172.200", False),
        ("0.0.0.0", False),
        ("10.40.32", False),
        ("", False),
    ],
)
def test_is_private_v4(addr: str, ok: bool) -> None:
    res = _run(["bash", "-c", f'. "{BOX / "common.sh"}"; is_private_v4 "$1"', "_", addr])
    assert (res.returncode == 0) is ok


# ── The egress firewall ───────────────────────────────────────────────────────


def _rules(door: str = "") -> list[str]:
    env = {"SANDBOX_DOOR_UPSTREAM": door} if door else {}
    res = _sh("egress_firewall.sh", "--print", env=env)
    assert res.returncode == 0, res.stderr
    return res.stdout.splitlines()


def test_firewall_drops_every_private_range_from_the_proxy_bridge() -> None:
    rules = _rules()
    for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16"):
        assert f"iptables -A METORITE-SBX -i docker0 -d {net} -m comment --comment metorite-sandbox-box -j DROP" in rules


def test_firewall_metadata_only_for_dns() -> None:
    meta = [r for r in _rules() if "169.254.169.254" in r]
    assert meta, "the proxy needs DNS through the metadata resolver"
    assert all("--dport 53" in r and r.endswith("-j RETURN") for r in meta)


def test_firewall_accepts_before_drops() -> None:
    chain = [r for r in _rules("10.40.0.9:8080") if r.startswith("iptables -A METORITE-SBX")]
    first_drop = next(i for i, r in enumerate(chain) if "-i docker0" in r and r.endswith("DROP"))
    door = next(i for i, r in enumerate(chain) if "10.40.0.9/32" in r)
    assert door < first_drop
    assert chain[-1].endswith("-j RETURN")


def test_firewall_door_rule_only_when_set() -> None:
    assert not [r for r in _rules() if "--dport 8080" in r]
    rule = [r for r in _rules("10.40.0.9:8080") if "10.40.0.9" in r]
    assert rule == [
        "iptables -A METORITE-SBX -i docker0 -d 10.40.0.9/32 -p tcp --dport 8080 "
        "-m comment --comment metorite-sandbox-box -j RETURN"
    ]


@pytest.mark.parametrize("door", ["187.127.172.200:443", "8.8.8.8:80", "10.40.0.9", "gateway:8080", "10.40.0.9:0", "10.40.0.9:70000"])
def test_firewall_refuses_a_bad_door(door: str) -> None:
    res = _sh("egress_firewall.sh", "--print", env={"SANDBOX_DOOR_UPSTREAM": door})
    assert res.returncode == 4
    assert res.stdout == ""


def test_firewall_egress_bridges_reach_only_themselves() -> None:
    assert (
        "iptables -A METORITE-SBX -i mtr-eg-+ ! -o mtr-eg-+ -m comment --comment metorite-sandbox-box -j DROP"
        in _rules()
    )


def test_firewall_keeps_the_proxy_off_ssh_and_docker() -> None:
    rule = [r for r in _rules() if r.startswith("iptables -I INPUT -i docker0")]
    assert rule and "--dports 22,2375,2376" in rule[0] and rule[0].endswith("-j DROP")


def test_firewall_reuses_the_ws43g1_host_rule() -> None:
    rules = _rules()
    assert "iptables -I INPUT -i mtr-eg-+ -m comment --comment metorite-sandbox-egress -j DROP" in rules
    assert "ip6tables -I INPUT -i mtr-eg-+ -m comment --comment metorite-sandbox-egress -j DROP" in rules
    assert "-j DROP" not in _read(BOX / "egress_firewall.sh").split("readonly HOST_PORTS")[0].split("host_firewall.sh")[-1]


def test_firewall_drop_in_fails_closed() -> None:
    dropin = _read(UNITS / "docker-firewall.conf")
    assert "ExecStartPre=/bin/bash /opt/metorite-sandbox-box/firewall/egress_firewall.sh --apply" in dropin
    assert "ExecStartPost=/bin/bash /opt/metorite-sandbox-box/firewall/egress_firewall.sh --apply" in dropin
    assert "ExecStartPre=-" not in dropin, "a '-' prefix would ignore a failed apply"
    assert not (UNITS / "metorite-sandbox-firewall.service").exists()


def test_firewall_runs_from_a_dir_that_only_the_gated_apply_writes() -> None:
    text = _read(BOX / "egress_firewall.sh")
    apply = text.split("apply() {", 1)[1].split("\n}\n", 1)[0]
    assert apply.index("need_gate WS43-G1") < apply.index('install -m 0755 "$here/egress_firewall.sh"')
    assert '$SANDBOX_BOX_LIB/firewall' in apply
    assert "/opt/metorite-sandbox-box/firewall" not in _read(BOX / "push.sh").split("ssh")[-1]


def test_firewall_swaps_the_chain_with_no_open_moment() -> None:
    body = _read(BOX / "egress_firewall.sh").split("apply_rules() {", 1)[1].split("\n}\n", 1)[0]
    assert body.index('fill_chain "$TMP_CHAIN"') < body.index('fill_chain "$CHAIN"')
    assert body.index('-j "$TMP_CHAIN"') < body.index('fill_chain "$CHAIN"')


def test_firewall_input_rule_on_ipv6_too() -> None:
    assert "ip6tables -I INPUT -i docker0 -p tcp -m multiport --dports 22,2375,2376 -m comment --comment metorite-sandbox-box -j DROP" in _rules()


def test_firewall_reads_the_recorded_door_as_data() -> None:
    text = _read(BOX / "egress_firewall.sh")
    assert "sed -n 's/^SANDBOX_DOOR_UPSTREAM=//p' \"$SANDBOX_BOX_ETC/firewall.env\"" in text
    assert '. "$SANDBOX_BOX_ETC' not in text and 'source "$SANDBOX_BOX_ETC' not in text


# ── daemon.json ───────────────────────────────────────────────────────────────

sys.path.insert(0, str(BOX))
import daemon_config  # noqa: E402

RUNSC = {"runtimes": {"runsc": {"path": "/usr/local/bin/runsc"}}, "data-root": "/var/lib/docker"}


def test_daemon_hardening_keeps_other_keys_and_the_default_runtime() -> None:
    out = daemon_config.merge(RUNSC, hardening=True, tls=None)
    assert "default-runtime" not in out, "the proxy must stay on runc (docker network connect)"
    assert out["runtimes"] == RUNSC["runtimes"]
    assert out["data-root"] == "/var/lib/docker"
    assert out["icc"] is False and out["no-new-privileges"] is True
    assert "cgroup-parent" not in out and "hosts" not in out


def test_daemon_slice_only_when_asked() -> None:
    assert daemon_config.merge(RUNSC, hardening=True, tls=None, slice_=True)["cgroup-parent"] == "metorite-sandbox.slice"


def test_daemon_slice_only_after_the_runsc_probe() -> None:
    apply = _read(BOX / "docker_daemon.sh").split("apply() {", 1)[1]
    assert apply.index("slice_probe") < apply.index('render "$use"')
    assert "--cgroup-parent" in _read(BOX / "docker_daemon.sh").split("slice_probe() {", 1)[1].split("}", 1)[0]


def test_daemon_verify(tmp_path: Path) -> None:
    f = tmp_path / "daemon.json"
    f.write_text(json.dumps(RUNSC), encoding="utf-8")
    cmd = [sys.executable, str(BOX / "daemon_config.py"), "--file", str(f), "--verify"]
    assert _run(cmd).returncode == 1
    f.write_text(json.dumps(daemon_config.merge(RUNSC, hardening=True, tls=None)), encoding="utf-8")
    assert _run(cmd).returncode == 0


def test_daemon_tls_on_the_private_address_only() -> None:
    out = daemon_config.merge(RUNSC, hardening=False, tls="10.40.32.2")
    assert out["hosts"] == ["unix:///var/run/docker.sock", "tcp://10.40.32.2:2376"]
    assert out["tlsverify"] is True and out["tls"] is True
    assert out["tlskey"].startswith("/etc/docker/tls/")


@pytest.mark.parametrize("addr", ["0.0.0.0", "127.0.0.1", "34.47.154.167", "187.127.172.200", "169.254.169.254"])
def test_daemon_tls_refuses_a_bad_address(addr: str) -> None:
    with pytest.raises(ValueError):
        daemon_config.merge(RUNSC, hardening=False, tls=addr)


@pytest.mark.parametrize(
    "current",
    [
        {"hosts": ["tcp://10.40.32.2:2376"]},
        {"hosts": ["tcp://0.0.0.0:2376"], "tlsverify": True},
        {"hosts": ["tcp://10.40.32.2:2375"], "tlsverify": True},
    ],
)
def test_daemon_refuses_an_open_tcp_host_already_in_the_file(current: dict) -> None:
    with pytest.raises(ValueError):
        daemon_config.merge(current, hardening=True, tls=None)


def test_daemon_config_cli_refuses_with_exit_4(tmp_path: Path) -> None:
    f = tmp_path / "daemon.json"
    f.write_text(json.dumps(RUNSC), encoding="utf-8")
    res = _run([sys.executable, str(BOX / "daemon_config.py"), "--file", str(f), "--tls", "8.8.8.8"])
    assert res.returncode == 4 and res.stdout == ""


def test_tls_dropin_drops_fd_socket() -> None:
    dropin = _read(UNITS / "docker-tls.conf")
    assert "ExecStart=\n" in dropin
    assert "-H fd://" not in dropin.split("ExecStart=\n", 1)[1]


def test_slice_caps_the_sum_of_containers() -> None:
    s = _read(UNITS / "metorite-sandbox.slice")
    for line in ("CPUQuota=180%", "MemoryMax=6G", "MemorySwapMax=0", "TasksMax=4096"):
        assert line in s


# ── Docker TLS ────────────────────────────────────────────────────────────────

TLS_ENV = {"SANDBOX_BOX_ADDR": "10.40.32.2"}


def test_tls_plan_names_one_source() -> None:
    res = _sh("docker_tls.sh", "--print", env={**TLS_ENV, "SANDBOX_DOCKER_CLIENT_CIDR": "10.40.0.2"})
    assert res.returncode == 0, res.stderr
    assert "ufw allow from 10.40.0.2/32 to 10.40.32.2 port 2376 proto tcp" in res.stdout
    assert "SAN IP:10.40.32.2" in res.stdout


@pytest.mark.parametrize("cidr", ["", "0.0.0.0/0", "10.0.0.0/8", "10.40.0.0/16", "187.127.172.200", "8.8.8.8/32", "10.40.0.2/33"])
def test_tls_refuses_a_wide_or_public_source(cidr: str) -> None:
    env = {**TLS_ENV}
    if cidr:
        env["SANDBOX_DOCKER_CLIENT_CIDR"] = cidr
    res = _sh("docker_tls.sh", "--print", env=env)
    assert res.returncode == 4


def test_tls_refuses_a_public_box_address() -> None:
    res = _sh("docker_tls.sh", "--print", env={"SANDBOX_BOX_ADDR": "34.47.154.167", "SANDBOX_DOCKER_CLIENT_CIDR": "10.40.0.2"})
    assert res.returncode == 4


def test_tls_never_prints_a_key_or_a_cert() -> None:
    text = _read(BOX / "docker_tls.sh")
    for bad in ("cat \"$TLS_DIR", "cat \"$CLIENT_DIR", "-text", "base64", "-noout -in"):
        assert bad not in text, bad
    for line in text.replace("\\\n", " ").splitlines():
        if "openssl" in line and ("genkey" in line or "x509 -req" in line or "req -new" in line):
            assert "-out " in line, line
    assert "umask 077" in text
    assert 'chmod 0600 "$TLS_DIR"/*.pem "$CLIENT_DIR"/*.pem' in text


# ── Prune ─────────────────────────────────────────────────────────────────────


def test_prune_removes_only_leftovers() -> None:
    svc = _read(UNITS / "metorite-sandbox-prune.service")
    cmds = [line.split("=", 1)[1] for line in svc.splitlines() if line.startswith("ExecStart=")]
    assert "/usr/bin/docker container prune --force --filter until=1h" in cmds
    assert "/usr/bin/docker volume prune --force" in cmds
    for cmd in cmds:
        assert "--all" not in cmd and " -a" not in cmd, cmd
        assert "system prune" not in cmd and " rm " not in cmd and "kill" not in cmd, cmd


def test_prune_timer_is_hourly() -> None:
    t = _read(UNITS / "metorite-sandbox-prune.timer")
    assert "OnUnitActiveSec=1h" in t and "WantedBy=timers.target" in t


# ── The image ─────────────────────────────────────────────────────────────────


def test_image_tag_names_a_full_commit(tmp_path: Path) -> None:
    ctx = tmp_path / "context"
    ctx.mkdir()
    (ctx / "SOURCE_SHA").write_text("abc123\n", encoding="utf-8")
    res = _sh("build_image.sh", "--print", env={"SANDBOX_IMAGE_CONTEXT": str(ctx)})
    assert res.returncode == 4
    sha = "0123456789abcdef0123456789abcdef01234567"
    (ctx / "SOURCE_SHA").write_text(sha + "\n", encoding="utf-8")
    res = _sh("build_image.sh", "--print", env={"SANDBOX_IMAGE_CONTEXT": str(ctx)})
    assert res.returncode == 0, res.stderr
    assert "-t metorite-sandbox:0123456789ab " in res.stdout


def test_image_smoke_matches_the_broker() -> None:
    text = _read(BOX / "build_image.sh")
    for flag in ("--runtime runsc", "--network none", "--read-only", "--cap-drop ALL", "no-new-privileges"):
        assert flag in text, flag
    assert "/opt/mtr-egress/egress_proxy.py" in text
    assert "--user 65534:65534" in text


def test_push_sends_no_secret() -> None:
    text = _read(BOX / "push.sh")
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    assert ".env" not in code
    assert 'git -C "$repo" archive "$sha" scripts/sandbox_box' in code
    assert "cp -r" not in code, "the working tree must never reach the box"
    for v in ("SANDBOX_BOX_GATE_OK", "SANDBOX_DOOR_UPSTREAM", "SANDBOX_DOCKER_CLIENT_CIDR", "SANDBOX_BOX_ADDR",
              "SANDBOX_DOCKER_CLIENT_IFACE", "SANDBOX_WG_PEER_PUBKEY", "SANDBOX_WG_PEER_ENDPOINT"):
        assert v in text
    # Nothing private passes: the WireGuard values are a public key and a public address.
    assert "PRIVATE" not in code.upper().replace("PRIVATE-KEY", "")


def test_push_runs_in_a_new_dir_and_refuses_a_dirty_tree() -> None:
    text = _read(BOX / "push.sh")
    assert 'run="/opt/metorite-sandbox-box/runs/' in text
    assert "rm -rf /opt/metorite-sandbox-box &&" not in text and "mv /opt/metorite-sandbox-box" not in text
    assert "status --porcelain -- scripts/sandbox_box" in text


def test_check_external_ip_needs_a_404() -> None:
    text = _read(BOX / "check.sh")
    assert "access-configs/0/external-ip" in text
    assert '404) echo "PASS' in text


_CURL_STUB = """#!/bin/bash
# Stub curl for check.sh: print STUB_BODY, then a newline and STUB_CODE, as -w does.
printf '%s\\n%s' "${STUB_BODY:-}" "${STUB_CODE:-404}"
"""


@pytest.mark.parametrize(
    ("code", "body", "verdict"),
    [
        ("404", "", "PASS no external IP"),
        ("200", "", "PASS no external IP"),
        ("200", "34.93.1.2", "FAIL the box has an external IP"),
        ("000", "", "FAIL the metadata server gave '000'"),
    ],
    ids=["404", "200-empty", "200-address", "no-answer"],
)
def test_check_external_ip_reads_the_body(tmp_path: Path, code: str, body: str, verdict: str) -> None:
    """Only the external-IP block of check.sh runs, against a stub curl (task 5057)."""
    text = _read(BOX / "check.sh")
    start = text.index("md=\"$(curl")
    block = "fail=0\n" + text[start : text.index("esac\n", start) + 5]
    stub = tmp_path / "curl"
    stub.write_text(_CURL_STUB, encoding="utf-8")
    stub.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ.get('PATH', '')}", "STUB_CODE": code, "STUB_BODY": body}
    res = _run(["bash", "-c", block], env=env)
    assert verdict in res.stdout + res.stderr


def test_tls_apply_replaces_the_old_source_before_any_docker_change() -> None:
    body = _read(BOX / "docker_tls.sh").split("apply() {", 1)[1]
    assert body.index("drop_ufw_rules") < body.index("ufw \"${rule[@]}\"") < body.index("daemon_config.py")
    assert "^[0-9]+$" in _read(BOX / "docker_tls.sh")


# ── The --check path, with stub tools (a check must not PASS a wrong box) ─────

_STUB = """#!/bin/bash
# A stub of iptables, ip6tables and docker for the --check tests.
name="$(basename "$0")"
if [[ "$name" == docker ]]; then echo 29.1.0; exit 0; fi
if [[ "$1" == -C ]]; then
  [[ "${STUB_MODE}" == ok ]] && exit 0
  exit 1
fi
if [[ "$1" == -S ]]; then
  for ((i = 0; i < ${STUB_N:-0}; i++)); do echo "-A $2 stub"; done
  exit 0
fi
exit 0
"""


def _stub_env(tmp_path: Path, mode: str, n: int, dropin: bool) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in ("iptables", "ip6tables", "docker"):
        f = bin_dir / name
        f.write_text(_STUB, encoding="utf-8")
        f.chmod(0o755)
    drop = tmp_path / "metorite-firewall.conf"
    if dropin:
        drop.write_text("x", encoding="utf-8")
    return {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "STUB_MODE": mode,
        "STUB_N": str(n),
        "SANDBOX_BOX_DROPIN": str(drop),
        "SANDBOX_DOOR_UPSTREAM": "",
    }


def _chain_len() -> int:
    return len([r for r in _rules() if r.startswith("iptables -A METORITE-SBX")])


def test_firewall_check_passes_a_whole_box(tmp_path: Path) -> None:
    res = _sh("egress_firewall.sh", "--check", env=_stub_env(tmp_path, "ok", _chain_len(), True))
    assert res.returncode == 0, res.stderr
    assert "PASS egress firewall" in res.stdout


@pytest.mark.parametrize(
    ("mode", "delta", "dropin"),
    [("missing", 0, True), ("ok", -1, True), ("ok", 1, True), ("ok", 0, False)],
    ids=["rule-missing", "chain-short", "chain-extra", "no-drop-in"],
)
def test_firewall_check_fails_a_wrong_box(tmp_path: Path, mode: str, delta: int, dropin: bool) -> None:
    res = _sh("egress_firewall.sh", "--check", env=_stub_env(tmp_path, mode, _chain_len() + delta, dropin))
    assert res.returncode != 0
    assert "PASS egress firewall" not in res.stdout


# ── docker_tls --check, with stub ufw, ss and stat ────────────────────────────

_TLS_STUB = """#!/bin/bash
name="$(basename "$0")"
case "$name" in
  stat) echo "${STUB_MODE_BITS:-600} root" ;;
  ss) printf '%s\\n' "LISTEN 0 4096 ${STUB_LISTEN:-10.40.32.2:2376} 0.0.0.0:*" | awk '{print}' ;;
  ufw)
    echo "Status: active"
    echo "10.40.32.2 2376/tcp${STUB_UFW_ON:+ on $STUB_UFW_ON} ALLOW IN ${STUB_UFW_SRC:-10.40.0.2} # metorite-docker-tls"
    ;;
esac
exit 0
"""


def _tls_env(tmp_path: Path, **over: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in ("stat", "ss", "ufw"):
        f = bin_dir / name
        f.write_text(_TLS_STUB, encoding="utf-8")
        f.chmod(0o755)
    tls, client = tmp_path / "tls", tmp_path / "client"
    tls.mkdir(exist_ok=True)
    client.mkdir(exist_ok=True)
    for f in (tls / "ca-key.pem", tls / "server-key.pem", client / "key.pem", client / "cert.pem", client / "ca.pem"):
        f.write_text("x", encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "SANDBOX_BOX_ADDR": "10.40.32.2",
        "SANDBOX_BOX_TLS_DIR": str(tls),
        "SANDBOX_BOX_CLIENT_DIR": str(client),
    }
    env.update(over)
    return env


def test_tls_check_passes_a_whole_box(tmp_path: Path) -> None:
    res = _sh("docker_tls.sh", "--check", env=_tls_env(tmp_path))
    assert res.returncode == 0, res.stderr
    assert "PASS docker TLS" in res.stdout


@pytest.mark.parametrize(
    "over",
    [
        {"STUB_MODE_BITS": "644"},
        {"STUB_UFW_SRC": "Anywhere"},
        {"STUB_LISTEN": "0.0.0.0:2376"},
    ],
    ids=["key-mode-644", "ufw-anywhere", "listen-every-address"],
)
def test_tls_check_fails_a_wrong_box(tmp_path: Path, over: dict[str, str]) -> None:
    res = _sh("docker_tls.sh", "--check", env=_tls_env(tmp_path, **over))
    assert res.returncode != 0
    assert "PASS docker TLS" not in res.stdout


def test_daemon_slice_key_goes_when_the_probe_fails() -> None:
    had = {**RUNSC, "cgroup-parent": "metorite-sandbox.slice"}
    assert "cgroup-parent" not in daemon_config.merge(had, hardening=True, tls=None)
    other = {**RUNSC, "cgroup-parent": "someone-else.slice"}
    assert daemon_config.merge(other, hardening=True, tls=None)["cgroup-parent"] == "someone-else.slice"


def test_daemon_verify_fails_a_runsc_default(tmp_path: Path) -> None:
    f = tmp_path / "daemon.json"
    f.write_text(json.dumps({**daemon_config.merge(RUNSC, hardening=True, tls=None), "default-runtime": "runsc"}), encoding="utf-8")
    assert _run([sys.executable, str(BOX / "daemon_config.py"), "--file", str(f), "--verify"]).returncode == 1


def test_drop_in_marks_itself() -> None:
    assert "Environment=SANDBOX_BOX_IN_DROPIN=1" in _read(UNITS / "docker-firewall.conf")
    assert "INVOCATION_ID" not in _read(BOX / "egress_firewall.sh")


def test_push_sends_an_empty_door() -> None:
    assert '${SANDBOX_DOOR_UPSTREAM+set}' in _read(BOX / "push.sh")



# ── Docker TLS over the WireGuard tunnel (SBX-G10, owner answer bc0016e4) ─────


def test_tls_rule_binds_to_the_tunnel_interface() -> None:
    env = {**TLS_ENV, "SANDBOX_DOCKER_CLIENT_CIDR": "10.77.0.1", "SANDBOX_DOCKER_CLIENT_IFACE": "wg-sbx"}
    res = _sh("docker_tls.sh", "--print", env=env)
    assert res.returncode == 0, res.stderr
    assert "ufw allow in on wg-sbx from 10.77.0.1/32 to 10.40.32.2 port 2376 proto tcp" in res.stdout


@pytest.mark.parametrize("iface", ["wg sbx", "wg0;id", "-wg", "a" * 16, "WG0"])
def test_tls_refuses_a_bad_interface(iface: str) -> None:
    env = {**TLS_ENV, "SANDBOX_DOCKER_CLIENT_CIDR": "10.77.0.1", "SANDBOX_DOCKER_CLIENT_IFACE": iface}
    assert _sh("docker_tls.sh", "--print", env=env).returncode == 4


def test_tls_check_wants_the_rule_on_the_interface(tmp_path: Path) -> None:
    on = _tls_env(tmp_path, SANDBOX_DOCKER_CLIENT_IFACE="wg-sbx", STUB_UFW_ON="wg-sbx", STUB_UFW_SRC="10.77.0.1")
    res = _sh("docker_tls.sh", "--check", env=on)
    assert res.returncode == 0, res.stderr
    off = _tls_env(tmp_path, SANDBOX_DOCKER_CLIENT_IFACE="wg-sbx", STUB_UFW_SRC="10.77.0.1")
    res = _sh("docker_tls.sh", "--check", env=off)
    assert res.returncode != 0
    assert "not bound to wg-sbx" in res.stderr


# ── WireGuard: the box end and the gateway end ────────────────────────────────

PUB_A = "xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg="
PUB_B = "HIgo9xNzJMWLKASShiTqIybxZ0U3wGLiUeJ1PKf8ykw="
WG_BOX = {"SANDBOX_WG_PEER_PUBKEY": PUB_A, "SANDBOX_WG_PEER_ENDPOINT": "187.127.172.200:51820"}
WG_GW = {"SANDBOX_WG_BOX_PUBKEY": PUB_B, "SANDBOX_WG_BOX_NAT_IP": "8.234.108.2"}


def _conf_lines(text: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out.setdefault(k.strip(), []).append(v.strip())
    return out


def test_box_conf_dials_the_gateway_and_carries_one_address() -> None:
    res = _sh("wireguard.sh", "--render", env=WG_BOX)
    assert res.returncode == 0, res.stderr
    conf = _conf_lines(res.stdout)
    assert conf["Address"] == ["10.77.0.2/32"]
    assert conf["AllowedIPs"] == ["10.77.0.1/32"]
    assert conf["Endpoint"] == ["187.127.172.200:51820"]
    assert conf["PersistentKeepalive"] == ["25"]
    assert conf["PublicKey"] == [PUB_A]
    assert "ListenPort" not in conf, "the box dials out and listens for nothing"
    assert "PrivateKey" not in conf
    assert conf["PostUp"] == ["wg set %i private-key /etc/wireguard/wg-sbx.key"]


def test_gateway_conf_routes_the_box_address_into_the_tunnel() -> None:
    res = _run(["bash", str(GATEWAY), "--render"], env=WG_GW)
    assert res.returncode == 0, res.stderr
    conf = _conf_lines(res.stdout)
    assert conf["Address"] == ["10.77.0.1/32"]
    assert conf["ListenPort"] == ["51820"]
    assert conf["AllowedIPs"] == ["10.77.0.2/32, 10.40.32.2/32"]
    assert conf["PublicKey"] == [PUB_B]
    assert "Endpoint" not in conf and "PrivateKey" not in conf


@pytest.mark.parametrize(
    "over",
    [
        {"SANDBOX_WG_PEER_ENDPOINT": "10.0.0.5:51820"},
        {"SANDBOX_WG_PEER_ENDPOINT": "100.64.1.1:51820"},
        {"SANDBOX_WG_PEER_ENDPOINT": "127.0.0.1:51820"},
        {"SANDBOX_WG_PEER_ENDPOINT": "187.127.172.200"},
        {"SANDBOX_WG_PEER_ENDPOINT": "187.127.172.200:0"},
        {"SANDBOX_WG_PEER_ENDPOINT": "187.127.172.200:70000"},
        {"SANDBOX_WG_PEER_PUBKEY": "not-a-key"},
        {"SANDBOX_WG_PEER_PUBKEY": PUB_A + "x"},
        {"SANDBOX_WG_PEER_PUBKEY": ""},
    ],
    ids=["private", "cgnat", "loopback", "no-port", "port-0", "port-big", "bad-key", "long-key", "no-key"],
)
def test_box_refuses_a_bad_peer(over: dict[str, str]) -> None:
    assert _sh("wireguard.sh", "--render", env={**WG_BOX, **over}).returncode == 4


@pytest.mark.parametrize(
    "over",
    [{"SANDBOX_WG_BOX_NAT_IP": "0.0.0.0"}, {"SANDBOX_WG_BOX_NAT_IP": "10.40.32.2"}, {"SANDBOX_WG_BOX_NAT_IP": ""},
     {"SANDBOX_WG_BOX_PUBKEY": "x"}],
    ids=["any", "private", "none", "bad-key"],
)
def test_gateway_refuses_a_wide_source_or_bad_key(over: dict[str, str]) -> None:
    # The inputs are checked before root, so the refusal shows without root.
    res = _run(["bash", str(GATEWAY), "--apply"], env={**WG_GW, **over, "SANDBOX_BOX_GATE_OK": "SBX-G10"})
    assert res.returncode == 4, (res.stdout, res.stderr)


def test_box_apply_checks_the_peer_before_root() -> None:
    env = {**WG_BOX, "SANDBOX_WG_PEER_ENDPOINT": "10.0.0.5:51820", "SANDBOX_BOX_GATE_OK": "SBX-G10"}
    assert _sh("wireguard.sh", "--apply", env=env).returncode == 4


def test_gateway_opens_its_port_to_one_source_only() -> None:
    text = _read(GATEWAY)
    assert 'ufw allow in proto udp from "$nat" to any port "$wg_port"' in text
    assert "ufw allow 51820" not in text and "from any" not in text


@pytest.mark.parametrize("path", [BOX / "wireguard.sh", GATEWAY], ids=["box", "gateway"])
def test_wireguard_never_prints_a_private_key(path: Path) -> None:
    text = _read(path)
    code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
    k = "$KEY" if path.name == "wireguard.sh" else "$key_file"
    assert f'wg genkey >"{k}"' in code
    assert "umask 077" in code and f'chmod 0600 "{k}"' in code
    assert f'cat "{k}"' not in code and "wg showconf" not in code and "wg show all private" not in code
    assert "PrivateKey =" not in code
    # The only reads of the key file feed wg pubkey or wg set.
    for line in code.splitlines():
        if k in line and "wg pubkey" not in line and "private-key" not in line:
            assert any(w in line for w in ("genkey", "chmod", f'-s "{k}"', "readonly", "for f in", f"key: {k}",
                                           "key stays", "private key is in", "PostUp", "/dev/null")), line


_WG_STUB = """#!/bin/bash
name="$(basename "$0")"
case "$name" in
  stat) echo "${STUB_MODE_BITS:-600} root" ;;
  ip)
    case "$*" in
      # Like ip: only "route show match" lists a covering route; an exact
      # "route show <addr>" does not.
      *"route show match"*) [[ -n "${STUB_ROUTE:-}" ]] && echo "$STUB_ROUTE" ;;
      *route*) ;;
      *"addr show dev"*) echo "9: wg-sbx    inet ${STUB_TUN}/32 scope global wg-sbx" ;;
      *addr*)
        echo "2: eth0    inet ${STUB_HOST_ADDR:-10.40.32.9}/24 brd x scope global eth0"
        [[ -n "${STUB_WG_ADDR:-}" ]] && echo "9: wg-sbx    inet ${STUB_WG_ADDR}/32 scope global wg-sbx"
        ;;
    esac ;;
  wg)
    case "$3" in
      peers) printf '%s\\n' ${STUB_PEERS:-xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg=} | tr ' ' '\\n' ;;
      allowed-ips) echo "xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg= ${STUB_ALLOWED}" ;;
      latest-handshakes) echo "xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg= ${STUB_HS:-0}" ;;
      listen-port) echo "${STUB_PORT:-51820}" ;;
    esac ;;
  ufw)
    echo "Status: active"
    echo "51820/udp ALLOW IN ${STUB_UFW_SRC:-8.234.108.2} # metorite-sandbox-wg" ;;
esac
exit 0
"""


_BOX_STUB = {"STUB_TUN": "10.77.0.2", "STUB_ALLOWED": "10.77.0.1/32"}
_GW_STUB = {"STUB_TUN": "10.77.0.1", "STUB_ALLOWED": "10.77.0.2/32 10.40.32.2/32", "STUB_HOST_ADDR": "187.127.172.200"}


def _now_minus(seconds: int) -> str:
    return str(int(time.time()) - seconds)


def _wg_env(tmp_path: Path, private_line: bool = False, gateway: bool = False, **over: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in ("stat", "ip", "wg", "ufw"):
        f = bin_dir / name
        f.write_text(_WG_STUB, encoding="utf-8")
        f.chmod(0o755)
    wg = tmp_path / "wg"
    wg.mkdir(exist_ok=True)
    (wg / "wg-sbx.key").write_text("x", encoding="utf-8")
    (wg / "wg-sbx.conf").write_text("[Interface]\n" + ("PrivateKey = x\n" if private_line else ""), encoding="utf-8")
    env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '')}", "SANDBOX_BOX_WG_DIR": str(wg)}
    env.update(_GW_STUB if gateway else _BOX_STUB)
    env.update(over)
    return env


def test_wireguard_check_passes_a_whole_box(tmp_path: Path) -> None:
    res = _sh("wireguard.sh", "--check", env=_wg_env(tmp_path))
    assert res.returncode == 0, res.stderr
    assert "PASS wireguard wg-sbx" in res.stdout
    assert "INFO no handshake yet" in res.stdout


@pytest.mark.parametrize(
    ("over", "private_line"),
    [
        ({"STUB_MODE_BITS": "644"}, False),
        ({}, True),
        ({"STUB_TUN": "10.77.0.9"}, False),
        ({"STUB_ALLOWED": "0.0.0.0/0"}, False),
        ({"STUB_PEERS": "a b"}, False),
        ({"STUB_ALLOWED": "10.77.0.1/32 0.0.0.0/0"}, False),
        ({"STUB_HS": "STALE"}, False),
    ],
    ids=["key-644", "private-key-in-conf", "wrong-address", "wide-allowed-ips", "two-peers", "wide-after-the-32", "stale"],
)
def test_wireguard_check_fails_a_wrong_box(tmp_path: Path, over: dict[str, str], private_line: bool) -> None:
    if over.get("STUB_HS") == "STALE":
        over = {"STUB_HS": _now_minus(600)}
    res = _sh("wireguard.sh", "--check", env=_wg_env(tmp_path, private_line=private_line, **over))
    assert res.returncode != 0
    assert "PASS wireguard" not in res.stdout


def test_push_knows_the_wireguard_step_and_gcloud() -> None:
    text = _read(BOX / "push.sh")
    assert "docker_tls|wireguard|check)" in text
    assert "--tunnel-through-iap" in text
    assert "compute ssh dev@aroh-sandbox-1 --project metorite-513907" in text


def test_wireguard_check_passes_a_fresh_handshake(tmp_path: Path) -> None:
    res = _sh("wireguard.sh", "--check", env=_wg_env(tmp_path, STUB_HS=_now_minus(20)))
    assert res.returncode == 0, res.stderr
    assert "INFO last handshake" in res.stdout


def _gw(mode: str, env: dict[str, str]) -> subprocess.CompletedProcess:
    return _run(["bash", str(GATEWAY), mode], env=env)


def test_gateway_check_passes_a_whole_gateway(tmp_path: Path) -> None:
    res = _gw("--check", _wg_env(tmp_path, gateway=True, STUB_HS=_now_minus(20)))
    assert res.returncode == 0, res.stderr
    assert "PASS wireguard wg-sbx on the gateway" in res.stdout


@pytest.mark.parametrize(
    "over",
    [
        {"STUB_ALLOWED": "10.77.0.2/32 10.40.0.0/16"},
        {"STUB_ALLOWED": "10.77.0.2/32"},
        {"STUB_PORT": "51821"},
        {"STUB_UFW_SRC": "Anywhere"},
        {"STUB_TUN": "10.77.0.9"},
        {"STUB_HS": "STALE"},
    ],
    ids=["wide-allowed-ips", "no-box-address", "wrong-port", "ufw-anywhere", "wrong-address", "stale"],
)
def test_gateway_check_fails_a_wrong_gateway(tmp_path: Path, over: dict[str, str]) -> None:
    if over.get("STUB_HS") == "STALE":
        over = {"STUB_HS": _now_minus(600)}
    res = _gw("--check", _wg_env(tmp_path, gateway=True, **over))
    assert res.returncode != 0
    assert "PASS wireguard" not in res.stdout


@pytest.mark.parametrize(
    "over",
    [
        {"STUB_ROUTE": "10.40.0.0/16 dev br-abc123 proto kernel scope link src 10.40.0.1"},
        {"STUB_ROUTE": "10.77.0.0/24 dev docker0 proto kernel scope link"},
        {"STUB_HOST_ADDR": "10.77.0.1"},
        {"STUB_HOST_ADDR": "10.40.32.2"},
        {"STUB_ROUTE": "10.77.0.0/24 dev wg-sbx2 scope link"},
    ],
    ids=["covering-docker-net", "covering-tunnel-net", "tunnel-address-on-eth0", "box-address-on-eth0", "similar-iface"],
)
def test_gateway_preflight_refuses_a_clash(tmp_path: Path, over: dict[str, str]) -> None:
    res = _gw("--preflight", _wg_env(tmp_path, gateway=True, **over))
    assert res.returncode == 4, (res.stdout, res.stderr)


def test_gateway_preflight_passes_a_clean_host(tmp_path: Path) -> None:
    res = _gw("--preflight", _wg_env(tmp_path, gateway=True))
    assert res.returncode == 0, res.stderr


def test_gateway_apply_runs_the_clash_guard_before_any_change() -> None:
    body = _read(GATEWAY).split("\napply() {", 1)[1].split("\n}", 1)[0]
    assert body.index("no_clash") < body.index('install -m 0600 -o root -g root "$tmp" "$conf_file"')
    assert body.index("no_clash") < body.index("drop_ufw_rules")


@pytest.mark.parametrize(
    ("over", "rc"),
    [
        ({}, 0),
        ({"STUB_ROUTE": "10.77.0.0/16 dev br-x scope link"}, 4),
        ({"STUB_HOST_ADDR": "10.77.0.2"}, 4),
        ({"STUB_ROUTE": "10.77.0.1 dev wg-sbx scope link"}, 0),
        ({"STUB_WG_ADDR": "10.77.0.2"}, 0),
        ({"STUB_ROUTE": "10.77.0.0/24 dev wg-sbx2 scope link"}, 4),
    ],
    ids=["clean", "covering-net", "address-on-eth0", "rerun-route", "rerun-address", "similar-iface"],
)
def test_box_preflight(tmp_path: Path, over: dict[str, str], rc: int) -> None:
    assert _sh("wireguard.sh", "--preflight", env=_wg_env(tmp_path, **over)).returncode == rc


def test_tls_refuses_a_tunnel_source_with_no_interface(tmp_path: Path) -> None:
    env = {**TLS_ENV, "SANDBOX_DOCKER_CLIENT_CIDR": "10.77.0.1", "SANDBOX_BOX_TLS_ENV": str(tmp_path / "none.env")}
    assert _sh("docker_tls.sh", "--print", env=env).returncode == 4


def test_tls_check_reads_the_recorded_interface(tmp_path: Path) -> None:
    rec = tmp_path / "docker_tls.env"
    rec.write_text("SANDBOX_DOCKER_CLIENT_IFACE=wg-sbx\n", encoding="utf-8")
    unbound = _tls_env(tmp_path, SANDBOX_BOX_TLS_ENV=str(rec), STUB_UFW_SRC="10.77.0.1")
    res = _sh("docker_tls.sh", "--check", env=unbound)
    assert res.returncode != 0 and "not bound to wg-sbx" in res.stderr
    bound = _tls_env(tmp_path, SANDBOX_BOX_TLS_ENV=str(rec), STUB_UFW_SRC="10.77.0.1", STUB_UFW_ON="wg-sbx")
    assert _sh("docker_tls.sh", "--check", env=bound).returncode == 0
    # A set but empty value clears the record: an unbound rule then passes.
    cleared = _tls_env(tmp_path, SANDBOX_BOX_TLS_ENV=str(rec), SANDBOX_DOCKER_CLIENT_IFACE="", STUB_UFW_SRC="10.40.0.2")
    assert _sh("docker_tls.sh", "--check", env=cleared).returncode == 0


def test_tls_records_the_interface_as_data() -> None:
    text = _read(BOX / "docker_tls.sh")
    assert "sed -n 's/^SANDBOX_DOCKER_CLIENT_IFACE=//p' \"$TLS_ENV\"" in text
    assert '. "$TLS_ENV"' not in text and 'source "$TLS_ENV"' not in text


def test_check_runs_the_tunnel_check() -> None:
    assert 'run bash "$here/wireguard.sh" --check' in _read(BOX / "check.sh")


@pytest.mark.parametrize("path", [BOX / "wireguard.sh", GATEWAY], ids=["box", "gateway"])
def test_keygen_makes_the_file_0600_before_the_key(path: Path) -> None:
    text = _read(path)
    k = "$KEY" if path.name == "wireguard.sh" else "$key_file"
    assert text.index(f'install -m 0600 -o root -g root /dev/null "{k}"') < text.index(f'wg genkey >"{k}"')
    assert 'pub="$(wg pubkey <' in text


@pytest.mark.parametrize(
    "over",
    [{"STUB_ROUTE": "10.40.32.2 dev wg-sbx scope link"}, {"STUB_WG_ADDR": "10.77.0.1"}],
    ids=["rerun-route", "rerun-address"],
)
def test_gateway_preflight_passes_its_own_live_tunnel(tmp_path: Path, over: dict[str, str]) -> None:
    assert _gw("--preflight", _wg_env(tmp_path, gateway=True, **over)).returncode == 0


def test_gateway_check_takes_allowed_ips_in_any_order(tmp_path: Path) -> None:
    env = _wg_env(tmp_path, gateway=True, STUB_ALLOWED="10.40.32.2/32 10.77.0.2/32", STUB_HS=_now_minus(20))
    assert _gw("--check", env).returncode == 0


def test_push_sends_an_empty_interface() -> None:
    assert "${SANDBOX_DOCKER_CLIENT_IFACE+set}" in _read(BOX / "push.sh")


# ── The compute proof (task 5399, rung 6a') ───────────────────────────────────

_ID = "sha256:" + "ab" * 32
_HOST_KERNEL = "6.8.0-1015-gcp"
_GOOD_PROBE = {
    "kernel": "Linux version 4.4.0 #1 SMP Sun Jan 10 15:06:54 PST 2016",
    "sum_duckdb": "1285576",
    "sum_pandas": "1285576",
    "net_metadata": "refused-101",
    "net_dns": "refused-101",
    "net_ifaces": "lo",
    "root_write": "refused-30",
    "tmp_write": "ok",
    "root_opts": "ro,relatime",
    "tmp_fs": "tmpfs",
    "uid": "4242",
    "passwd": "none",
    "cap_eff": "0000000000000000",
}
_GOOD_INSPECT = (
    'runsc none true 1000000000 1073741824 1073741824 64 ["ALL"] ["no-new-privileges"] 4242:4242'
)

# A stub of docker and uname for prove_compute.sh --check. Each call goes to
# STUB_LOG, so a test can see that the container was removed.
_DOCKER_STUB = """#!/bin/bash
echo "$*" >>"$STUB_LOG"
case "$1" in
  run) echo 0123abcd ;;
  exec) printf '%s\\n' "$STUB_PROBE" ;;
  diff) [[ -n "${STUB_DIFF:-}" ]] && printf '%s\\n' "$STUB_DIFF"; exit "${STUB_DIFF_RC:-0}" ;;
  inspect) printf '%s\\n' "$STUB_INSPECT" ;;
  rm) ;;
  *) exit 9 ;;
esac
"""


def _prove_env(tmp_path: Path, image_id: str = _ID, inspect: str = _GOOD_INSPECT, diff: str = "",
               **probe: str) -> dict[str, str]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "docker").write_text(_DOCKER_STUB, encoding="utf-8")
    (bin_dir / "uname").write_text(f"#!/bin/bash\necho {_HOST_KERNEL}\n", encoding="utf-8")
    for f in ("docker", "uname"):
        (bin_dir / f).chmod(0o755)
    image_env = tmp_path / "image.env"
    image_env.write_text(f"SANDBOX_IMAGE_TAG=metorite-sandbox:0123456789ab\nSANDBOX_IMAGE={image_id}\n", encoding="utf-8")
    lines = {**_GOOD_PROBE, **probe}
    return {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
        "SANDBOX_BOX_IMAGE_ENV": str(image_env),
        "STUB_LOG": str(tmp_path / "docker.log"),
        "STUB_PROBE": "\n".join(f"{k}={v}" for k, v in lines.items()),
        "STUB_INSPECT": inspect,
        "STUB_DIFF": diff,
    }


def test_prove_compute_passes_a_whole_box(tmp_path: Path) -> None:
    res = _sh("prove_compute.sh", "--check", env=_prove_env(tmp_path))
    assert res.returncode == 0, res.stdout + res.stderr
    for item in ("(a)", "(b)", "(c)", "(d)", "(e)"):
        assert f"PASS {item}" in res.stdout, item
    assert f"PASS compute proof on {_ID}" in res.stdout
    log = (tmp_path / "docker.log").read_text(encoding="utf-8")
    assert f" {_ID} sleep 300" in log, "the run must name the image by its id"
    assert "PASS (c) no network: only lo" in res.stdout
    assert "rm -f metorite-prove-compute-" in log


def test_prove_compute_ignores_the_init_mount_point(tmp_path: Path) -> None:
    # Live on aroh-sandbox-1, 2026-12-06: `--init` alone gives these lines.
    diff = "C /usr\nC /usr/sbin\nA /usr/sbin/docker-init"
    res = _sh("prove_compute.sh", "--check", env=_prove_env(tmp_path, diff=diff))
    assert res.returncode == 0, res.stderr
    assert "PASS (d)" in res.stdout


def test_prove_compute_fails_when_docker_diff_fails(tmp_path: Path) -> None:
    # Task 5634: `|| true` read a failed `docker diff` as "no path" and passed (d).
    env = {**_prove_env(tmp_path), "STUB_DIFF_RC": "1"}
    res = _sh("prove_compute.sh", "--check", env=env)
    assert res.returncode != 0, res.stdout
    assert "PASS (d)" not in res.stdout
    assert "diff 'docker diff failed'" in res.stderr


@pytest.mark.parametrize(
    ("item", "over"),
    [
        ("(a)", {"kernel": f"Linux version {_HOST_KERNEL} (buildd@lcy02) #20-Ubuntu SMP"}),
        ("(b)", {"sum_duckdb": "1285575"}),
        ("(b)", {"sum_duckdb": "ModuleNotFoundError"}),
        ("(c)", {"net_metadata": "open"}),
        ("(c)", {"net_dns": "open"}),
        ("(c)", {"net_metadata": "timeout", "net_dns": "timeout", "net_ifaces": "eth0,lo"}),
        ("(c)", {"net_metadata": "timeout", "net_dns": "timeout"}),
        ("(c)", {"net_ifaces": "eth0,lo"}),
        ("(d)", {"root_write": "refused-13", "root_opts": "rw,relatime"}),
        ("(d)", {"root_write": "open"}),
        ("(d)", {"tmp_fs": "overlay"}),
        ("(d)", {"diff": "A /compute-proof"}),
        ("(d)", {"diff": "C /usr\nC /usr/sbin\nA /usr/sbin/docker-init\nA /usr/sbin/evil"}),
        ("(d)", {"diff": "C /usr/sbin/docker-init"}),
        ("(e)", {"inspect": _GOOD_INSPECT.replace(" 64 ", " 256 ")}),
        ("(e)", {"inspect": _GOOD_INSPECT.replace("runsc", "runc")}),
        ("(e)", {"passwd": "listed"}),
        ("(e)", {"cap_eff": "00000000a80425fb"}),
    ],
    ids=["runc-kernel", "wrong-sum", "no-duckdb", "metadata-open", "dns-open", "timeout-and-eth0",
         "timeout-only-lo", "refused-but-eth0", "root-rw-eacces",
         "root-write-open", "tmp-not-tmpfs", "diff-path", "diff-init-plus-path", "diff-init-changed", "pids-256", "runtime-runc", "passwd-listed", "caps-left"],
)
def test_prove_compute_fails_a_wrong_box(tmp_path: Path, item: str, over: dict[str, str]) -> None:
    res = _sh("prove_compute.sh", "--check", env=_prove_env(tmp_path, **over))
    assert res.returncode != 0
    assert f"FAIL {item}" in res.stderr
    assert "PASS compute proof" not in res.stdout
    assert "rm -f metorite-prove-compute-" in (tmp_path / "docker.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("image_id", ["metorite-sandbox:0123456789ab", "sha256:abc", "", "sha256:" + "AB" * 32])
def test_prove_compute_refuses_an_image_that_is_not_an_id(tmp_path: Path, image_id: str) -> None:
    res = _sh("prove_compute.sh", "--check", env=_prove_env(tmp_path, image_id=image_id))
    assert res.returncode == 4
    assert not (tmp_path / "docker.log").exists(), "no container may start"


def test_prove_compute_print_matches_the_broker(tmp_path: Path) -> None:
    broker = _read(REPO / "apps" / "services" / "orchestrator" / "orchestrator" / "sandbox_broker.py")
    assert 'COMPUTE_CPUS = "1"' in broker and 'COMPUTE_MEMORY = "1g"' in broker
    assert "COMPUTE_PIDS = 64" in broker
    assert 'COMPUTE_WORKSPACE_TMPFS = "/workspace:rw,nosuid,size=192m"' in broker
    res = _sh("prove_compute.sh", "--print", env=_prove_env(tmp_path))
    assert res.returncode == 0, res.stderr
    run = res.stdout.splitlines()[0]
    for flag in ("--runtime=runsc", "--network none", "--read-only", "--cap-drop ALL",
                 "--security-opt no-new-privileges", "--init", "--cpus 1", "--memory 1g",
                 "--memory-swap 1g", "--pids-limit 64", "--tmpfs /workspace:rw,nosuid,size=192m,",
                 "--user 4242:4242", "--rm",
                 "--env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"):
        assert flag in run, flag
    assert f" {_ID} sleep 300" in run, "a finite sleep, so --rm takes a container that a SIGKILL left"
    assert "infinity" not in run
    system_path = broker.split('SYSTEM_PATH = "', 1)[1].split('"', 1)[0]
    assert f"--env PATH={system_path} " in run, "the PATH of the broker's compute env"
    assert "metorite-sandbox:" not in run, "never by the tag"
    assert "metorite.sandbox" not in run, "a broker label would let the broker sweep take it"


def test_prove_compute_client_prints_only_read_only_probes() -> None:
    res = _sh("prove_compute.sh", "--client")
    assert res.returncode == 0, res.stderr
    cmds = [line for line in res.stdout.splitlines() if line.startswith("docker ")]
    assert len(cmds) == 2
    assert all("--tlsverify" in c and "-H tcp://10.40.32.2:2376" in c for c in cmds)
    assert cmds[0].endswith(" version") and " info " in cmds[1] and "runsc" in res.stdout
    for word in (" run ", " exec ", " rm ", " pull ", "BEGIN"):
        assert word not in res.stdout


def test_push_knows_the_prove_compute_step() -> None:
    assert "|prove_compute|" in _read(BOX / "push.sh")


@pytest.mark.parametrize("has_image", [True, False], ids=["image", "no-image"])
def test_check_runs_the_compute_proof_only_with_an_image(tmp_path: Path, has_image: bool) -> None:
    text = _read(BOX / "check.sh")
    start = text.index('if [[ -f "$SANDBOX_BOX_ETC/image.env" ]]')
    block = text[start : text.index("fi\n", start) + 3]
    if has_image:
        (tmp_path / "image.env").write_text("SANDBOX_IMAGE=x\n", encoding="utf-8")
    script = f'here=/box; SANDBOX_BOX_ETC="{tmp_path}"; run() {{ echo "RUN $*"; }}\n{block}'
    res = _run(["bash", "-c", script])
    assert res.returncode == 0, res.stderr
    if has_image:
        assert res.stdout.strip() == "RUN bash /box/prove_compute.sh --check"
    else:
        assert res.stdout.startswith("SKIP compute proof")
