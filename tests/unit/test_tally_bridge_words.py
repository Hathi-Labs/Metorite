"""LCJ-2b (task 5852): the words of the setup page and the tray.

The fence is ``test_no_banned_word_shows_on_the_setup_page_or_the_tray``. It
reads the text that a person sees. That text is the visible words of
``setup.html``, the sentences in ``setup.js``, and the sentences in the Python
modules that feed the page and the tray. A sentence must not say "local
connector", "pair", "registry name", "link", "MCP" or "port". Three lines
keep a word, because they are inside the own instruction of a step.
Mutation: put "Pair a local connector" in a sentence of ``setup.js`` and the
fence goes red.
"""

from __future__ import annotations

import ast
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge import brand  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore, new_token, token_sha256  # noqa: E402
from tally_bridge.settings import FileSettingsStore, LiveSettings  # noqa: E402
from tally_bridge.transport import build_address_app  # noqa: E402

PKG = ROOT / "tally_bridge"
STATIC = PKG / "setup" / "static"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
KEY = new_token()

BANNED = re.compile(
    r"local connector|\bpair\w*|registry name|\blinks?\b|\blinked\b|\bunlink\w*|\bMCP\b|\bports?\b",
    re.I,
)

#: The sentences that keep a banned word, each inside the own instruction of a
#: step. The Tally step says "port 9000". The Business Central form has a Port
#: field, its note and its error, because the customer types that number.
KEPT = (
    "Port",
    "7048 is the usual port of Business Central. Ask your Business Central admin to confirm it.",
    "The port is a number from 1 to 65535.",
    "Set it to Server or Both, on port 9000.",
    # The name of a program and a command line. A log reads the exception. No
    # person sees them.
    "setup-link",
)

#: The Python modules whose sentences reach the page or the tray.
PY_FILES = (
    "setup/routes.py",
    "setup/bc_routes.py",
    "transport/link/controller.py",
    "transport/link/api.py",
    "transport/link/protocol.py",
    "transport/link/pairing.py",
    "tray/app.py",
    "tray/window.py",
    "tray/status.py",
    "plugins/catalog.py",
)


class _Text(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        self._skip = tag in ("script", "style")
        for name, value in attrs:
            if name in ("placeholder", "aria-label", "title") and value:
                self.out.append(value)

    def handle_endtag(self, tag):
        self._skip = False

    def handle_data(self, data):
        if not self._skip and data.strip():
            self.out.append(data.strip())


def _html_sentences() -> list[str]:
    parser = _Text()
    parser.feed((STATIC / "setup.html").read_text(encoding="utf-8"))
    # A sentence can break at a tag: join the pieces of one paragraph.
    page = re.sub(
        r"<[^>]+>",
        "",
        re.sub(
            r"<(script|style).*?</\1>",
            "",
            (STATIC / "setup.html").read_text(encoding="utf-8"),
            flags=re.S,
        ),
    )
    lines = [" ".join(line.split()) for line in page.splitlines() if line.strip()]
    return parser.out + lines


def _js_sentences() -> list[str]:
    text = (STATIC / "setup.js").read_text(encoding="utf-8")
    text = re.sub(r"//[^\n]*", "", text)
    found = re.findall(r'"((?:[^"\\\n]|\\.)*)"', text)
    # A sentence has a space. Ids, routes and keys do not.
    return [s for s in found if " " in s]


def _py_sentences(rel: str) -> list[str]:
    tree = ast.parse((PKG / rel).read_text(encoding="utf-8"))
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                skip.add(id(body[0].value))
        # A log line is for an engineer, and so is an exception that a log takes.
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in ("info", "warning", "error", "exception", "debug")
        ):
            for sub in ast.walk(node):
                skip.add(id(sub))
    out = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skip
            and " " in node.value.strip()
            and not node.value.startswith(("http", "/"))
        ):
            out.append(" ".join(node.value.split()))
    return out


def _all_sentences() -> list[tuple[str, str]]:
    rows = [("setup.html", s) for s in _html_sentences()]
    rows += [("setup.js", s) for s in _js_sentences()]
    for rel in PY_FILES:
        rows += [(rel, s) for s in _py_sentences(rel)]
    return rows


def test_no_banned_word_shows_on_the_setup_page_or_the_tray():
    bad = []
    for where, sentence in _all_sentences():
        if not BANNED.search(sentence):
            continue
        if any(kept in sentence or sentence in kept for kept in KEPT):
            continue
        bad.append(f"{where}: {sentence}")
    assert not bad, "\n".join(bad)


def test_the_fence_reads_real_text():
    """A fence that reads nothing passes. These words must be in what it reads."""
    sentences = [s for _, s in _all_sentences()]
    assert any("Welcome" in s for s in sentences)
    assert any("Keep it running" in s for s in sentences)
    assert any("Open one in TallyPrime" in s for s in sentences)
    assert any("Ask your administrator for help" in s for s in sentences)
    assert any(s == "Open setup" or s == "TallyPrime is closed" for s in sentences)


def _page(tmp_path, monkeypatch, raw: str) -> str:
    monkeypatch.delenv("BRAND", raising=False)
    monkeypatch.setattr(brand, "_build_default", lambda: "")
    store = FileSettingsStore(tmp_path / "settings.json")
    live = LiveSettings(store.load())
    secrets = MemorySecretStore(None, token_sha256(KEY))

    class _Reader:
        async def is_up(self) -> bool:
            return False

    app = build_address_app(live, secrets, _Reader(), store)
    brand.use_setting(raw)
    try:
        with TestClient(app, base_url=BASE) as c:
            return c.get(f"/setup?k={KEY}").text
    finally:
        brand.use_setting("")


@pytest.mark.parametrize(
    "raw,name,other", [("metorite", "Metorite", "Aroh"), ("aroh", "Aroh", "Metorite")]
)
def test_the_welcome_line_and_the_other_lines_take_the_brand_word(
    tmp_path, monkeypatch, raw, name, other
):
    page = _page(tmp_path, monkeypatch, raw)
    assert f"to {name} in a few minutes.</p>" in page
    assert f"<h1>What may {name} read?</h1>" in page
    assert f"{name} reads only the companies that you tick." in page
    assert other not in page


def test_the_keep_running_switches_start_on():
    """Mutation: show the saved False when nothing is chosen → red. The page
    draws both switches ON until the person saves, or until a saved ON value
    comes back. A saved choice of this session wins, so a switch turned off
    stays off."""
    script = (STATIC / "setup.js").read_text(encoding="utf-8")
    assert 'recall("machine-chosen") === "1"' in script
    assert '$("machine-start").checked = chosen ? !!m.start_tally_at_signin : true;' in script
    assert '$("machine-awake").checked = chosen ? !!m.keep_awake : true;' in script
    assert 'remember("machine-chosen", "1");' in script
    page = (STATIC / "setup.html").read_text(encoding="utf-8")
    assert "Both switches are on." in page
    assert "was found at" in page and "An administrator sets" not in page
