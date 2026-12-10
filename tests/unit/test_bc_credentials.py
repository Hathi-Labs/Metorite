"""BC-OP-2: the stores of the BC credential (§3.8.15.3, "The credential").

The stores follow the link store: a memory store, a store over a ``Blob``
(``bc.bin``, DPAPI on Windows) and a DEV ONLY file with mode 600. No file
but the store holds the key, and no repr shows it.
"""

from __future__ import annotations

import argparse
import logging
import os
import stat
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "apps" / "connectors" / "tally_bridge"))

from tally_bridge import __main__ as cli  # noqa: E402
from tally_bridge import linkcli  # noqa: E402
from tally_bridge.bc.credentials import (  # noqa: E402
    BcCredential,
    BlobBcStore,
    DevFileBcStore,
    MemoryBcStore,
    credential_from_bytes,
    credential_to_bytes,
)
from tally_bridge.settings import FileSettingsStore, Settings  # noqa: E402
from tally_bridge.windows import dpapi, stores  # noqa: E402

KEY = "SYNTHETIC-key-7Qm2+vX9/aL0="
CRED = BcCredential("BCREADER", KEY)


class FakeBlob:
    def __init__(self) -> None:
        self.data: bytes | None = None

    def read(self) -> bytes | None:
        return self.data

    def write(self, data: bytes) -> None:
        self.data = data

    def delete(self) -> None:
        self.data = None


class FakeProtector:
    def protect(self, data: bytes) -> bytes:
        return b"P" + bytes(b ^ 0x33 for b in data)

    def unprotect(self, blob: bytes) -> bytes:
        if not blob.startswith(b"P"):
            raise dpapi.ProtectError("not ours")
        return bytes(b ^ 0x33 for b in blob[1:])


def test_the_repr_hides_the_secret():
    for text in (repr(CRED), str(CRED), f"{CRED}", repr(MemoryBcStore(CRED))):
        assert KEY not in text
    assert "BCREADER" in repr(CRED)


def test_bytes_round_trip_and_a_broken_blob_is_no_credential():
    assert credential_from_bytes(credential_to_bytes(CRED)) == CRED
    for bad in (b"", b"{", b'{"user": "x"}', b'{"user": "", "secret": "y"}', b"\xff"):
        assert credential_from_bytes(bad) is None


def test_memory_store():
    store = MemoryBcStore()
    assert store.load() is None
    store.save(CRED)
    assert store.load() == CRED
    store.delete()
    assert store.load() is None


def test_blob_store():
    blob = FakeBlob()
    store = BlobBcStore(blob)
    store.save(CRED)
    assert blob.data is not None and store.load() == CRED
    blob.data = b"damaged"
    assert store.load() is None
    store.delete()
    assert blob.data is None


def test_dev_file_store_has_mode_600(tmp_path):
    path = tmp_path / "bc.json"
    store = DevFileBcStore(path)
    assert store.load() is None
    store.save(CRED)
    assert store.load() == CRED
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    store.delete()
    assert not path.exists()


def test_no_file_but_the_store_holds_the_key(tmp_path, monkeypatch):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    monkeypatch.setattr(dpapi, "DpapiProtector", FakeProtector)
    folder = stores.data_dir()
    store = linkcli.bc_store(argparse.Namespace(windows=True))
    store.save(CRED)
    FileSettingsStore(folder / "settings.json").save(
        Settings(bc_url="https://bc01.office.lan:7048", bc_instance="BC230")
    )
    holders = [
        f.name
        for f in sorted(tmp_path.rglob("*"))
        if f.is_file() and KEY.encode() in f.read_bytes()
    ]
    # The fake protector hides the key in bc.bin, as DPAPI does.
    assert holders == []
    assert (folder / stores.BC_FILE).is_file()
    assert store.load() == CRED


def test_dev_file_is_the_only_file_with_the_key(tmp_path):
    store = DevFileBcStore(tmp_path / "bc-dev.json")
    store.save(CRED)
    FileSettingsStore(tmp_path / "settings.json").save(Settings(bc_instance="BC230"))
    holders = [f.name for f in tmp_path.iterdir() if KEY.encode() in f.read_bytes()]
    assert holders == ["bc-dev.json"]


def test_bc_file_sits_beside_the_link_file():
    assert stores.BC_FILE == "bc.bin" and stores.LINK_FILE == "link.bin"


def test_bc_store_picks_the_dev_file_and_logs_dev_only(tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    path = tmp_path / "bc.json"
    store = linkcli.bc_store(argparse.Namespace(windows=False, dev_bc_file=str(path)))
    assert isinstance(store, DevFileBcStore)
    assert "DEV ONLY" in caplog.text
    assert linkcli.bc_store(argparse.Namespace(windows=False, dev_bc_file=None)) is None


def test_the_command_line_takes_dev_bc_file(monkeypatch, tmp_path):
    seen = {}

    def fake_serve(args):
        seen["dev_bc_file"] = args.dev_bc_file
        return 0

    monkeypatch.setattr(cli, "_serve", fake_serve)
    assert cli.main(["serve", "--dev-bc-file", str(tmp_path / "bc.json")]) == 0
    assert seen["dev_bc_file"] == str(tmp_path / "bc.json")


def test_uninstall_deletes_bc_bin(tmp_path, monkeypatch):
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    monkeypatch.setattr(dpapi, "DpapiProtector", FakeProtector)
    store = linkcli.bc_store(argparse.Namespace(windows=True))
    store.save(CRED)
    folder = stores.data_dir()
    FileSettingsStore(folder / "settings.json").save(Settings())
    args = argparse.Namespace(
        windows=True,
        settings_file=None,
        dev_secret_file=None,
        dev_copy_key_file=None,
        dev_link_file=None,
    )
    assert cli._uninstall_windows(args, runner=lambda a: 0) == 0
    assert not (folder / stores.BC_FILE).exists()


def test_unlink_keeps_bc_bin(tmp_path, monkeypatch):
    """The credential belongs to the BC server, not to the link (§3.8.15.3)."""
    from tally_bridge.transport.link.store import LinkState

    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))
    monkeypatch.setattr(dpapi, "DpapiProtector", FakeProtector)
    args = argparse.Namespace(windows=True)
    linkcli.bc_store(args).save(CRED)
    link = linkcli.link_store(args)
    link.save(
        LinkState(
            credential="c" * 40, connector_id="k1", company_name="SYNTHETIC Ltd", confirmed=True
        )
    )

    class _Api:
        async def revoke(self, credential: str) -> None:
            return None

    assert linkcli.do_unlink(Settings(), link, api=_Api()) == 0
    assert link.load() is None
    assert linkcli.bc_store(args).load() == CRED


@pytest.mark.skipif(sys.platform != "win32", reason="real DPAPI exists on Windows only")
def test_real_dpapi_round_trip_of_bc_bin(tmp_path):
    """On Windows, bc.bin is a real DPAPI blob at machine scope, and the
    file on disk does not hold the key."""
    path = tmp_path / stores.BC_FILE
    store = BlobBcStore(stores.DpapiBlobFile(path, dpapi.DpapiProtector()))
    store.save(CRED)
    assert KEY.encode() not in path.read_bytes()
    assert store.load() == CRED
    store.delete()
    assert not path.exists()
