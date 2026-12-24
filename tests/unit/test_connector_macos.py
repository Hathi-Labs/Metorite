"""CONN-3a: the macOS side of the connector (spec section 3.8.16).

Each case runs on Linux, with a fake Keychain and a fake ``launchctl``:

* A blob that the Keychain protector writes reads back. A wrong key, a
  missing key, a short blob and a changed blob raise ``ProtectError``.
* No file of the data folder, and not the plist, holds the key or a plain
  secret.
* The data folder has mode 700, and the status file is in it.
* The plist parses, starts ``serve --macos`` and holds no secret.
* Uninstall removes the plist, the Keychain item and the data folder, and
  it calls ``bootout`` through the runner.
* ``macos/`` imports no reader, tools, transport, setup page or Windows side.
* The store classes moved to ``protected.py``. The Windows names are the
  same classes.
* ``apply-macos`` and ``uninstall-macos``, and the ``--macos`` stores.
"""

from __future__ import annotations

import ast
import base64
import os
import plistlib
import stat
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from cryptography.exceptions import InvalidTag  # noqa: E402
from tally_bridge import protected  # noqa: E402
from tally_bridge.macos import keychain, launchagent, stores  # noqa: E402
from tally_bridge.protected import ProtectError  # noqa: E402
from tally_bridge.secret_store import token_sha256  # noqa: E402
from tally_bridge.tray.status import STATUS_FILE  # noqa: E402

PLAIN = b"plain-link-credential-0123456789"
HASH = token_sha256("read-token-for-the-test")


class FakeKeyring:
    """The three calls of ``keyring``, over a dict. ``delete_password`` of
    an absent item raises, like the real one."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], str] = {}
        self.calls: list[str] = []

    def get_password(self, service_name: str, username: str) -> str | None:
        self.calls.append("get")
        return self.items.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.calls.append("set")
        self.items[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.calls.append("delete")
        if (service_name, username) not in self.items:
            raise KeyError("no such item")
        del self.items[(service_name, username)]


class FakeRunner:
    def __init__(self, code: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.prints: list[list[str]] = []
        self.code = code

    def __call__(self, argv) -> int:
        if list(argv)[1:2] == ["print"]:
            # The agent is already gone, so a reinstall does not wait.
            self.prints.append(list(argv))
            return 113
        self.calls.append(list(argv))
        return self.code


@pytest.fixture(autouse=True)
def _default_brand(monkeypatch):
    """Each case runs as a build with no packed brand, unless it sets one."""
    monkeypatch.delenv("BRAND", raising=False)
    monkeypatch.setattr("tally_bridge.brand._setting", "")
    monkeypatch.setattr("tally_bridge.brand._build_default", lambda: "")


def _build_brand(monkeypatch, value: str) -> None:
    """The packed ``brand_default.txt`` of an installer build."""
    monkeypatch.setattr("tally_bridge.brand._build_default", lambda: value)


def _protector(ring: FakeKeyring | None = None) -> keychain.KeychainProtector:
    return keychain.KeychainProtector(keyring_backend=ring or FakeKeyring())


def _stored_key(ring: FakeKeyring) -> tuple[str, bytes]:
    [b64] = ring.items.values()
    return b64, base64.b64decode(b64)


# --- The Keychain protector ----------------------------------------------------------


def test_a_blob_reads_back_and_the_key_is_in_the_keychain():
    ring = FakeKeyring()
    p = _protector(ring)
    blob = p.protect(PLAIN)
    assert blob != PLAIN and PLAIN not in blob
    assert blob[:1] == keychain.VERSION
    assert p.unprotect(blob) == PLAIN
    # A new protector on the same Keychain reads it too.
    assert _protector(ring).unprotect(blob) == PLAIN
    [(service, account)] = ring.items
    assert service == keychain.service_name() == "com.metorite.connector"
    assert account == "store-key"
    _, raw = _stored_key(ring)
    assert len(raw) == 32


def test_each_protect_takes_a_fresh_nonce():
    p = _protector()
    assert p.protect(PLAIN) != p.protect(PLAIN)


def test_a_wrong_key_raises_protect_error():
    blob = _protector().protect(PLAIN)
    other = _protector()
    other.protect(b"makes another key")
    with pytest.raises(ProtectError):
        other.unprotect(blob)


def test_an_invalid_tag_maps_to_protect_error():
    p = _protector()
    blob = bytearray(p.protect(PLAIN))
    blob[-1] ^= 0x01
    with pytest.raises(ProtectError) as err:
        p.unprotect(bytes(blob))
    assert err.value.__cause__ is None
    assert isinstance(err.value.__context__, InvalidTag)


def test_unprotect_never_makes_a_key():
    ring = FakeKeyring()
    blob = _protector().protect(PLAIN)
    with pytest.raises(ProtectError):
        _protector(ring).unprotect(blob)
    assert ring.items == {} and "set" not in ring.calls


@pytest.mark.parametrize("blob", [b"", b"\x01short", b"\x02" + b"\x00" * 40])
def test_a_short_or_foreign_blob_raises_protect_error(blob):
    p = _protector()
    p.protect(b"key")
    with pytest.raises(ProtectError):
        p.unprotect(blob)


def test_a_damaged_keychain_item_raises_protect_error():
    ring = FakeKeyring()
    ring.items[(keychain.service_name(), keychain.ACCOUNT)] = "not base64 !"
    with pytest.raises(ProtectError):
        _protector(ring).protect(PLAIN)
    ring.items[(keychain.service_name(), keychain.ACCOUNT)] = base64.b64encode(b"short").decode()
    with pytest.raises(ProtectError):
        _protector(ring).protect(PLAIN)


def test_an_existing_key_is_never_replaced():
    ring = FakeKeyring()
    first = _protector(ring)
    blob = first.protect(PLAIN)
    before = dict(ring.items)
    _protector(ring).protect(b"second process")
    assert ring.items == before
    assert ring.calls.count("set") == 1
    assert _protector(ring).unprotect(blob) == PLAIN


def test_a_key_written_by_another_process_wins():
    """Two processes make a key at the same time. Each reads the item again
    after its write, so it uses the key that the Keychain kept."""

    class Racing(FakeKeyring):
        def set_password(self, service_name, username, password):
            super().set_password(service_name, username, password)
            other = base64.b64encode(b"\x07" * 32).decode()
            self.items[(service_name, username)] = other

    ring = Racing()
    blob = _protector(ring).protect(PLAIN)
    assert _protector(ring).unprotect(blob) == PLAIN


def test_a_keychain_error_is_a_protect_error_with_no_key_in_it():
    class Locked(FakeKeyring):
        def get_password(self, service_name, username):
            raise RuntimeError("locked")

    with pytest.raises(ProtectError) as err:
        _protector(Locked()).protect(PLAIN)
    assert "locked" not in str(err.value)


def test_delete_key_removes_the_item_and_ignores_a_missing_one():
    ring = FakeKeyring()
    p = _protector(ring)
    blob = p.protect(PLAIN)
    p.delete_key()
    assert ring.items == {}
    p.delete_key()
    with pytest.raises(ProtectError):
        p.unprotect(blob)


def test_keychain_module_does_not_import_keyring_at_the_top():
    tree = ast.parse((ROOT / "tally_bridge" / "macos" / "keychain.py").read_text("utf-8"))
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {a.name for n in top for a in n.names} | {
        n.module for n in top if isinstance(n, ast.ImportFrom) and n.module
    }
    assert "keyring" not in names


# --- The data folder and the stores --------------------------------------------------


def test_the_data_folder_has_mode_700_and_holds_the_status_file(tmp_path):
    folder = stores.data_dir(tmp_path)
    assert folder == tmp_path / "Library" / "Application Support" / "Metorite Connector"
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert stores.status_path(tmp_path) == folder / STATUS_FILE


def test_the_data_folder_mode_is_set_after_a_wide_umask(tmp_path):
    old = os.umask(0o000)
    try:
        folder = stores.data_dir(tmp_path)
    finally:
        os.umask(old)
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700


def _names(home):
    return (stores.data_path(home), keychain.service_name(), launchagent.label())


def test_the_names_take_the_brand_of_the_build(tmp_path, monkeypatch):
    _build_brand(monkeypatch, "aroh\n")
    assert stores.data_path(tmp_path).name == "Aroh Connector"
    assert keychain.service_name() == "com.aroh.connector"
    assert launchagent.label() == "com.aroh.connector"
    _build_brand(monkeypatch, "typo")
    assert launchagent.label() == "com.metorite.connector"


def test_the_names_take_a_brand_that_a_test_passes(tmp_path):
    assert stores.data_path(tmp_path, brand="aroh").name == "Aroh Connector"
    assert keychain.service_name("aroh") == "com.aroh.connector"
    assert launchagent.label("aroh") == "com.aroh.connector"


def test_the_brand_env_and_setting_never_move_the_names(tmp_path, monkeypatch):
    """launchd does not pass the env of the apply shell, and the settings
    live in the data folder, so neither may choose the names."""
    before = _names(tmp_path)
    monkeypatch.setenv("BRAND", "aroh")
    monkeypatch.setattr("tally_bridge.brand._setting", "aroh")
    assert _names(tmp_path) == before
    assert before[0].name == "Metorite Connector"


@pytest.mark.parametrize("build,setting", [("metorite", "aroh"), ("aroh", "metorite")])
def test_a_settings_load_in_a_run_does_not_move_the_names(mac_home, monkeypatch, build, setting):
    """The regression of the verifier: a settings BRAND that differs from the
    build brand must not move the folder, the Keychain item or the label.
    Uninstall then removes the same items that apply made."""
    from tally_bridge import __main__ as entry
    from tally_bridge import brand as brand_module
    from tally_bridge.settings import FileSettingsStore, Settings

    home, ring = mac_home
    _build_brand(monkeypatch, build)
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    before = _names(home)
    run = FakeRunner()
    assert entry._apply_macos(_args(), runner=run, opener=lambda url: None) == 0
    made_plist = launchagent.plist_path(home)
    assert made_plist.is_file() and before[0].is_dir()
    assert list(ring.items) == [(before[1], keychain.ACCOUNT)]
    # The setup page saves a BRAND, and the next load keeps it.
    settings_file = before[0] / "settings.json"
    FileSettingsStore(settings_file).save(Settings(brand=setting))
    FileSettingsStore(settings_file).load()
    assert brand_module.brand_key() == setting
    assert _names(home) == before
    assert entry._stores(_args())[1].read_token_sha256() is None
    assert [p.name for p in before[0].parent.iterdir()] == [before[0].name]
    off = FakeRunner()
    assert entry._uninstall_macos(_args(), runner=off) == 0
    assert off.calls[-1][-1].endswith(f"/{before[2]}")
    assert not made_plist.exists()
    assert not before[0].exists()
    assert ring.items == {}
    assert not list((home / "Library" / "LaunchAgents").iterdir())


def test_the_stores_keep_the_file_names_of_windows(tmp_path):
    ring = FakeKeyring()
    p = _protector(ring)
    folder = stores.data_dir(tmp_path)
    s = stores.secret_store(tmp_path, p)
    s.set_read_token_sha256(HASH)
    link = stores.link_file(tmp_path, p)
    link.write(PLAIN)
    copy_key = stores.key_provider(tmp_path, p).key()
    names = {f.name for f in folder.iterdir()}
    assert names == {
        protected.SECRETS_FILE,
        protected.LINK_FILE,
        protected.COPY_KEY_FILE,
    }
    # They read back through new store objects.
    assert stores.secret_store(tmp_path, _protector(ring)).read_token_sha256() == HASH
    assert stores.link_file(tmp_path, _protector(ring)).read() == PLAIN
    assert stores.key_provider(tmp_path, _protector(ring)).key() == copy_key


def test_no_file_in_the_data_folder_holds_the_key_or_a_plain_secret(tmp_path):
    ring = FakeKeyring()
    p = _protector(ring)
    stores.secret_store(tmp_path, p).set_read_token_sha256(HASH)
    stores.link_file(tmp_path, p).write(PLAIN)
    copy_key = stores.key_provider(tmp_path, p).key()
    stores.status_path(tmp_path).write_text('{"v": 1}', encoding="utf-8")
    launchagent.write_plist(["/x/connector", "serve", "--macos"], tmp_path)
    b64, raw = _stored_key(ring)
    files = [f for f in (tmp_path / "Library").rglob("*") if f.is_file()]
    assert len(files) >= 5
    for f in files:
        data = f.read_bytes()
        for needle in (raw, b64.encode(), PLAIN, HASH.encode(), copy_key):
            assert needle not in data, f"{f.name} holds a secret"
    # The files of the stores are for the owner only.
    for name in (protected.SECRETS_FILE, protected.LINK_FILE):
        mode = stat.S_IMODE((stores.data_path(tmp_path) / name).stat().st_mode)
        assert mode == 0o600


# --- The LaunchAgent -----------------------------------------------------------------


def test_program_arguments_of_a_packed_app_and_of_a_dev_run():
    exe = "/some/where/Metorite Connector.app/Contents/MacOS/connector"
    assert launchagent.program_arguments(exe, True) == [exe, "serve", "--macos"]
    assert launchagent.program_arguments("/usr/bin/python3", False) == [
        "/usr/bin/python3",
        "-m",
        "tally_bridge",
        "serve",
        "--macos",
    ]


def test_no_install_folder_is_hard_coded():
    src = (ROOT / "tally_bridge" / "macos" / "launchagent.py").read_text("utf-8")
    assert "/Applications" not in src


def test_the_plist_parses_starts_serve_macos_and_holds_no_secret(tmp_path):
    ring = FakeKeyring()
    p = _protector(ring)
    stores.link_file(tmp_path, p).write(PLAIN)
    args = launchagent.program_arguments("/opt/c/connector", True)
    path = launchagent.write_plist(args, tmp_path)
    assert path == tmp_path / "Library" / "LaunchAgents" / "com.metorite.connector.plist"
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    raw = path.read_bytes()
    data = plistlib.loads(raw)
    assert data["Label"] == "com.metorite.connector"
    assert data["ProgramArguments"][-2:] == ["serve", "--macos"]
    assert data["RunAtLoad"] is True
    assert data["KeepAlive"] == {"SuccessfulExit": False}
    folder = str(stores.data_path(tmp_path))
    assert data["StandardOutPath"].startswith(folder)
    assert data["StandardErrorPath"].startswith(folder)
    assert "EnvironmentVariables" not in data
    b64, key = _stored_key(ring)
    for needle in (key, b64.encode(), PLAIN):
        assert needle not in raw
    assert not list(path.parent.glob("*.tmp"))


def test_install_writes_the_plist_and_bootstraps_it(tmp_path):
    run = FakeRunner()
    code = launchagent.install(run, uid=501, home=tmp_path, arguments=["/c", "serve", "--macos"])
    assert code == 0
    path = launchagent.plist_path(tmp_path)
    assert path.is_file()
    assert run.calls == [
        ["/bin/launchctl", "bootout", "gui/501/com.metorite.connector"],
        ["/bin/launchctl", "bootstrap", "gui/501", str(path)],
    ]


def test_install_waits_until_the_old_agent_is_gone_then_bootstraps(tmp_path, monkeypatch):
    naps: list[float] = []
    monkeypatch.setattr(launchagent, "sleep", naps.append)
    seen: list[str] = []
    still_loaded = [0, 0, 113]  # print finds the agent twice, then no more

    def run(argv) -> int:
        seen.append(argv[1])
        return still_loaded.pop(0) if argv[1] == "print" else 0

    assert launchagent.install(run, uid=501, home=tmp_path, arguments=["/c"]) == 0
    assert seen == ["bootout", "print", "print", "print", "bootstrap"]
    assert naps == [launchagent.UNLOAD_POLL_S] * 2


def test_install_retries_a_refused_bootstrap_once_after_the_same_wait(tmp_path, monkeypatch):
    monkeypatch.setattr(launchagent, "sleep", lambda s: None)
    seen: list[str] = []
    boots = [5, 0]

    def run(argv) -> int:
        seen.append(argv[1])
        if argv[1] == "bootstrap":
            return boots.pop(0)
        return 113 if argv[1] == "print" else 0

    assert launchagent.install(run, uid=501, home=tmp_path, arguments=["/c"]) == 0
    assert seen == ["bootout", "print", "bootstrap", "print", "bootstrap"]
    assert boots == []
    # A second refusal ends the install with that code, and there is no third try.
    seen.clear()
    assert (
        launchagent.install(
            lambda a: (seen.append(a[1]), 5 if a[1] == "bootstrap" else 113)[1],
            uid=501,
            home=tmp_path,
            arguments=["/c"],
        )
        == 5
    )
    assert seen.count("bootstrap") == 2


def test_install_gives_up_the_wait_after_the_timeout(tmp_path, monkeypatch):
    naps: list[float] = []
    monkeypatch.setattr(launchagent, "sleep", naps.append)
    run = lambda argv: 0  # noqa: E731 - the agent never goes, and bootstrap works
    assert launchagent.install(run, uid=501, home=tmp_path, arguments=["/c"]) == 0
    assert len(naps) == launchagent.UNLOAD_POLLS
    assert sum(naps) == 10


def test_uninstall_removes_the_plist_the_keychain_item_and_the_data_folder(tmp_path):
    ring = FakeKeyring()
    p = _protector(ring)
    stores.link_file(tmp_path, p).write(PLAIN)
    launchagent.install(FakeRunner(), uid=501, home=tmp_path, arguments=["/c", "serve", "--macos"])
    assert ring.items
    run = FakeRunner(code=3)  # launchctl: the agent is not loaded
    launchagent.uninstall(run, uid=501, home=tmp_path, protector=_protector(ring))
    assert run.calls == [
        ["/bin/launchctl", "bootout", "gui/501/com.metorite.connector.menubar"],
        ["/bin/launchctl", "bootout", "gui/501/com.metorite.connector"],
    ]
    assert not launchagent.plist_path(tmp_path).exists()
    assert not stores.data_path(tmp_path).exists()
    assert ring.items == {}
    # A second uninstall finds nothing to remove, and it does not fail.
    launchagent.uninstall(FakeRunner(code=3), uid=501, home=tmp_path, protector=_protector(ring))


def test_the_child_env_holds_only_the_named_variables():
    env = {"PATH": "/usr/bin", "HOME": "/Users/a", "SECRET_TOKEN": "x"}
    assert launchagent.child_env(env) == {"PATH": "/usr/bin", "HOME": "/Users/a"}


# --- The import fence ----------------------------------------------------------------


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def test_the_macos_module_imports_no_reader_tools_transport_setup_or_windows():
    files = sorted((ROOT / "tally_bridge" / "macos").rglob("*.py"))
    assert {f.name for f in files} >= {"__init__.py", "keychain.py", "stores.py", "launchagent.py"}
    bad = {
        f"{f.name}: {m}"
        for f in files
        for m in _imports(f)
        if m.startswith(
            (
                "tally_bridge.reader",
                "tally_bridge.tools",
                "tally_bridge.transport",
                "tally_bridge.setup",
                "tally_bridge.windows",
            )
        )
    }
    assert not bad, bad
    # No relative import hides a module from the scan.
    for f in files:
        tree = ast.parse(f.read_text(encoding="utf-8"))
        assert not any(isinstance(n, ast.ImportFrom) and n.level for n in ast.walk(tree)), f.name


def test_the_protected_module_imports_no_system_side():
    names = _imports(ROOT / "tally_bridge" / "protected.py")
    bad = {m for m in names if m.startswith(("tally_bridge.windows", "tally_bridge.macos"))}
    assert not bad and "ctypes" not in names and "keyring" not in names, bad


# --- The move of CONN-D7 -------------------------------------------------------------


def test_the_windows_names_are_the_protected_classes():
    from tally_bridge.windows import dpapi
    from tally_bridge.windows import stores as windows_stores

    assert windows_stores.DpapiSecretStore is protected.ProtectedSecretStore
    assert windows_stores.DpapiKeyProvider is protected.ProtectedKeyProvider
    assert windows_stores.DpapiBlobFile is protected.ProtectedBlobFile
    assert dpapi.ProtectError is windows_stores.ProtectError is ProtectError
    assert dpapi.Protector is protected.Protector
    for name in ("SECRETS_FILE", "COPY_KEY_FILE", "LINK_FILE"):
        assert getattr(windows_stores, name) == getattr(protected, name)
    assert (protected.SECRETS_FILE, protected.COPY_KEY_FILE, protected.LINK_FILE) == (
        "secrets.bin",
        "copy.key",
        "link.bin",
    )


def test_no_store_class_is_defined_twice():
    """The file formats have one home: ``protected.py`` (CONN-D7)."""
    hits = []
    for f in sorted((ROOT / "tally_bridge").rglob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ClassDef)
                and node.name.endswith(("SecretStore", "KeyProvider", "BlobFile"))
                and node.name.startswith(("Protected", "Dpapi", "Keychain"))
            ):
                hits.append(f"{f.name}:{node.name}")
    assert sorted(hits) == sorted(
        [
            "protected.py:ProtectedSecretStore",
            "protected.py:ProtectedKeyProvider",
            "protected.py:ProtectedBlobFile",
        ]
    ), hits


# --- The commands --------------------------------------------------------------------


@pytest.fixture
def mac_home(tmp_path, monkeypatch):
    """A Mac home folder in tmp_path, with a fake Keychain."""
    ring = FakeKeyring()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(keychain, "system_keyring", lambda: ring)
    # A CI runner can run as root. The commands refuse root, so each case
    # here runs as a person unless it passes euid=0.
    monkeypatch.setattr("os.geteuid", lambda: 501)
    return tmp_path, ring


def _args(**kw):
    import argparse

    base = {"macos": True, "windows": False, "dev_link_file": None, "dev_copy_key_file": None}
    base.update(kw)
    return argparse.Namespace(**base)


def test_the_macos_flag_picks_the_keychain_stores(mac_home):
    from tally_bridge import __main__ as entry
    from tally_bridge import linkcli
    from tally_bridge.settings import FileSettingsStore

    home, ring = mac_home
    settings_store, secrets = entry._stores(_args())
    assert isinstance(settings_store, FileSettingsStore)
    assert isinstance(secrets, protected.ProtectedSecretStore)
    secrets.set_read_token_sha256(HASH)
    folder = stores.data_path(home)
    assert (folder / protected.SECRETS_FILE).is_file()
    assert HASH.encode() not in (folder / protected.SECRETS_FILE).read_bytes()
    assert ring.items, "the key went to the Keychain"
    link = linkcli.link_store(_args())
    assert link is not None
    assert entry._stores(_args())[1].read_token_sha256() == HASH


def test_the_macos_copy_store_takes_the_keychain_key(mac_home, tmp_path, monkeypatch):
    from tally_bridge import __main__ as entry
    from tally_bridge.settings import Settings

    made = []
    real = stores.key_provider
    monkeypatch.setattr(stores, "key_provider", lambda: made.append(real()) or made[-1])
    copy = entry._copy_store(_args(), Settings(copy_dir=str(tmp_path / "copy")))
    assert copy is not None
    [provider] = made
    assert isinstance(provider, protected.ProtectedKeyProvider)


def test_the_cli_accepts_the_macos_commands(monkeypatch):
    from tally_bridge import __main__ as entry

    seen: dict[str, bool] = {}

    def fake(name):
        def run(args):
            seen[name] = args.macos
            return 0

        return run

    monkeypatch.setattr(entry, "_apply_macos", fake("apply"))
    monkeypatch.setattr(entry, "_uninstall_macos", fake("uninstall"))
    assert entry.main(["apply-macos", "--macos"]) == 0
    assert entry.main(["uninstall-macos"]) == 0
    assert seen == {"apply": True, "uninstall": False}


def test_apply_macos_loads_the_agent_and_opens_the_setup_page_once(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry

    home, _ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: url.endswith("/health"))
    run = FakeRunner()
    opened: list[str] = []
    assert entry._apply_macos(_args(macos=False), runner=run, opener=opened.append) == 0
    plist = launchagent.plist_path(home)
    assert plist.is_file()
    assert [c[1] for c in run.calls] == ["bootout", "bootstrap", "bootout", "bootstrap"]
    assert run.calls[1][-1] == str(plist)
    assert plistlib.loads(plist.read_bytes())["ProgramArguments"][-2:] == ["serve", "--macos"]
    [url] = opened
    assert url.startswith("http://127.0.0.1:") and "/setup?k=" in url
    key = url.split("k=", 1)[1]
    # The store holds the hash of the setup key, never the key.
    secrets = stores.secret_store(home)
    assert secrets.setup_secret_sha256() == token_sha256(key)
    for f in (home / "Library").rglob("*"):
        if f.is_file():
            assert key.encode() not in f.read_bytes(), f.name


def test_apply_macos_writes_the_setup_secret_before_the_bootstrap(mac_home, monkeypatch):
    """``serve --macos`` starts at the bootstrap, and it exits when it finds
    no setup secret. So the secret is in the store first."""
    from tally_bridge import __main__ as entry

    home, _ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    seen: list[tuple[str, str | None]] = []

    def runner(argv) -> int:
        seen.append((argv[1], stores.secret_store(home).setup_secret_sha256()))
        return 113 if argv[1] == "print" else 0

    assert entry._apply_macos(_args(), runner=runner, opener=lambda url: None) == 0
    assert [word for word, _ in seen][:3] == ["bootout", "print", "bootstrap"]
    assert seen[2][1] is not None


def test_apply_macos_stops_when_the_agent_does_not_load(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry

    opened: list[str] = []
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    assert entry._apply_macos(_args(), runner=FakeRunner(code=5), opener=opened.append) == 1
    assert opened == []


def test_apply_macos_exits_3_with_one_plain_line_when_the_keychain_is_refused(
    mac_home, monkeypatch, capsys
):
    from tally_bridge import __main__ as entry

    _home, ring = mac_home

    def refused(service_name, username):
        raise RuntimeError("the person pressed Deny")

    monkeypatch.setattr(ring, "get_password", refused)
    monkeypatch.setattr(ring, "set_password", refused)
    run = FakeRunner()
    opened: list[str] = []
    code = entry._apply_macos(_args(), runner=run, opener=opened.append)
    assert code == entry.MACOS_KEYCHAIN_REFUSED == 3
    assert run.calls == [] and opened == []
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "Keychain refused" in err
    assert "Traceback" not in err and "Deny" not in err


def test_uninstall_macos_undoes_every_change(mac_home, monkeypatch, tmp_path):
    from tally_bridge import __main__ as entry
    from tally_bridge.settings import FileSettingsStore, Settings

    home, ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    entry._apply_macos(_args(), runner=FakeRunner(), opener=lambda url: None)
    copy = tmp_path / "copy"
    copy.mkdir()
    FileSettingsStore(stores.data_path(home) / "settings.json").save(Settings(copy_dir=str(copy)))
    deleted = []
    monkeypatch.setattr(entry.CopyStore, "delete_all", lambda self: deleted.append(self) or 1)
    run = FakeRunner(code=3)
    assert entry._uninstall_macos(_args(), runner=run) == 0
    uid = os.getuid()
    assert run.calls == [
        ["/bin/launchctl", "bootout", f"gui/{uid}/com.metorite.connector.menubar"],
        ["/bin/launchctl", "bootout", f"gui/{uid}/com.metorite.connector"],
    ]
    assert not launchagent.plist_path(home).exists()
    assert not stores.data_path(home).exists()
    assert ring.items == {}
    assert len(deleted) == 1


def test_uninstall_goes_on_when_the_keychain_is_locked(mac_home, monkeypatch, capsys):
    from tally_bridge import __main__ as entry

    home, ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    entry._apply_macos(_args(), runner=FakeRunner(), opener=lambda url: None)

    def locked(service_name, username):
        raise RuntimeError("the Keychain is locked")

    monkeypatch.setattr(ring, "delete_password", locked)
    assert entry._uninstall_macos(_args(), runner=FakeRunner()) == 1
    assert not launchagent.plist_path(home).exists()
    assert not stores.data_path(home).exists()
    assert ring.items, "the item stays"
    err = capsys.readouterr().err
    assert "com.metorite.connector" in err and "Keychain Access" in err
    assert "Traceback" not in err
    for value in ring.items.values():
        assert value not in err


# --- The BC credential on macOS (CONN-D5) --------------------------------------------

BC_SECRET = "bc-web-service-key-plain-0123456789"


def test_a_bc_credential_reads_back_through_the_macos_store(mac_home):
    from tally_bridge import linkcli
    from tally_bridge.bc.credentials import BcCredential, BlobBcStore

    home, ring = mac_home
    store = linkcli.bc_store(_args())
    assert isinstance(store, BlobBcStore)
    store.save(BcCredential(user="reader", secret=BC_SECRET))
    path = stores.data_path(home) / protected.BC_FILE
    assert path.is_file() and stat.S_IMODE(path.stat().st_mode) == 0o600
    again = linkcli.bc_store(_args()).load()
    assert again is not None and again.secret == BC_SECRET and again.user == "reader"
    b64, raw = _stored_key(ring)
    data = path.read_bytes()
    for needle in (BC_SECRET.encode(), b'"secret"', raw, b64.encode()):
        assert needle not in data


def test_a_bc_blob_from_another_keychain_reads_as_no_credential(mac_home):
    from tally_bridge import linkcli
    from tally_bridge.bc.credentials import BcCredential

    _home, ring = mac_home
    linkcli.bc_store(_args()).save(BcCredential(user="reader", secret=BC_SECRET))
    ring.items.clear()
    assert linkcli.bc_store(_args()).load() is None


def test_uninstall_macos_removes_the_bc_credential(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry
    from tally_bridge import linkcli
    from tally_bridge.bc.credentials import BcCredential

    home, ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    entry._apply_macos(_args(), runner=FakeRunner(), opener=lambda url: None)
    linkcli.bc_store(_args()).save(BcCredential(user="reader", secret=BC_SECRET))
    path = stores.data_path(home) / protected.BC_FILE
    assert path.is_file()
    assert entry._uninstall_macos(_args(), runner=FakeRunner()) == 0
    assert not path.exists()
    assert not stores.data_path(home).exists()
    assert ring.items == {}


def test_the_macos_bc_store_takes_no_windows_name():
    src = (ROOT / "tally_bridge" / "linkcli.py").read_text(encoding="utf-8")
    body = src.split("def bc_store", 1)[1].split("\ndef ", 1)[0]
    mac = body.split('getattr(args, "macos", False)', 1)[1].split("if getattr", 1)[0]
    assert "windows" not in mac.lower() and "Dpapi" not in mac
    assert "bc_file" in mac


# --- No run as root ------------------------------------------------------------------


@pytest.mark.parametrize("command", ["apply", "uninstall"])
def test_a_macos_command_refuses_root_and_changes_nothing(mac_home, monkeypatch, capsys, command):
    from tally_bridge import __main__ as entry

    home, ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    run = FakeRunner()
    opened: list[str] = []
    if command == "apply":
        code = entry._apply_macos(_args(), runner=run, opener=opened.append, euid=0)
    else:
        code = entry._uninstall_macos(_args(), runner=run, euid=0)
    assert code == 2
    assert run.calls == [] and ring.calls == [] and opened == []
    assert not (home / "Library").exists()
    assert capsys.readouterr().err.strip() == entry.MACOS_ROOT_REFUSED
    assert "without sudo" in entry.MACOS_ROOT_REFUSED


def test_the_root_check_reads_the_effective_uid(monkeypatch, capsys):
    from tally_bridge import __main__ as entry

    monkeypatch.setattr(entry.os, "geteuid", lambda: 0)
    assert entry._macos_as_root(None) is True
    monkeypatch.setattr(entry.os, "geteuid", lambda: 501)
    assert entry._macos_as_root(None) is False
    assert capsys.readouterr().err.count("without sudo") == 1


def test_a_normal_uid_still_applies_and_uninstalls(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry

    home, ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    run = FakeRunner()
    assert entry._apply_macos(_args(), runner=run, opener=lambda url: None, euid=501) == 0
    assert launchagent.plist_path(home).is_file() and ring.items
    assert entry._uninstall_macos(_args(), runner=run, euid=501) == 0
    assert not launchagent.plist_path(home).exists() and ring.items == {}


# --- serve --macos under launchd -----------------------------------------------------


def test_serve_macos_serves_with_no_secret_yet(monkeypatch):
    from tally_bridge import __main__ as entry

    seen: list[dict] = []
    monkeypatch.setattr(entry, "_serve", lambda args, **kw: seen.append(kw) or 0)
    assert entry.main(["serve", "--macos"]) == 0
    assert seen == [{"need_secret": False}]


def test_serve_without_macos_keeps_the_default(monkeypatch):
    from tally_bridge import __main__ as entry

    seen: list[dict] = []
    monkeypatch.setattr(entry, "_serve", lambda args, **kw: seen.append(kw) or 0)
    assert entry.main(["serve"]) == 0
    assert seen == [{}]


def test_a_refused_keychain_ends_serve_macos_with_0_and_one_line(monkeypatch, caplog):
    from tally_bridge import __main__ as entry

    def refused(args, **kw):
        raise ProtectError("The Keychain refused the read (RuntimeError).")

    monkeypatch.setattr(entry, "_serve", refused)
    with caplog.at_level("ERROR", logger="tally_bridge"):
        assert entry.main(["serve", "--macos"]) == 0
    [record] = [r for r in caplog.records if r.name == "tally_bridge"]
    assert record.getMessage() == (
        "The Keychain refused the key. Open the Metorite Connector menu to try again."
    )
    assert BC_SECRET not in caplog.text and PLAIN.decode() not in caplog.text


def test_serve_macos_lets_another_error_through(monkeypatch):
    from tally_bridge import __main__ as entry

    def broken(args, **kw):
        raise RuntimeError("not a Keychain error")

    monkeypatch.setattr(entry, "_serve", broken)
    with pytest.raises(RuntimeError):
        entry.main(["serve", "--macos"])


# --- CONN-3c: the menu-bar agent -----------------------------------------------------


def test_the_menubar_plist_parses_and_holds_tray_macos_and_no_secret(tmp_path):
    path = launchagent.write_menubar_plist(["/c", "tray", "--macos"], home=tmp_path)
    assert path.name == "com.metorite.connector.menubar.plist"
    assert stat.S_IMODE(path.stat().st_mode) == 0o644
    data = plistlib.loads(path.read_bytes())
    assert data["Label"] == "com.metorite.connector.menubar"
    assert data["ProgramArguments"] == ["/c", "tray", "--macos"]
    assert data["LimitLoadToSessionType"] == "Aqua"
    assert data["RunAtLoad"] is True
    assert data["KeepAlive"] == {"SuccessfulExit": False}
    assert data["StandardOutPath"].endswith("menubar.log")
    assert str(stores.data_dir(tmp_path)) in data["StandardOutPath"]
    text = path.read_text(encoding="utf-8").lower()
    for word in ("secret", "token", "password"):
        assert word not in text


def test_the_menubar_arguments_of_a_packed_app_and_of_a_dev_run():
    assert launchagent.menubar_arguments("/A/c", True) == ["/A/c", "tray", "--macos"]
    assert launchagent.menubar_arguments("/py", False) == [
        "/py",
        "-m",
        "tally_bridge",
        "tray",
        "--macos",
    ]


def test_the_menubar_label_takes_the_build_brand(monkeypatch):
    _build_brand(monkeypatch, "aroh")
    assert launchagent.menubar_label() == "com.aroh.connector.menubar"


def test_install_menubar_boots_out_then_bootstraps(tmp_path):
    run = FakeRunner()
    assert launchagent.install_menubar(run, uid=501, home=tmp_path, arguments=["/c"]) == 0
    path = launchagent.menubar_plist_path(tmp_path)
    assert run.calls == [
        ["/bin/launchctl", "bootout", "gui/501/com.metorite.connector.menubar"],
        ["/bin/launchctl", "bootstrap", "gui/501", str(path)],
    ]


def test_apply_macos_bootstraps_the_main_agent_then_the_menubar_agent(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry

    home, _ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    run = FakeRunner()
    assert entry._apply_macos(_args(), runner=run, opener=lambda url: None) == 0
    boots = [c for c in run.calls if c[1] == "bootstrap"]
    assert [Path(c[-1]).name for c in boots] == [
        "com.metorite.connector.plist",
        "com.metorite.connector.menubar.plist",
    ]
    assert launchagent.menubar_plist_path(home).is_file()


def test_a_failed_menubar_bootstrap_keeps_apply_at_exit_zero(mac_home, monkeypatch, capsys):
    from tally_bridge import __main__ as entry

    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    opened: list[str] = []

    def runner(argv) -> int:
        return 5 if Path(argv[-1]).name.endswith("menubar.plist") and argv[1] == "bootstrap" else 0

    assert entry._apply_macos(_args(), runner=runner, opener=opened.append) == 0
    err = capsys.readouterr().err.strip().splitlines()
    assert err == ["The menu-bar icon did not load. The connector runs without it."]
    assert len(opened) == 1


def test_uninstall_macos_removes_both_plists_before_the_folder(mac_home, monkeypatch):
    from tally_bridge import __main__ as entry

    home, _ring = mac_home
    monkeypatch.setattr(entry, "_wait_up", lambda url: True)
    entry._apply_macos(_args(), runner=FakeRunner(), opener=lambda url: None)
    assert launchagent.menubar_plist_path(home).is_file()
    assert entry._uninstall_macos(_args(), runner=FakeRunner()) == 0
    assert not launchagent.menubar_plist_path(home).exists()
    assert not launchagent.plist_path(home).exists()


def test_run_timed_uses_the_limited_env_no_shell_and_a_timeout(monkeypatch):
    import subprocess

    seen = {}

    def fake(argv, **kw):
        seen.update(kw, argv=argv)
        return subprocess.CompletedProcess(argv, 7)

    monkeypatch.setenv("SECRET_TOKEN", "x")
    monkeypatch.setattr(subprocess, "run", fake)
    assert launchagent.run_timed(["/c", "a"], 9) == 7
    assert seen["timeout"] == 9 and not seen.get("shell")
    assert "SECRET_TOKEN" not in seen["env"]
    assert set(seen["env"]) <= set(launchagent.CHILD_ENV_NAMES)

    def slow(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 9)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(TimeoutError):
        launchagent.run_timed(["/c"], 9)
