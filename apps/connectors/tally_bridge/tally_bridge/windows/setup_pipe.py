"""CONN-7h (task 5791): a setup key from the service, with no consent prompt.

The tray click used to run ``setup-link`` with a consent prompt (UAC),
because that command replaces the setup secret in ``secrets.bin``, and only
SYSTEM and the administrators may write that file. The owner rule (answer
f30dc178, 2026-12-09): the person who installed the program opens setup with
no prompt. So does an administrator whose token is elevated or has UAC off.
An administrator with a filtered token (UAC on, not elevated) holds the
administrators group as deny-only, so the DACL refuses that person, and the
tray shows the consent prompt. That gap is open on purpose.

So the service (SYSTEM) serves a local named pipe. A click asks the pipe, and
the service gives back the setup address with a NEW key. The key:

* is random (``secret_store.new_token``), and each new key revokes the earlier
  pipe key;
* lives 15 minutes, in memory only, as its SHA-256. It never goes to a file
  or to the log;
* passes the setup guard beside the stored setup secret
  (``SetupGuard(extra_key=...)``). The stored secret works as before.

Who may ask:

* The DACL of the pipe (``pipe_sddl``) admits SYSTEM, the administrators and
  the SID of the person who installed the program. Nobody else: no Everyone,
  no Users, no Authenticated Users, no network logon.
* The server also reads the identity of the client (impersonation at the
  identification level) and refuses a client that is not SYSTEM, an
  administrator with the group enabled, or the installer SID
  (``client_allowed``). A second check, in case the DACL is wrong.

The installer records the person (``set-installer-sid --from-session``): the
user who is signed in to the session of the installer. The service reads it at
start. With no recorded SID, the pipe admits the administrators only.

The core is plain Python, so a test on Linux covers it: ``KeyIssuer``,
``answer``, ``client_allowed``, ``valid_sid``, ``pipe_sddl``, the SID file,
``open_with_retry``, ``serve_clients`` and ``SetupPipe``. The pywin32 parts import pywin32 inside their functions, and
only Windows runs them.
"""

from __future__ import annotations

import contextlib
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path

from tally_bridge.protected import _write_atomic
from tally_bridge.secret_store import new_token, token_matches, token_sha256
from tally_bridge.windows.service import SERVICE_NAME

log = logging.getLogger("tally_bridge.setup_pipe")

#: The pipe name comes from the service name, like the other Windows names.
#: It does not follow the brand: a ``BRAND`` setting can change while the
#: program runs, and the tray and the service must agree on one name.
PIPE_NAME = f"{SERVICE_NAME}Setup"
PIPE_PATH = rf"\\.\pipe\{PIPE_NAME}"

#: The one request that the pipe knows. A longer request is refused.
REQUEST = b"setup-key/1"
MAX_REQUEST = 64
#: The longest answer: the setup address with a key of 43 characters.
MAX_ANSWER = 256
#: Seconds that one read or write on the pipe waits, on both ends.
IO_TIMEOUT_S = 2.0
#: Seconds that a pipe key lives.
KEY_LIFE_S = 15 * 60

#: The file in the data folder (SYSTEM and administrators only) that holds
#: the SID of the person who installed the program. It holds no secret.
INSTALLER_SID_FILE = "installer_sid.txt"

SYSTEM_SID = "S-1-5-18"

#: The SID of a person: a local or domain account (S-1-5-21-a-b-c-RID), or an
#: Entra ID account (S-1-12-1-a-b-c-d). Nothing else. A well-known SID such
#: as Everyone (S-1-1-0) or Users (S-1-5-32-545) never matches.
_SID = re.compile(r"\AS-1-(?:5-21|12-1)((?:-[0-9]{1,10}){4})\Z")
#: A RID under 1000 is a built-in account or group, such as Guest (501) or
#: Domain Users (513). The installer SID is always a person. RID 500 is the
#: built-in Administrator account, a person, so it passes too.
_FIRST_PERSON_RID = 1000
_ADMINISTRATOR_RID = 500
_MAX_SUB = 0xFFFFFFFF

#: The rights of a client on the pipe: read data, write data, read the
#: attributes and the security, and wait. Not ``GW``: that holds
#: FILE_APPEND_DATA, which on a pipe is FILE_CREATE_PIPE_INSTANCE, so a client
#: could make a second server end of the pipe.
CLIENT_RIGHTS = "0x12008b"


def valid_sid(text: str | None) -> str | None:
    """The SID of a person in its normal form, or None for anything else."""
    value = (text or "").strip()
    if len(value) > 80:
        return None
    value = "S" + value[1:] if value[:1] == "s" else value
    m = _SID.match(value)
    if m is None:
        return None
    texts = m.group(1).split("-")[1:]
    # No leading zero: one SID has one spelling, so the compare is exact.
    if any(len(p) > 1 and p.startswith("0") for p in texts):
        return None
    parts = [int(p) for p in texts]
    if any(p > _MAX_SUB for p in parts):
        return None
    rid = parts[-1]
    if value.startswith("S-1-5-21-") and rid < _FIRST_PERSON_RID and rid != _ADMINISTRATOR_RID:
        return None
    return value


#: The owner of the pipe in the service. Only a test passes another owner.
OWNER = "SY"


def pipe_sddl(installer_sid: str | None, owner: str = OWNER) -> str:
    """The security descriptor of the pipe. Owner SYSTEM. A protected DACL:
    deny the network logon, SYSTEM full, the administrators and the installer
    SID the client rights. Nobody else.

    *owner* is for a Windows test only. Windows refuses an owner that is not
    in the token of the process, and a test does not run as SYSTEM. So the
    test passes its own user SID. The DACL does not change."""
    if owner != OWNER and valid_sid(owner) != owner:
        raise ValueError("The owner is SYSTEM or the SID of a person.")
    sddl = f"O:{owner}G:{owner}D:P(D;;GA;;;NU)(A;;GA;;;SY)(A;;{CLIENT_RIGHTS};;;BA)"
    if installer_sid is not None:
        sid = valid_sid(installer_sid)
        if sid is None:
            raise ValueError("The installer SID is not the SID of a person.")
        sddl += f"(A;;{CLIENT_RIGHTS};;;{sid})"
    return sddl


def client_allowed(sid: str | None, is_admin: bool, installer_sid: str | None) -> bool:
    """True for SYSTEM, an administrator with the group enabled, or the
    installer SID. The second check after the DACL."""
    if not sid:
        return False
    if sid == SYSTEM_SID or is_admin:
        return True
    return installer_sid is not None and sid == installer_sid


class KeyIssuer:
    """The pipe keys. One key is live at a time. The issuer keeps only its
    SHA-256 and the time it ends, in memory."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        token: Callable[[], str] = new_token,
        life_s: float = KEY_LIFE_S,
    ) -> None:
        self._clock = clock
        self._token = token
        self._life_s = life_s
        self._lock = threading.Lock()
        self._digest: str | None = None
        self._ends = 0.0
        #: The count of keys made. The serve loop reads it to know whether a
        #: client that failed got a key.
        self.minted = 0

    def mint(self) -> str:
        """A new key. It revokes every earlier pipe key."""
        key = self._token()
        with self._lock:
            self._digest = token_sha256(key)
            self._ends = self._clock() + self._life_s
            self.minted += 1
        return key

    def revoke(self) -> None:
        with self._lock:
            self._digest = None
            self._ends = 0.0

    def matches(self, presented: str) -> bool:
        """True when *presented* is the live key. The compare runs in constant
        time (``token_matches``). A key ends at exactly ``life_s``."""
        with self._lock:
            digest, ends = self._digest, self._ends
        if digest is None or self._clock() >= ends:
            return False
        return token_matches(presented, digest)


def answer(request: bytes, allowed: bool, issuer: KeyIssuer, port: int) -> bytes:
    """The answer to one pipe request: the setup address with a new key, or
    nothing. Nothing means "refused", so it tells a probe nothing."""
    if not allowed or len(request) > MAX_REQUEST or request.strip() != REQUEST:
        return b""
    return f"http://127.0.0.1:{int(port)}/setup?k={issuer.mint()}\n".encode("ascii")


# --- The installer SID -----------------------------------------------------------


def write_installer_sid(folder: Path, sid: str) -> None:
    """Keep the SID of the person who installed the program. The data folder
    lets only SYSTEM and the administrators write."""
    value = valid_sid(sid)
    if value is None:
        raise ValueError("Not the SID of a person.")
    _write_atomic(Path(folder) / INSTALLER_SID_FILE, value.encode("ascii"))


def read_installer_sid(folder: Path) -> str | None:
    """The recorded SID, or None when there is none or it is not valid."""
    try:
        with (Path(folder) / INSTALLER_SID_FILE).open("rb") as fh:
            raw = fh.read(MAX_REQUEST + 1)
    except OSError:
        return None
    try:
        return valid_sid(raw.decode("ascii"))
    except UnicodeDecodeError:
        return None


# --- The server thread of the service --------------------------------------------

Stopped = Callable[[], bool]
Serve = Callable[[KeyIssuer, int, str | None, Stopped], None]


class SetupPipe:
    """The pipe server of the service. ``start`` runs it on a daemon thread.
    A failure goes to the log and ends the thread only. The HTTP server goes
    on, and the tray then falls back to the consent prompt."""

    def __init__(
        self,
        port: int,
        installer_sid: str | None,
        issuer: KeyIssuer | None = None,
        serve: Serve | None = None,
    ) -> None:
        self.port = port
        self.installer_sid = valid_sid(installer_sid) if installer_sid else None
        self.issuer = issuer or KeyIssuer()
        self._serve = serve
        self.error: BaseException | None = None
        self.thread: threading.Thread | None = None

    def _run(self, stopped: Stopped) -> None:
        serve = self._serve or serve_pipe
        try:
            serve(self.issuer, self.port, self.installer_sid, stopped)
        except Exception as exc:
            self.error = exc
            log.error(
                "The setup pipe stopped (%s: %s). The tray asks for consent instead.",
                type(exc).__name__,
                exc,
            )
        finally:
            self.issuer.revoke()

    def start(self, stopped: Stopped) -> threading.Thread | None:
        try:
            thread = threading.Thread(
                target=self._run, args=(stopped,), name="tally-bridge-setup-pipe", daemon=True
            )
            thread.start()
        except Exception as exc:
            log.error("The setup pipe did not start (%s).", type(exc).__name__)
            return None
        self.thread = thread
        return thread


#: Seconds between two tries to make the pipe, while another process holds the
#: name. The log line comes once a minute at most.
RETRY_S = 5.0
RETRY_LOG_S = 60.0


class _OncePerMinute:
    """True at most once in each ``RETRY_LOG_S`` seconds. One helper for
    each log line that a fault can repeat."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._at: float | None = None

    def due(self) -> bool:
        now = self._clock()
        if self._at is not None and now - self._at < RETRY_LOG_S:
            return False
        self._at = now
        return True


def _pause(seconds: float, stopped: Stopped) -> None:
    """Wait *seconds*, and end early when the service stops."""
    end = time.monotonic() + seconds
    while not stopped():
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.5, left))


def open_with_retry[T](
    make: Callable[[], T],
    stopped: Stopped,
    pause: Callable[[float, Stopped], None] = _pause,
    clock: Callable[[], float] = time.monotonic,
) -> T | None:
    """CONN-7h: make the pipe, and try again every ``RETRY_S`` seconds until
    the service stops. Another process can hold the name for a time. Without
    the retry, the pipe would stay off until the next service start. The log
    names the class of the error, once a minute at most. Returns None when
    the service stops first."""
    once = _OncePerMinute(clock)
    while not stopped():
        try:
            return make()
        except Exception as exc:
            if once.due():
                log.warning(
                    "The setup pipe cannot open (%s). It tries again every %d s.",
                    type(exc).__name__,
                    int(RETRY_S),
                )
        pause(RETRY_S, stopped)
    return None


def serve_clients(
    connect: Callable[[], bool],
    serve_client: Callable[[], None],
    disconnect: Callable[[], None],
    stopped: Stopped,
    issuer: KeyIssuer,
    pause: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """CONN-7h: the loop of the pipe server, one client at a time. One bad
    client never ends the server: its error goes to the log by class only,
    once a minute at most, the key that it got (if any) is revoked, and its
    end of the pipe closes.
    ``_ImpersonationStuck`` ends the loop, because a thread that may still
    act as a client must not serve again (fail closed)."""
    once = _OncePerMinute(clock)
    while not stopped():
        before = issuer.minted
        try:
            if not connect():
                break
            serve_client()
        except _ImpersonationStuck:
            raise
        except Exception as exc:
            if once.due():
                log.warning("A setup pipe client failed (%s).", type(exc).__name__)
            if issuer.minted != before:
                issuer.revoke()
            # The pause stops a fault that repeats from using all of a CPU.
            pause(0.1)
        finally:
            with contextlib.suppress(Exception):
                disconnect()


# --- Windows only ------------------------------------------------------------------

PIPE_ACCESS_DUPLEX = 0x00000003
FILE_FLAG_OVERLAPPED = 0x40000000
FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00080000
PIPE_TYPE_BYTE = 0x00000000
PIPE_READMODE_BYTE = 0x00000000
PIPE_WAIT = 0x00000000
PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
#: The client asks for read and FILE_WRITE_DATA only: inside CLIENT_RIGHTS.
CLIENT_ACCESS = 0x80000000 | 0x00000002  # GENERIC_READ | FILE_WRITE_DATA
#: The client lets the server identify it, never act as it.
SECURITY_SQOS_PRESENT = 0x00100000
SECURITY_IDENTIFICATION = 0x00010000


class _ImpersonationStuck(RuntimeError):
    """``RevertToSelf`` failed. The server thread must end at once."""


def _wait_io(handle, overlapped, timeout_s: float) -> int:  # pragma: no cover - Windows
    import pywintypes
    import win32event
    import win32file

    if win32event.WaitForSingleObject(overlapped.hEvent, int(timeout_s * 1000)) != 0:
        win32file.CancelIo(handle)
        with contextlib.suppress(pywintypes.error):
            win32file.GetOverlappedResult(handle, overlapped, True)
        raise TimeoutError("The pipe did not answer in time.")
    return int(win32file.GetOverlappedResult(handle, overlapped, False))


def _read(handle, event, size: int, timeout_s: float) -> bytes:  # pragma: no cover - Windows
    import pywintypes
    import win32event
    import win32file

    win32event.ResetEvent(event)
    overlapped = pywintypes.OVERLAPPED()
    overlapped.hEvent = event
    buf = win32file.AllocateReadBuffer(size)
    win32file.ReadFile(handle, buf, overlapped)
    return bytes(buf[: _wait_io(handle, overlapped, timeout_s)])


def _write(handle, event, data: bytes, timeout_s: float) -> None:  # pragma: no cover - Windows
    import pywintypes
    import win32event
    import win32file

    win32event.ResetEvent(event)
    overlapped = pywintypes.OVERLAPPED()
    overlapped.hEvent = event
    win32file.WriteFile(handle, data, overlapped)
    if _wait_io(handle, overlapped, timeout_s) != len(data):
        raise OSError("The pipe took part of the answer only.")


def _client_identity(handle) -> tuple[str, bool]:  # pragma: no cover - Windows
    """The SID of the client, and True when it is an administrator with the
    group enabled. It reads the token of the client, then reverts."""
    import pywintypes
    import win32api
    import win32security

    # pywin32 puts ImpersonateNamedPipeClient in win32security, not win32pipe.
    win32security.ImpersonateNamedPipeClient(handle)
    try:
        token = win32security.OpenThreadToken(
            win32api.GetCurrentThread(), win32security.TOKEN_QUERY, True
        )
        try:
            user = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
            admins = win32security.CreateWellKnownSid(
                win32security.WinBuiltinAdministratorsSid, None
            )
            is_admin = bool(win32security.CheckTokenMembership(token, admins))
            return str(win32security.ConvertSidToStringSid(user)), is_admin
        finally:
            token.Close()
    finally:
        try:
            win32security.RevertToSelf()
        except pywintypes.error as exc:
            raise _ImpersonationStuck("RevertToSelf failed.") from exc


def _connect(handle, event, stopped: Stopped) -> bool:  # pragma: no cover - Windows
    """Wait for one client. False when the service stops first."""
    import pywintypes
    import win32event
    import win32file
    import win32pipe
    import winerror

    win32event.ResetEvent(event)
    overlapped = pywintypes.OVERLAPPED()
    overlapped.hEvent = event
    if win32pipe.ConnectNamedPipe(handle, overlapped) == winerror.ERROR_PIPE_CONNECTED:
        return True
    while True:
        if win32event.WaitForSingleObject(event, 500) == 0:
            win32file.GetOverlappedResult(handle, overlapped, False)
            return True
        if stopped():
            win32file.CancelIo(handle)
            with contextlib.suppress(pywintypes.error):
                win32file.GetOverlappedResult(handle, overlapped, True)
            return False


def _serve_one(
    handle, event, issuer: KeyIssuer, port: int, installer_sid: str | None
) -> None:  # pragma: no cover - Windows
    import pywintypes

    request = _read(handle, event, MAX_REQUEST + 1, IO_TIMEOUT_S)
    sid, is_admin = _client_identity(handle)
    reply = answer(request, client_allowed(sid, is_admin, installer_sid), issuer, port)
    if not reply:
        log.warning("The setup pipe refused a client (%s).", sid)
        return
    _write(handle, event, reply, IO_TIMEOUT_S)
    log.info("The setup pipe gave a new setup key to %s.", sid)
    # Wait until the client reads the answer and closes its end. A disconnect
    # before that drops the unread answer.
    with contextlib.suppress(pywintypes.error, TimeoutError):
        _read(handle, event, 1, IO_TIMEOUT_S)


def serve_pipe(
    issuer: KeyIssuer,
    port: int,
    installer_sid: str | None,
    stopped: Stopped,
    path: str = PIPE_PATH,
    owner: str = OWNER,
) -> None:  # pragma: no cover - Windows
    """The pipe server. One instance, made once and used again for each
    client, so no gap lets another process take the name. *path* and *owner*
    are for a test only. When the name is taken, it tries again
    (``open_with_retry``)."""
    import win32event
    import win32pipe
    import win32security

    attrs = win32security.SECURITY_ATTRIBUTES()
    attrs.SECURITY_DESCRIPTOR = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        pipe_sddl(installer_sid, owner), win32security.SDDL_REVISION_1
    )
    attrs.bInheritHandle = False
    handle = open_with_retry(
        lambda: win32pipe.CreateNamedPipe(
            path,
            PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED | FILE_FLAG_FIRST_PIPE_INSTANCE,
            PIPE_TYPE_BYTE | PIPE_READMODE_BYTE | PIPE_WAIT | PIPE_REJECT_REMOTE_CLIENTS,
            1,
            MAX_ANSWER,
            MAX_REQUEST + 1,
            0,
            attrs,
        ),
        stopped,
    )
    if handle is None:
        return
    event = win32event.CreateEvent(None, True, False, None)
    log.info(
        "The setup pipe is open for the administrators%s.",
        " and the person who installed the program" if installer_sid else "",
    )
    try:
        serve_clients(
            lambda: _connect(handle, event, stopped),
            lambda: _serve_one(handle, event, issuer, port, installer_sid),
            lambda: win32pipe.DisconnectNamedPipe(handle),
            stopped,
            issuer,
        )
    finally:
        handle.Close()
        event.Close()


def service_pid(name: str = SERVICE_NAME) -> int:  # pragma: no cover - Windows
    """The process id of the running service, or 0 when it is not installed
    or not running. *name* is for a test only."""
    import pywintypes
    import win32service

    try:
        scm = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_CONNECT)
    except pywintypes.error:
        return 0
    try:
        svc = win32service.OpenService(scm, name, win32service.SERVICE_QUERY_STATUS)
    except pywintypes.error:
        win32service.CloseServiceHandle(scm)
        return 0
    try:
        return int(win32service.QueryServiceStatusEx(svc).get("ProcessId", 0))
    except pywintypes.error:
        return 0
    finally:
        win32service.CloseServiceHandle(svc)
        win32service.CloseServiceHandle(scm)


def _server_pid(handle) -> int:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    kernel.GetNamedPipeServerProcessId.restype = wintypes.BOOL
    pid = wintypes.ULONG()
    if not kernel.GetNamedPipeServerProcessId(int(handle), ctypes.byref(pid)):
        raise ctypes.WinError(ctypes.get_last_error())
    return int(pid.value)


def exchange(
    path: str, request: bytes, timeout_s: float, server_pid: Callable[[], int] | None = None
) -> bytes:  # pragma: no cover - Windows
    """The client end: send *request*, return the answer. It refuses a pipe
    that the service does not serve, so a process that took the name first
    gets no request and gives no address. *server_pid* is the expected server
    (the service by default)."""
    import pywintypes
    import win32event
    import win32file
    import win32pipe
    import winerror

    def open_pipe():
        return win32file.CreateFile(
            path,
            CLIENT_ACCESS,
            0,
            None,
            win32file.OPEN_EXISTING,
            FILE_FLAG_OVERLAPPED | SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION,
            None,
        )

    try:
        handle = open_pipe()
    except pywintypes.error as exc:
        # One instance: it is busy between two clients. Wait once, then try again.
        if exc.winerror != winerror.ERROR_PIPE_BUSY:
            raise
        win32pipe.WaitNamedPipe(path, int(timeout_s * 1000))
        handle = open_pipe()
    event = win32event.CreateEvent(None, True, False, None)
    try:
        expected = (server_pid or service_pid)()
        if not expected or _server_pid(handle) != expected:
            raise PermissionError("The setup pipe is not served by the service.")
        _write(handle, event, request, timeout_s)
        return _read(handle, event, MAX_ANSWER + 1, timeout_s)
    finally:
        handle.Close()
        event.Close()


def session_user_sid() -> str | None:  # pragma: no cover - Windows
    """The SID of the person signed in to the session of this process, or
    None when nobody is signed in (a silent install as SYSTEM has no person).
    The installer runs elevated, maybe as another account, and its session
    stays the session of the person who started it. A failed lookup raises:
    it is not the same as "nobody"."""
    import win32security
    import win32ts

    def info(kind: int) -> str:
        return str(
            win32ts.WTSQuerySessionInformation(
                win32ts.WTS_CURRENT_SERVER_HANDLE, win32ts.WTS_CURRENT_SESSION, kind
            )
            or ""
        )

    user = info(win32ts.WTSUserName)
    if not user:
        return None
    domain = info(win32ts.WTSDomainName)
    sid, _domain, kind = win32security.LookupAccountName(
        None, f"{domain}\\{user}" if domain else user
    )
    if kind != win32security.SidTypeUser:
        raise LookupError("The account of this session is not a user account.")
    value = valid_sid(win32security.ConvertSidToStringSid(sid))
    if value is None:
        raise LookupError("The SID of this session is not the SID of a person.")
    return value
