"""CONN-7h (task 5791): the setup pipe of the Windows service.

The core of ``windows/setup_pipe.py`` is plain Python, so these tests run on
Linux: the key issuer, the request handler, the client check, the security
descriptor, the installer SID, the guard seam, the tray click, the serve
loop, the setup page after the key ends, and the service wiring. The
``test_windows_real_*`` tests at the end run the real pipe on Windows only.
The ``tally-bridge-windows.yml`` job runs them, and a skip there fails it.
"""

from __future__ import annotations

import argparse
import logging
import re
import sys
import threading
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge import __main__ as cli  # noqa: E402
from tally_bridge import secret_store  # noqa: E402
from tally_bridge.reader.client import TallyDown  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore, new_token, token_sha256  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.setup.guard import SetupGuard  # noqa: E402
from tally_bridge.transport import build_address_app  # noqa: E402
from tally_bridge.tray import app as tray_app  # noqa: E402
from tally_bridge.windows import setup_pipe as sp  # noqa: E402

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
PERSON = "S-1-5-21-1111111111-2222222222-3333333333-1001"
OTHER = "S-1-5-21-1111111111-2222222222-3333333333-1002"


class Clock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


# --- The key issuer ----------------------------------------------------------------


def test_a_key_is_new_random_and_matches():
    issuer = sp.KeyIssuer(clock=Clock())
    key = issuer.mint()
    assert len(key) == 43 and re.fullmatch(r"[A-Za-z0-9_-]{43}", key)
    assert issuer.matches(key)
    assert not issuer.matches(key + "x") and not issuer.matches("") and not issuer.matches("x")
    assert issuer.mint() != key


def test_a_new_key_revokes_the_older_key():
    issuer = sp.KeyIssuer(clock=Clock())
    first = issuer.mint()
    second = issuer.mint()
    assert not issuer.matches(first)
    assert issuer.matches(second)


def test_a_key_ends_at_exactly_fifteen_minutes():
    clock = Clock(5000.0)
    issuer = sp.KeyIssuer(clock=clock)
    key = issuer.mint()
    assert sp.KEY_LIFE_S == 900
    clock.now = 5000.0 + 899.999
    assert issuer.matches(key)
    clock.now = 5000.0 + 900.0
    assert not issuer.matches(key)
    clock.now = 5000.0 + 10_000
    assert not issuer.matches(key)


def test_the_issuer_uses_the_injected_token_source_and_keeps_only_a_hash():
    issuer = sp.KeyIssuer(clock=Clock(), token=lambda: "K" * 43)
    key = issuer.mint()
    assert key == "K" * 43
    held = repr(vars(issuer))
    assert key not in held and token_sha256(key) in held


def test_the_compare_runs_in_constant_time(monkeypatch):
    seen = []
    real = secret_store.hmac.compare_digest

    def spy(a, b):
        seen.append((a, b))
        return real(a, b)

    monkeypatch.setattr(secret_store.hmac, "compare_digest", spy)
    issuer = sp.KeyIssuer(clock=Clock())
    key = issuer.mint()
    assert issuer.matches(key) and not issuer.matches(new_token())
    assert len(seen) == 2
    assert seen[0] == (token_sha256(key), token_sha256(key))


def test_revoke_ends_the_live_key():
    issuer = sp.KeyIssuer(clock=Clock())
    key = issuer.mint()
    issuer.revoke()
    assert not issuer.matches(key)


# --- The request handler -----------------------------------------------------------


def _key_of(reply: bytes) -> str:
    text = reply.decode("ascii")
    assert text.endswith("\n")
    m = re.fullmatch(rf"http://127\.0\.0\.1:{PORT}/setup\?k=([A-Za-z0-9_-]{{43}})\n", text)
    assert m, text
    return m.group(1)


def test_a_valid_request_gets_the_address_with_a_new_key():
    issuer = sp.KeyIssuer(clock=Clock())
    key = _key_of(sp.answer(sp.REQUEST, True, issuer, PORT))
    assert issuer.matches(key)


@pytest.mark.parametrize(
    "request_bytes",
    [
        b"",
        b"setup-key/2",
        b"SETUP-KEY/1",
        b"give me a key",
        sp.REQUEST + b"x",
        # Over the cap, even though it strips to the request.
        sp.REQUEST + b" " * (sp.MAX_REQUEST + 1 - len(sp.REQUEST)),
        b"A" * 10_000,
    ],
)
def test_a_wrong_or_long_request_gets_nothing_and_mints_nothing(request_bytes):
    issuer = sp.KeyIssuer(clock=Clock())
    live = issuer.mint()
    assert sp.answer(request_bytes, True, issuer, PORT) == b""
    assert issuer.matches(live)  # no new key revoked the live one


def test_the_request_cap_is_64_bytes():
    issuer = sp.KeyIssuer(clock=Clock())
    padded = sp.REQUEST + b" " * (sp.MAX_REQUEST - len(sp.REQUEST))
    assert len(padded) == 64 == sp.MAX_REQUEST
    assert sp.answer(padded, True, issuer, PORT) != b""
    assert sp.answer(padded + b" ", True, issuer, PORT) == b""


def test_a_refused_client_gets_nothing_and_mints_nothing():
    issuer = sp.KeyIssuer(clock=Clock())
    live = issuer.mint()
    assert sp.answer(sp.REQUEST, False, issuer, PORT) == b""
    assert issuer.matches(live)


@pytest.mark.parametrize(
    "sid,admin,installer,ok",
    [
        ("S-1-5-18", False, None, True),  # SYSTEM
        (OTHER, True, None, True),  # an administrator with the group enabled
        (PERSON, False, PERSON, True),  # the person who installed the program
        (PERSON, False, None, False),  # no recorded person: administrators only
        (OTHER, False, PERSON, False),  # another user
        ("S-1-1-0", False, PERSON, False),
        ("", True, PERSON, False),
        (None, True, PERSON, False),
    ],
)
def test_the_client_check(sid, admin, installer, ok):
    assert sp.client_allowed(sid, admin, installer) is ok


# --- The security descriptor -------------------------------------------------------

_ACE = re.compile(r"\(([AD]);([^;]*);([^;]*);([^;]*);([^;]*);([^)]*)\)")


def test_the_pipe_dacl_admits_system_the_admins_and_the_installer_only():
    sddl = sp.pipe_sddl(PERSON)
    assert sddl == (
        f"O:SYG:SYD:P(D;;GA;;;NU)(A;;GA;;;SY)(A;;0x12008b;;;BA)(A;;0x12008b;;;{PERSON})"
    )
    aces = _ACE.findall(sddl)
    allow = {ace[5]: ace[2] for ace in aces if ace[0] == "A"}
    deny = {ace[5] for ace in aces if ace[0] == "D"}
    assert allow == {"SY": "GA", "BA": "0x12008b", PERSON: "0x12008b"}
    assert deny == {"NU"}
    # No broad group, by alias or by SID.
    for broad in ("WD", "BU", "AU", "AN", "IU", "S-1-1-0", "S-1-5-11", "S-1-5-32-545", "S-1-5-7"):
        assert f";;;{broad})" not in sddl, broad
    # "D:P": the DACL takes nothing from a parent.
    assert "D:P(" in sddl


def test_the_client_rights_hold_no_create_pipe_instance():
    rights = int(sp.CLIENT_RIGHTS, 16)
    assert rights & 0x4 == 0  # FILE_APPEND_DATA is FILE_CREATE_PIPE_INSTANCE on a pipe
    assert rights & 0x10 == 0  # FILE_WRITE_EA
    assert rights & 0x40000 == 0 and rights & 0x80000 == 0  # WRITE_DAC, WRITE_OWNER
    assert rights & 0x10000 == 0  # DELETE
    # The client asks for nothing more than the DACL gives.
    asked = 0x1 | 0x8 | 0x80 | 0x20000 | 0x100000 | 0x2  # GENERIC_READ mapped, FILE_WRITE_DATA
    assert asked & ~rights == 0
    assert sp.CLIENT_ACCESS == 0x80000002


def test_only_a_test_passes_another_owner_and_the_dacl_stays():
    assert sp.OWNER == "SY"
    assert sp.pipe_sddl(PERSON) == sp.pipe_sddl(PERSON, owner="SY")
    own = sp.pipe_sddl(PERSON, owner=OTHER)
    assert own.startswith(f"O:{OTHER}G:{OTHER}D:P(")
    assert own.split("D:", 1)[1] == sp.pipe_sddl(PERSON).split("D:", 1)[1]
    for bad in ("WD", "BA", "S-1-1-0", f"{OTHER}D:(A;;GA;;;WD)", ""):
        with pytest.raises(ValueError):
            sp.pipe_sddl(PERSON, owner=bad)


def test_with_no_recorded_person_the_pipe_admits_the_admins_only():
    sddl = sp.pipe_sddl(None)
    assert sddl == "O:SYG:SYD:P(D;;GA;;;NU)(A;;GA;;;SY)(A;;0x12008b;;;BA)"


def test_the_dacl_refuses_a_sid_that_is_not_a_person():
    for bad in ("S-1-1-0", "WD", f"{PERSON})(A;;GA;;;WD", "S-1-5-32-545"):
        with pytest.raises(ValueError):
            sp.pipe_sddl(bad)


def test_the_pipe_name_follows_the_service_name():
    assert sp.PIPE_NAME == "TallyBridgeSetup"
    assert sp.PIPE_PATH == r"\\.\pipe\TallyBridgeSetup"
    assert sp.PIPE_REJECT_REMOTE_CLIENTS == 0x8


# --- The installer SID -------------------------------------------------------------


@pytest.mark.parametrize(
    "text,want",
    [
        (PERSON, PERSON),
        ("  " + PERSON + "\n", PERSON),
        ("s" + PERSON[1:], PERSON),
        (
            "S-1-12-1-1234567890-1234567890-1234567890-1234567890",
            "S-1-12-1-1234567890-1234567890-1234567890-1234567890",
        ),
        ("S-1-5-21-1-2-3-500", "S-1-5-21-1-2-3-500"),  # the built-in Administrator
        ("S-1-5-21-1-2-3-1000", "S-1-5-21-1-2-3-1000"),  # the first person RID
        ("S-1-5-21-1-2-3-499", None),
        ("S-1-5-21-1-2-3-501", None),  # Guest
        ("S-1-5-21-1-2-3-502", None),  # krbtgt
        ("S-1-5-21-1-2-3-512", None),  # Domain Admins, a group
        ("S-1-5-21-1-2-3-999", None),
        ("S-1-5-21-1-2-3-513", None),  # Domain Users, a group
        ("S-1-1-0", None),  # Everyone
        ("S-1-5-11", None),  # Authenticated Users
        ("S-1-5-32-545", None),  # Users
        ("S-1-5-32-544", None),  # Administrators
        ("S-1-5-18", None),  # SYSTEM
        ("S-1-5-21-1-2-1001", None),  # too few parts
        ("S-1-5-21-1-2-3-4-1001", None),  # too many parts
        ("S-1-5-21-1-2-3-01001", None),  # a leading zero
        ("S-1-5-21-4294967296-2-3-1001", None),  # over 32 bits
        ("S-1-5-21-12345678901-2-3-1001", None),  # 11 digits
        ("S-1-5-21-\u0661-2-3-1001", None),  # not an ASCII digit
        (f"{PERSON})(A;;GA;;;WD)", None),  # SDDL injection
        (f"{PERSON}\n(A;;GA;;;WD)", None),
        (f"{PERSON};", None),
        ("", None),
        (None, None),
        ("x" * 200, None),
    ],
)
def test_the_sid_check(text, want):
    assert sp.valid_sid(text) == want


def test_the_installer_sid_file_round_trip(tmp_path):
    sp.write_installer_sid(tmp_path, PERSON)
    assert (tmp_path / sp.INSTALLER_SID_FILE).read_text(encoding="ascii") == PERSON
    assert sp.read_installer_sid(tmp_path) == PERSON
    with pytest.raises(ValueError):
        sp.write_installer_sid(tmp_path, "S-1-1-0")
    assert sp.read_installer_sid(tmp_path) == PERSON


@pytest.mark.parametrize("raw", [b"S-1-1-0", b"\xff\xfe", b"", PERSON.encode() + b"(A;;GA;;;WD)"])
def test_a_bad_or_missing_sid_file_reads_as_none(tmp_path, raw):
    assert sp.read_installer_sid(tmp_path) is None
    (tmp_path / sp.INSTALLER_SID_FILE).write_bytes(raw)
    assert sp.read_installer_sid(tmp_path) is None


def _sid_args(**kw):
    base = {"windows": False, "from_session": False, "sid": None}
    base.update(kw)
    return argparse.Namespace(**base)


def test_set_installer_sid_records_a_named_sid(tmp_path, capsys):
    assert cli._set_installer_sid(_sid_args(sid=PERSON), folder=tmp_path) == 0
    assert sp.read_installer_sid(tmp_path) == PERSON


@pytest.mark.parametrize("bad", ["", "S-1-1-0", "S-1-5-32-545", f"{PERSON})(A;;GA;;;WD"])
def test_set_installer_sid_refuses_junk_and_writes_nothing(tmp_path, capsys, bad):
    assert cli._set_installer_sid(_sid_args(sid=bad), folder=tmp_path) == 2
    assert not (tmp_path / sp.INSTALLER_SID_FILE).exists()
    assert cli.INSTALLER_SID_BAD in capsys.readouterr().err


def test_set_installer_sid_from_the_session(tmp_path):
    args = _sid_args(from_session=True, sid=OTHER)  # --from-session wins
    assert cli._set_installer_sid(args, folder=tmp_path, session_sid=lambda: PERSON) == 0
    assert sp.read_installer_sid(tmp_path) == PERSON


@pytest.mark.parametrize("session", [lambda: None, lambda: ""])
def test_a_session_with_nobody_keeps_the_recorded_person(tmp_path, capsys, session):
    sp.write_installer_sid(tmp_path, PERSON)
    args = _sid_args(from_session=True)
    assert cli._set_installer_sid(args, folder=tmp_path, session_sid=session) == 0
    assert sp.read_installer_sid(tmp_path) == PERSON
    assert cli.INSTALLER_SID_NOBODY in capsys.readouterr().out


class _LookupFailed(Exception):
    """Like ``pywintypes.error``: its text could hold anything."""


@pytest.mark.parametrize(
    "error,cause",
    [
        (_LookupFailed(1332, "LookupAccountName", "SECRET-TEXT"), "_LookupFailed"),
        (LookupError("The account of this session is not a user account."), "LookupError"),
    ],
)
def test_a_failed_session_lookup_says_so_and_keeps_the_person(
    tmp_path, capsys, caplog, error, cause
):
    sp.write_installer_sid(tmp_path, PERSON)

    def session():
        raise error

    args = _sid_args(from_session=True)
    with caplog.at_level(logging.WARNING):
        assert cli._set_installer_sid(args, folder=tmp_path, session_sid=session) == 1
    assert sp.read_installer_sid(tmp_path) == PERSON
    err = capsys.readouterr()
    assert err.err.strip() == cli.INSTALLER_SID_LOOKUP.format(cause=cause)
    assert cli.INSTALLER_SID_NOBODY not in err.out + err.err
    assert cause in caplog.text and "SECRET-TEXT" not in caplog.text + err.err


@pytest.mark.parametrize(
    "error,words",
    [
        (PermissionError(13, "denied"), "Run this command as an administrator."),
        (OSError(28, "No space left on device"), "The SID file could not be written (OSError)."),
        (IsADirectoryError(21, "is a directory"), "(IsADirectoryError)"),
    ],
)
def test_a_failed_sid_write_exits_2_with_a_sentence(tmp_path, capsys, monkeypatch, error, words):
    def broken(folder, sid):
        raise error

    monkeypatch.setattr(sp, "write_installer_sid", broken)
    assert cli._set_installer_sid(_sid_args(sid=PERSON), folder=tmp_path) == 2
    assert words in capsys.readouterr().err


def test_set_installer_sid_needs_windows_for_the_real_folder(capsys):
    assert cli._set_installer_sid(_sid_args(sid=PERSON)) == 2


def test_the_command_line_knows_set_installer_sid(tmp_path, monkeypatch):
    seen = {}

    def fake(args):
        seen.update(vars(args))
        return 0

    monkeypatch.setattr(cli, "_set_installer_sid", fake)
    assert cli.main(["set-installer-sid", "--windows", "--from-session"]) == 0
    assert seen["windows"] and seen["from_session"] and seen["sid"] is None
    assert cli.main(["set-installer-sid", "--windows", "--sid", PERSON]) == 0
    assert seen["sid"] == PERSON and not seen["from_session"]


# --- The guard seam ----------------------------------------------------------------


class _Reader:
    """TallyPrime is closed: the page state reads no company."""

    async def is_up(self) -> bool:
        return False

    async def post(self, envelope: bytes):
        raise TallyDown("closed")


def _client(stored: str | None, check=None) -> TestClient:
    secrets = MemorySecretStore(None, token_sha256(stored) if stored else None)
    app = build_address_app(Settings(), secrets, _Reader(), setup_key_check=check)
    return TestClient(app, base_url=BASE)


def test_the_guard_takes_a_live_pipe_key():
    clock = Clock()
    issuer = sp.KeyIssuer(clock=clock)
    key = issuer.mint()
    with _client(None, issuer.matches) as c:
        assert c.get(f"/setup?k={key}").status_code == 200
        assert c.get("/setup/api/state", headers={"X-Setup-Key": key}).status_code == 200


def test_the_guard_refuses_a_wrong_an_old_or_an_expired_pipe_key():
    clock = Clock()
    issuer = sp.KeyIssuer(clock=clock)
    old = issuer.mint()
    key = issuer.mint()
    with _client(None, issuer.matches) as c:
        assert c.get(f"/setup?k={key}x").status_code == 403
        assert c.get(f"/setup?k={old}").status_code == 403
        assert c.get("/setup?k=").status_code == 403
        assert c.get("/setup").status_code == 403
        clock.now += sp.KEY_LIFE_S
        assert c.get(f"/setup?k={key}").status_code == 403


def test_a_pipe_key_still_passes_every_other_check():
    issuer = sp.KeyIssuer(clock=Clock())
    key = issuer.mint()
    with _client(None, issuer.matches) as c:
        assert c.get(f"/setup?k={key}", headers={"Host": "box.example.ts.net"}).status_code == 403
        assert (
            c.get(f"/setup?k={key}", headers={"Origin": "http://evil.example"}).status_code == 403
        )
        assert c.get(f"/setup?k={key}", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 403


def test_the_stored_secret_works_as_before_with_and_without_the_pipe():
    stored = new_token()
    issuer = sp.KeyIssuer(clock=Clock())
    pipe_key = issuer.mint()
    for check in (None, issuer.matches):
        with _client(stored, check) as c:
            assert c.get(f"/setup?k={stored}").status_code == 200
            assert c.get(f"/setup?k={stored}x").status_code == 403
    # With no pipe check, a pipe key is just a wrong key.
    with _client(stored, None) as c:
        assert c.get(f"/setup?k={pipe_key}").status_code == 403


def test_the_guard_never_asks_the_extra_check_for_an_empty_key():
    asked = []

    def check(key):
        asked.append(key)
        return True

    guard = SetupGuard(PORT, MemorySecretStore(None, None), check)
    assert guard._key_matches("") is False and asked == []
    assert guard._key_matches("k") is True and asked == ["k"]


# --- The tray click ----------------------------------------------------------------

GOOD = f"http://127.0.0.1:{PORT}/setup?k={'a' * 43}"


def test_the_click_asks_the_pipe_with_the_one_request():
    seen = []

    def opener(path, request, timeout_s):
        seen.append((path, request, timeout_s))
        return (GOOD + "\n").encode()

    assert tray_app.request_setup_key(opener=opener) == GOOD
    assert seen == [(sp.PIPE_PATH, sp.REQUEST, tray_app.PIPE_TIMEOUT_S)]


class _PipeError(Exception):
    """Like ``pywintypes.error``, which is not an ``OSError``."""


@pytest.mark.parametrize(
    "error",
    [
        FileNotFoundError(2, "no pipe"),
        PermissionError(5, "denied"),
        TimeoutError(),
        _PipeError(231, "busy"),
    ],
)
def test_a_pipe_failure_gives_no_address(error, caplog):
    def opener(*_):
        raise error

    with caplog.at_level(logging.INFO):
        assert tray_app.request_setup_key(opener=opener) is None


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"refused",
        b"http://evil.example/setup?k=" + b"a" * 43,
        b"https://127.0.0.1:8765/setup?k=" + b"a" * 43,
        b"http://127.0.0.1:8765/other?k=" + b"a" * 43,
        b"http://127.0.0.1:8765/setup?k=" + b"a" * 42,
        b"http://127.0.0.1:8765/setup?k=" + b"a" * 43 + b"&next=http://evil.example",
        b"http://127.0.0.1:8765/setup?k=" + b"a" * 43 + b"#x",
        b"http://user@127.0.0.1:8765/setup?k=" + b"a" * 43,
        b"http://127.0.0.1/setup?k=" + b"a" * 43,
        b"http://127.0.0.1:8765/setup?k=" + "\u00e9".encode() * 43,
        GOOD.encode() + b" " * 300,
    ],
)
def test_a_foreign_answer_gives_no_address(raw):
    assert tray_app.request_setup_key(opener=lambda *_: raw) is None


def _uac(calls, url="http://127.0.0.1:8765/setup?k=uac"):
    def launch(url_file):
        calls.append(url_file)
        Path(url_file).write_text(url, encoding="utf-8")
        return 0

    return launch


def test_the_click_opens_the_pipe_address_with_no_consent_prompt(tmp_path):
    calls, opened = [], []
    note = tray_app.open_setup_page(
        _uac(calls), open_url=opened.append, folder=str(tmp_path), pipe=lambda: GOOD
    )
    assert note is None and opened == [GOOD] and calls == []


@pytest.mark.parametrize(
    "pipe",
    [
        lambda: None,
        lambda: tray_app.request_setup_key(opener=lambda *_: (_ for _ in ()).throw(TimeoutError())),
        lambda: 1 / 0,
        lambda: "http://evil.example/setup?k=x",
    ],
)
def test_a_failed_pipe_falls_back_to_the_consent_prompt(tmp_path, pipe):
    calls, opened = [], []
    note = tray_app.open_setup_page(
        _uac(calls), open_url=opened.append, folder=str(tmp_path), pipe=pipe
    )
    assert note is None and len(calls) == 1
    assert opened == ["http://127.0.0.1:8765/setup?k=uac"]


def test_with_no_pipe_the_click_is_unchanged(tmp_path):
    calls, opened = [], []
    assert (
        tray_app.open_setup_page(_uac(calls), open_url=opened.append, folder=str(tmp_path)) is None
    )
    assert len(calls) == 1 and opened == ["http://127.0.0.1:8765/setup?k=uac"]


def test_the_windows_tray_asks_the_pipe_first():
    text = (ROOT / "tally_bridge" / "tray" / "app.py").read_text(encoding="utf-8")
    run_tray = text.split("def run_tray(", 1)[1].split("\ndef ", 1)[0]
    assert "open_setup_page(launch, pipe=request_setup_key)" in run_tray
    # macOS keeps its own click with no pipe.
    run_macos = text.split("def run_tray_macos(", 1)[1].split("\ndef ", 1)[0]
    assert "pipe=" not in run_macos


# --- The service ------------------------------------------------------------------


class _Retry:
    """A fake clock and pause for ``open_with_retry``."""

    def __init__(self) -> None:
        self.now = 0.0
        self.pauses: list[float] = []

    def clock(self) -> float:
        return self.now

    def pause(self, seconds: float, stopped) -> None:
        self.pauses.append(seconds)
        self.now += seconds


def test_a_taken_pipe_name_is_tried_again_every_five_seconds(caplog):
    fake = _Retry()
    tries = []

    def make():
        tries.append(fake.now)
        if len(tries) <= 2:
            raise OSError(231, "All pipe instances are busy")
        return "the handle"

    with caplog.at_level(logging.WARNING):
        got = sp.open_with_retry(make, lambda: False, fake.pause, fake.clock)
    assert got == "the handle"
    assert tries == [0.0, 5.0, 10.0] and fake.pauses == [5.0, 5.0]
    assert sp.RETRY_S == 5.0
    # Two failures inside one minute: one log line, with the class only.
    lines = [r.getMessage() for r in caplog.records]
    assert lines == ["The setup pipe cannot open (OSError). It tries again every 5 s."]


def test_the_retry_logs_once_a_minute_and_ends_with_the_service(caplog):
    fake = _Retry()

    def make():
        raise OSError(231, "busy")

    with caplog.at_level(logging.WARNING):
        got = sp.open_with_retry(make, lambda: fake.now >= 130, fake.pause, fake.clock)
    assert got is None
    assert len(fake.pauses) == 26  # 0, 5, ... 125: then the stop
    # At 0 s, 60 s and 120 s.
    assert len(caplog.records) == 3


def test_a_stopped_service_makes_no_pipe():
    made = []
    assert sp.open_with_retry(lambda: made.append(1), lambda: True) is None
    assert made == []


class _Clients:
    """Fake pipe ends for ``serve_clients``: a list of client handlers."""

    def __init__(self, handlers) -> None:
        self.handlers = list(handlers)
        self.disconnects = 0
        self.pauses: list[float] = []

    def connect(self) -> bool:
        return bool(self.handlers)

    def serve(self) -> None:
        self.handlers.pop(0)()

    def disconnect(self) -> None:
        self.disconnects += 1

    def stopped(self) -> bool:
        return not self.handlers


def test_a_bad_client_never_ends_the_serve_loop(caplog):
    issuer = sp.KeyIssuer(clock=Clock())
    replies: list[bytes] = []

    def bad():
        raise AttributeError("module 'win32pipe' has no attribute 'SECRET-TEXT'")

    def good():
        replies.append(sp.answer(sp.REQUEST, True, issuer, PORT))

    fake = _Clients([bad, good])
    with caplog.at_level(logging.WARNING):
        sp.serve_clients(
            fake.connect, fake.serve, fake.disconnect, fake.stopped, issuer, fake.pauses.append
        )
    assert issuer.matches(_key_of(replies[0]))  # client 2 got a live key
    assert fake.disconnects == 2 and fake.pauses == [0.1]
    assert "A setup pipe client failed (AttributeError)." in caplog.text
    assert "SECRET-TEXT" not in caplog.text


def test_the_client_failure_line_comes_once_a_minute_at_most(caplog):
    issuer = sp.KeyIssuer(clock=Clock())
    clock = Clock(0.0)

    def bad_at(t):
        def handler():
            clock.now = t
            raise OSError(232, "The pipe is being closed")

        return handler

    fake = _Clients([bad_at(t) for t in (0.0, 10.0, 59.0, 60.0, 61.0, 125.0)])
    with caplog.at_level(logging.WARNING):
        sp.serve_clients(
            fake.connect, fake.serve, fake.disconnect, fake.stopped, issuer, lambda s: None, clock
        )
    # Six failures: one line at 0 s, one at 60 s and one at 125 s.
    assert [r.getMessage() for r in caplog.records] == ["A setup pipe client failed (OSError)."] * 3
    assert fake.disconnects == 6


def test_a_client_that_fails_after_its_key_loses_the_key():
    issuer = sp.KeyIssuer(clock=Clock())
    earlier = issuer.mint()
    got = []

    def fails_after_mint():
        got.append(issuer.mint())
        raise OSError(232, "The pipe is being closed")

    def fails_before_mint():
        raise TimeoutError

    fake = _Clients([fails_before_mint])
    sp.serve_clients(
        fake.connect, fake.serve, fake.disconnect, fake.stopped, issuer, lambda s: None
    )
    assert issuer.matches(earlier)  # no key of its own: the earlier key stays
    fake = _Clients([fails_after_mint])
    sp.serve_clients(
        fake.connect, fake.serve, fake.disconnect, fake.stopped, issuer, lambda s: None
    )
    assert not issuer.matches(got[0]) and not issuer.matches(earlier)


def test_a_stuck_impersonation_ends_the_serve_loop():
    issuer = sp.KeyIssuer(clock=Clock())

    def stuck():
        raise sp._ImpersonationStuck("RevertToSelf failed.")

    def never():  # pragma: no cover - the loop must end before it
        raise AssertionError("served after a stuck impersonation")

    fake = _Clients([stuck, never])
    with pytest.raises(sp._ImpersonationStuck):
        sp.serve_clients(
            fake.connect, fake.serve, fake.disconnect, fake.stopped, issuer, lambda s: None
        )
    assert fake.disconnects == 1 and len(fake.handlers) == 1


def test_a_failed_disconnect_does_not_end_the_loop():
    issuer = sp.KeyIssuer(clock=Clock())
    served = []
    fake = _Clients([lambda: served.append(1), lambda: served.append(2)])

    def broken_disconnect():
        raise OSError(6, "The handle is invalid")

    sp.serve_clients(fake.connect, fake.serve, broken_disconnect, fake.stopped, issuer, print)
    assert served == [1, 2]


#: Each pywin32 name that setup_pipe.py and this file use. On 2026-12-09 a
#: check against the locked wheel pywin32-312 (cp312, win_amd64, the sha256
#: of uv.lock) found each name in the binary module (or in the Python module
#: winerror) and in the typeshed stubs. Check a new name the same way, then
#: add it here.
PYWIN32_CHECKED = {
    "pywintypes": {"OVERLAPPED", "error"},
    "win32api": {"GetCurrentProcess", "GetCurrentThread"},
    "win32event": {"CreateEvent", "ResetEvent", "WaitForSingleObject"},
    "win32file": {
        "AllocateReadBuffer",
        "CancelIo",
        "CreateFile",
        "GetOverlappedResult",
        "OPEN_EXISTING",
        "ReadFile",
        "WriteFile",
    },
    "win32pipe": {"ConnectNamedPipe", "CreateNamedPipe", "DisconnectNamedPipe", "WaitNamedPipe"},
    "win32security": {
        "CheckTokenMembership",
        "ConvertSidToStringSid",
        "ConvertStringSecurityDescriptorToSecurityDescriptor",
        "CreateRestrictedToken",
        "CreateWellKnownSid",
        "DISABLE_MAX_PRIVILEGE",
        "GetTokenInformation",
        "ImpersonateLoggedOnUser",
        "ImpersonateNamedPipeClient",
        "LookupAccountName",
        "OpenProcessToken",
        "OpenThreadToken",
        "RevertToSelf",
        "SDDL_REVISION_1",
        "SECURITY_ATTRIBUTES",
        "SidTypeUser",
        "TOKEN_ASSIGN_PRIMARY",
        "TOKEN_DUPLICATE",
        "TOKEN_IMPERSONATE",
        "TOKEN_QUERY",
        "TokenGroups",
        "TokenUser",
        "WinBuiltinAdministratorsSid",
    },
    "win32service": {
        "CloseServiceHandle",
        "OpenSCManager",
        "OpenService",
        "QueryServiceStatusEx",
        "SC_MANAGER_CONNECT",
        "SERVICE_QUERY_STATUS",
    },
    "win32ts": {
        "WTSDomainName",
        "WTSQuerySessionInformation",
        "WTSUserName",
        "WTS_CURRENT_SERVER_HANDLE",
        "WTS_CURRENT_SESSION",
    },
    "winerror": {"ERROR_PIPE_BUSY", "ERROR_PIPE_CONNECTED"},
}


def test_each_pywin32_name_was_checked_against_the_locked_wheel():
    """The Windows code runs only on Windows, so a wrong name shows nowhere
    on Linux. An example: ImpersonateNamedPipeClient is in win32security, and
    win32pipe does not have it. This fence fails on a name that nobody
    checked."""
    used: dict[str, set[str]] = {}
    for path in (ROOT / "tally_bridge" / "windows" / "setup_pipe.py", Path(__file__)):
        text = path.read_text(encoding="utf-8")
        for mod, attr in re.findall(
            r"\b(win32[a-z]+|pywintypes|winerror)\.([A-Za-z_][A-Za-z0-9_]*)", text
        ):
            used.setdefault(mod, set()).add(attr)
    unchecked = {
        m: sorted(a - PYWIN32_CHECKED.get(m, set()))
        for m, a in used.items()
        if a - PYWIN32_CHECKED.get(m, set())
    }
    assert not unchecked, unchecked
    assert "ImpersonateNamedPipeClient" not in used.get("win32pipe", set())


def test_a_pipe_failure_ends_the_pipe_thread_only(caplog):
    issuer = sp.KeyIssuer(clock=Clock())
    key = issuer.mint()

    def broken(*_):
        raise OSError(231, "All pipe instances are busy")

    pipe = sp.SetupPipe(PORT, PERSON, issuer=issuer, serve=broken)
    with caplog.at_level(logging.INFO):
        thread = pipe.start(lambda: False)
        assert thread is not None
        thread.join(2)
    assert not thread.is_alive()
    assert isinstance(pipe.error, OSError)
    assert "The tray asks for consent instead" in caplog.text
    assert key not in caplog.text
    assert not issuer.matches(key)  # the keys end with the pipe


def test_the_pipe_thread_gets_the_issuer_the_port_the_sid_and_the_stop():
    seen = {}
    stop = threading.Event()

    def serve(issuer, port, installer_sid, stopped):
        seen.update(issuer=issuer, port=port, sid=installer_sid, stopped=stopped())
        stop.set()
        seen["after"] = stopped()

    pipe = sp.SetupPipe(PORT, PERSON, serve=serve)
    pipe.start(stop.is_set).join(2)
    assert seen == {
        "issuer": pipe.issuer,
        "port": PORT,
        "sid": PERSON,
        "stopped": False,
        "after": True,
    }


def test_a_junk_sid_gives_an_admins_only_pipe():
    assert sp.SetupPipe(PORT, "S-1-1-0").installer_sid is None
    assert sp.SetupPipe(PORT, None).installer_sid is None


def test_only_the_service_asks_for_the_pipe(tmp_path):
    settings = Settings()
    assert cli._setup_pipe(argparse.Namespace(), settings, folder=tmp_path) is None
    sp.write_installer_sid(tmp_path, PERSON)
    pipe = cli._setup_pipe(argparse.Namespace(setup_pipe=True), settings, folder=tmp_path)
    assert isinstance(pipe, sp.SetupPipe)
    assert pipe.port == settings.bind_port and pipe.installer_sid == PERSON


def test_a_pipe_that_cannot_be_made_leaves_the_server_on(monkeypatch, caplog):
    def broken(*_a, **_k):
        raise RuntimeError("PROGRAMDATA is not set.")

    monkeypatch.setattr(sp, "read_installer_sid", broken)
    args = argparse.Namespace(setup_pipe=True)
    assert cli._setup_pipe(args, Settings(), folder=Path("/nonexistent")) is None
    assert "The setup pipe is off" in caplog.text


def test_serve_until_asks_for_the_pipe(monkeypatch):
    seen = {}
    monkeypatch.setenv("PROGRAMDATA", "C:\\ProgramData")

    def fake_serve(args, stop=None, need_secret=True):
        seen["pipe"] = getattr(args, "setup_pipe", False)
        return 0

    monkeypatch.setattr(cli, "_serve", fake_serve)
    cli.serve_until(threading.Event())
    assert seen == {"pipe": True}


def _fake_uvicorn(monkeypatch, seen):
    import uvicorn

    class Config:
        def __init__(self, app, **kw):
            seen["app"] = app

    class Server:
        def __init__(self, config):
            pass

    monkeypatch.setattr(uvicorn, "Config", Config)
    monkeypatch.setattr(uvicorn, "Server", Server)


def test_the_service_serves_http_while_the_pipe_fails(tmp_path, monkeypatch):
    """A pipe failure must not stop the HTTP server: ``_serve`` runs it."""
    seen: dict = {}
    _fake_uvicorn(monkeypatch, seen)
    made: list = []
    real = sp.SetupPipe

    def make(port, sid):
        def broken(*_):
            raise OSError(5, "Access is denied")

        made.append(real(port, sid, serve=broken))
        return made[-1]

    monkeypatch.setattr(sp, "SetupPipe", make)
    monkeypatch.setattr(sp, "read_installer_sid", lambda folder: PERSON)
    monkeypatch.setattr(cli, "_awake_while", lambda keep, run, awake=None: seen.update(ran=True))
    from tally_bridge.windows import stores

    monkeypatch.setattr(stores, "data_dir", lambda env=None: tmp_path)
    args = argparse.Namespace(
        windows=False,
        settings_file=str(tmp_path / "settings.json"),
        dev_secret_file=str(tmp_path / "secrets.json"),
        dev_copy_key_file=None,
        status_file=None,
        dev_link_file=None,
        setup_pipe=True,
    )
    assert cli._serve(args, need_secret=False) == 0
    assert seen["ran"] and len(made) == 1
    # The pipe thread fails, logs and revokes, then ends.
    made[0].thread.join(2)
    assert not made[0].thread.is_alive() and isinstance(made[0].error, OSError)
    # The app of the server takes the live key of the pipe.
    key = made[0].issuer.mint()
    with TestClient(seen["app"], base_url=BASE) as c:
        assert c.get(f"/setup?k={key}").status_code == 200
        assert c.get(f"/setup?k={new_token()}").status_code == 403


# --- The installer -----------------------------------------------------------------


def _run_lines() -> list[str]:
    iss = (ROOT / "installer" / "tally_bridge.iss").read_text(encoding="utf-8")
    m = re.search(r"^\[Run\]\n(.*?)(?=^\[|\Z)", iss, re.M | re.S)
    assert m
    return [ln for ln in m.group(1).splitlines() if ln.strip() and not ln.startswith(";")]


def test_the_installer_records_the_person_before_the_service_starts():
    lines = _run_lines()
    idx = {
        name: next(i for i, ln in enumerate(lines) if needle in ln)
        for name, needle in (
            ("apply", '"apply-windows --windows"'),
            ("sid", '"set-installer-sid --windows --from-session"'),
            ("start", 'Parameters: "start"'),
        )
    }
    assert idx["apply"] < idx["sid"] < idx["start"]
    line = lines[idx["sid"]]
    assert line.startswith(r'Filename: "{app}\tally_bridge.exe"')
    # Elevated, so it may write the data folder. Never as the original user.
    assert "runhidden" in line and "waituntilterminated" in line
    assert "runasoriginaluser" not in line


# --- No key in the log -------------------------------------------------------------


def test_no_key_reaches_the_log(caplog):
    issuer = sp.KeyIssuer(clock=Clock())
    with caplog.at_level(logging.DEBUG):
        reply = sp.answer(sp.REQUEST, True, issuer, PORT)
        key = _key_of(reply)
        assert tray_app.request_setup_key(opener=lambda *_: reply) is not None
        tray_app.request_setup_key(opener=lambda *_: (_ for _ in ()).throw(OSError(key)))
    assert key not in caplog.text


# --- The setup page after the key ends -------------------------------------------

#: A small fake browser for ``setup.js``: any element id, a fetch that the
#: test switches to 403 "refused", and timers that the test can see and fire.
_PAGE_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const [script, stateText, scenario] = process.argv.slice(2);
const els = {};
function makeEl(id) {
  const handlers = {};
  const classes = new Set();
  return {
    id, textContent: "", hidden: false, value: "", disabled: false, checked: false,
    className: "", type: "", name: "", handlers, style: {},
    classList: {
      add(...c) { c.forEach((x) => classes.add(x)); },
      remove(...c) { c.forEach((x) => classes.delete(x)); },
      toggle(c, on) { if (on === undefined ? !classes.has(c) : on) { classes.add(c); } else { classes.delete(c); } },
      contains(c) { return classes.has(c); },
    },
    addEventListener(t, f) { (handlers[t] = handlers[t] || []).push(f); },
    setAttribute() {}, getAttribute() { return null; }, focus() {},
    click() { (handlers.click || []).forEach((f) => f({})); },
    appendChild(c) { return c; },
    querySelector() { return makeEl("inner"); },
    querySelectorAll() { return []; },
  };
}
function el(id) { if (!els[id]) { els[id] = makeEl(id); } return els[id]; }
globalThis.document = {
  getElementById: el,
  querySelector() { return null; },
  // One back button, so a test can step back from the confirm card to the code card.
  querySelectorAll(sel) {
    if (sel === ".view") { return ["welcome", "domain", "companies", "code", "confirm", "done"].map((v) => el("view-" + v)); }
    return sel === "[data-back]" ? [el("back-button")] : [];
  },
  createElement(tag) { return makeEl("new-" + tag); },
};
let nextId = 1;
const timers = new Map();
globalThis.window = globalThis;
window.location = { search: "?k=" + "a".repeat(43) };
window.history = { replaceState() {} };
const store = {};
window.sessionStorage = { getItem: (k) => store[k] || null, setItem: (k, v) => { store[k] = v; } };
window.setInterval = (f) => { const id = nextId++; timers.set(id, f); return id; };
window.clearInterval = (id) => { timers.delete(id); };
window.setTimeout = () => 0;
let phase = "live";
const calls = [];
globalThis.fetch = (path, init) => {
  calls.push([init.method, path, phase]);
  const ok = phase === "live";
  const body = ok ? (path === "/setup/api/state" ? JSON.parse(stateText) : { link: JSON.parse(stateText).link })
                  : { error: "refused" };
  return Promise.resolve({ ok, status: ok ? 200 : 403, json: () => Promise.resolve(body) });
};
async function flush() { for (let i = 0; i < 20; i++) { await new Promise((r) => setImmediate(r)); } }
function snap() {
  return { banner: el("link-line").textContent, bannerHidden: el("link-line").hidden,
           companiesLine: el("companies-line").textContent, timers: timers.size };
}
(async () => {
  vm.runInThisContext(fs.readFileSync(script, "utf-8"), { filename: script });
  await flush();
  if (scenario === "welcome") {
    const card = () => ({
      lead: el("welcome-lead").hidden, ended: el("welcome-ended").hidden,
      start: el("welcome-start").hidden, again: el("welcome-again").hidden,
      welcomeShown: !el("view-welcome").hidden, domainShown: !el("view-domain").hidden,
      domain: el("link-domain").value,
    });
    const first = card();
    el(scenario === "welcome" && process.argv[5] === "again" ? "welcome-again" : "welcome-start").click();
    await flush();
    process.stdout.write(JSON.stringify({ first, clicked: card() }));
    return;
  }
  const before = snap();
  phase = "ended";
  if (scenario === "back") {
    // The key ends on the confirm card. Back then shows the code card, and
    // the clock of the code must not start again.
    el("link-confirm").click();
    await flush();
    el("back-button").click();
  } else {
    el("save-companies").click();
  }
  await flush();
  const afterSave = snap();
  // A timer that fires after the end must not start anything again.
  for (const f of Array.from(timers.values())) { f(); }
  await flush();
  process.stdout.write(JSON.stringify({ before, afterSave, afterTimers: snap(), calls }));
})().catch((e) => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""

ENDED_SENTENCE = "This page has ended. Click the connector icon to open it again."


def _page_state(link_mode: str) -> dict:
    stored = new_token()
    with _client(stored) as c:
        state = c.get("/setup/api/state", headers={"X-Setup-Key": stored}).json()
    state["link"] = dict(state["link"], mode=link_mode, code="ABCD-EFGH" if link_mode else "")
    return state


def _run_page(tmp_path: Path, state: dict, scenario: str = "save") -> dict:
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "harness.js"
    harness.write_text(_PAGE_HARNESS, encoding="utf-8")
    script = ROOT / "tally_bridge" / "setup" / "static" / "setup.js"
    out = subprocess.run(
        [node, str(harness), str(script), json.dumps(state), scenario],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_save_after_the_key_ends_shows_the_ended_banner(tmp_path):
    got = _run_page(tmp_path, _page_state("off"))
    assert got["before"]["banner"] == ""  # the live key: no banner
    after = got["afterSave"]
    assert after["banner"] == ENDED_SENTENCE and after["bannerHidden"] is False
    assert after["companiesLine"] == ENDED_SENTENCE
    assert "refused" not in after["banner"] + after["companiesLine"]
    assert ["POST", "/setup/api/companies", "ended"] in got["calls"]


def test_the_end_of_the_key_stops_the_link_poll_and_the_clock(tmp_path):
    got = _run_page(tmp_path, _page_state("waiting_approval"))
    assert got["before"]["timers"] >= 1  # the poll of the link (and the clock)
    assert got["afterSave"]["timers"] == 0
    assert got["afterTimers"]["timers"] == 0
    assert got["afterTimers"]["banner"] == ENDED_SENTENCE


def test_an_ended_page_starts_no_clock_on_the_code_card(tmp_path):
    got = _run_page(tmp_path, _page_state("waiting_confirm"), scenario="back")
    assert got["before"]["timers"] == 0  # the confirm card has no clock
    assert ["POST", "/setup/api/link/confirm", "ended"] in got["calls"]
    assert got["afterSave"]["timers"] == 0
    assert got["afterSave"]["banner"] == ENDED_SENTENCE


def _run_welcome(tmp_path: Path, mode: str, button: str) -> dict:
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    harness = tmp_path / "harness.js"
    harness.write_text(_PAGE_HARNESS, encoding="utf-8")
    script = ROOT / "tally_bridge" / "setup" / "static" / "setup.js"
    out = subprocess.run(
        [node, str(harness), str(script), json.dumps(_page_state(mode)), "welcome", button],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_html_holds_the_connect_again_button():
    html = (ROOT / "tally_bridge" / "setup" / "static" / "setup.html").read_text(encoding="utf-8")
    assert 'id="welcome-again" hidden>Connect again</button>' in html
    assert "Your admin disconnected this computer." in html
    assert "Connect again" not in (
        ROOT / "tally_bridge" / "setup" / "static" / "setup.js"
    ).read_text(encoding="utf-8")


def test_a_disconnected_link_shows_connect_again_and_hides_get_started(tmp_path):
    got = _run_welcome(tmp_path, "disconnected", "again")
    first = got["first"]
    assert first["again"] is False and first["start"] is True
    assert first["ended"] is False and first["lead"] is True
    # The click goes to the next step, as Get started does.
    assert got["clicked"]["domainShown"] is True and got["clicked"]["welcomeShown"] is False


@pytest.mark.parametrize("mode", ["off", "idle"])
def test_other_modes_keep_get_started(tmp_path, mode):
    first = _run_welcome(tmp_path, mode, "start")["first"]
    assert first["start"] is False and first["again"] is True
    assert first["lead"] is False and first["ended"] is True


def test_connect_again_takes_the_same_step_as_get_started():
    text = (ROOT / "tally_bridge" / "setup" / "static" / "setup.js").read_text(encoding="utf-8")
    assert 'show(after("welcome"))' in text
    assert text.count('addEventListener("click", startFromWelcome)') == 2


def test_the_page_says_it_ended_in_one_place():
    text = (ROOT / "tally_bridge" / "setup" / "static" / "setup.js").read_text(encoding="utf-8")
    assert text.count(ENDED_SENTENCE) == 1
    assert 'r.status === 403 && data && data.error === "refused"' in text


# --- Windows only: the real pipe ------------------------------------------------------
#
# Each name starts with ``test_windows_real_``. The step "The real setup pipe
# must pass, not skip" of tally-bridge-windows.yml selects them by that name
# and fails the job on a skip. The runner of GitHub is an administrator with
# UAC off, and it is not SYSTEM, so the server takes the runner's SID as owner.

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="named pipes exist on Windows only"
)
WINDOWS_REAL_TESTS = 8
NETWORK_SID = "S-1-5-2"


def _token_groups() -> list[str]:
    """The groups of the runner's token, as "SID attributes" lines."""
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    groups = win32security.GetTokenInformation(token, win32security.TokenGroups)
    return [f"{win32security.ConvertSidToStringSid(sid)} 0x{attrs:x}" for sid, attrs in groups]


def _test_path() -> str:
    return rf"\\.\pipe\TallyBridgeSetupTest{new_token()[:12]}"


def _current_sid() -> str:
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return win32security.ConvertSidToStringSid(
        win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    )


def _start_real(path: str, installer_sid: str | None):
    import time

    import pywintypes
    import win32pipe

    issuer = sp.KeyIssuer()
    done = threading.Event()
    owner = sp.valid_sid(_current_sid())
    assert owner is not None, "the runner account is not a person account"
    thread = threading.Thread(
        target=sp.serve_pipe,
        args=(issuer, PORT, installer_sid, done.is_set, path, owner),
        daemon=True,
    )
    thread.start()
    # Wait until the pipe exists. WaitNamedPipe does not connect, so it takes
    # no client slot (os.stat would open the pipe as a client).
    for _ in range(100):
        try:
            win32pipe.WaitNamedPipe(path, 100)
            break
        except pywintypes.error:
            time.sleep(0.05)
    return issuer, done, thread


def _as_restricted(work):
    """Run *work* as a copy of the runner's token with the administrators
    group set to deny-only: the token of an unprivileged person with the same
    SID. Both token handles close at the end."""
    import win32api
    import win32security

    own = win32security.OpenProcessToken(
        win32api.GetCurrentProcess(),
        win32security.TOKEN_DUPLICATE
        | win32security.TOKEN_QUERY
        | win32security.TOKEN_IMPERSONATE
        | win32security.TOKEN_ASSIGN_PRIMARY,
    )
    try:
        admins = win32security.CreateWellKnownSid(win32security.WinBuiltinAdministratorsSid, None)
        restricted = win32security.CreateRestrictedToken(
            own, win32security.DISABLE_MAX_PRIVILEGE, ((admins, 0),), (), ()
        )
        try:
            win32security.ImpersonateLoggedOnUser(restricted)
            try:
                return work()
            finally:
                win32security.RevertToSelf()
        finally:
            restricted.Close()
    finally:
        own.Close()


def _key_from(raw: bytes) -> str:
    url = tray_app.request_setup_key("unused", 5.0, opener=lambda *a: raw)
    assert url is not None, raw
    return url.split("k=", 1)[1]


@windows_only
def test_windows_real_pipe_gives_the_installer_a_live_key_and_a_new_key_revokes_it():
    import os

    path = _test_path()
    issuer, done, thread = _start_real(path, sp.valid_sid(_current_sid()))
    try:
        key = _key_from(sp.exchange(path, sp.REQUEST, 5.0, server_pid=os.getpid))
        assert issuer.matches(key)
        second = _key_from(sp.exchange(path, sp.REQUEST, 5.0, server_pid=os.getpid))
        assert second != key and issuer.matches(second) and not issuer.matches(key)
    finally:
        done.set()
        thread.join(5)


@windows_only
def test_windows_real_pipe_admits_an_elevated_admin_with_no_installer_sid():
    """The admin branch of ``_client_identity``: no recorded person, and the
    runner's token holds the administrators group enabled."""
    import os

    path = _test_path()
    issuer, done, thread = _start_real(path, None)
    try:
        assert issuer.matches(_key_from(sp.exchange(path, sp.REQUEST, 5.0, server_pid=os.getpid)))
    finally:
        done.set()
        thread.join(5)


@windows_only
def test_windows_real_pipe_admits_the_installer_with_no_admin_group():
    """The installer branch: the token has the administrators group as
    deny-only, and its SID is the recorded person."""
    import os

    path = _test_path()
    issuer, done, thread = _start_real(path, sp.valid_sid(_current_sid()))
    try:
        raw = _as_restricted(lambda: sp.exchange(path, sp.REQUEST, 5.0, server_pid=os.getpid))
        assert issuer.matches(_key_from(raw))
    finally:
        done.set()
        thread.join(5)


@windows_only
def test_windows_real_pipe_refuses_a_token_with_no_admin_group_and_no_installer_sid():
    """An unprivileged client. With no recorded person, the DACL admits the
    administrators only, so the open fails with "access denied"."""
    import os

    import pywintypes

    path = _test_path()
    _issuer, done, thread = _start_real(path, None)
    try:
        with pytest.raises(pywintypes.error) as err:
            _as_restricted(lambda: sp.exchange(path, sp.REQUEST, 5.0, server_pid=os.getpid))
        assert err.value.winerror == 5  # ERROR_ACCESS_DENIED
    finally:
        done.set()
        thread.join(5)


@windows_only
def test_windows_real_pipe_client_refuses_a_server_that_is_not_the_service():
    import os

    path = _test_path()
    _issuer, done, thread = _start_real(path, None)
    try:
        with pytest.raises(PermissionError):
            sp.exchange(path, sp.REQUEST, 5.0, server_pid=lambda: os.getpid() + 1)
    finally:
        done.set()
        thread.join(5)


@windows_only
def test_windows_real_runner_token_has_no_network_sid():
    """The DACL denies NETWORK (S-1-5-2). A runner token with that group
    would fail the real pipe tests with "access denied" for that reason only.
    This test names the cause and prints the groups of the token."""
    groups = _token_groups()
    assert not any(g.split()[0] == NETWORK_SID for g in groups), (
        "The runner token holds NETWORK, which the pipe DACL denies. Groups:\n" + "\n".join(groups)
    )


@windows_only
def test_windows_real_session_user_sid_names_a_person_or_nobody():
    """On the runner, the session may have nobody (a service session) or the
    runner account. Either way the call answers, and a SID is a person."""
    got = sp.session_user_sid()
    assert got is None or sp.valid_sid(got) == got


@windows_only
def test_windows_real_service_pid_reads_a_running_service_and_zero_for_none():
    assert sp.service_pid("EventLog") > 0
    assert sp.service_pid("TallyBridgeNoSuchService" + new_token()[:8]) == 0


def test_the_windows_job_runs_each_real_test_and_fails_on_a_skip():
    """Eight tests run only on Windows. A skip there would prove nothing, so
    one step of the PR workflow selects them and fails unless all pass."""
    import ast

    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    names = [
        n.name
        for n in tree.body
        if isinstance(n, ast.FunctionDef) and n.name.startswith("test_windows_real_")
    ]
    assert len(names) == WINDOWS_REAL_TESTS
    flow = (REPO / ".github" / "workflows" / "tally-bridge-windows.yml").read_text(encoding="utf-8")
    step = flow.split("- name: The real setup pipe must pass, not skip", 1)[1].split("- name:", 1)[
        0
    ]
    assert "tests/unit/test_tally_bridge_setup_pipe.py -k windows_real" in step
    assert f"{WINDOWS_REAL_TESTS} passed" in step and "-match 'skipped'" in step
