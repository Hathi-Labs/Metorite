# PyInstaller spec of the macOS app of the connector (CONN-3b, task 5630).
# One bundle, "<Brand> Connector.app", with two programs in Contents/MacOS:
# tally_bridge_tray (the menu-bar icon, and the program that a double click
# starts) and tally_bridge (the command line, which also serves). Python and
# every library are bundled. Run it through installer/macos/build_macos.sh.
#
# The build carries no Developer ID signature. PyInstaller adds the ad-hoc
# signature that Apple silicon needs to run a program at all.
import os
import sys
from pathlib import Path

MACOS = Path(SPECPATH)
ROOT = MACOS.parent.parent
sys.path.insert(0, str(ROOT))

from tally_bridge import __version__  # noqa: E402
from tally_bridge.brand import DEFAULT_BRAND, PRODUCT_NAMES  # noqa: E402

STATIC = (str(ROOT / "tally_bridge" / "setup" / "static"), "tally_bridge/setup/static")
# AROH-3d (task 4272): build_macos.sh -b writes the default brand of this build
# into this file. tally_bridge.brand reads it when no setting names a brand.
BRAND_DEFAULT = ROOT / "tally_bridge" / "brand_default.txt"
BRAND = BRAND_DEFAULT.read_text(encoding="utf-8").strip() if BRAND_DEFAULT.exists() else DEFAULT_BRAND
APP_NAME = f"{PRODUCT_NAMES[BRAND]} Connector"
VERSION = os.environ.get("CONNECTOR_VERSION") or __version__
# CONN-7c: build_macos.sh -l writes the LINK_URL default here.
LINK_DEFAULT = ROOT / "tally_bridge" / "link_url_default.txt"
# The uninstall script lands in Contents/Resources, so the person has it.
DATAS = [STATIC, (str(MACOS / "uninstall.sh"), ".")] + [
    (str(f), "tally_bridge") for f in (BRAND_DEFAULT, LINK_DEFAULT) if f.exists()
]
HIDDEN = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
]

# The command line has one entry script for both systems. The menu-bar program
# has its own (CONN-3c fills it in).
cli = Analysis([str(ROOT / "installer" / "cli_entry.py")], pathex=[str(ROOT)], datas=DATAS,
               hiddenimports=HIDDEN)
tray = Analysis([str(MACOS / "menubar_entry.py")], pathex=[str(ROOT)], datas=DATAS,
                hiddenimports=HIDDEN + ["pystray._darwin"])

cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True,
              name="tally_bridge", console=True, target_arch="arm64")
tray_exe = EXE(PYZ(tray.pure), tray.scripts, [], exclude_binaries=True,
               name="tally_bridge_tray", console=False, target_arch="arm64")

folder = COLLECT(tray_exe, tray.binaries, tray.datas, cli_exe, cli.binaries, cli.datas,
                 name="ConnectorMacos")

BUNDLE(
    folder,
    name=f"{APP_NAME}.app",
    bundle_identifier=f"com.{BRAND}.connector",
    version=VERSION,
    info_plist={
        "CFBundleExecutable": "tally_bridge_tray",
        "CFBundleShortVersionString": VERSION,
        "CFBundleVersion": VERSION,
        # A menu-bar program: no Dock icon.
        "LSUIElement": True,
        # PyInstaller sets this to True when the last program has a console, and
        # a background-only app can show no menu-bar icon.
        "LSBackgroundOnly": False,
        # PyInstaller leaves this out for the same reason. A sharp menu-bar icon.
        "NSHighResolutionCapable": True,
    },
)
