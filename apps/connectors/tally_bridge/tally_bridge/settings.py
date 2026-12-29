"""The settings of the bridge, and the store that holds them.

The setup screen writes the settings (brief section 6.3). A customer never
edits a file. The secrets (the tokens) are not here: ``secret_store`` holds
them.

``SettingsStore`` is the seam. Rung 1 on Linux reads the environment
(``EnvSettingsStore``). Step 4 of the build order adds the Windows store
behind the same interface, and no tool changes.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path, PureWindowsPath
from typing import Protocol
from urllib.parse import urlsplit

from tally_bridge import brand
from tally_bridge.plugins import catalog

# Metorite stops waiting for one tool call at 30 seconds (brief section 3).
METORITE_CALL_LIMIT_S = 30.0


class SettingsError(ValueError):
    """A setting that the bridge refuses to start with."""


@dataclass(frozen=True)
class Settings:
    tally_url: str = "http://127.0.0.1:9000"
    bind_host: str = "127.0.0.1"
    bind_port: int = 8765
    # The public host name of the tunnel, such as office-pc.example.ts.net.
    # The MCP layer accepts a request whose Host header is this name or a
    # loopback name. Empty means loopback only.
    public_host: str = ""
    allowed_companies: tuple[str, ...] = field(default_factory=tuple)
    tally_timeout_s: float = 20.0
    call_deadline_s: float = 25.0
    max_range_days: int = 92
    max_rows: int = 200
    calls_per_minute: int = 60
    # TLY-4, the local copy. The owner's answer to LNK-Q9 (task 3769): every
    # 30 minutes while TallyPrime is open, and a maximum age of 7 days. An
    # empty COPY_DIR turns the copy off.
    copy_dir: str = ""
    copy_interval_min: int = 30
    copy_max_age_days: int = 7
    log_dir: str = ""
    # TLY-5 (integrations_console.md §3.8.13, "Keep Tally reachable"). Each one
    # is off until the customer turns it on. The Windows module applies them:
    # a Task Scheduler task that starts TallyPrime at sign-in, and a request
    # to Windows that the machine does not sleep while the bridge runs.
    start_tally_at_signin: bool = False
    tally_exe: str = ""
    keep_awake: bool = False
    # LCJ-2b. True once a person saved the two switches. The page draws both ON
    # until then, and draws the saved values after. Only the machine route sets it.
    machine_chosen: bool = False
    # TLY-2, link mode (integrations_console.md §3.8). The address of
    # Metorite, such as https://metorite.example. Empty turns link mode off.
    # It has no default, so the program holds no domain of ours (test 17).
    link_url: str = ""
    # AROH-3d (task 4272): the brand of the words of the bridge, "metorite"
    # or "aroh". Empty falls back to the BRAND env and then to the default of
    # the build. ``tally_bridge.brand`` reads it, and an unknown value is
    # Metorite.
    brand: str = ""
    # BC-OP-2 (integrations_console.md §3.8.15). The connector kind, and the
    # settings of the Business Central reader. ``bc_enabled`` is off, so
    # ``validate`` refuses the BC kind (§3.8.15.7). The BC credential is not
    # here: ``bc/credentials.py`` holds it.
    # CONN-2: the default comes from this system, not from a constant:
    # "tally" on Windows and on a dev box, so an old settings file with no
    # KIND stays Tally, and "" (UNSET, not chosen yet) on macOS.
    kind: str = field(default_factory=lambda: catalog.default_kind(catalog.this_system()))
    bc_enabled: bool = False
    bc_url: str = ""
    bc_instance: str = ""
    bc_auth: str = "basic"
    bc_tls: str = "verify"
    bc_cert_sha256: str = ""
    # ``api`` or ``odata``. The first connect sets it. Empty until then.
    bc_mode: str = ""

    def validate(self) -> Settings:
        """Refuse a setting that breaks a rule of the brief. Returns self."""
        if not _is_loopback(self.bind_host):
            # Security rule 1: only the tunnel reaches the bridge.
            raise SettingsError(f"BIND_HOST must be a loopback address, not {self.bind_host!r}.")
        parts = urlsplit(self.tally_url)
        if parts.scheme != "http" or not parts.hostname or not _is_loopback(parts.hostname):
            # Brief section 5.2: the bridge talks to TallyPrime on this machine only.
            raise SettingsError("TALLY_URL must be http:// on a loopback address.")
        if not 0 < self.bind_port < 65536:
            raise SettingsError("BIND_PORT must be between 1 and 65535.")
        if not 0 < self.call_deadline_s < METORITE_CALL_LIMIT_S:
            raise SettingsError("CALL_DEADLINE_S must be above 0 and below 30.")
        if not 0 < self.tally_timeout_s <= self.call_deadline_s:
            raise SettingsError("TALLY_TIMEOUT_S must be above 0 and not above CALL_DEADLINE_S.")
        if self.start_tally_at_signin and not self.tally_exe:
            raise SettingsError("START_TALLY_AT_SIGNIN needs TALLY_EXE, the path of TallyPrime.")
        if self.tally_exe:
            _check_tally_exe(self.tally_exe)
        if not 5 <= self.copy_interval_min <= 1440:
            raise SettingsError("COPY_INTERVAL_MIN must be between 5 and 1440.")
        if not 1 <= self.copy_max_age_days <= 90:
            raise SettingsError("COPY_MAX_AGE_DAYS must be between 1 and 90.")
        if not 1 <= self.calls_per_minute <= 600:
            raise SettingsError("CALLS_PER_MINUTE must be between 1 and 600.")
        if self.link_url:
            link = urlsplit(self.link_url)
            dev = link.scheme == "http" and link.hostname and _is_loopback(link.hostname)
            if not (link.scheme == "https" or dev) or not link.hostname:
                raise SettingsError("LINK_URL must be https:// (http:// only on a loopback test).")
            if link.path not in ("", "/") or link.query or link.fragment or "@" in link.netloc:
                raise SettingsError(
                    "LINK_URL is a scheme and a host only, such as https://x.example."
                )
        if self.public_host and ("/" in self.public_host or ":" in self.public_host):
            raise SettingsError("PUBLIC_HOST is a host name only, with no scheme, path or port.")
        _check_bc(self)
        _check_offered(self)
        return self


#: ``catalog.UNSET`` ("") is "not chosen yet" (CONN-2). Each system accepts it.
KINDS = (catalog.UNSET, "tally", "business-central")
_BC_INSTANCE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def normal_pin(text: str) -> str:
    """A SHA-256 fingerprint as 64 lower-case hex characters, with no colons.

    The one home of the pin form. ``bc/reader/tls.py`` imports it from here,
    so the settings import nothing of the reader. Raises ValueError."""
    pin = text.replace(":", "").strip().lower()
    if not _SHA256_HEX.match(pin):
        raise ValueError("A pin is the SHA-256 of the certificate: 64 hex characters.")
    return pin


def _check_bc(s: Settings) -> None:
    """BC-OP-2: the kind, and the settings of the BC reader (§3.8.15.2,
    §3.8.15.3 and §3.8.15.7). The loopback check of TALLY_URL stays for Tally."""
    if s.kind not in KINDS:
        raise SettingsError("KIND must be tally or business-central.")
    if s.kind == "business-central" and not s.bc_enabled:
        # §3.8.15.7: the program gate against a wrong click.
        raise SettingsError("KIND business-central needs BC_ENABLED. It is off in this release.")
    if s.kind == "business-central" and not (s.bc_url and s.bc_instance):
        raise SettingsError("KIND business-central needs BC_URL and BC_INSTANCE.")
    if s.bc_auth not in ("basic", "windows"):
        raise SettingsError("BC_AUTH must be basic or windows.")
    if s.bc_tls not in ("verify", "pin", "plain"):
        raise SettingsError("BC_TLS must be verify, pin or plain.")
    if s.bc_cert_sha256 and not _SHA256_HEX.match(s.bc_cert_sha256):
        # The loaders store the normal form (``normal_pin``). validate only checks.
        raise SettingsError("BC_CERT_SHA256 must be 64 lower-case hex characters, with no colons.")
    if s.bc_tls == "pin" and not s.bc_cert_sha256:
        raise SettingsError("BC_TLS pin needs BC_CERT_SHA256: 64 lower-case hex characters.")
    if s.bc_mode not in ("", "api", "odata"):
        raise SettingsError("BC_MODE must be api or odata.")
    if s.bc_instance and not _BC_INSTANCE.match(s.bc_instance):
        raise SettingsError("BC_INSTANCE must be 1 to 64 letters, digits, - or _, such as BC230.")
    if s.bc_url:
        _check_bc_url(s.bc_url, s.bc_tls)


def _check_offered(s: Settings) -> None:
    """CONN-2 (§3.8.16.2, CONN-D4 and CONN-D5): the kind must be one that this
    system offers, and macOS has no Windows sign-in. On a dev box or a CI
    runner (``catalog.DEV``), each kind of ``KINDS`` stays valid, because DEV
    offers every kind, so the tests run on Linux."""
    system = catalog.this_system()
    unset = s.kind == catalog.UNSET  # "not chosen yet" is valid on each system
    if system != catalog.DEV and not unset and s.kind not in catalog.offered(system):
        raise SettingsError(f"KIND {s.kind} is not offered on this computer.")
    if system == catalog.MACOS and s.bc_auth == "windows":
        raise SettingsError("BC_AUTH windows works on Windows only. Use basic on macOS.")


def _check_bc_url(url: str, tls: str) -> None:
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - a bad port raises here
    except ValueError as exc:
        raise SettingsError("BC_URL has a bad port.") from exc
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or "@" in parts.netloc
    ):
        raise SettingsError(
            "BC_URL is a scheme, a host and a port only, such as https://bc01.office.lan:7048."
        )
    if parts.scheme == "http":
        if tls != "plain":
            raise SettingsError("BC_URL http:// needs BC_TLS plain. Else use https://.")
        if not _is_local_address(parts.hostname):
            raise SettingsError(
                "BC_URL http:// goes only to a loopback or private address. Use https://."
            )
    elif tls == "plain":
        raise SettingsError("BC_TLS plain needs an http:// BC_URL.")


#: The only nets that plain HTTP may reach. ``is_private`` is not used: on
#: Python 3.12 it is true for 6to4 (2002::/16) and NAT64 (64:ff9b:1::/48),
#: which route to public addresses.
_LOCAL_NETS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)


def _is_local_address(host: str) -> bool:
    """A loopback or private IP address. A host name is not an address."""
    if host == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]").split("%")[0])
    except ValueError:
        return False
    return any(ip.version == net.version and ip in net for net in _LOCAL_NETS)


def _check_tally_exe(path: str) -> None:
    """TLY-2d: the setup page can set this path, and the sign-in task runs it
    for each person who signs in. So it is TallyPrime only: a full path on a
    drive letter (no network share), to a file named tally.exe."""
    if not path.lower().endswith(".exe") or '"' in path:
        raise SettingsError("TALLY_EXE must be the path of a program (.exe), with no quotes.")
    exe = PureWindowsPath(path)
    drive = exe.drive
    on_a_letter = len(drive) == 2 and drive[0].isalpha() and drive[1] == ":"
    if not on_a_letter or not exe.is_absolute() or exe.name.lower() != "tally.exe":
        raise SettingsError(
            "TALLY_EXE must be the full path of TallyPrime on a drive, such as "
            "C:\\Program Files\\TallyPrime\\tally.exe."
        )


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


# The names of brief section 6.3, without the token hashes.
_NAMES: dict[str, tuple[str, type]] = {
    "TALLY_URL": ("tally_url", str),
    "BIND_HOST": ("bind_host", str),
    "BIND_PORT": ("bind_port", int),
    "PUBLIC_HOST": ("public_host", str),
    "ALLOWED_COMPANIES": ("allowed_companies", tuple),
    "TALLY_TIMEOUT_S": ("tally_timeout_s", float),
    "CALL_DEADLINE_S": ("call_deadline_s", float),
    "MAX_RANGE_DAYS": ("max_range_days", int),
    "MAX_ROWS": ("max_rows", int),
    "CALLS_PER_MINUTE": ("calls_per_minute", int),
    "COPY_DIR": ("copy_dir", str),
    "COPY_INTERVAL_MIN": ("copy_interval_min", int),
    "COPY_MAX_AGE_DAYS": ("copy_max_age_days", int),
    "START_TALLY_AT_SIGNIN": ("start_tally_at_signin", bool),
    "TALLY_EXE": ("tally_exe", str),
    "KEEP_AWAKE": ("keep_awake", bool),
    "MACHINE_CHOSEN": ("machine_chosen", bool),
    "LINK_URL": ("link_url", str),
    "LOG_DIR": ("log_dir", str),
    "BRAND": ("brand", str),
    # BC-OP-2 (§3.8.15). The env name of bc_enabled is TALLY_BRIDGE_BC_ENABLED.
    "KIND": ("kind", str),
    "BC_ENABLED": ("bc_enabled", bool),
    "BC_URL": ("bc_url", str),
    "BC_INSTANCE": ("bc_instance", str),
    "BC_AUTH": ("bc_auth", str),
    "BC_TLS": ("bc_tls", str),
    "BC_CERT_SHA256": ("bc_cert_sha256", str),
    "BC_MODE": ("bc_mode", str),
}


def settings_from_mapping(values: Mapping[str, str]) -> Settings:
    """Build the settings from the names of brief section 6.3.

    ``ALLOWED_COMPANIES`` is a list split by ``|``, because a Tally company
    name can hold a comma. A name that is missing keeps its default.
    """
    kwargs: dict[str, object] = {}
    for name, (attr, kind) in _NAMES.items():
        raw = values.get(name)
        if raw is None or raw == "":
            continue
        try:
            if kind is tuple:
                kwargs[attr] = tuple(p.strip() for p in raw.split("|") if p.strip())
            elif kind is bool:
                kwargs[attr] = _on_off(raw)
            elif attr == "bc_cert_sha256":
                # BC-OP-2: AB:CD:.. or upper case is stored as 64 lower-case hex.
                kwargs[attr] = normal_pin(raw)
            else:
                kwargs[attr] = kind(raw)
        except ValueError as exc:
            raise SettingsError(f"{name} has a bad value.") from exc
    return Settings(**kwargs).validate()  # type: ignore[arg-type]


def settings_to_mapping(settings: Settings) -> dict[str, str]:
    """The names of brief section 6.3, as text. The reverse of settings_from_mapping."""
    out: dict[str, str] = {}
    for name, (attr, kind) in _NAMES.items():
        value = getattr(settings, attr)
        if kind is tuple:
            out[name] = "|".join(value)
        elif kind is bool:
            out[name] = "true" if value else "false"
        else:
            out[name] = str(value)
    return out


def _on_off(raw: str) -> bool:
    """``true``/``false``, ``1``/``0``, ``yes``/``no`` or ``on``/``off``.
    Anything else is refused, never read as true."""
    text = raw.strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    raise ValueError(raw)


#: CONN-7c (task 5689). ``installer/build.ps1 -LinkUrl`` packs the LINK_URL
#: default of an installer build into this file, next to this module. The
#: repo never holds it (.gitignore), so the program names no domain of ours.
LINK_DEFAULT_FILE = "link_url_default.txt"


def build_link_url() -> str:
    """The LINK_URL default of this build, or "" when the build packed none."""
    try:
        packed = resources.files("tally_bridge").joinpath(LINK_DEFAULT_FILE)
        text = packed.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    return text.strip()


def link_host(url: str) -> str:
    """The host of *url* and nothing else: no scheme, userinfo, port, path or
    query. "" when there is none. Each screen that names the server uses it.
    The dot at the end of a full name goes: it names the same host."""
    try:
        return (urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return ""


def is_other_link_host(url: str) -> bool:
    """True when the host of *url* is not the host of the shown brand, so the
    person must check it before they give a code to anybody. It only warns.
    It never blocks, because a test box uses another host.

    The program holds no domain of ours (brief test 17). So the host of a brand
    is a host that has the brand key as one of its labels. A build of that brand
    also packs its exact host (``build_link_url``), and then that host wins."""
    host = link_host(url)
    if not host:
        return False
    key = brand.brand_key()
    if key not in host.split("."):
        return True
    default = link_host(build_link_url())
    return bool(default) and brand.build_brand_key() == key and host != default


def _with_brand(settings: Settings) -> Settings:
    """*settings*, after the brand module keeps their ``BRAND`` value. An
    empty LINK_URL takes the default of the build (CONN-7c), so a fresh
    install pairs with no edit of the settings file. A LINK_URL of the
    settings always wins."""
    brand.use_setting(settings.brand)
    if not settings.link_url:
        default = build_link_url()
        if default:
            settings = replace(settings, link_url=default).validate()
    return settings


class SettingsStore(Protocol):
    def load(self) -> Settings: ...

    def save(self, settings: Settings) -> None:
        """Write the settings. The setup screen calls it. A read-only store raises."""
        ...


class EnvSettingsStore:
    """Reads ``TALLY_BRIDGE_<NAME>`` from the environment. For a dev box."""

    PREFIX = "TALLY_BRIDGE_"

    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self._env = os.environ if env is None else env

    def load(self) -> Settings:
        values = {
            name: self._env[self.PREFIX + name]
            for name in _NAMES
            if self.PREFIX + name in self._env
        }
        return _with_brand(settings_from_mapping(values))

    def save(self, settings: Settings) -> None:
        raise SettingsError("The environment store is read only. Pass --settings-file.")


class FileSettingsStore:
    """The settings in one JSON file, with the names of brief section 6.3.

    For a dev box, and the shape that step 4 keeps on Windows (under
    ProgramData). A save writes a new file and then replaces the old one, so a
    crash never leaves half a file. The file holds no secret.
    """

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = Path(path)

    def load(self) -> Settings:
        if not self._path.exists():
            return _with_brand(Settings().validate())
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise SettingsError(f"The settings file {self._path} is not readable.") from exc
        if not isinstance(data, dict):
            raise SettingsError(f"The settings file {self._path} is not a JSON object.")
        return _with_brand(settings_from_mapping({str(k): str(v) for k, v in data.items()}))

    def save(self, settings: Settings) -> None:
        settings.validate()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(self._path.suffix + ".tmp")
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(settings_to_mapping(settings), fh, indent=2, ensure_ascii=False)
        os.replace(tmp, self._path)


class LiveSettings:
    """The settings that the running bridge reads on each call.

    The tools and the setup screen share one LiveSettings. When the setup
    screen saves a new allow-list, ``replace`` swaps the settings, and the next
    tool call reads the new list with no restart. The bind address, the port,
    the public host and the call limit take effect at the next start.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = _with_brand(settings.validate())

    @property
    def current(self) -> Settings:
        return self._settings

    def replace(self, settings: Settings) -> None:
        self._settings = _with_brand(settings.validate())

    def __getattr__(self, name: str) -> object:
        return getattr(self._settings, name)
