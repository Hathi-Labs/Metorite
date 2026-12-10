"""Run the bridge.

    python -m tally_bridge new-token   # print a new read token and its hash, once
    python -m tally_bridge serve       # address mode on BIND_HOST:BIND_PORT
    python -m tally_bridge setup-link  # a new setup key, and the address that opens the page
    python -m tally_bridge record-requests <folder> --company "<name>" --ledger "<name>" \
        --year-from YYYY-MM-DD --as-of YYYY-MM-DD --month-from YYYY-MM-DD --month-to YYYY-MM-DD
    python -m tally_bridge delete-copy # delete every local copy (TLY-4)
    python -m tally_bridge apply-windows --windows      # TLY-5: sign-in task, firewall
    python -m tally_bridge uninstall-windows --windows  # TLY-5: undo every change
    python -m tally_bridge set-installer-sid --windows --from-session  # CONN-7h: the installer
    python -m tally_bridge apply-macos      # CONN-3a: the LaunchAgent, then the setup page
    python -m tally_bridge uninstall-macos  # CONN-3a: undo every change on macOS
    python -m tally_bridge pair --domain <domain>   # link mode (TLY-2): see linkcli.py
    python -m tally_bridge confirm-link --company "<name>"
    python -m tally_bridge unlink
    python -m tally_bridge diagnostics   # LCJ-7a: the block for a support call

On a dev box the settings and the hashes come from the environment
(``TALLY_BRIDGE_*``), or from two files: ``--settings-file`` (the settings,
which the setup page writes) and ``--dev-secret-file`` (the hashes, DEV ONLY).
The local copy (TLY-4) is on when COPY_DIR is set. On a dev box its key is in
``--dev-copy-key-file`` (DEV ONLY). Step 4 of the build order adds the Windows stores
(DPAPI) and the installer, which runs ``setup-link`` itself.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any

from tally_bridge import __version__
from tally_bridge.brand import product_name
from tally_bridge.calllog import open_call_log
from tally_bridge.localcopy import CopyStore, DevFileKeyProvider
from tally_bridge.secret_store import (
    DevFileSecretStore,
    EnvSecretStore,
    ReadOnlySecretStore,
    SecretStore,
    new_token,
    token_sha256,
)
from tally_bridge.settings import (
    EnvSettingsStore,
    FileSettingsStore,
    LiveSettings,
    Settings,
    SettingsError,
    SettingsStore,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tally_bridge")
    parser.add_argument(
        "command",
        choices=[
            "serve",
            "new-token",
            "version",
            "record-requests",
            "setup-link",
            "delete-copy",
            "apply-windows",
            "uninstall-windows",
            "apply-macos",
            "uninstall-macos",
            "pair",
            "confirm-link",
            "unlink",
            "tray",
            "set-installer-sid",
            "setup-pipe-check",
            "diagnostics",
        ],
    )
    parser.add_argument("folder", nargs="?", help="record-requests: where to write the requests")
    parser.add_argument(
        "--company",
        help="record-requests: the exact Tally company name; confirm-link: the company"
        " name that the pairing showed",
    )
    parser.add_argument("--domain", help="pair: the company domain, such as example.com")
    parser.add_argument(
        "--dev-link-file", help="pair, serve: DEV ONLY, a file that holds the link credential"
    )
    parser.add_argument(
        "--dev-bc-file",
        help="BC-OP-2: DEV ONLY, a file that holds the Business Central user and key",
    )
    parser.add_argument("--ledger", help="record-requests: a busy ledger with a known Dr balance")
    for flag, what in (
        ("--year-from", "the first day of the books"),
        ("--as-of", "the as-of date"),
        ("--month-from", "the first day of a month with vouchers"),
        ("--month-to", "the last day of that month"),
    ):
        parser.add_argument(flag, help=f"record-requests: {what}, YYYY-MM-DD")
    parser.add_argument("--settings-file", help="serve, setup-link: the settings file (JSON)")
    parser.add_argument(
        "--dev-secret-file", help="serve, setup-link: DEV ONLY, a file that holds the hashes"
    )
    parser.add_argument(
        "--dev-copy-key-file", help="serve, delete-copy: DEV ONLY, the key of the local copy"
    )
    parser.add_argument(
        "--wait",
        action="store_true",
        help="setup-link: wait until the bridge answers (the installer)",
    )
    parser.add_argument(
        "--url-file",
        help="setup-link: write the address to this file and print nothing (the installer)",
    )
    parser.add_argument(
        "--from-session",
        action="store_true",
        help="set-installer-sid: record the person signed in to this session (the installer)",
    )
    parser.add_argument(
        "--sid", help="set-installer-sid: record this SID of a person (an administrator)"
    )
    parser.add_argument(
        "--open-url",
        help="tray: show this local setup address in the window at start (the installer)",
    )
    parser.add_argument(
        "--status-file",
        help="serve: write the tray status file here every few seconds (TLY-3). Off by default",
    )
    parser.add_argument(
        "--windows",
        action="store_true",
        help="The product stores of a customer's machine: the settings, the DPAPI hashes"
        " and the DPAPI copy key under %%ProgramData%%\\TallyBridge (TLY-5)",
    )
    parser.add_argument(
        "--macos",
        action="store_true",
        help="The product stores of a Mac: the settings, and the hashes and the copy key"
        " with their key in the login Keychain, under ~/Library/Application Support (CONN-3a)",
    )
    args = parser.parse_args(argv)

    if args.command == "record-requests":
        return _record(args)
    if args.command == "setup-link":
        return _setup_link(args)
    if args.command == "delete-copy":
        return _delete_copy(args)
    if args.command == "apply-windows":
        return _apply_windows(args)
    if args.command == "uninstall-windows":
        return _uninstall_windows(args)
    if args.command == "apply-macos":
        return _apply_macos(args)
    if args.command == "uninstall-macos":
        return _uninstall_macos(args)
    if args.command in ("pair", "confirm-link", "unlink"):
        return _link_command(args)
    if args.command == "tray":
        return _tray(args)
    small = {
        "set-installer-sid": lambda: _set_installer_sid(args),
        "setup-pipe-check": _setup_pipe_check,
        "diagnostics": lambda: _diagnostics(args),
    }
    if args.command in small:
        return small[args.command]()

    if args.command == "version":
        print(__version__)
        return 0
    if args.command == "new-token":
        token = new_token()
        print(f"Read token (shown once; give it to the {product_name()} admin):")
        print(token)
        print("Its SHA-256 (set TALLY_BRIDGE_READ_TOKEN_SHA256 to this):")
        print(token_sha256(token))
        return 0
    if getattr(args, "macos", False):
        return _serve_macos(args)
    return _serve(args)


def _serve_macos(args: argparse.Namespace) -> int:
    """CONN-3a: ``serve --macos``, which the LaunchAgent runs.

    ``KeepAlive`` restarts the program after an exit that is not 0. So it
    serves with no secret yet, like the Windows service, and a refused
    Keychain ends it with 0: ``launchd`` then does not loop, and does not
    ask for the Keychain again and again."""
    from tally_bridge.macos import macos_product_name
    from tally_bridge.protected import ProtectError

    try:
        return _serve(args, need_secret=False)
    except ProtectError:
        logging.getLogger("tally_bridge").error(
            "The Keychain refused the key. Open the %s Connector menu to try again.",
            macos_product_name(),
        )
        return 0


def _record(args: argparse.Namespace) -> int:
    from datetime import date
    from pathlib import Path

    from tally_bridge.reader.recording import Dates, write_requests

    need = (args.year_from, args.as_of, args.month_from, args.month_to)
    if not (args.folder and args.company and args.ledger and all(need)):
        print(
            "record-requests needs a folder, --company, --ledger, --year-from, --as-of,"
            " --month-from and --month-to.",
            file=sys.stderr,
        )
        return 2
    parsed = []
    for flag, text in zip(
        ("--year-from", "--as-of", "--month-from", "--month-to"), need, strict=True
    ):
        try:
            if len(text) != 10:
                raise ValueError(text)
            parsed.append(date.fromisoformat(text))
        except ValueError:
            print(
                f"record-requests: write {flag} as YYYY-MM-DD, for example 2026-04-01.",
                file=sys.stderr,
            )
            return 2
    try:
        dates = Dates(*parsed)
        written = write_requests(Path(args.folder), args.company, args.ledger, dates)
    except ValueError as exc:
        print(f"record-requests: {exc}", file=sys.stderr)
        return 2
    for path in written:
        print(path)
    return 0


def _stores(args: argparse.Namespace) -> tuple[SettingsStore, SecretStore]:
    if getattr(args, "macos", False):
        return _macos_stores()
    if getattr(args, "windows", False):
        from tally_bridge.windows import stores
        from tally_bridge.windows.dpapi import DpapiProtector

        folder = stores.data_dir()
        return (
            FileSettingsStore(folder / "settings.json"),
            stores.DpapiSecretStore(folder / stores.SECRETS_FILE, DpapiProtector()),
        )
    settings_file = args.settings_file
    secret_file = args.dev_secret_file
    settings: SettingsStore = (
        FileSettingsStore(settings_file) if settings_file else EnvSettingsStore()
    )
    secrets: SecretStore = DevFileSecretStore(secret_file) if secret_file else EnvSecretStore()
    return settings, secrets


def _macos_stores() -> tuple[SettingsStore, SecretStore]:
    """CONN-3a: the product stores of a Mac, in the data folder of the person."""
    from tally_bridge.macos import stores

    return FileSettingsStore(stores.data_dir() / "settings.json"), stores.secret_store()


def _copy_store(args: argparse.Namespace, settings: Settings) -> CopyStore | None:
    """The local copy, or None when COPY_DIR is empty. Step 4 adds the DPAPI
    key on Windows. Until then the copy needs the DEV ONLY key file."""
    if not settings.copy_dir:
        return None
    if getattr(args, "macos", False):
        from tally_bridge.macos import stores as macos_stores

        return CopyStore(settings.copy_dir, macos_stores.key_provider())
    if getattr(args, "windows", False):
        from tally_bridge.windows import stores
        from tally_bridge.windows.dpapi import DpapiProtector

        key = stores.DpapiKeyProvider(stores.data_dir() / stores.COPY_KEY_FILE, DpapiProtector())
        return CopyStore(settings.copy_dir, key)
    if not args.dev_copy_key_file:
        raise SettingsError("COPY_DIR is set. Pass --dev-copy-key-file (DEV ONLY) for its key.")
    return CopyStore(settings.copy_dir, DevFileKeyProvider(args.dev_copy_key_file))


def _delete_copy(args: argparse.Namespace) -> int:
    settings_store, _secrets = _stores(args)
    folder = settings_store.load().copy_dir
    if not folder:
        print("The local copy is off (COPY_DIR is empty). Nothing to delete.")
        return 0
    # Deleting needs no key: the files go, readable or not.
    gone = CopyStore(folder, DevFileKeyProvider(args.dev_copy_key_file or "")).delete_all()
    print(f"Deleted {gone} local copies.")
    return 0


def _apply_windows(args: argparse.Namespace, runner: Any = None, check_folder: Any = None) -> int:
    """Make the machine match the settings (TLY-5): the sign-in task of
    TallyPrime, and one firewall rule. The installer runs it, and so does a
    person after a change of the settings."""
    from tally_bridge.windows import system

    run = runner or system.run
    settings = _stores(args)[0].load()
    failed = 0
    refused = False
    from tally_bridge.windows.acl import UnsafeTallyFolder

    if settings.start_tally_at_signin or _had_startup(run):
        try:
            failed += (
                system.apply_startup(
                    settings.start_tally_at_signin, settings.tally_exe, run, check_folder
                )
                != 0
            )
        except UnsafeTallyFolder as exc:  # task 3974: the folder is not locked
            print(str(exc), file=sys.stderr)
            refused = True
    # Delete, then add: one rule, whatever ran before.
    run(system.firewall_off())
    failed += run(system.firewall_on()) != 0
    if refused:
        print("The firewall rule is applied. The sign-in task is off: see the message above.")
        return 1
    print("Applied." if not failed else f"{failed} change(s) failed. Run as an administrator.")
    return 0 if not failed else 1


def _machine_check(windows: bool, check_folder: Any = None) -> Any:
    """Task 3974: for the setup page, why the sign-in task is off, or None.
    Without ``--windows`` there is no task, so there is no check."""
    if not windows:
        return None

    def problem(settings: Settings) -> str | None:
        from tally_bridge.windows import acl

        try:
            (check_folder or acl.check)(settings.tally_exe)
        except acl.UnsafeTallyFolder as exc:
            return str(exc)
        return None

    return problem


def _signin_guard_at_start(
    settings: Settings, runner: Any = None, check_folder: Any = None
) -> str | None:
    """Task 3974: at each start of the service, check the TallyPrime folder
    again. When a user can now change the program (a support person loosened
    the folder after setup), remove the sign-in task. Returns the message."""
    if not settings.start_tally_at_signin:
        return None
    from tally_bridge.windows import acl, system

    try:
        (check_folder or acl.check)(settings.tally_exe)
    except acl.UnsafeTallyFolder as exc:
        (runner or system.run)(system.startup_off())
        logging.getLogger("tally_bridge").warning("%s", exc)
        return str(exc)
    return None


def _machine_applier(
    windows: bool, awake: Any, runner: Any = None, check_folder: Any = None
) -> Any:
    """The callback of the setup page (TLY-2d). It makes the machine match the
    two switches at once, and returns an error text, or None. Without
    ``--windows`` (a dev box) it only saves, so it returns None to the caller."""
    if not windows:
        return None

    def startup(new: Settings) -> str | None:
        """The schtasks part. It runs in a worker thread (two processes)."""
        from tally_bridge.windows import system
        from tally_bridge.windows.acl import UnsafeTallyFolder

        run = runner or system.run
        wanted = new.start_tally_at_signin or _had_startup(run)
        try:
            if wanted and (
                system.apply_startup(new.start_tally_at_signin, new.tally_exe, run, check_folder)
                != 0
            ):
                return "Windows did not take the sign-in task. Restart the bridge, then try again."
        except UnsafeTallyFolder as exc:  # task 3974: the folder is not locked
            return str(exc)
        return None

    async def apply(new: Settings) -> str | None:
        # Keep-awake stays on this thread: the request handlers run on the
        # thread of ``_awake_while``, which ``SetThreadExecutionState`` binds to.
        if new.keep_awake:
            awake.start()
        else:
            awake.stop()
        # schtasks blocks for up to a second, so it runs off the event loop.
        try:
            return await asyncio.to_thread(startup, new)
        except Exception as exc:
            logging.getLogger("tally_bridge").warning("the sign-in task failed (%s)", exc)
            return "The switches are saved, but the sign-in task did not change."

    return apply


def _had_startup(run: Any) -> bool:
    """True when the sign-in task may exist, so that turning the setting off
    removes it. ``schtasks /Query`` answers 0 for a task that exists."""
    from tally_bridge.windows import system

    return run(["schtasks", "/Query", "/TN", system.TASK_NAME]) == 0


def _link_command(args: argparse.Namespace) -> int:
    from tally_bridge import linkcli

    try:
        store = linkcli.link_store(args)
        if args.command == "confirm-link":
            return linkcli.do_confirm(args, store)
        settings = _stores(args)[0].load()
        if args.command == "pair":
            return linkcli.do_pair(args, settings, store)
        return linkcli.do_unlink(settings, store, delete_copy=_copy_deleter(args, settings))
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except PermissionError:
        # The data folder gives a user no right at all (TLY-2).
        print("Run this command as an administrator.", file=sys.stderr)
        return 2


def _uninstall_windows(args: argparse.Namespace, runner: Any = None) -> int:
    """Undo every change of the program (brief §6.7): the sign-in task, the
    firewall rule, the stored hashes, the copy key and the local copy."""
    from tally_bridge.windows import stores, system

    run = runner or system.run
    # The machine changes go first, so a damaged settings file cannot leave
    # the task or the firewall rule behind (review finding 2). Each delete
    # answers non-zero when there is nothing to delete, so the exit codes say
    # nothing here.
    run(system.startup_off())
    run(system.firewall_off())
    settings_store, secrets = _stores(args)
    if isinstance(secrets, stores.DpapiSecretStore):
        secrets.delete()
    _unlink_quietly(args, settings_store)
    if getattr(args, "windows", False):
        (stores.data_dir() / stores.COPY_KEY_FILE).unlink(missing_ok=True)
        # BC-OP-2: the BC credential goes with the program (§3.8.15.3).
        (stores.data_dir() / stores.BC_FILE).unlink(missing_ok=True)
    try:
        copy_dir = settings_store.load().copy_dir
    except SettingsError as exc:
        print(
            f"Removed the sign-in task, the firewall rule and the stored secrets. "
            f"The settings file is damaged ({exc}), so delete the local copy by hand."
        )
        return 1
    if copy_dir:
        CopyStore(copy_dir, DevFileKeyProvider("")).delete_all()
    print("Removed the sign-in task, the firewall rule, the stored secrets and the local copy.")
    return 0


#: CONN-3a: the words of a macOS command that runs as root.
MACOS_ROOT_REFUSED = "Run this command as the person who uses the Mac, without sudo."


def _macos_as_root(euid: int | None) -> bool:
    """True, with one sentence on stderr, when a macOS command runs as root.

    The LaunchAgent, the data folder and the Keychain item belong to the
    person (CONN-D6). As root, they go to the wrong home and Keychain."""
    if (os.geteuid() if euid is None else euid) != 0:
        return False
    print(MACOS_ROOT_REFUSED, file=sys.stderr)
    return True


#: The exit code of ``apply-macos`` when the person refuses the Keychain.
MACOS_KEYCHAIN_REFUSED = 3


def _apply_macos(
    args: argparse.Namespace, runner: Any = None, opener: Any = None, euid: int | None = None
) -> int:
    """CONN-3a: the steps after the install on a Mac. The ``.pkg`` runs it as
    the person, never as root. It writes and loads the LaunchAgent, then it
    opens the setup page once, in the browser of that person.

    The browser gets the address through the system, not through a command
    line of this program, so no other process sees the setup key in ``ps``."""
    import webbrowser

    from tally_bridge.macos import launchagent, macos_product_name
    from tally_bridge.protected import ProtectError

    if _macos_as_root(euid):
        return 2
    args.macos = True
    # The stores and the setup secret go first: ``serve --macos`` exits when
    # it finds no secret, and the bootstrap starts it at once.
    key = new_token()
    try:
        settings_store, secrets = _stores(args)
        secrets.set_setup_secret_sha256(token_sha256(key))
    except ProtectError:
        # The person refused the Keychain prompt. One plain line, no secret.
        print(
            f"The Keychain refused the key. Run apply-macos again and allow the "
            f"{macos_product_name()} Connector.",
            file=sys.stderr,
        )
        return MACOS_KEYCHAIN_REFUSED
    port = settings_store.load().bind_port
    if launchagent.install(runner or launchagent.run) != 0:
        print("The LaunchAgent did not load. Run apply-macos again.", file=sys.stderr)
        return 1
    if not _wait_up(f"http://127.0.0.1:{port}/health"):
        print("The connector did not start. Run setup-link --macos later.", file=sys.stderr)
        return 1
    # CONN-3c: the menu-bar icon is an extra. A failure keeps the install whole.
    try:
        menubar_code = launchagent.install_menubar(runner or launchagent.run)
    except OSError:
        menubar_code = 1
    if menubar_code != 0:
        print("The menu-bar icon did not load. The connector runs without it.", file=sys.stderr)
    (opener or webbrowser.open)(f"http://127.0.0.1:{port}/setup?k={key}")
    print("Applied. The setup page is open in your browser.")
    return 0


def _uninstall_macos(args: argparse.Namespace, runner: Any = None, euid: int | None = None) -> int:
    """CONN-3a: undo every change on a Mac. It revokes the link while the
    link is up, then it unloads the LaunchAgent and removes the plist, the
    Keychain item, the data folder and the local copy."""
    from tally_bridge.macos import launchagent

    if _macos_as_root(euid):
        return 2
    args.macos = True
    settings_store, _secrets = _stores(args)
    _unlink_quietly(args, settings_store)
    try:
        copy_dir = settings_store.load().copy_dir
    except SettingsError:
        copy_dir = ""
    keychain_left = launchagent.uninstall(runner or launchagent.run)
    if copy_dir:
        CopyStore(copy_dir, DevFileKeyProvider("")).delete_all()
    if keychain_left:
        print("Removed the LaunchAgent, the data folder and the local copy.")
        print(keychain_left, file=sys.stderr)
        return 1
    print("Removed the LaunchAgent, the Keychain item, the data folder and the local copy.")
    return 0


def _copy_deleter(args: argparse.Namespace, settings: Settings) -> Any:
    """TLY-4: the delete of the local copy, or None when the copy is off or its
    key is missing (then the copy cannot be read and ``delete-copy`` clears it)."""
    try:
        copy = _copy_store(args, settings)
    except SettingsError:
        return None
    return copy.delete_all if copy is not None else None


def _unlink_quietly(args: argparse.Namespace, settings_store: SettingsStore) -> None:
    """TLY-2 (§3.8.6): an uninstall revokes the link credential while the
    link is up, and deletes it here in any case."""
    from tally_bridge import linkcli

    store = linkcli.link_store(args)
    if store is None or store.load() is None:
        return
    try:
        settings = settings_store.load()
    except SettingsError:
        settings = Settings()
    linkcli.do_unlink(settings, store)


def _tray(args: argparse.Namespace) -> int:  # pragma: no cover - Windows
    """TLY-3: the tray icon of the signed-in person. It reads the status file.
    Open asks the setup pipe of the service first (CONN-7h). When the pipe
    fails, it starts ``setup-link`` beside it, with a consent prompt. CONN-7g:
    with the WebView2 runtime, the setup page opens in the window of the
    program. Without it, Open starts the browser as before. CONN-3c:
    ``--macos`` shows the menu-bar icon, with no consent prompt."""
    if getattr(args, "macos", False):
        from tally_bridge.macos import stores as macos_stores
        from tally_bridge.tray.app import macos_launch, run_tray_macos

        return run_tray_macos(macos_stores.status_path(), macos_launch())
    from tally_bridge.tray.app import elevated_launch, run_tray
    from tally_bridge.tray.window import run_window_tray, webview2_version
    from tally_bridge.windows import stores

    exe = Path(sys.executable).parent / "tally_bridge.exe"
    launch = elevated_launch(exe)
    if webview2_version() is not None:
        return run_window_tray(stores.status_path(), launch, getattr(args, "open_url", None))
    logging.getLogger("tally_bridge.tray").warning(
        "WebView2 is not on this PC, so the setup page opens in the browser"
    )
    return run_tray(stores.status_path(), launch, getattr(args, "open_url", None))


def _setup_pipe_check(request: Any = None) -> int:
    """CONN-7i: ask the setup pipe of the installed service for a setup key,
    the way the tray does, and say only whether it worked. The installer
    smoke test runs it. It never prints the address or the key."""
    try:
        if request is None:
            from tally_bridge.tray.app import request_setup_key as request
        answer = request()
    except Exception as exc:
        print(f"The setup pipe check failed ({type(exc).__name__}).")
        return 1
    if answer is None:
        print("The setup pipe check failed (NoAnswer).")
        return 1
    print("PIPE OK")
    return 0


def _diagnostics(args: argparse.Namespace) -> int:
    """LCJ-7a (task 5878): print the diagnostics block for a support call.
    It reads the settings, the link mode and the log file. It starts nothing
    and asks nobody, so each field of a running bridge that this process
    cannot see prints as not known."""
    from tally_bridge import diagnostics, linkcli
    from tally_bridge.settings import LiveSettings

    try:
        store, _ = _stores(args)
        settings = store.load()
    except Exception as exc:
        print(f"The diagnostics could not read the settings ({type(exc).__name__}).")
        return 1

    async def never() -> bool:
        return False

    link: dict[str, Any] = {}
    try:
        controller = linkcli.link_controller(args, LiveSettings(settings), never, None)
        link = controller.state() if controller is not None else {}
    except Exception:
        link = {}
    folder = settings.log_dir or _service_log_dir(args)
    lines = diagnostics.tail_lines(Path(folder) / BRIDGE_LOG) if folder else []
    print(
        diagnostics.build_diagnostics(
            version=__version__,
            link_mode=link.get("mode"),
            proxy_set=diagnostics.proxy_variable_set(os.environ),
            log_lines=lines,
            company_names=[*settings.allowed_companies, link.get("company") or ""],
        ),
        end="",
    )
    return 0


#: CONN-7h: the words of ``set-installer-sid``.
INSTALLER_SID_NOBODY = "Nobody is signed in to this session. The recorded person stays as it is."
INSTALLER_SID_LOOKUP = (
    "The person of this session could not be found ({cause}). The recorded person stays as it is."
)
INSTALLER_SID_BAD = "set-installer-sid needs the SID of a person, such as S-1-5-21-...-1001."
INSTALLER_SID_WRITE = "The SID file could not be written ({cause}). Run this command again."


def _set_installer_sid(
    args: argparse.Namespace, folder: Path | None = None, session_sid: Any = None
) -> int:
    """CONN-7h: record the person who installed the program, for the setup
    pipe of the service. The installer runs it elevated with
    ``--from-session``, before it starts the service. ``--sid`` records a SID
    that an administrator names. Only SYSTEM and the administrators may write
    the data folder, so a user cannot change it."""
    from tally_bridge.windows import setup_pipe

    if folder is None:
        if not getattr(args, "windows", False):
            print("set-installer-sid needs --windows.", file=sys.stderr)
            return 2
        from tally_bridge.windows import stores

        folder = stores.data_dir()
    if getattr(args, "from_session", False):
        try:
            raw = (session_sid or setup_pipe.session_user_sid)()
        except Exception as exc:
            # Only the class: a message of the system could hold anything.
            cause = type(exc).__name__
            logging.getLogger("tally_bridge").warning("The session lookup failed (%s).", cause)
            print(INSTALLER_SID_LOOKUP.format(cause=cause), file=sys.stderr)
            return 1
        if not raw:
            # A silent install as SYSTEM, such as an update: no person.
            print(INSTALLER_SID_NOBODY)
            return 0
    else:
        raw = getattr(args, "sid", None) or ""
    sid = setup_pipe.valid_sid(raw)
    if sid is None:
        print(INSTALLER_SID_BAD, file=sys.stderr)
        return 2
    try:
        setup_pipe.write_installer_sid(folder, sid)
    except PermissionError:
        print("Run this command as an administrator.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(INSTALLER_SID_WRITE.format(cause=type(exc).__name__), file=sys.stderr)
        return 2
    print(f"Recorded {sid}. The service reads it when it starts.")
    return 0


def _setup_pipe(args: argparse.Namespace, settings: Settings, folder: Path | None = None) -> Any:
    """CONN-7h: the setup pipe of the Windows service, or None. Only the
    service asks for it (``serve_until``). A failure here gives None, and the
    HTTP server starts without the pipe."""
    if not getattr(args, "setup_pipe", False):
        return None
    try:
        from tally_bridge.windows import setup_pipe, stores

        sid = setup_pipe.read_installer_sid(folder if folder is not None else stores.data_dir())
        return setup_pipe.SetupPipe(settings.bind_port, sid)
    except Exception as exc:
        logging.getLogger("tally_bridge").error(
            "The setup pipe is off (%s). The tray asks for consent instead.", type(exc).__name__
        )
        return None


def _setup_link(args: argparse.Namespace) -> int:
    settings_store, secrets = _stores(args)
    key = new_token()
    try:
        secrets.set_setup_secret_sha256(token_sha256(key))
    except ReadOnlySecretStore:
        print(
            "setup-link needs a store that can write. Pass --dev-secret-file.",
            file=sys.stderr,
        )
        return 2
    port = settings_store.load().bind_port
    url = f"http://127.0.0.1:{port}/setup?k={key}"
    if getattr(args, "wait", False) and not _wait_up(f"http://127.0.0.1:{port}/health"):
        print("The bridge did not start. Open the setup page later.", file=sys.stderr)
        if not getattr(args, "url_file", None):
            print(url, file=sys.stderr)
        return 1
    if getattr(args, "url_file", None):
        # The installer: the elevated step writes the address here, and a
        # second step opens it as the person who signed in (Inno
        # runasoriginaluser), so the key never opens in an administrator's
        # browser.
        _write_private(Path(args.url_file), url)
        return 0
    print("Open this address on this computer (shown once):")
    print(url)
    return 0


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)


def _wait_up(health_url: str, timeout_s: float = 60.0, get: Any = None) -> bool:
    """True once *health_url* answers 200, within *timeout_s*."""
    import time

    import httpx

    get = get or (lambda u: httpx.get(u, timeout=2.0).status_code)
    end = time.monotonic() + timeout_s
    while True:
        try:
            if get(health_url) == 200:
                return True
        except httpx.HTTPError:
            pass
        if time.monotonic() >= end:
            return False
        time.sleep(1.0)


def serve_until(stop: Any) -> None:
    """The service's server (TLY-5 PR B): the product stores of ``--windows``,
    until *stop* (a ``threading.Event``) is set. Unlike ``serve``, it starts
    with no token and no setup key yet: the installer starts the service
    before the customer opens the setup page, and both guards refuse every
    request until a key exists."""
    from tally_bridge.windows import stores

    try:
        status_file: str | None = str(stores.status_path())
    except RuntimeError:  # no PROGRAMDATA: serve with no icon
        status_file = None
    args = argparse.Namespace(
        windows=True,
        settings_file=None,
        dev_secret_file=None,
        dev_copy_key_file=None,
        # TLY-3: the icon of the signed-in person reads this file.
        status_file=status_file,
        # CONN-7h: the setup pipe gives a setup key with no consent prompt.
        setup_pipe=True,
    )
    code = _serve(args, stop=stop, need_secret=False)
    if code != 0:
        raise RuntimeError(f"The bridge could not start (code {code}).")


def _serve(args: argparse.Namespace, stop: Any = None, need_secret: bool = True) -> int:
    import uvicorn

    from tally_bridge.transport import build_address_app

    store, secrets = _stores(args)
    settings = store.load()
    _configure_logging(settings.log_dir or _service_log_dir(args))
    # Link mode (TLY-2): one httpx line per poll and per request is noise.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    open_call_log(settings.log_dir)
    if isinstance(secrets, DevFileSecretStore):
        logging.getLogger("tally_bridge").warning(
            "DEV ONLY: the hashes are in a plain file, not in DPAPI. Never ship this."
        )
    if (
        need_secret
        and secrets.read_token_sha256() is None
        and secrets.setup_secret_sha256() is None
    ):
        print(
            "No read token and no setup key. Run `setup-link` or `new-token` first.",
            file=sys.stderr,
        )
        return 2
    # CONN-2 (§3.8.16.2): the plug-in of the kind gives the local source and
    # the MCP app. No site here names a kind.
    from tally_bridge.plugins import factories

    try:
        plugin = factories.for_kind(settings.kind)
    except factories.PluginError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        # The local copy reads through the Tally reader (TLY-4). A kind with
        # no local copy serves with none.
        copy = _copy_store(args, settings) if plugin.local_copy else None
    except SettingsError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    live = LiveSettings(settings)
    from tally_bridge import linkcli

    # BC-OP-4b: the store of the BC credential. The setup page saves to it on
    # each kind, and the source signs in with it. The source reads the live
    # settings, so a save on the setup page holds from the next read.
    credentials = linkcli.bc_store(args)
    source = plugin.source(live, credentials)
    controller = linkcli.link_controller(args, live, source.is_up, copy)
    from tally_bridge.windows.system import KeepAwake

    awake = KeepAwake()
    pipe = _setup_pipe(args, settings)
    app = build_address_app(
        live,
        secrets,
        source,
        store,
        copy,
        link=controller,
        on_machine_saved=_machine_applier(getattr(args, "windows", False), awake),
        machine_check=_machine_check(getattr(args, "windows", False)),
        build_mcp=plugin.build_mcp,
        credentials=credentials,
        setup_key_check=pipe.issuer.matches if pipe is not None else None,
    )
    if getattr(args, "windows", False):
        _signin_guard_at_start(settings)
    link = None
    if controller is not None:
        from tally_bridge.transport.link.dispatch import McpDispatcher

        controller.dispatch = McpDispatcher(app.inner, settings.bind_port)
        link = controller.run
    server = uvicorn.Server(uvicorn.Config(app, **_server_options(settings)))
    status = None
    if getattr(args, "status_file", None):
        from tally_bridge.tray.status import status_loop

        def link_mode() -> str:
            return str(controller.state().get("mode", "off")) if controller is not None else "off"

        def status(stop_event: Any) -> Any:
            return status_loop(
                Path(args.status_file), source.is_up, link_mode, stop_event, kind=settings.kind
            )

    import threading

    # CONN-7h: the pipe ends with the service stop, or when the server ends.
    pipe_done = threading.Event()
    if pipe is not None:
        pipe.start(lambda: pipe_done.is_set() or (stop is not None and stop.is_set()))
    try:
        _awake_while(
            settings.keep_awake,
            lambda: asyncio.run(
                _serve_with_copy(
                    server,
                    source,
                    copy,
                    live,
                    stop,
                    link,
                    controller.copy_allowed if controller is not None else None,
                    status,
                )
            ),
            awake=awake,
        )
    finally:
        pipe_done.set()
    return 0


#: TLY-5. Seconds that a stop waits for open requests (a slow Tally call)
#: before uvicorn cancels them, so a service stop ends well inside the 30 s
#: that Windows waits.
GRACEFUL_SHUTDOWN_S = 10


def _server_options(settings: Settings) -> dict[str, Any]:
    """The options of ``uvicorn.Config``, one place for ``serve`` and the
    service."""
    return {
        "host": settings.bind_host,
        "port": settings.bind_port,
        "proxy_headers": False,
        "server_header": False,
        # The setup page takes its key in the address. No access log, so the
        # key never reaches a log file.
        "access_log": False,
        "timeout_graceful_shutdown": GRACEFUL_SHUTDOWN_S,
        # CONN-7a: no uvicorn logging config. Its default formatter calls
        # sys.stdout.isatty(), and a Windows service has no sys.stdout, so
        # the service crashed at every start. The uvicorn loggers reach the
        # root handler of _configure_logging instead.
        "log_config": None,
    }


#: CONN-7a. The file of the bridge log in LOG_DIR, when there is no console.
BRIDGE_LOG = "bridge.log"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def _service_log_dir(args: argparse.Namespace) -> str:
    """The log folder of ``--windows`` when LOG_DIR is empty:
    ``%ProgramData%\\TallyBridge\\logs``. Empty off Windows."""
    if not getattr(args, "windows", False):
        return ""
    from tally_bridge.windows import stores

    try:
        return str(stores.data_dir() / "logs")
    except RuntimeError:
        return ""


def _configure_logging(log_dir: str) -> None:
    """Send the log to stderr in a console. A Windows service has no
    stderr (``sys.stderr is None``), so there the log goes to
    LOG_DIR/bridge.log, rotated daily and kept 14 days. With no console and
    no LOG_DIR, the log is dropped and nothing writes to a None stream."""
    from logging.handlers import TimedRotatingFileHandler

    handler: logging.Handler
    if sys.stderr is not None:
        handler = logging.StreamHandler(sys.stderr)
    elif log_dir:
        folder = Path(log_dir)
        folder.mkdir(parents=True, exist_ok=True)
        handler = TimedRotatingFileHandler(
            folder / BRIDGE_LOG, when="midnight", backupCount=14, encoding="utf-8", utc=True
        )
    else:
        handler = logging.NullHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    # LCJ-7a: the last lines stay in memory for the diagnostics of the setup page.
    from tally_bridge import diagnostics

    diagnostics.install_ring()


def _awake_while(keep_awake: bool, run: Any, awake: Any = None) -> None:
    """Run *run*, and keep the machine awake meanwhile when the setting is on.
    The request ends when *run* returns or raises (TLY-5)."""
    from tally_bridge.windows.system import KeepAwake

    awake = awake or KeepAwake()
    if keep_awake:
        awake.start()
    try:
        run()
    finally:
        awake.stop()


async def _serve_with_copy(
    server: Any,
    reader: Any,
    copy: CopyStore | None,
    live: Any,
    stop: Any = None,
    link: Any = None,
    copy_allowed: Any = None,
    status: Any = None,
) -> None:
    """Run the server, and the copy loop beside it when the copy is on. With
    *stop* (a ``threading.Event``), the server ends when it is set: the
    Windows service sets it on a stop request. With *link* (TLY-2), the link
    loop runs beside them, and it ends with the server."""
    from tally_bridge.localcopy.schedule import run_forever

    loop_task = asyncio.create_task(run_forever(reader, copy, live, copy_allowed)) if copy else None
    link_stop = asyncio.Event()
    stop_task = (
        asyncio.create_task(_stop_when(stop, server, link_stop.set)) if stop is not None else None
    )
    link_task = asyncio.create_task(link(link_stop)) if link else None
    status_task = asyncio.create_task(status(link_stop)) if status else None
    try:
        await server.serve()
    finally:
        link_stop.set()
        if status_task is not None:
            try:
                await asyncio.wait_for(status_task, 5)
            except TimeoutError:
                pass
            except asyncio.CancelledError:
                if not status_task.cancelled():
                    raise
            except Exception:
                logging.getLogger("tally_bridge.tray").exception("the status loop failed")
        for task in (loop_task, stop_task):
            if task is not None:
                task.cancel()
        if link_task is not None:
            try:
                await asyncio.wait_for(link_task, 5)
            except (TimeoutError, asyncio.CancelledError):
                pass
            except Exception:
                logging.getLogger("tally_bridge.link").exception("the link loop failed")


async def _stop_when(stop: Any, server: Any, on_stop: Any = None) -> None:
    """Ask *server* to exit once *stop* is set. ``uvicorn.Server`` reads
    ``should_exit`` in its loop. *on_stop* runs first: the link stops polling
    at once, not after the graceful window of the server (TLY-2)."""
    while not stop.is_set():
        await asyncio.sleep(0.2)
    if on_stop is not None:
        on_stop()
    server.should_exit = True


if __name__ == "__main__":
    raise SystemExit(main())
