"""Fence for the street map file of an Aroh VM (task 6441, R7).

The Aroh deploy places one pinned PMTiles file on the VM and points the gateway
at it. Each test uses made-up bytes and a fake opener. No test calls a host.

Mutation notes (each edit must turn a test red):
  - Drop the sha256 check of a part: the wrong-part test fails.
  - Drop the sha256 check of the whole file: the wrong-whole test fails.
  - Write into the target and not into <target>.part: the old-target test fails.
  - Forget to delete <target>.part on a failure: each failure test fails.
  - Rehash a file with a good stamp: the kept test fails (the fake hash raises).
  - Allow any host in the pin or in a redirect: the allow-list tests fail.
  - Let a failure of step 6b call `fail`: the deploy-block tests fail.
  - Drop MAPS_PMTILES_PATH from the template: the render test fails.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import stat
import subprocess
import sys
import types
import urllib.error
import urllib.request
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
GCP = REPO / "deploy" / "gcp"
SCRIPT = REPO / "scripts" / "street_map_place.py"
PIN = GCP / "street_map.json"
DEPLOY = GCP / "deploy.sh"
RENDER = GCP / "render_env.sh"
LIB = GCP / "lib.sh"
TEMPLATE = GCP / "env" / "app.env.template"
TARGET_ON_VM = "/opt/aroh/shared/maps/street_map.pmtiles"
BUILD = "20991231"
PREFIX = f"https://github.com/Hathi-Labs/Metorite/releases/download/street-map-{BUILD}/"

PART_BYTES = [b"PMTiles-made-up-part-one|" * 400, b"PMTiles-made-up-part-two|" * 300, b"end-of-file"]
WHOLE = b"".join(PART_BYTES)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("street_map_place_6441", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = bytecode
    return module


@pytest.fixture
def placer(mod, monkeypatch):
    """The module, with a small margin and no sleep between tries."""
    monkeypatch.setattr(mod, "MARGIN", 0)
    monkeypatch.setattr(mod.time, "sleep", lambda _s: None)
    return mod


def _pin(**over) -> dict:
    pin = {
        "state": "published",
        "build": BUILD,
        "size": len(WHOLE),
        "sha256": _sha(WHOLE),
        "parts": [
            {"url": f"{PREFIX}street_map.pmtiles.part{n}", "size": len(b), "sha256": _sha(b)}
            for n, b in enumerate(PART_BYTES, start=1)
        ],
        "license": "ODbL 1.0, OpenStreetMap contributors",
    }
    pin.update(over)
    return pin


def _write_pin(tmp_path: Path, pin: dict) -> Path:
    path = tmp_path / "street_map.json"
    path.write_text(json.dumps(pin), encoding="utf-8")
    return path


@pytest.fixture
def target(tmp_path: Path) -> Path:
    folder = tmp_path / "shared" / "maps"
    folder.mkdir(parents=True)
    return folder / "street_map.pmtiles"


class _Resp:
    def __init__(self, data: bytes, url: str, status: int = 200, length: str | None = None):
        self._body = io.BytesIO(data)
        self.status = status
        self._url = url
        self.headers = {"Content-Length": length if length is not None else str(len(data))}

    def read(self, n: int = -1) -> bytes:
        return self._body.read(n)

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self._body.close()


class _Opener:
    """A fake _open_url: each part URL gives its bytes. It counts the calls."""

    def __init__(self, parts: list[bytes] | None = None, *, final_host: str | None = None,
                 fail_first: int = 0, length: str | None = None):
        self.parts = parts if parts is not None else PART_BYTES
        self.calls: list[str] = []
        self.final_host = final_host
        self.fail_first = fail_first
        self.length = length

    def __call__(self, url: str, timeout: float):
        self.calls.append(url)
        if self.fail_first:
            self.fail_first -= 1
            raise urllib.error.URLError("made-up network error")
        n = int(url.rsplit("part", 1)[1])
        final = url if self.final_host is None else f"https://{self.final_host}/asset"
        return _Resp(self.parts[n - 1], final, length=self.length)


def _no_open(url: str, timeout: float):
    raise AssertionError(f"the placer opened {url}, and it must read no part")


def _run(placer, monkeypatch, capsys, pin: dict, target: Path, opener) -> tuple[int, str, str]:
    monkeypatch.setattr(placer, "_open_url", opener)
    rc = placer.main([str(_write_pin(target.parent.parent, pin)), str(target)])
    out = capsys.readouterr()
    return rc, out.out, out.err


def _leftovers(target: Path) -> list[str]:
    return sorted(p.name for p in target.parent.iterdir() if p.name.endswith((".part", ".tmp")))


# ── The committed pin ───────────────────────────────────────────────────────

def test_the_committed_pin_has_the_shape_of_the_placer(mod):
    pin = json.loads(PIN.read_text(encoding="utf-8"))
    assert set(pin) == {"state", "build", "size", "sha256", "parts", "license"}
    assert pin["state"] in ("unpublished", "published")
    assert "ODbL" in pin["license"] and "OpenStreetMap" in pin["license"]
    if pin["state"] == "unpublished":
        assert pin["parts"] == []
        assert mod.check_pin(pin) is None
    else:
        assert mod.check_pin(pin) is pin


def test_a_filled_pin_of_the_committed_shape_passes(mod):
    pin = json.loads(PIN.read_text(encoding="utf-8"))
    filled = _pin(license=pin["license"])
    assert set(filled) == set(pin)
    assert mod.check_pin(filled) is filled


# ── The placement ───────────────────────────────────────────────────────────

def test_a_good_set_places_the_file_and_the_stamp(placer, monkeypatch, capsys, target):
    opener = _Opener()
    rc, out, err = _run(placer, monkeypatch, capsys, _pin(), target, opener)
    assert rc == 0, err
    assert out.strip() == (f"AROH-STREET-MAP state=placed path={target} size={len(WHOLE)} "
                           f"sha256={_sha(WHOLE)} build={BUILD}")
    assert target.read_bytes() == WHOLE
    assert stat.S_IMODE(target.stat().st_mode) == 0o644
    stamp = json.loads((target.parent / "street_map.pmtiles.stamp").read_text(encoding="utf-8"))
    assert stamp["sha256"] == _sha(WHOLE) and stamp["size"] == len(WHOLE)
    assert len(opener.calls) == 3
    assert _leftovers(target) == []


def test_a_second_run_keeps_the_file_and_reads_no_part(placer, monkeypatch, capsys, target):
    assert _run(placer, monkeypatch, capsys, _pin(), target, _Opener())[0] == 0
    inode = target.stat().st_ino

    def _no_hash(_path):
        raise AssertionError("a good stamp must spare the hash")

    monkeypatch.setattr(placer, "_hash_file", _no_hash)
    rc, out, err = _run(placer, monkeypatch, capsys, _pin(), target, _no_open)
    assert rc == 0, err
    assert out.startswith("AROH-STREET-MAP state=kept ")
    assert target.stat().st_ino == inode


def test_a_right_file_with_no_stamp_is_hashed_once_and_kept(placer, monkeypatch, capsys, target):
    target.write_bytes(WHOLE)
    rc, out, err = _run(placer, monkeypatch, capsys, _pin(), target, _no_open)
    assert rc == 0, err
    assert out.startswith("AROH-STREET-MAP state=kept ")
    assert (target.parent / "street_map.pmtiles.stamp").is_file()


def test_a_wrong_part_sha_fails_and_leaves_no_file(placer, monkeypatch, capsys, target):
    pin = _pin()
    pin["parts"][1]["sha256"] = "0" * 64
    rc, out, err = _run(placer, monkeypatch, capsys, pin, target, _Opener())
    assert rc == 1
    assert "part 2: the sha256" in err
    assert out == ""
    assert not target.exists()
    assert _leftovers(target) == []


def test_a_wrong_whole_sha_fails_and_keeps_the_old_target(placer, monkeypatch, capsys, target):
    old = b"the old street map file"
    target.write_bytes(old)
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(sha256="1" * 64), target, _Opener())
    assert rc == 1
    assert "whole file" in err
    assert target.read_bytes() == old
    assert _leftovers(target) == []


def test_a_network_error_tries_the_part_again(placer, monkeypatch, capsys, target):
    rc, out, err = _run(placer, monkeypatch, capsys, _pin(), target, _Opener(fail_first=1))
    assert rc == 0, err
    assert "state=placed" in out
    assert target.read_bytes() == WHOLE


def test_a_part_that_fails_each_try_fails(placer, monkeypatch, capsys, target):
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(), target, _Opener(fail_first=99))
    assert rc == 1
    assert "failed 3 times" in err
    assert not target.exists() and _leftovers(target) == []


def test_a_wrong_content_length_fails(placer, monkeypatch, capsys, target):
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(), target, _Opener(length="7"))
    assert rc == 1
    assert "sends 7 bytes" in err
    assert not target.exists() and _leftovers(target) == []


def test_a_full_disk_fails_before_any_download(placer, monkeypatch, capsys, target):
    monkeypatch.setattr(placer.shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=10))
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(), target, _no_open)
    assert rc == 1
    assert "free" in err
    assert not target.exists() and _leftovers(target) == []


def test_an_old_part_file_is_removed_first(placer, monkeypatch, capsys, target):
    (target.parent / "street_map.pmtiles.part").write_bytes(b"left by a killed run")
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(), target, _Opener())
    assert rc == 0, err
    assert target.read_bytes() == WHOLE
    assert _leftovers(target) == []


def test_an_unpublished_pin_skips(placer, monkeypatch, capsys, target):
    rc, out, _err = _run(placer, monkeypatch, capsys,
                         {"state": "unpublished", "build": "", "size": 0, "sha256": "", "parts": [],
                          "license": "ODbL"}, target, _no_open)
    assert rc == 3
    assert out.strip() == f"AROH-STREET-MAP state=skipped reason=unpublished path={target}"
    assert not target.exists()


# ── The allow-list ──────────────────────────────────────────────────────────

def _bad_url(url: str) -> dict:
    pin = _pin()
    pin["parts"][0]["url"] = url
    return pin


@pytest.mark.parametrize("pin", [
    _bad_url(f"https://example.com/street-map-{BUILD}/street_map.pmtiles.part1"),
    _bad_url(f"http://github.com/Hathi-Labs/Metorite/releases/download/street-map-{BUILD}/street_map.pmtiles.part1"),
    _bad_url(f"https://github.com/someone/Metorite/releases/download/street-map-{BUILD}/street_map.pmtiles.part1"),
    _bad_url(f"{PREFIX}street_map.pmtiles.part2"),
    _bad_url("https://github.com/Hathi-Labs/Metorite/releases/download/street-map-20000101/street_map.pmtiles.part1"),
    _pin(build="latest"),
    _pin(sha256="ABC"),
    _pin(size=len(WHOLE) + 1),
    _pin(state="maybe"),
    _pin(parts=[]),
    _pin(parts=[{"url": f"{PREFIX}street_map.pmtiles.part1", "size": 2 * 1024 ** 3, "sha256": "a" * 64}],
         size=2 * 1024 ** 3),
], ids=["other-host", "http", "other-repo", "wrong-part-number", "other-build", "bad-build",
        "bad-sha", "sizes-do-not-add-up", "bad-state", "no-parts", "part-of-2-gib"])
def test_a_pin_outside_the_rules_is_refused(placer, monkeypatch, capsys, target, pin):
    rc, out, err = _run(placer, monkeypatch, capsys, pin, target, _no_open)
    assert rc == 4, err
    assert err.startswith("INVALID: ")
    assert out == ""
    assert not target.exists() and _leftovers(target) == []


@pytest.mark.parametrize("newurl", [
    "https://example.com/asset",
    "http://objects.githubusercontent.com/asset",
    "https://objects.githubusercontent.com.example.com/asset",
])
def test_a_redirect_off_the_allow_list_is_refused(mod, newurl):
    req = urllib.request.Request(f"{PREFIX}street_map.pmtiles.part1")
    with pytest.raises(mod.Failed):
        mod._AllowListRedirect().redirect_request(req, None, 302, "Found", {}, newurl)


@pytest.mark.parametrize("host", ["objects.githubusercontent.com", "release-assets.githubusercontent.com"])
def test_a_redirect_to_the_github_asset_hosts_passes(mod, host):
    req = urllib.request.Request(f"{PREFIX}street_map.pmtiles.part1")
    out = mod._AllowListRedirect().redirect_request(req, None, 302, "Found", {}, f"https://{host}/a?x=1")
    assert out is not None and out.full_url.startswith(f"https://{host}/")


def test_an_answer_from_another_host_fails(placer, monkeypatch, capsys, target):
    rc, _out, err = _run(placer, monkeypatch, capsys, _pin(), target, _Opener(final_host="example.com"))
    assert rc == 1
    assert "not allowed" in err
    assert not target.exists() and _leftovers(target) == []


def test_the_placer_uses_the_standard_library_only():
    text = SCRIPT.read_text(encoding="utf-8")
    mods = set(re.findall(r"^(?:import|from) ([a-z_.]+)", text, re.M))
    third_party = {m.split(".")[0] for m in mods} - set(sys.stdlib_module_names) - {"__future__"}
    assert third_party == set()


# ── deploy.sh step 6b ───────────────────────────────────────────────────────

def _block_6b() -> str:
    text = DEPLOY.read_text(encoding="utf-8")
    m = re.search(r"^# ── 6b\. The street map.*?(?=^fi  # phase != after)", text, re.M | re.S)
    assert m, "deploy.sh has no step 6b at the end of steps 1 to 6"
    return m.group(0)


def test_step_6b_runs_the_placer_before_the_gateway_starts():
    text = DEPLOY.read_text(encoding="utf-8")
    block = _block_6b()
    assert re.search(r'as_acb timeout .*?/usr/bin/python3 -I "\$SRC/scripts/street_map_place\.py" \\\n'
                     r'\s+"\$GCP_DIR/street_map\.json" "\$AROH_STREET_MAP"', block)
    assert "|| map_rc=$?" in block
    # Steps 1 to 6 run in the phases all and build, before the candidates of
    # release.sh and before step 7 restarts the gateway.
    at = text.index("# ── 6b. The street map")
    assert text.index("# ── 6. The Next.js builds") < at < text.index("fi  # phase != after")
    assert at < text.index("systemctl restart acb-gateway.service")


def test_step_6b_never_stops_the_deploy():
    block = _block_6b()
    code = [ln for ln in block.splitlines() if not ln.lstrip().startswith("#")]
    for ln in code:
        assert not re.search(r"(^|[;&|]\s*)(fail|exit)\b", ln.strip()), ln
    assert "printf 'AROH-STREET-MAP state=failed rc=%s\\n'" in block


def _run_6b(tmp_path: Path, rc: int, line: str) -> subprocess.CompletedProcess:
    src = tmp_path / "src"
    (src / "scripts").mkdir(parents=True)
    (src / "scripts" / "street_map_place.py").write_text(
        f"import sys\nprint({line!r})\nprint('made-up reason', file=sys.stderr)\nraise SystemExit({rc})\n",
        encoding="utf-8")
    shared = tmp_path / "shared"
    shared.mkdir()
    run = tmp_path / "run"
    run.mkdir()
    script = tmp_path / "step.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"SRC={src.as_posix()}\nGCP_DIR={src.as_posix()}\nAROH_RUN={run.as_posix()}\n"
        f"AROH_SHARED={shared.as_posix()}\nAROH_STREET_MAP={shared.as_posix()}/maps/street_map.pmtiles\n"
        "say() { printf '==> %s\\n' \"$*\"; }\nnote() { printf '    %s\\n' \"$*\"; }\n"
        "fail() { printf 'FAIL %s\\n' \"$*\"; exit 1; }\nas_acb() { \"$@\"; }\n"
        + _block_6b() + "printf 'AFTER-6B\\n'\n",
        encoding="utf-8")
    return subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="step 6b runs /usr/bin/python3")
@pytest.mark.parametrize(("rc", "line", "want"), [
    (0, "AROH-STREET-MAP state=placed path=/x size=1 sha256=a build=1",
     "AROH-STREET-MAP state=placed path=/x size=1 sha256=a build=1"),
    (3, "AROH-STREET-MAP state=skipped reason=unpublished path=/x",
     "AROH-STREET-MAP state=skipped reason=unpublished path=/x"),
    (1, "", "AROH-STREET-MAP state=failed rc=1"),
    (4, "", "AROH-STREET-MAP state=failed rc=4"),
    (0, "a line that is not the evidence", "AROH-STREET-MAP state=failed rc=92"),
])
def test_step_6b_prints_one_line_and_the_deploy_goes_on(tmp_path, rc, line, want):
    r = _run_6b(tmp_path, rc, line)
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("AROH-STREET-MAP")]
    assert lines == [want]
    assert r.stdout.rstrip().endswith("AFTER-6B")
    assert "FAIL" not in r.stdout


# ── render_env.sh: MAPS_PMTILES_PATH of the gateway ─────────────────────────

def test_the_render_writes_the_street_map_path(tmp_path):
    render = RENDER.read_text(encoding="utf-8")
    fn = re.search(r"^render\(\) \{\n.*?^\}\n", render, re.M | re.S)
    assert fn, "render_env.sh has no render function"
    entry = re.search(r'^  \[STREET_MAP_PATH\]=.*$', render, re.M)
    assert entry, "the var map of render_env.sh has no STREET_MAP_PATH"
    tpl = TEMPLATE.read_text(encoding="utf-8")
    names = sorted(set(re.findall(r"\{\{var:([A-Za-z0-9_-]+)\}\}", tpl)) - {"STREET_MAP_PATH"})
    others = "".join(f"  [{n}]=v\n" for n in names)
    out = tmp_path / "app.env"
    script = tmp_path / "render.sh"
    script.write_text(
        "set -euo pipefail\n"
        f". {LIB.as_posix()}\n"
        f"AROH_RUN={tmp_path.as_posix()}\n"
        "declare -A cache=()\nmissing=''\n"
        "load() { cache[$1]=made-up; }\nnote() { :; }\nwa_door_gate() { :; }\nagent_access_gate() { :; }\nas_acb() { \"$@\"; }\n"
        "declare -A var=(\n" + others + entry.group(0) + "\n)\n"
        + fn.group(0) + f"render {TEMPLATE.as_posix()} {out.as_posix()}\ncat {out.as_posix()}\n",
        encoding="utf-8")
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    values = [ln.split("=", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("MAPS_PMTILES_PATH=")]
    assert values == [TARGET_ON_VM]


def test_no_overlay_moves_the_street_map_path():
    for overlay in sorted((GCP / "parity").glob("*.env")):
        text = overlay.read_text(encoding="utf-8")
        assert not re.search(r"^MAPS_PMTILES_PATH=", text, re.M), overlay.name


def test_the_path_is_outside_each_release_folder():
    lib = LIB.read_text(encoding="utf-8")
    assert re.search(r'^AROH_STREET_MAP="\$AROH_SHARED/maps/street_map\.pmtiles"$', lib, re.M)
    assert re.search(r"^AROH_SHARED=/opt/aroh/shared$", lib, re.M)


def test_a_sigterm_mid_download_leaves_no_part_file(placer, monkeypatch, capsys, target, tmp_path):
    """`timeout` in deploy.sh sends SIGTERM. main() turns it into Failed, so the
    cleanup deletes <target>.part (reviewer finding of task 6441)."""
    import os
    import signal

    old = signal.getsignal(signal.SIGTERM)
    pin_path = _write_pin(tmp_path, _pin())
    seen: list[bool] = []

    def opener(url: str, timeout: float):
        n = int(url.rsplit("part", 1)[1])
        if n == 2:
            seen.append(target.with_name(target.name + ".part").exists())
            os.kill(os.getpid(), signal.SIGTERM)
        return _Resp(PART_BYTES[n - 1], url)

    monkeypatch.setattr(placer, "_open_url", opener)
    try:
        rc = placer.main([str(pin_path), str(target)])
    finally:
        signal.signal(signal.SIGTERM, old)
    assert seen == [True], "the .part file must exist when the stop comes"
    assert rc == placer.EXIT_FAILED
    assert not target.exists()
    assert not target.with_name(target.name + ".part").exists()
    assert "SIGTERM" in capsys.readouterr().err


def test_the_margin_keeps_the_release_floor(mod):
    """release_dir.sh refuses a release folder with less than N GB free. The placer
    must leave that floor plus 1 GiB, so a placement never starves the next release."""
    text = (GCP / "release_dir.sh").read_text(encoding="utf-8")
    m = re.search(r"avail_kb\" -ge \$\(\((\d+) \* 1024 \* 1024\)\)", text)
    assert m, "release_dir.sh no longer states its free-space floor"
    assert (int(m.group(1)) + 1) * 1024 ** 3 <= mod.MARGIN


def _ops_logs():
    spec = importlib.util.spec_from_file_location("ops_logs_6441", GCP / "ops_logs.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    # No .pyc under deploy/gcp: other fences read each file there as text.
    bytecode, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = bytecode
    return module


def test_the_ops_log_filter_keeps_the_street_map_file_line():
    """`infra.sh logs` on aroh-prod-1 is the only way to read the gateway log
    (no SSH), so the D6 file line must pass the filter with its size and sha256."""
    logs = _ops_logs()
    sha = "ab" * 32
    console = (f"2026-12-22T16:00:00Z [info     ] maps.street_map.file           "
               f"path=/opt/aroh/shared/maps/street_map.pmtiles sha256={sha} size=4019386345 state=present")
    out = logs.parse(console)
    assert out is not None
    assert "maps.street_map.file" in out
    assert f"sha256={sha}" in out and "size=4019386345" in out and "state=present" in out
    assert "/opt/aroh" not in out
    js = json.dumps({"event": "maps.street_map.file", "timestamp": "2026-12-22T16:00:00Z",
                     "path": "/opt/aroh/shared/maps/street_map.pmtiles", "state": "missing",
                     "error": "FileNotFoundError"})
    out = logs.parse(js)
    assert out is not None and "state=missing" in out and "/opt/aroh" not in out
