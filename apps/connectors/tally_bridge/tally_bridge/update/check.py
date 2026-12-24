"""The once-a-day update check (LNK-5, integrations_console.md §3.8.13).

``UpdateChecker.run_once`` is the whole check. The clock, the HTTP client, the
saved state and the install step are seams, so the tests need no network, no
clock and no Windows. The caller (the service, later) calls ``run_once`` on its
own timer, and the check itself runs at most once in 24 hours.

The program calls one host, the one of its LINK_URL setting. It follows no
redirect. It downloads the installer only after the manifest passes, and it
hands the file to the install step only after the sha256 and the size match.
The real install step is a Windows job (LNK-5, later). Until then the seam is
``None`` or ``NoInstall``, and an update is checked and never installed.

No log line holds a signature, a key or a body.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import math
import os
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from tally_bridge.update import verify

log = logging.getLogger("tally_bridge.update")

#: The three fixed paths of the one trusted host. The agent edge serves the same three.
MANIFEST_PATH = "/connectors/download/manifest"
SIGNATURE_PATH = "/connectors/download/manifest.sig"
INSTALLER_PATH = "/connectors/download/installer"

CHECK_EVERY_S = 24 * 60 * 60
HTTP_TIMEOUT_S = 30.0
_CHUNK = 1024 * 1024


class FetchError(Exception):
    """The host did not answer with a whole file. The text holds no body."""


class InstallOff(Exception):
    """The install step is off."""


class Fetcher(Protocol):
    def get(self, path: str, max_bytes: int) -> bytes: ...
    def download(self, path: str, dest: Path, max_bytes: int) -> None: ...


class Installer(Protocol):
    def install(self, installer: Path, version: str) -> None:
        """Take over the verified file. It owns the file from now on."""


class NoInstall:
    """The stub of the install step. The Windows job replaces it."""

    def install(self, installer: Path, version: str) -> None:
        raise InstallOff("The install step is off.")


@dataclass
class UpdateState:
    #: The clock value of the last check, in seconds.
    last_check: float = 0.0
    #: The highest version that this program saw in a verified manifest.
    floor: str = ""


class StateStore(Protocol):
    state: UpdateState

    def save(self) -> None: ...


class MemoryState:
    def __init__(self, state: UpdateState | None = None) -> None:
        self.state = state or UpdateState()

    def save(self) -> None:
        return None


class FileState:
    """The state in one small JSON file. It holds no secret."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.state = self._load()

    def _load(self) -> UpdateState:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            last = float(data.get("last_check", 0.0))
            floor = str(data.get("floor", ""))
        except (OSError, ValueError, AttributeError, TypeError):
            return UpdateState()
        last = last if math.isfinite(last) else 0.0
        floor = floor if floor and verify._VERSION.fullmatch(floor) else ""
        return UpdateState(last, floor)

    def save(self) -> None:
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(asdict(self.state)), encoding="utf-8")
        os.replace(tmp, self.path)


@dataclass(frozen=True)
class CheckResult:
    #: ``disabled``, ``not_due``, ``unreachable``, ``rejected``, ``up_to_date``,
    #: ``verified_not_installed`` or ``handed_over``.
    status: str
    version: str = ""
    reason: str = ""


class HttpFetcher:
    """One host, GET only, no redirect, a size cap on each file."""

    def __init__(self, base_url: str, transport: httpx.BaseTransport | None = None) -> None:
        parts = urlsplit(base_url)
        loopback = parts.hostname in ("localhost",) or _is_loopback_ip(parts.hostname)
        if not parts.hostname or not (parts.scheme == "https" or (parts.scheme == "http" and loopback)):
            raise FetchError("The update host must be https.")
        self._base = base_url.rstrip("/")
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self._base, transport=self._transport, timeout=HTTP_TIMEOUT_S,
            follow_redirects=False, headers={"user-agent": "tally-bridge"})

    def get(self, path: str, max_bytes: int) -> bytes:
        out = bytearray()
        try:
            with self._client() as client, client.stream("GET", path) as answer:
                _need_ok(answer)
                for chunk in answer.iter_bytes(_CHUNK):
                    out += chunk
                    if len(out) > max_bytes:
                        raise FetchError("The file is larger than its limit.")
        except httpx.HTTPError:
            raise FetchError("The host did not answer.") from None
        return bytes(out)

    def download(self, path: str, dest: Path, max_bytes: int) -> None:
        total = 0
        try:
            with self._client() as client, client.stream("GET", path) as answer, dest.open("wb") as out:
                _need_ok(answer)
                for chunk in answer.iter_bytes(_CHUNK):
                    total += len(chunk)
                    if total > max_bytes:
                        raise FetchError("The file is larger than its limit.")
                    out.write(chunk)
        except httpx.HTTPError:
            raise FetchError("The host did not answer.") from None


def _need_ok(answer: httpx.Response) -> None:
    if answer.status_code != 200:
        raise FetchError(f"The host answered HTTP {answer.status_code}.")


def _is_loopback_ip(host: str | None) -> bool:
    try:
        return bool(host) and ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


class UpdateChecker:
    def __init__(
        self,
        *,
        public_key_hex: str,
        current_version: str,
        fetcher: Fetcher,
        state: StateStore,
        clock: Callable[[], float],
        installer: Installer | None = None,
        temp_dir: Path | None = None,
    ) -> None:
        self.public_key_hex = public_key_hex
        self.current_version = current_version
        self.fetcher = fetcher
        self.state = state
        self.clock = clock
        self.installer = installer
        self.temp_dir = temp_dir

    def run_once(self) -> CheckResult:
        try:
            key = verify.public_key_from_hex(self.public_key_hex)
        except verify.UpdateRejected:
            log.error("update.disabled: the pinned public key is not a valid key")
            return CheckResult("disabled", reason="bad_key")
        if key is None:
            log.info("update.disabled: no public key is pinned in this build, so updates are off")
            return CheckResult("disabled")
        now = self.clock()
        last = self.state.state.last_check
        if last and 0 <= now - last < CHECK_EVERY_S:
            return CheckResult("not_due")
        self.state.state.last_check = now
        self.state.save()
        try:
            manifest = self.fetcher.get(MANIFEST_PATH, verify.MAX_MANIFEST_BYTES)
            signature = self.fetcher.get(SIGNATURE_PATH, verify.SIGNATURE_BYTES)
        except FetchError as exc:
            log.warning("update.unreachable: %s", exc)
            return CheckResult("unreachable")
        try:
            offer = verify.verify_manifest(
                manifest, signature, public_key=key,
                current=self.current_version, floor=self.state.state.floor or None)
        except verify.UpdateRejected as exc:
            log.warning("update.rejected: %s", exc.reason)
            return CheckResult("rejected", reason=exc.reason)
        if offer is None:
            return CheckResult("up_to_date", version=self.current_version)
        self.state.state.floor = offer.version
        self.state.save()
        return self._take(offer)

    def _take(self, offer: verify.Offer) -> CheckResult:
        fd, name = tempfile.mkstemp(prefix="update-", suffix=".part", dir=self.temp_dir)
        os.close(fd)
        path = Path(name)
        handed = False
        try:
            self.fetcher.download(INSTALLER_PATH, path, offer.size)
            verify.check_installer(path, offer)
            if self.installer is None:
                log.info("update.verified: version %s checked, the install step is off", offer.version)
                return CheckResult("verified_not_installed", version=offer.version)
            handed = True
            self.installer.install(path, offer.version)
            log.info("update.handed_over: version %s", offer.version)
            return CheckResult("handed_over", version=offer.version)
        except FetchError as exc:
            log.warning("update.unreachable: %s", exc)
            return CheckResult("unreachable")
        except verify.UpdateRejected as exc:
            log.warning("update.rejected: %s", exc.reason)
            return CheckResult("rejected", reason=exc.reason)
        except InstallOff:
            handed = False
            log.info("update.verified: version %s checked, the install step is off", offer.version)
            return CheckResult("verified_not_installed", version=offer.version)
        finally:
            if not handed:
                with contextlib.suppress(OSError):
                    path.unlink()
