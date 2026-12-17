"""TLY-5 PR B: the Windows service and the installer build of the Tally bridge.

The service class needs ``pywin32`` and Windows. Its run loop
(``ServiceRunner``) is plain Python, and these tests drive it on Linux. The
installer files are text, so these tests read them: the Inno Setup script must
run the same restart rule as the code, in an order that works, and the
uninstall must undo every change (brief §6.7).
"""

from __future__ import annotations

import asyncio
import importlib.util
import re
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
INSTALLER = ROOT / "installer"
sys.path.insert(0, str(ROOT))

from tally_bridge import __main__ as cli  # noqa: E402
from tally_bridge.windows import service  # noqa: E402

ISS = (INSTALLER / "tally_bridge.iss").read_text(encoding="utf-8")
# Each path as one string: the PR gate (scripts/affected_tests.py) runs this
# suite for a changed file only when this text holds its path.
WORKFLOW = ".github/workflows/tally-bridge-installer.yml"
BUILD_FILES = (
    "apps/connectors/tally_bridge/installer/build.ps1",
    "apps/connectors/tally_bridge/installer/tally_bridge.iss",
)


def _section(name: str) -> list[str]:
    """The lines of one ``[Section]`` of the Inno script, comments left out."""
    m = re.search(rf"^\[{name}\]\n(.*?)(?=^\[|\Z)", ISS, re.M | re.S)
    assert m, name
    return [ln for ln in m.group(1).splitlines() if ln.strip() and not ln.startswith(";")]


# --- The service runner ------------------------------------------------------------


def test_the_runner_serves_until_stop():
    started = threading.Event()

    def serve(stop):
        started.set()
        stop.wait()

    runner = service.ServiceRunner(serve)
    runner.start()
    assert started.wait(2)
    assert runner.stop(timeout_s=2) is True
    assert runner.error is None


def test_an_error_of_the_server_ends_the_runner_and_is_kept():
    def serve(stop):
        raise OSError("port 8765 is in use")

    runner = service.ServiceRunner(serve)
    runner.start()
    assert runner.wait(2) is True
    assert isinstance(runner.error, OSError)


def test_a_runner_that_never_started_waits_for_nothing():
    assert service.ServiceRunner(lambda stop: None).stop(timeout_s=0.1) is True


def test_the_recovery_rule_word_for_word():
    assert service.recovery_commands() == [
        [
            "sc",
            "failure",
            "TallyBridge",
            "reset=",
            "86400",
            "actions=",
            "restart/5000/restart/15000/restart/60000",
        ],
        ["sc", "failureflag", "TallyBridge", "1"],
    ]


class FakeServer:
    """Serves until ``should_exit``, or gives up after 3 s, so a stop that
    never arrives fails the test and does not hang it."""

    def __init__(self) -> None:
        self.should_exit = False

    async def serve(self) -> None:
        for _ in range(60):
            if self.should_exit:
                return
            await asyncio.sleep(0.05)


def test_the_stop_event_makes_the_server_exit():
    stop = threading.Event()
    server = FakeServer()
    threading.Timer(0.3, stop.set).start()
    start = time.monotonic()
    asyncio.run(cli._serve_with_copy(server, None, None, None, stop))
    assert server.should_exit and time.monotonic() - start < 3


def test_serve_until_starts_with_no_secret_and_the_product_stores(monkeypatch):
    """The installer starts the service before any key exists. ``serve``
    alone refuses that, so the service must ask for no secret."""
    seen = {}
    monkeypatch.setenv("PROGRAMDATA", "C:\\ProgramData")  # TLY-3: the status folder

    def fake_serve(args, stop=None, need_secret=True):
        seen.update(windows=args.windows, stop=stop, need_secret=need_secret)
        return 0

    monkeypatch.setattr(cli, "_serve", fake_serve)
    stop = threading.Event()
    cli.serve_until(stop)
    assert seen == {"windows": True, "stop": stop, "need_secret": False}


def test_serve_until_raises_when_the_bridge_cannot_start(monkeypatch):
    monkeypatch.setattr(cli, "_serve", lambda args, stop=None, need_secret=True: 2)
    with pytest.raises(RuntimeError):
        cli.serve_until(threading.Event())


def test_a_stop_waits_for_open_requests_ten_seconds_at_most():
    from tally_bridge.settings import Settings

    options = cli._server_options(Settings())
    assert options["timeout_graceful_shutdown"] == cli.GRACEFUL_SHUTDOWN_S == 10
    assert options["access_log"] is False and options["host"] == "127.0.0.1"


def test_setup_link_writes_the_address_to_a_private_file(tmp_path, capsys):
    url_file = tmp_path / "setup-url.txt"
    args = cli.argparse.Namespace(
        windows=False,
        settings_file=str(tmp_path / "s.json"),
        dev_secret_file=str(tmp_path / "sec.json"),
        dev_copy_key_file=None,
        wait=False,
        url_file=str(url_file),
    )
    assert cli._setup_link(args) == 0
    text = url_file.read_text(encoding="utf-8")
    assert text.startswith("http://127.0.0.1:8765/setup?k=")
    assert "setup?k=" not in capsys.readouterr().out
    if sys.platform != "win32":
        assert url_file.stat().st_mode & 0o777 == 0o600


def test_setup_link_waits_for_the_bridge(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)
    answers = iter([500, 500, 200])
    assert cli._wait_up("http://127.0.0.1:8765/health", get=lambda u: next(answers)) is True
    assert cli._wait_up("http://127.0.0.1:8765/health", timeout_s=0, get=lambda u: 503) is False


# --- The installer -----------------------------------------------------------------


def test_the_installer_runs_the_same_recovery_rule_as_the_code():
    run = "\n".join(_section("Run"))
    for argv in service.recovery_commands():
        assert f'Parameters: "{" ".join(argv[1:])}"' in run, argv


def _step(line: str) -> str:
    m = re.search(r'Parameters: "((?:[^"]|"")*)"', line)
    return m.group(1) if m else re.search(r'Filename: "([^"]*)"', line).group(1)


def test_the_install_steps_run_in_an_order_that_works():
    steps = [_step(ln) for ln in _section("Run")]
    order = [
        "--startup auto install",
        "failure TallyBridge",
        "failureflag TallyBridge 1",
        "apply-windows --windows",
        "start",
        "setup-link --windows --wait --url-file",
        "--open-url",
    ]
    found = [next(i for i, s in enumerate(steps) if s.startswith(o)) for o in order]
    assert found == sorted(found), steps


def test_the_page_opens_as_the_person_who_signed_in():
    """Review finding 7: the elevated step only writes the address. The page
    opens as the original user, never as the admin. CONN-7g: the program
    shows it in its own window (``--open-url``), not the shell's browser."""
    run = _section("Run")
    with_url, without = run[-2], run[-1]
    exe = r'Filename: "{app}\tally_bridge_tray.exe"'
    assert with_url.startswith(exe) and without.startswith(exe)
    assert 'Parameters: "--open-url ""{code:SetupUrl}"""' in with_url
    for line in (with_url, without):
        for flag in ("runasoriginaluser", "postinstall", "nowait"):
            assert flag in line
        assert "shellexec" not in line
    assert "function SetupUrl" in ISS and r"{tmp}\setup-url.txt" in ISS
    # Verifier note N1: no address file (the bridge did not start), so the
    # program starts with no address.
    assert with_url.endswith("Check: HasSetupUrl") and without.endswith("Check: not HasSetupUrl")
    assert "function HasSetupUrl: Boolean" in ISS
    assert not any("setup-link" in ln and "--open" in ln for ln in run)


def test_the_uninstall_undoes_every_change():
    steps = [re.search(r'Parameters: "([^"]*)"', ln).group(1) for ln in _section("UninstallRun")]
    # TLY-3: the icon ends first, so its files are free.
    assert steps == [
        "/F /IM tally_bridge_tray.exe",
        "stop",
        "remove",
        "uninstall-windows --windows",
    ]
    assert all("RunOnceId" in ln for ln in _section("UninstallRun"))
    assert _section("UninstallDelete") == [
        r'Type: filesandordirs; Name: "{commonappdata}\TallyBridge"',
        r'Type: filesandordirs; Name: "{commonappdata}\TallyBridgeStatus"',
    ]


def test_the_installer_needs_an_administrator_and_a_64_bit_windows_10():
    setup = "\n".join(_section("Setup"))
    assert "PrivilegesRequired=admin" in setup
    assert "MinVersion=10.0" in setup
    assert "ArchitecturesAllowed=x64compatible" in _section("Setup")
    assert "ArchitecturesInstallIn64BitMode=x64compatible" in _section("Setup")
    # The data folder is made by [Code] ProtectDataDir, not by [Dirs].
    assert "[Dirs]" not in ISS


def test_the_build_makes_both_programs_and_bundles_the_setup_page():
    spec = (INSTALLER / "tally_bridge.spec").read_text(encoding="utf-8")
    assert 'name="tally_bridge"' in spec and 'name="tally_bridge_service"' in spec
    assert "win32timezone" in spec
    assert (ROOT / "tally_bridge" / "setup" / "static" / "setup.html").exists()
    # Review finding 3: the frozen build puts the page where the setup routes
    # read it: resources.files("tally_bridge.setup") / "static".
    assert '"tally_bridge/setup/static")' in spec
    routes = (ROOT / "tally_bridge" / "setup" / "routes.py").read_text(encoding="utf-8")
    assert 'resources.files("tally_bridge.setup").joinpath("static"' in routes
    build = (INSTALLER / "build.ps1").read_text(encoding="utf-8")
    assert r"installer\tally_bridge.spec" in build and r"installer\tally_bridge.iss" in build
    assert "pyinstaller" in build


@pytest.mark.parametrize("name", ["cli_entry.py", "service_entry.py"])
def test_the_entry_scripts_import_on_any_system(name):
    spec = importlib.util.spec_from_file_location(f"tally_entry_{name[:-3]}", INSTALLER / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # not run as __main__, so nothing starts


def test_pywin32_installs_on_windows_only():
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    pywin = [d for d in deps["project"]["dependencies"] if d.startswith("pywin32")]
    assert pywin == ["pywin32>=306; sys_platform == 'win32'"]


# --- Review fixes: the data folder, the upgrade, the locked build ----------------


def _pascal(head: str) -> str:
    """The body of one [Code] routine, from its header to its ``end;``."""
    return ISS.split(head, 1)[1].split("\nend;", 1)[0]


def test_the_data_folder_is_for_admins_and_system_only():
    """Review finding 1: %ProgramData% lets users create files, and the
    LocalSystem service trusts them. Only SYSTEM and the administrators may
    write, and inheritance from %ProgramData% stops. TLY-2: a user may not
    even read, because machine-scope DPAPI lets any reader unprotect the link
    credential in link.bin."""
    assert (
        "GrantOnly = ' /inheritance:r /grant:r *S-1-5-18:(OI)(CI)F *S-1-5-32-544:(OI)(CI)F';"
    ) in ISS
    # No right for Users anywhere. An upgrade removes the read right that an
    # earlier build gave, by name, before it resets the files.
    code = ISS.split("[Code]", 1)[1]
    # TLY-3: the second one is the READ-ONLY right of Users on the separate
    # status folder (no secret in it). The data folder gets no Users right.
    assert code.count("S-1-5-32-545") == 2
    assert "S-1-5-32-545:(OI)(CI)RX" in _pascal("function ProtectStatusDir: String;")
    upgrade = _pascal("function ProtectDataDir(Fresh: Boolean): String;").split("\n  end\n", 1)[1]
    assert upgrade.index("/remove:g *S-1-5-32-545") < upgrade.index("/reset /T /C")
    assert upgrade.index("GrantOnly") < upgrade.index("/remove:g *S-1-5-32-545")


def test_a_fresh_install_never_follows_what_a_user_left_at_the_path():
    """Re-review 2: a user's junction at the path made the admin take,
    open and delete the target. A fresh install removes the path as a link
    only, makes a new folder, closes it with no /T, then deletes children."""
    body = _pascal("function ProtectDataDir(Fresh: Boolean): String;")
    fresh = body.split("if Fresh or not DirExists(Dir) then", 1)[1].split("\n  end\n", 1)[0]
    steps = [
        "DeleteFile(Dir)",
        "DelTree(Dir, True, True, True)",
        "CreateDir(Dir)",
        "Icacls('\"' + Dir + '\"' + GrantOnly)",
        "DelTree(Dir + '\\*', False, True, True)",
    ]
    at = [fresh.index(x) for x in steps]
    assert at == sorted(at), fresh
    assert "ForceDirectories" not in ISS and "/T" not in fresh
    assert "'Could not make a new data folder '" in fresh
    # Review advisory: a child that the delete could not remove stops the setup.
    assert fresh.index("DelTree(Dir + '\\*'") < fresh.index("if HasChildren(Dir) then")
    assert "'Could not empty the new data folder '" in fresh


def test_an_upgrade_refuses_a_link_and_closes_the_folder_before_its_items():
    body = _pascal("function ProtectDataDir(Fresh: Boolean): String;")
    upgrade = body.split("\n  end\n", 1)[1]
    steps = [
        "IsReparsePoint(Dir)",
        "Icacls('\"' + Dir + '\"' + GrantOnly)",
        "/setowner *S-1-5-32-544 /T /C",
        '\\*" /reset /T /C',
    ]
    at = [upgrade.index(x) for x in steps]
    assert at == sorted(at), upgrade
    assert "BRIDGE_REPARSE_POINT = $400;" in ISS
    assert "(Find.Attributes and BRIDGE_REPARSE_POINT) <> 0" in ISS
    # Inno Setup 6.7 defines FILE_ATTRIBUTE_REPARSE_POINT, so a const of that name
    # stops the compile (task 5221).
    assert "FILE_ATTRIBUTE_REPARSE_POINT =" not in ISS
    assert "Result := 'The data folder is a link." in upgrade


def test_the_folder_is_safe_before_any_file_or_run_step():
    """Re-review 1: [Run] steps run before ssPostInstall. PrepareToInstall
    runs before [Files] and [Run], and its error text cancels the setup."""
    prep = _pascal("function PrepareToInstall(var NeedsRestart: Boolean): String;")
    assert "Result := ProtectDataDir(not WasInstalled);" in prep
    assert "ssPostInstall" not in ISS
    assert "RaiseException" not in ISS
    # CONN-9b (task 5856): CurStepChanged may only remove the program folder of
    # a build before CONN-9b, at ssDone, after every [Run] step. It makes no
    # folder safe, so the rule above still holds.
    step = _pascal("procedure CurStepChanged(CurStep: TSetupStep);")
    assert "if CurStep = ssDone then" in step
    assert "Protect" not in step and "commonappdata" not in step
    assert "DelTree(Old, True, True, True);" in step
    assert ISS.count("CurStepChanged(") == 1
    assert '#define OldDirName "Tally Bridge"' in ISS


def test_an_upgrade_keeps_the_old_folder_while_the_service_runs_from_it():
    """CONN-9b (task 5856): Inno ignores a failed [Run] step. When the service
    install step fails, ImagePath still names the old folder. So the setup
    deletes the old folder only when ImagePath names a file of {app} and not
    of the old folder. A failed read keeps the folder."""
    guard = _pascal("function ServiceUsesNewDir(Old: String): Boolean;")
    assert "Result := RegQueryStringValue(HKLM, ServiceKey, 'ImagePath', Image)" in guard
    assert "and (Pos(Lowercase(ExpandConstant('{app}') + '\\'), Lowercase(Image)) > 0)" in guard
    assert "and (Pos(Lowercase(Old + '\\'), Lowercase(Image)) = 0);" in guard
    step = _pascal("procedure CurStepChanged(CurStep: TSetupStep);")
    head = step.split("DelTree(Old, True, True, True);")[0]
    assert "and ServiceUsesNewDir(Old) then" in head
    # The guard is the only way in: DelTree of Old appears once, after it.
    assert step.count("DelTree(") == 1


def test_an_upgrade_stops_the_service_only_after_the_folder_is_safe():
    prep = _pascal("function PrepareToInstall(var NeedsRestart: Boolean): String;")
    assert "WasInstalled := RegKeyExists(HKLM, ServiceKey);" in prep
    assert prep.index("ProtectDataDir(") < prep.index("'stop TallyBridge'")
    assert "if (Result = '') and WasInstalled then" in prep
    assert "{sys}\\net.exe'), 'stop TallyBridge'" in prep
    assert r"'SYSTEM\CurrentControlSet\Services\TallyBridge'" in ISS


def test_the_build_installs_only_the_locked_versions():
    """Review finding 4: no `pip install` of the newest versions. The build
    syncs the lock, with PyInstaller in a locked group."""
    build = (INSTALLER / "build.ps1").read_text(encoding="utf-8")
    assert "uv sync --frozen --group build" in build
    assert "uv run --frozen --group build pyinstaller" in build
    assert "pip install" not in build
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["dependency-groups"]["build"] == ["pyinstaller>=6,<7"]
    lock = (ROOT / "uv.lock").read_text(encoding="utf-8")
    assert '\nname = "pyinstaller"\n' in lock and '\nname = "pywin32"\n' in lock


# --- CONN-4: one workflow builds both installers ---------------------------------


def _workflow() -> dict:
    # The Windows bridge job of pr-check installs no YAML library. The Linux
    # shards run these cases.
    yaml = pytest.importorskip("yaml")
    return yaml.safe_load((REPO / WORKFLOW).read_text(encoding="utf-8"))


def _scripts(job: dict) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def _artifact(job: dict) -> dict:
    (step,) = [s for s in job["steps"] if s.get("uses", "").startswith("actions/upload-artifact@")]
    return step["with"]


def test_one_hand_started_workflow_builds_for_both_systems():
    flow = _workflow()
    # YAML reads the key `on` as True.
    assert list(flow[True]) == ["workflow_dispatch"]
    assert set(flow[True]["workflow_dispatch"]["inputs"]) == {"brand", "version", "publish"}
    jobs = flow["jobs"]
    assert {name: job["runs-on"] for name, job in jobs.items()} == {
        "windows": "windows-latest",
        "macos": "macos-15",
        "checksums": "ubuntu-latest",
        "publish": "ubuntu-latest",
    }
    assert "installer/build.ps1" in _scripts(jobs["windows"])
    assert "installer/macos/build_macos.sh" in _scripts(jobs["macos"])


def test_each_build_has_a_sum_and_one_file_holds_both():
    jobs = _workflow()["jobs"]
    for name in ("windows", "macos"):
        assert ".sha256" in _scripts(jobs[name]) and "GITHUB_STEP_SUMMARY" in _scripts(jobs[name])
        assert _artifact(jobs[name])["name"] == f"connector-{name}"
        assert ".sha256" in _artifact(jobs[name])["path"]
    # A CRLF sum file breaks `sha256sum -c` on the Linux runner.
    windows = _scripts(jobs["windows"])
    assert "WriteAllText" in windows and "Out-File" not in windows
    sums = jobs["checksums"]
    assert sorted(sums["needs"]) == ["macos", "windows"]
    assert "sha256sum --strict -c SHA256SUMS.txt" in _scripts(sums)
    assert _artifact(sums)["path"].endswith("SHA256SUMS.txt")
    for job in jobs.values():
        assert _artifact(job)["retention-days"] == 7


def test_the_installer_file_names_take_the_product_name():
    from tally_bridge.brand import PRODUCT_NAMES

    build, iss = ((REPO / path).read_text(encoding="utf-8") for path in BUILD_FILES)
    assert "OutputBaseFilename={#SetupBase}-{#AppVersion}\n" in iss
    assert '#ifndef SetupBase\n  #define SetupBase "MetoriteConnectorSetup"\n#endif' in iss
    # CONN-9b (task 5856): the build also gives the shown name to the setup.
    assert (
        '& $iscc "/DSetupBase=${product}ConnectorSetup" "/DProductName=$product"'
        " installer\\tally_bridge.iss"
    ) in build
    assert '#ifndef ProductName\n  #define ProductName "Metorite"\n#endif' in iss
    table = "; ".join(f'{key} = "{PRODUCT_NAMES[key]}"' for key in sorted(PRODUCT_NAMES))
    for text in (build, _scripts(_workflow()["jobs"]["windows"])):
        assert "@{ " + table + " }" in text


def test_the_macos_job_names_the_package_of_the_brand():
    from tally_bridge.brand import PRODUCT_NAMES

    macos = _workflow()["jobs"]["macos"]
    scripts = _scripts(macos)
    assert 'case "$BRIDGE_BRAND" in aroh) product=Aroh ;; *) product=Metorite ;; esac' in scripts
    assert set(PRODUCT_NAMES.values()) == {"Aroh", "Metorite"}
    assert 'pkg="${product}Connector-${BRIDGE_VERSION}-arm64.pkg"' in scripts
    assert 'app="$product Connector.app"' in scripts
    assert _artifact(macos)["path"].split() == [
        "apps/connectors/tally_bridge/dist/*Connector-${{",
        "steps.ver.outputs.version",
        "}}-arm64.pkg",
        "apps/connectors/tally_bridge/dist/*Connector-${{",
        "steps.ver.outputs.version",
        "}}-arm64.pkg.sha256",
        "apps/connectors/tally_bridge/dist/dist-macos.json",
    ]


WINDOWS_PR_WORKFLOW = ".github/workflows/tally-bridge-windows.yml"


def test_each_smoke_run_installs_a_file_that_the_build_makes():
    """CONN-7f installs the built file. The old name makes no file now."""
    for name in (WORKFLOW, WINDOWS_PR_WORKFLOW, "apps/connectors/tally_bridge/installer/smoke.ps1"):
        assert "TallyBridgeSetup" not in (REPO / name).read_text(encoding="utf-8"), name
    manual = (REPO / WORKFLOW).read_text(encoding="utf-8")
    assert 'smoke.ps1 -Setup "apps/connectors/tally_bridge/dist/${product}ConnectorSetup-' in manual
    # The step that installs reads the brand, so it can name the file.
    smoke = manual[manual.index("- name: Install it") : manual.index("smoke.ps1 -Setup")]
    assert "BRIDGE_BRAND: ${{ inputs.brand }}" in smoke
    pr = (REPO / WINDOWS_PR_WORKFLOW).read_text(encoding="utf-8")
    assert "build.ps1 -Version 0.0.1 -Brand aroh" in pr
    assert "dist/ArohConnectorSetup-0.0.1.exe" in pr


def test_both_builds_take_the_link_url_of_the_brand():
    text = (REPO / WORKFLOW).read_text(encoding="utf-8")
    assert "-LinkUrl $env:BRIDGE_LINK_URL" in text
    assert '-b "$BRIDGE_BRAND" -l "$BRIDGE_LINK_URL"' in text
    assert text.count("BRIDGE_LINK_URL: ${{ steps.link.outputs.link_url }}") == 4
    assert "inputs.link_url" not in text


def test_bj2_a_server_2022_job_installs_the_build_and_runs_the_bc_reader():
    """BC-OP-BJ2 (task 5794): Bjain runs the connector on Windows Server 2022.
    One job of the PR workflow runs on that image, checks the system, installs
    the build, reads /health and runs the BC reader tests."""
    yaml = pytest.importorskip("yaml")
    flow = yaml.safe_load((REPO / WINDOWS_PR_WORKFLOW).read_text(encoding="utf-8"))
    job = flow["jobs"]["server-2022"]
    assert job["runs-on"] == "windows-2022"
    run = "\n".join(step.get("run", "") for step in job["steps"])
    assert "-notmatch 'Server 2022'" in run  # a run on another system fails
    assert "build.ps1 -Version 0.0.1 -Brand aroh" in run
    assert "smoke.ps1 -Setup apps/connectors/tally_bridge/dist/ArohConnectorSetup-0.0.1.exe" in run
    assert "tests/unit/test_bc_*.py" in run
    assert "test_real_dpapi_round_trip_of_bc_bin" in run


def test_a_metorite_build_says_metorite_in_each_name():
    """CONN-10a (task 6329): with ``brand: metorite`` no shown name says Aroh,
    and an Aroh build keeps "Aroh Connector"."""
    from tally_bridge import brand as brand_mod

    assert brand_mod.build_connector_name("metorite") == "Metorite Connector"
    assert brand_mod.build_connector_name("aroh") == "Aroh Connector"
    # The window title, the tray and the menu bar read connector_name().
    saved = brand_mod._build_default
    try:
        brand_mod._build_default = lambda: "metorite"
        brand_mod.use_setting(None)
        assert brand_mod.connector_name() == "Metorite Connector"
        assert "Aroh" not in brand_mod.connector_name()
        brand_mod._build_default = lambda: "aroh"
        assert brand_mod.connector_name() == "Aroh Connector"
    finally:
        brand_mod._build_default = saved
    # The workflow dispatch offers metorite first and takes it by default.
    inputs = _workflow().get("on", _workflow().get(True))["workflow_dispatch"]["inputs"]
    assert inputs["brand"]["default"] == "metorite"
    assert set(inputs["brand"]["options"]) == {"metorite", "aroh"}
    # The smoke script holds no brand word: the title comes from the setup name.
    smoke = (INSTALLER / "smoke.ps1").read_text(encoding="utf-8")
    assert '$WindowTitle = ""' in smoke
    assert "if (-not $WindowTitle) { $WindowTitle = $Shown }" in smoke
