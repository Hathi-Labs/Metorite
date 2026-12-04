"""LNK-5: the update check of the Tally program.

Spec: ``project-docs/specs/integrations_console.md`` §3.8.13 and the LNK-5 row.
The program checks one update file once a day. It installs an update only when
the signature checks, the version moves forward and the installer matches the
size and the sha256 of the file. The tests make their own key pair at run time.
No key is stored in the repo.

Run::

    uv run pytest tests/unit/test_tally_bridge_update.py -v
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from tally_bridge.update import check as chk  # noqa: E402
from tally_bridge.update import pinned  # noqa: E402
from tally_bridge.update import verify as ver  # noqa: E402

INSTALLER = b"fake installer bytes, made in the test" * 50
DAY = 86400.0


def _pair() -> tuple[Ed25519PrivateKey, str]:
    private = Ed25519PrivateKey.generate()
    raw = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return private, raw.hex()


def _manifest(version: str = "0.2.0", payload: bytes = INSTALLER, **over: object) -> bytes:
    body = {
        "version": version,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "size": len(payload),
        **over,
    }
    return json.dumps(body, sort_keys=True).encode("utf-8")


# ── The pure check ──────────────────────────────────────────────────────────


def test_the_pinned_key_ships_empty() -> None:
    assert pinned.PUBLIC_KEY_HEX == ""
    assert ver.public_key_from_hex(pinned.PUBLIC_KEY_HEX) is None


@pytest.mark.parametrize("bad", ["zz", "ab" * 31, "ab" * 33, "xyz" * 22])
def test_a_key_of_the_wrong_shape_is_refused(bad: str) -> None:
    with pytest.raises(ver.UpdateRejected) as err:
        ver.public_key_from_hex(bad)
    assert err.value.reason == "bad_key"


def test_a_good_signature_gives_the_offer() -> None:
    private, pub = _pair()
    raw = _manifest()
    offer = ver.verify_manifest(
        raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.1.0")
    assert offer is not None
    assert (offer.version, offer.size) == ("0.2.0", len(INSTALLER))
    assert offer.sha256 == hashlib.sha256(INSTALLER).hexdigest()


def test_a_bad_signature_is_refused() -> None:
    private, pub = _pair()
    other, _ = _pair()
    raw = _manifest()
    for signature in (other.sign(raw), private.sign(raw + b" "), b"\x00" * 64, b"short", b""):
        with pytest.raises(ver.UpdateRejected) as err:
            ver.verify_manifest(
                raw, signature, public_key=ver.public_key_from_hex(pub), current="0.1.0")
        assert err.value.reason == "bad_signature"


def test_one_changed_byte_of_the_manifest_is_refused() -> None:
    private, pub = _pair()
    raw = _manifest()
    signature = private.sign(raw)
    tampered = raw.replace(b"0.2.0", b"0.9.0")
    with pytest.raises(ver.UpdateRejected) as err:
        ver.verify_manifest(
            tampered, signature, public_key=ver.public_key_from_hex(pub), current="0.1.0")
    assert err.value.reason == "bad_signature"


def test_the_signature_is_over_the_exact_bytes() -> None:
    """A signed manifest that is valid JSON, written another way, fails."""
    private, pub = _pair()
    raw = _manifest()
    signature = private.sign(raw)
    pretty = json.dumps(json.loads(raw), indent=2).encode()
    with pytest.raises(ver.UpdateRejected):
        ver.verify_manifest(
            pretty, signature, public_key=ver.public_key_from_hex(pub), current="0.1.0")


def test_a_downgrade_is_refused_even_when_signed() -> None:
    private, pub = _pair()
    raw = _manifest("0.1.0")
    with pytest.raises(ver.UpdateRejected) as err:
        ver.verify_manifest(
            raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.3.0")
    assert err.value.reason == "downgrade"


def test_a_replay_of_an_older_manifest_is_refused() -> None:
    """The floor is the highest version that this program saw verified."""
    private, pub = _pair()
    raw = _manifest("0.2.0")
    with pytest.raises(ver.UpdateRejected) as err:
        ver.verify_manifest(
            raw, private.sign(raw), public_key=ver.public_key_from_hex(pub),
            current="0.1.0", floor="0.4.0")
    assert err.value.reason == "replay"


def test_the_same_version_as_the_program_is_no_update() -> None:
    private, pub = _pair()
    raw = _manifest("0.1.0")
    assert ver.verify_manifest(
        raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.1.0") is None


def test_versions_compare_as_numbers() -> None:
    assert ver.parse_version("0.10.0") > ver.parse_version("0.9.0")
    for bad in ("", "1", "1.2", "1.2.3.4", "1.2.x", "v1.2.3", "01.2.3", "1.2.3-rc1", 5, None):
        with pytest.raises(ver.UpdateRejected) as err:
            ver.parse_version(bad)
        assert err.value.reason == "bad_manifest"


@pytest.mark.parametrize("over", [
    {"sha256": "A" * 64}, {"sha256": "a" * 63}, {"sha256": 5},
    {"size": 0}, {"size": -1}, {"size": "9"}, {"size": True},
    {"size": ver.MAX_INSTALLER_BYTES + 1}, {"version": "not-a-version"},
])
def test_a_signed_manifest_of_a_bad_shape_is_refused(over: dict) -> None:
    private, pub = _pair()
    raw = _manifest(**over)
    with pytest.raises(ver.UpdateRejected) as err:
        ver.verify_manifest(
            raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.1.0")
    assert err.value.reason == "bad_manifest"


@pytest.mark.parametrize("raw", [b"not json", b"[]", b"\xff\xfe", b"{}", b"x" * (ver.MAX_MANIFEST_BYTES + 1)])
def test_a_signed_manifest_that_is_not_an_object_is_refused(raw: bytes) -> None:
    private, pub = _pair()
    with pytest.raises(ver.UpdateRejected) as err:
        ver.verify_manifest(
            raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.1.0")
    assert err.value.reason in ("bad_manifest", "bad_signature")


def test_the_installer_check_reads_size_then_sha256(tmp_path: Path) -> None:
    private, pub = _pair()
    raw = _manifest()
    offer = ver.verify_manifest(
        raw, private.sign(raw), public_key=ver.public_key_from_hex(pub), current="0.1.0")
    good = tmp_path / "good.bin"
    good.write_bytes(INSTALLER)
    ver.check_installer(good, offer)
    wrong_hash = tmp_path / "hash.bin"
    wrong_hash.write_bytes(b"x" * len(INSTALLER))
    short = tmp_path / "short.bin"
    short.write_bytes(INSTALLER[:-1])
    for bad in (wrong_hash, short):
        with pytest.raises(ver.UpdateRejected) as err:
            ver.check_installer(bad, offer)
        assert err.value.reason == "bad_installer"


# ── The daily check ─────────────────────────────────────────────────────────


class FakeFetcher:
    def __init__(self, manifest: bytes, signature: bytes, installer: bytes = INSTALLER) -> None:
        self.manifest, self.signature, self.installer = manifest, signature, installer
        self.calls: list[str] = []

    def get(self, path: str, max_bytes: int) -> bytes:
        self.calls.append(path)
        return {chk.MANIFEST_PATH: self.manifest, chk.SIGNATURE_PATH: self.signature}[path]

    def download(self, path: str, dest: Path, max_bytes: int) -> None:
        self.calls.append(path)
        assert path == chk.INSTALLER_PATH
        dest.write_bytes(self.installer)


class Recorder:
    def __init__(self) -> None:
        self.installed: list[tuple[bytes, str]] = []

    def install(self, installer: Path, version: str) -> None:
        self.installed.append((installer.read_bytes(), version))


def _checker(fetcher: FakeFetcher, pub: str, *, tmp_path: Path, now: float = 10 * DAY,
             current: str = "0.1.0", installer: Recorder | None = None,
             state: chk.UpdateState | None = None) -> tuple[chk.UpdateChecker, chk.MemoryState]:
    store = chk.MemoryState(state or chk.UpdateState())
    clock = [now]
    checker = chk.UpdateChecker(
        public_key_hex=pub, current_version=current, fetcher=fetcher, state=store,
        clock=lambda: clock[0], installer=installer, temp_dir=tmp_path)
    checker.clock_cell = clock  # type: ignore[attr-defined]
    return checker, store


def _signed_fetcher(version: str = "0.2.0", payload: bytes = INSTALLER) -> tuple[FakeFetcher, str]:
    private, pub = _pair()
    raw = _manifest(version, payload)
    return FakeFetcher(raw, private.sign(raw), payload), pub


def test_an_empty_key_disables_updates_with_a_log_line(tmp_path: Path, caplog) -> None:
    fetcher, _ = _signed_fetcher()
    checker, _ = _checker(fetcher, "", tmp_path=tmp_path)
    with caplog.at_level("INFO", logger="tally_bridge.update"):
        result = checker.run_once()
    assert result.status == "disabled"
    assert fetcher.calls == []
    assert any("no public key" in r.getMessage() for r in caplog.records)


def test_a_good_update_is_downloaded_checked_and_handed_to_the_install_seam(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher()
    seam = Recorder()
    checker, store = _checker(fetcher, pub, tmp_path=tmp_path, installer=seam)
    result = checker.run_once()
    assert result.status == "handed_over" and result.version == "0.2.0"
    assert seam.installed == [(INSTALLER, "0.2.0")]
    assert store.state.floor == "0.2.0"
    assert fetcher.calls == [chk.MANIFEST_PATH, chk.SIGNATURE_PATH, chk.INSTALLER_PATH]


def test_with_no_install_seam_the_update_is_checked_and_not_installed(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher()
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path)
    assert checker.run_once().status == "verified_not_installed"
    assert list(tmp_path.iterdir()) == []


def test_the_default_install_step_is_a_stub_that_does_nothing(tmp_path: Path) -> None:
    stub = chk.NoInstall()
    file = tmp_path / "x.exe"
    file.write_bytes(b"x")
    with pytest.raises(chk.InstallOff):
        stub.install(file, "0.2.0")


def test_a_bad_signature_downloads_nothing(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher()
    other, _ = _pair()
    fetcher.signature = other.sign(fetcher.manifest)
    seam = Recorder()
    checker, store = _checker(fetcher, pub, tmp_path=tmp_path, installer=seam)
    result = checker.run_once()
    assert result.status == "rejected" and result.reason == "bad_signature"
    assert chk.INSTALLER_PATH not in fetcher.calls
    assert seam.installed == [] and store.state.floor == ""


def test_an_installer_with_a_wrong_hash_is_not_installed_and_leaves_no_file(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher()
    fetcher.installer = b"y" * len(INSTALLER)
    seam = Recorder()
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path, installer=seam)
    result = checker.run_once()
    assert result.status == "rejected" and result.reason == "bad_installer"
    assert seam.installed == []
    assert list(tmp_path.iterdir()) == []


def test_a_replayed_older_manifest_is_refused_after_a_newer_one(tmp_path: Path) -> None:
    private, pub = _pair()
    new, old = _manifest("0.3.0"), _manifest("0.2.0")
    seam = Recorder()
    first = FakeFetcher(new, private.sign(new))
    checker, store = _checker(first, pub, tmp_path=tmp_path, installer=seam)
    assert checker.run_once().status == "handed_over"
    checker.fetcher = FakeFetcher(old, private.sign(old))
    checker.clock_cell[0] += 2 * DAY
    # The program is still at 0.1.0 (the install seam did not restart it).
    result = checker.run_once()
    assert result.status == "rejected" and result.reason == "replay"
    assert store.state.floor == "0.3.0"


def test_a_downgrade_is_refused_by_the_check(tmp_path: Path) -> None:
    private, pub = _pair()
    raw = _manifest("0.1.0")
    checker, _ = _checker(FakeFetcher(raw, private.sign(raw)), pub, tmp_path=tmp_path, current="0.5.0")
    result = checker.run_once()
    assert result.status == "rejected" and result.reason == "downgrade"


def test_the_check_runs_once_a_day(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher("0.1.0")
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path)
    assert checker.run_once().status == "up_to_date"
    n = len(fetcher.calls)
    checker.clock_cell[0] += DAY - 1
    assert checker.run_once().status == "not_due"
    assert len(fetcher.calls) == n
    checker.clock_cell[0] += 2
    assert checker.run_once().status == "up_to_date"
    assert len(fetcher.calls) == 2 * n


def test_a_clock_that_runs_backward_counts_as_due(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher("0.1.0")
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path)
    checker.run_once()
    checker.clock_cell[0] -= 5 * DAY
    assert checker.run_once().status == "up_to_date"


def test_a_clock_from_2027_back_to_2026_still_checks(tmp_path: Path) -> None:
    fetcher, pub = _signed_fetcher("0.1.0")
    y2027, y2026 = 1798761600.0, 1767225600.0
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path, now=y2027)
    assert checker.run_once().status == "up_to_date"
    checker.clock_cell[0] = y2026
    assert checker.run_once().status == "up_to_date"


@pytest.mark.parametrize("raw", ['{"last_check": Infinity}', '{"last_check": NaN}',
                                 '{"last_check": -Infinity}'])
def test_a_saved_last_check_that_is_not_finite_is_dropped(tmp_path: Path, raw: str) -> None:
    path = tmp_path / "state.json"
    path.write_text(raw, encoding="utf-8")
    assert chk.FileState(path).state.last_check == 0.0


@pytest.mark.parametrize("floor", ["1.2", "x", "1.2.3.4", "v1.2.3", "01.2.3"])
def test_a_saved_floor_that_is_not_a_version_is_dropped(tmp_path: Path, floor: str) -> None:
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"last_check": 5.0, "floor": floor}), encoding="utf-8")
    state = chk.FileState(path).state
    assert state.floor == "" and state.last_check == 5.0


def test_a_saved_good_floor_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"last_check": 5.0, "floor": "1.2.3"}), encoding="utf-8")
    assert chk.FileState(path).state.floor == "1.2.3"


def test_a_fetch_failure_is_a_status_and_is_not_retried_the_same_day(tmp_path: Path) -> None:
    class Down(FakeFetcher):
        def get(self, path: str, max_bytes: int) -> bytes:
            self.calls.append(path)
            raise chk.FetchError("down")

    _, pub = _pair()
    fetcher = Down(b"", b"")
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path)
    assert checker.run_once().status == "unreachable"
    assert checker.run_once().status == "not_due"
    assert len(fetcher.calls) == 1


def test_no_log_line_holds_the_signature_or_the_key(tmp_path: Path, caplog) -> None:
    fetcher, pub = _signed_fetcher()
    checker, _ = _checker(fetcher, pub, tmp_path=tmp_path, installer=Recorder())
    with caplog.at_level("DEBUG", logger="tally_bridge.update"):
        checker.run_once()
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert pub not in text and fetcher.signature.hex() not in text


# ── The HTTP client ─────────────────────────────────────────────────────────


def _http(handler, base: str = "https://link.example") -> chk.HttpFetcher:
    return chk.HttpFetcher(base, transport=httpx.MockTransport(handler))


def test_the_http_fetcher_reads_one_host_and_follows_no_redirect() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if request.url.path == chk.MANIFEST_PATH:
            return httpx.Response(302, headers={"location": "https://elsewhere.example/x"})
        return httpx.Response(200, content=b"ok")

    fetcher = _http(handler)
    with pytest.raises(chk.FetchError):
        fetcher.get(chk.MANIFEST_PATH, 100)
    assert fetcher.get(chk.SIGNATURE_PATH, 100) == b"ok"
    assert all(u.startswith("https://link.example/") for u in seen)


def test_the_http_fetcher_stops_at_the_size_cap(tmp_path: Path) -> None:
    fetcher = _http(lambda r: httpx.Response(200, content=b"z" * 1000))
    with pytest.raises(chk.FetchError):
        fetcher.get(chk.MANIFEST_PATH, 999)
    dest = tmp_path / "big.bin"
    with pytest.raises(chk.FetchError):
        fetcher.download(chk.INSTALLER_PATH, dest, 999)
    fetcher.download(chk.INSTALLER_PATH, dest, 1000)
    assert dest.stat().st_size == 1000


def test_the_http_fetcher_refuses_a_status_that_is_not_200() -> None:
    fetcher = _http(lambda r: httpx.Response(404))
    with pytest.raises(chk.FetchError):
        fetcher.get(chk.MANIFEST_PATH, 100)


def test_the_http_fetcher_takes_https_or_a_loopback_test_only() -> None:
    with pytest.raises(chk.FetchError):
        chk.HttpFetcher("http://link.example")
    chk.HttpFetcher("https://link.example")
    chk.HttpFetcher("http://127.0.0.1:8000")


def test_the_paths_equal_the_paths_of_the_edge() -> None:
    edge = (REPO / "apps/services/agent_edge/agent_edge/connector_download.py").read_text(encoding="utf-8")
    for path in (chk.MANIFEST_PATH, chk.SIGNATURE_PATH, chk.INSTALLER_PATH):
        assert f'"{path}"' in edge


# ── The fences ──────────────────────────────────────────────────────────────


def test_the_update_package_imports_nothing_of_the_rest_of_the_program() -> None:
    """The verify code is pure. The Windows job and the service reach it, and it reaches nothing."""
    bad = []
    for f in sorted((ROOT / "tally_bridge" / "update").rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names = [node.module]
            bad += [f"{f.name}: {n}" for n in names
                    if n.startswith("tally_bridge.") and not n.startswith("tally_bridge.update")]
    assert not bad, bad


def test_the_package_holds_no_private_key_and_no_key_that_looks_real() -> None:
    for f in sorted((ROOT / "tally_bridge" / "update").rglob("*.py")):
        text = f.read_text(encoding="utf-8")
        assert "PRIVATE KEY" not in text and "private_bytes" not in text, f.name
        assert "Ed25519PrivateKey" not in text, f.name
