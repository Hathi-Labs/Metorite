# PyInstaller spec of the Tally bridge (TLY-5 PR B). One folder, two programs:
# tally_bridge.exe (the command line), tally_bridge_service.exe (the Windows
# service) and tally_bridge_tray.exe (the tray icon, TLY-3, no console). Python and every library are bundled (brief §6.7 item 3).
# Run it through installer/build.ps1.
from pathlib import Path

ROOT = Path(SPECPATH).parent
STATIC = (str(ROOT / "tally_bridge" / "setup" / "static"), "tally_bridge/setup/static")
# AROH-3d (task 4272): build.ps1 -Brand writes the default brand of this build
# into this file. tally_bridge.brand reads it when no setting names a brand.
BRAND_DEFAULT = ROOT / "tally_bridge" / "brand_default.txt"
# CONN-7c (task 5689): build.ps1 -LinkUrl writes the LINK_URL default here.
LINK_DEFAULT = ROOT / "tally_bridge" / "link_url_default.txt"
DATAS = [STATIC] + [
    (str(f), "tally_bridge") for f in (BRAND_DEFAULT, LINK_DEFAULT) if f.exists()
]
HIDDEN = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    # BC-OP-2: the BC reader imports these two inside a function, and no entry
    # point imports the BC reader until BC-OP-4b. So the build names them.
    "spnego",
    "spnego._negotiate",
    "spnego._ntlm",
    "spnego._sspi",
    "truststore",
    # pyspnego imports sspilib inside a try, and the modules of sspilib.raw
    # are compiled (.pyd). They import each other from C, where PyInstaller
    # cannot see it, so the build names each one.
    "sspilib",
    "sspilib.raw",
    "sspilib.raw._context_attributes",
    "sspilib.raw._credential",
    "sspilib.raw._credential_attributes",
    "sspilib.raw._message",
    "sspilib.raw._ntstatus",
    "sspilib.raw._security_buffer",
    "sspilib.raw._security_context",
    "sspilib.raw._security_package",
    "sspilib.raw._text",
    "sspilib.raw._winerror",
]

cli = Analysis(["cli_entry.py"], pathex=[str(ROOT)], datas=DATAS, hiddenimports=HIDDEN)
svc = Analysis(["service_entry.py"], pathex=[str(ROOT)], datas=DATAS,
               hiddenimports=HIDDEN + ["win32timezone"])

tray = Analysis(["tray_entry.py"], pathex=[str(ROOT)], datas=DATAS,
                hiddenimports=HIDDEN + ["pystray._win32",
                                        # CONN-7g: the window (pywebview on WebView2).
                                        "webview.platforms.winforms",
                                        "webview.platforms.edgechromium",
                                        "clr"])

cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True,
              name="tally_bridge", console=True)
svc_exe = EXE(PYZ(svc.pure), svc.scripts, [], exclude_binaries=True,
              name="tally_bridge_service", console=True)

tray_exe = EXE(PYZ(tray.pure), tray.scripts, [], exclude_binaries=True,
               name="tally_bridge_tray", console=False)

COLLECT(cli_exe, cli.binaries, cli.datas, svc_exe, svc.binaries, svc.datas,
        tray_exe, tray.binaries, tray.datas, name="TallyBridge")
