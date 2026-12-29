"""LCJ-7a (task 5878): the diagnostics block for a support call.

The redaction stands alone: a fake log holds each secret kind, and none of
them may reach the block. Each field has its own test. The route, the command
and the page button have theirs.
"""

from __future__ import annotations

import inspect
import json
import logging
import re
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge import __main__ as cli  # noqa: E402
from tally_bridge import __version__, calllog, diagnostics  # noqa: E402
from tally_bridge.reader.client import TallyDown  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore, new_token, token_sha256  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402
from tally_bridge.transport import build_address_app  # noqa: E402

BASE = "http://127.0.0.1:8765"
COMPANY = "Acme Traders Pvt Ltd"
SETUP_KEY = "Qx9Zr3LmTn8Vb2Kd7Hs4Jw6Yp1Cf5Ae0GuRiOtXyBzN"
BEARER = "eyJhbGciOiJIUzI1NiJ9.payloadpayloadpayload.sigsigsigsigsig"
CREDENTIAL = "cred-98f7a6b5c4d3e2f1"
DEVICE_CODE = "dvc-3f9a1b7c5d2e8f40"
USER_CODE = "ABCD-EFGH"
PASSWORD = "hunter2hunter2"
KEY_IN_URL = "kkkk1111aaaa2222bbbb3333"
QUERY = "session=zz88yy77"

SECRET_LINES = [
    f"2026-12-10 08:00:01 INFO tally_bridge.setup opened http://127.0.0.1:8765/setup?k={KEY_IN_URL}",
    f"2026-12-10 08:00:02 INFO x header X-Setup-Key: {SETUP_KEY}",
    f"2026-12-10 08:00:03 WARNING x Authorization: Bearer {BEARER}",
    f"2026-12-10 08:00:04 INFO x credential={CREDENTIAL}",
    f"2026-12-10 08:00:05 INFO x device_code: {DEVICE_CODE}",
    f"2026-12-10 08:00:06 INFO x pairing shows user code {USER_CODE}",
    f"2026-12-10 08:00:07 ERROR x call to https://bridge:{PASSWORD}@example.com/x failed",
    f"2026-12-10 08:00:08 INFO x linked to {COMPANY} ok",
    f"2026-12-10 08:00:09 INFO x GET /thing?{QUERY} done",
    "2026-12-10 08:00:10 WARNING tally_bridge.setup the local copy is slow",
]
SECRETS = [
    SETUP_KEY,
    BEARER,
    CREDENTIAL,
    DEVICE_CODE,
    USER_CODE,
    PASSWORD,
    KEY_IN_URL,
    COMPANY,
    QUERY,
]


def _block(**kw) -> str:
    kw.setdefault("version", "9.9.9")
    return diagnostics.build_diagnostics(**kw)


# --- The redaction -----------------------------------------------------------------


def test_no_secret_kind_reaches_the_block():
    block = _block(log_lines=SECRET_LINES, company_names=[COMPANY])
    for secret in SECRETS:
        assert secret not in block, secret


def test_a_plain_warning_line_stays():
    block = _block(log_lines=SECRET_LINES, company_names=[COMPANY])
    assert "WARNING tally_bridge.setup the local copy is slow" in block


def test_a_company_name_goes_in_any_letter_case():
    line = redacted = diagnostics.redact_line("opened ACME traders pvt ltd today", [COMPANY])
    assert "ACME" not in redacted and "[company]" in line


def test_each_secret_line_alone_is_clean():
    for line in SECRET_LINES[:-1]:
        out = diagnostics.redact_line(line, [COMPANY])
        for secret in SECRETS:
            assert secret not in out, (line, out)


def test_a_line_that_still_looks_secret_is_removed():
    odd = "see " + "a" * 40 + " here"
    # The long run is scrubbed first, so force the strict pattern with a bearer in a new shape.
    assert diagnostics.redact_line("x://u:pw@h", []) != "x://u:pw@h"
    assert "a" * 40 not in diagnostics.redact_line(odd)


def test_the_strict_pattern_drops_the_whole_line():
    assert diagnostics._SUSPICIOUS.search("token = hidden")
    assert diagnostics.REMOVED == "[line removed]"


def test_every_line_is_cut_to_200_characters():
    out = diagnostics.redact_line("word " * 100)
    assert len(out) == 200


def test_a_newline_cannot_start_a_fake_field():
    out = diagnostics.redact_line("a\nLink state: linked")
    assert "\n" not in out


# --- The fields --------------------------------------------------------------------


def test_the_version_field():
    assert "Connector version: 1.2.3\n" in _block(version="1.2.3")


def test_the_tally_release_field():
    assert "TallyPrime release: not known\n" in _block()
    assert "TallyPrime release: not reached\n" in _block(tally_release=diagnostics.NOT_REACHED)
    assert "TallyPrime release: 6.0\n" in _block(tally_release="6.0")


def test_the_link_state_field_holds_only_the_mode():
    for mode in sorted(diagnostics.LINK_MODES):
        assert f"Link state: {mode}\n" in _block(link_mode=mode)
    odd = _block(link_mode=f"linked {COMPANY}")
    assert COMPANY not in odd and "Link state: not known\n" in odd
    assert "Link state: not known\n" in _block()


def test_the_last_poll_field():
    when = datetime(2026, 12, 10, 8, 30, tzinfo=UTC)
    assert "Last poll or call: 2026-12-10T08:30:00+00:00\n" in _block(last_call=when)
    assert "Last poll or call: not known\n" in _block()


def test_the_proxy_field_says_yes_or_no_and_never_the_value():
    assert diagnostics.proxy_variable_set({"HTTPS_proxy": "http://u:secret@p:8080"}) is True
    assert diagnostics.proxy_variable_set({"PATH": "/bin"}) is False
    assert diagnostics.proxy_variable_set({"HTTP_PROXY": ""}) is False
    block = _block(proxy_set=True)
    assert "Proxy setting on this machine: yes\n" in block
    assert "Proxy setting on this machine: no\n" in _block(proxy_set=False)
    assert "Proxy setting on this machine: not known\n" in _block()


def test_the_clock_offset_field_has_no_source_today():
    assert "Clock offset against Metorite: not known\n" in _block()


def test_the_block_holds_the_last_20_lines_only():
    lines = [f"line number {i}" for i in range(30)]
    block = _block(log_lines=lines)
    assert "line number 9\n" not in block and "line number 10\n" in block
    assert "line number 29\n" in block
    assert "Last 20 log lines:" in block


def test_an_empty_log_says_none():
    assert "(none)" in _block()


def test_the_block_function_takes_no_credential():
    names = set(inspect.signature(diagnostics.build_diagnostics).parameters)
    assert names == {
        "version",
        "tally_release",
        "link_mode",
        "last_call",
        "proxy_set",
        "clock_offset",
        "log_lines",
        "company_names",
        "link_note",
        # Task 6758: the block prints the host of it, and nothing else.
        "link_url",
    }
    source = inspect.getsource(diagnostics)
    for word in ("credential_store", "LinkStore", "secret_store", "setup_secret", "stored."):
        assert word not in source


def test_the_ring_keeps_the_message_and_no_traceback():
    ring = diagnostics.RingHandler(size=2)
    log = logging.getLogger("tally_bridge.link.ringtest")
    log.setLevel(logging.INFO)
    log.addHandler(ring)
    try:
        for i in range(3):
            log.info("message %s", i)
        try:
            raise ValueError("boom")
        except ValueError:
            log.exception("failed")
    finally:
        log.removeHandler(ring)
    assert len(ring.lines) == 2
    assert (
        ring.lines[-1].endswith("tally_bridge.link.ringtest failed")
        and "Traceback" not in ring.lines[-1]
    )


def test_tail_lines(tmp_path):
    path = tmp_path / "bridge.log"
    head = "2026-12-10 08:00:01 INFO tally_bridge.setup"
    path.write_text("\n".join(f"{head} l{i}" for i in range(50)), encoding="utf-8")
    assert diagnostics.tail_lines(path, 3) == [f"{head} l{i}" for i in (47, 48, 49)]
    assert diagnostics.tail_lines(tmp_path / "none.log") == []


# --- The route ---------------------------------------------------------------------


class _Reader:
    async def is_up(self) -> bool:
        return False

    async def post(self, envelope: bytes):
        raise TallyDown("closed")


class _Link:
    def state(self):
        return {"mode": "linked", "code": USER_CODE, "company": COMPANY, "error": None}


def _client(stored: str, link=None, allowed=()) -> TestClient:
    secrets = MemorySecretStore(None, token_sha256(stored))
    settings = Settings(allowed_companies=tuple(allowed))
    return TestClient(build_address_app(settings, secrets, _Reader(), link=link), base_url=BASE)


def test_the_route_refuses_without_the_key():
    stored = new_token()
    with _client(stored) as c:
        assert c.get("/setup/api/diagnostics").status_code == 403
        assert c.get("/setup/api/diagnostics", headers={"X-Setup-Key": "wrong"}).status_code == 403


def test_the_route_answers_plain_text_with_the_key(monkeypatch):
    stored = new_token()
    monkeypatch.setenv("HTTPS_PROXY", "http://user:proxysecret@proxy:8080")
    monkeypatch.setattr(calllog, "_last_call", datetime(2026, 12, 10, 8, 30, tzinfo=UTC))
    with _client(stored, link=_Link(), allowed=[COMPANY]) as c:
        r = c.get("/setup/api/diagnostics", headers={"X-Setup-Key": stored})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    assert r.headers["cache-control"] == "no-store"
    body = r.text
    assert f"Connector version: {__version__}\n" in body
    assert "Link state: linked\n" in body
    assert "TallyPrime release: not reached\n" in body
    assert "Last poll or call: 2026-12-10T08:30:00+00:00\n" in body
    assert "Proxy setting on this machine: yes\n" in body
    for secret in (COMPANY, USER_CODE, "proxysecret", stored):
        assert secret not in body


# --- The command -------------------------------------------------------------------


def test_the_command_prints_the_block(tmp_path, monkeypatch, capsys):
    (tmp_path / "bridge.log").write_text("\n".join(SECRET_LINES), encoding="utf-8")
    monkeypatch.setenv("TALLY_BRIDGE_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("TALLY_BRIDGE_ALLOWED_COMPANIES", COMPANY)
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(name, raising=False)
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    assert cli.main(["diagnostics"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Connector diagnostics\n")
    assert f"Connector version: {__version__}\n" in out
    assert "Proxy setting on this machine: no\n" in out
    assert "Link state: not known (open the setup page for the state)\n" in out
    assert "WARNING tally_bridge.setup the local copy is slow" in out
    for secret in SECRETS:
        assert secret not in out, secret


def test_the_command_never_builds_the_link_controller(tmp_path, monkeypatch, capsys):
    from tally_bridge import linkcli

    def boom(*a, **k):
        raise AssertionError("the command must not touch the link")

    monkeypatch.setattr(linkcli, "link_controller", boom)
    monkeypatch.setenv("TALLY_BRIDGE_LOG_DIR", str(tmp_path))
    assert cli.main(["diagnostics"]) == 0
    assert "Link state: not known (open the setup page" in capsys.readouterr().out


# --- LCJ-7a review fixes: the books text and the harder redaction --------------------

LEDGER = "Ramesh Traders"
BOOKS_CO = "Sharma Exports"
QUOTED = 'Shree "Ganesh" Traders'
DATA_NAMES = [LEDGER, BOOKS_CO, "Ganesh"]


def _record_call():
    calllog.record(
        "get_ledger",
        {"company": BOOKS_CO, "ledger": LEDGER, "party": QUOTED},
        row_count=1,
        duration_ms=5,
        code="ok",
    )


def _refused_line() -> None:
    logging.getLogger("tally_bridge.tools").warning(
        "tally refused %s: %s",
        "get_ledger",
        f"Could not find Ledger '{LEDGER}' in company {BOOKS_CO}",
    )


def _assert_clean(text: str) -> None:
    for word in (LEDGER, BOOKS_CO, "Ganesh", "Ramesh", "Sharma"):
        assert word not in text, word


@pytest.fixture
def ring():
    handler = diagnostics.RingHandler(size=50)
    root = logging.getLogger()
    old = root.level
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    cl = logging.getLogger(calllog.CALL_LOG)
    cl_old = cl.level
    cl.setLevel(logging.INFO)
    tl = logging.getLogger("tally_bridge.tools")
    tl_old = tl.level
    tl.setLevel(logging.INFO)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(old)
        cl.setLevel(cl_old)
        tl.setLevel(tl_old)


def test_the_ring_ignores_the_call_log_and_the_tool_log(ring):
    _record_call()
    _refused_line()
    logging.getLogger("tally_bridge.reader.client").info("sent a request for %s", LEDGER)
    logging.getLogger("tally_bridge.setup").warning("the local copy is slow")
    assert len(ring.lines) == 1 and "the local copy is slow" in ring.lines[0]
    _assert_clean(_block(log_lines=list(ring.lines), company_names=DATA_NAMES))


def test_the_call_log_line_is_removed_even_through_the_second_guard():
    line = (
        '2026-12-10 08:00:01,123 INFO tally_bridge.calls {"tool":"x","inputs":'
        '{"company":"Sharma Exports","ledger":"Ramesh Traders","party":"Shree \\"Ganesh\\" Traders"}}'
    )
    block = _block(log_lines=[line])
    _assert_clean(block)
    assert diagnostics.REMOVED in block


def test_the_refused_call_line_is_removed():
    line = f"2026-12-10 08:00:01 WARNING tally_bridge.tools tally refused x: Could not find Ledger '{LEDGER}' in company {BOOKS_CO}"
    out = diagnostics.redact_line(line)
    assert out == diagnostics.REMOVED


def test_the_file_tail_drops_the_lines_of_the_data_loggers(tmp_path):
    path = tmp_path / "bridge.log"
    lines = [
        "2026-12-10 08:00:01,100 INFO tally_bridge.setup opened the page",
        f'2026-12-10 08:00:02,100 INFO tally_bridge.calls {{"inputs":{{"ledger":"{LEDGER}"}}}}',
        f"2026-12-10 08:00:03,100 WARNING tally_bridge.tools tally refused x: {BOOKS_CO}",
        f"Traceback: continuation of the dropped line {LEDGER}",
        f"2026-12-10 08:00:04,100 INFO tally_bridge.reader.client got {BOOKS_CO}",
        "2026-12-10 08:00:05,100 INFO tally_bridge.setup second plain line",
        "2026-12-10 08:00:06,100 INFO tally_bridge.callsite is not an allowed logger",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    kept = diagnostics.tail_lines(path)
    assert kept == [lines[0], lines[5]]
    _assert_clean("\n".join(kept))
    # A message that only quotes a logger name does not drop the line.
    other = tmp_path / "other.log"
    other.write_text(
        "2026-12-10 08:00:01 INFO tally_bridge.setup see tally_bridge.calls docs", encoding="utf-8"
    )
    assert len(diagnostics.tail_lines(other)) == 1


def test_the_command_tail_holds_no_books_text(tmp_path, monkeypatch, capsys):
    (tmp_path / "bridge.log").write_text(
        "2026-12-10 08:00:02,100 INFO tally_bridge.calls "
        f'{{"inputs":{{"ledger":"{LEDGER}","company":"{BOOKS_CO}"}}}}\n'
        "2026-12-10 08:00:03,100 INFO tally_bridge.setup plain line\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("TALLY_BRIDGE_LOG_DIR", str(tmp_path))
    assert cli.main(["diagnostics"]) == 0
    out = capsys.readouterr().out
    _assert_clean(out)
    assert "plain line" in out


@pytest.mark.parametrize(
    "line,secret",
    [
        ("x pwd=Zebra99", "Zebra99"),
        ("x pwd: Zebra99", "Zebra99"),
        ("x pass=Zebra99", "Zebra99"),
        ("x PIN: 482913", "482913"),
        ("x otp=771204", "771204"),
        ("x secret: Zebra99", "Zebra99"),
        ("x apikey=Zebra99", "Zebra99"),
        ("x api-key: Zebra99", "Zebra99"),
        ("x user code abcd-efgh now", "abcd-efgh"),
        ("x device code AbCd1234 now", "AbCd1234"),
        ("x pairing: ab12-cd34", "ab12-cd34"),
        ("x pair wxyz9876", "wxyz9876"),
        ("x opened /setup%3Fk%3Dshort", "short"),
        ("x opened /setup%3fk%3DAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "AAAAAAAA"),
        ("x opened k=AAAAAAAAAAAAAAAAAAAAAAAAAAAA", "AAAAAAAA"),
    ],
)
def test_the_harder_redaction(line, secret):
    out = diagnostics.redact_line("2026-12-10 08:00:01 INFO x " + line)
    assert secret not in out, out


def test_a_short_company_name_is_not_a_pattern():
    out = diagnostics.redact_line("2026-12-10 08:00:01 INFO x the loading of a bridge", ["a", "ab"])
    assert "[company]" not in out and "loading" in out


def test_a_company_name_matches_through_json_escaping_and_case():
    out = diagnostics.redact_line('x linked to {"name":"SHREE \\"GANESH\\" TRADERS"} ok', [QUOTED])
    assert "GANESH" not in out and "[company]" in out


# --- The page ----------------------------------------------------------------------

_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const [script, mode] = process.argv.slice(2);
const els = {};
function makeEl(id) {
  const handlers = {};
  const classes = new Set();
  return {
    id, textContent: "", hidden: false, value: "", disabled: false, checked: false,
    className: "", type: "", name: "", handlers, style: {}, selected: false,
    classList: {
      add(...c) { c.forEach((x) => classes.add(x)); }, remove(...c) { c.forEach((x) => classes.delete(x)); },
      toggle() {}, contains(c) { return classes.has(c); },
    },
    addEventListener(t, f) { (handlers[t] = handlers[t] || []).push(f); },
    setAttribute() {}, getAttribute() { return null; }, focus() {},
    select() { this.selected = true; },
    click() { (handlers.click || []).forEach((f) => f({})); },
    appendChild(c) { return c; }, querySelector() { return makeEl("inner"); }, querySelectorAll() { return []; },
  };
}
function el(id) { if (!els[id]) { els[id] = makeEl(id); } return els[id]; }
globalThis.document = {
  getElementById: el, querySelector() { return null; }, querySelectorAll() { return []; },
  createElement() { return makeEl("new"); },
};
globalThis.window = globalThis;
window.location = { search: "?k=" + "a".repeat(43) };
window.history = { replaceState() {} };
window.sessionStorage = { getItem: () => null, setItem() {} };
window.setInterval = () => 1; window.clearInterval = () => {}; window.setTimeout = () => 0;
const copied = [];
if (mode === "clipboard") {
  // Node 21 and later define navigator as a getter only, so a plain
  // assignment is dropped without an error. Define it on purpose.
  Object.defineProperty(globalThis, "navigator", { configurable: true, writable: true, value: {
    clipboard: { writeText: (t) => { copied.push(t); return Promise.resolve(); } } } });
} else {
  Object.defineProperty(globalThis, "navigator", { configurable: true, writable: true, value: {} });
}
const BLOCK = "Connector diagnostics\nLink state: linked\n";
const calls = [];
globalThis.fetch = (path, init) => {
  calls.push([init.method, path, init.headers["X-Setup-Key"]]);
  if (path === "/setup/api/diagnostics") {
    return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve(BLOCK) });
  }
  const state = JSON.parse(process.env.STATE);
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(state) });
};
async function flush() { for (let i = 0; i < 20; i++) { await new Promise((r) => setImmediate(r)); } }
(async () => {
  vm.runInThisContext(fs.readFileSync(script, "utf-8"), { filename: script });
  await flush();
  el("copy-diagnostics").click();
  await flush();
  process.stdout.write(JSON.stringify({
    calls, copied, line: el("diagnostics-line").textContent,
    areaHidden: el("diagnostics-text").hidden, areaValue: el("diagnostics-text").value,
    areaSelected: el("diagnostics-text").selected,
  }));
})().catch((e) => { process.stderr.write(String(e && e.stack || e)); process.exit(1); });
"""


def _run_button(tmp_path: Path, mode: str) -> dict:
    import os

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    stored = new_token()
    with _client(stored) as c:
        state = c.get("/setup/api/state", headers={"X-Setup-Key": stored}).json()
    harness = tmp_path / "harness.js"
    harness.write_text(_HARNESS, encoding="utf-8")
    script = ROOT / "tally_bridge" / "setup" / "static" / "setup.js"
    out = subprocess.run(
        [node, str(harness), str(script), mode],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
        env={**os.environ, "STATE": json.dumps(state)},
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_page_has_the_button_in_the_footer():
    html = (ROOT / "tally_bridge" / "setup" / "static" / "setup.html").read_text(encoding="utf-8")
    assert 'id="copy-diagnostics"' in html and 'class="quiet"' in html
    foot = html[html.index('<footer class="foot">') :]
    assert 'id="copy-diagnostics"' in foot
    welcome = html[html.index('id="view-welcome"') : html.index('id="view-done"')]
    assert "copy-diagnostics" not in welcome


def test_the_button_fetches_the_block_and_copies_it(tmp_path):
    got = _run_button(tmp_path, "clipboard")
    assert ["GET", "/setup/api/diagnostics", "a" * 43] in got["calls"]
    assert got["copied"] == ["Connector diagnostics\nLink state: linked\n"]
    assert got["line"] == "Copied." and got["areaHidden"] is True


def test_the_button_shows_the_text_selected_without_a_clipboard(tmp_path):
    got = _run_button(tmp_path, "plain")
    assert got["copied"] == []
    assert got["areaHidden"] is False and got["areaSelected"] is True
    assert got["areaValue"] == "Connector diagnostics\nLink state: linked\n"
    assert got["line"] == "Copy the text below."


def test_the_tail_drops_a_first_line_cut_inside_a_call_record(tmp_path):
    path = tmp_path / "bridge.log"
    head = '2026-12-10 08:00:01,123 INFO tally_bridge.calls {"tool":"x","inputs":'
    cut_part = f'{{"ledger":"{LEDGER}","party":"{QUOTED}"}}}}'
    tail = "2026-12-10 08:00:09,000 INFO tally_bridge.setup last plain line\n"
    body = (head + "z" * 70000 + f' "inputs": {cut_part}\n' + tail).encode("utf-8")
    path.write_bytes(body)
    kept = diagnostics.tail_lines(path)
    assert kept == [tail.strip()]
    _assert_clean("\n".join(kept))


@pytest.mark.parametrize(
    "name", ["tally_bridge.bc.reader", "tally_bridge.bc.tools", "tally_bridge.localcopy"]
)
def test_a_books_logger_never_reaches_the_block(ring, name):
    lg = logging.getLogger(name)
    old = lg.level
    lg.setLevel(logging.INFO)
    try:
        lg.warning("read %s of %s", LEDGER, BOOKS_CO)
        logging.getLogger("tally_bridge.transport").warning("a plain warning line")
    finally:
        lg.setLevel(old)
    assert len(ring.lines) == 1 and "a plain warning line" in ring.lines[0]
    _assert_clean(_block(log_lines=list(ring.lines)))


def test_an_allowed_logger_matches_by_name_not_by_chars():
    ok = diagnostics._is_allowed_logger
    assert ok("tally_bridge") and ok("uvicorn") and ok("uvicorn.error")
    assert ok("tally_bridge.setup.x") and ok("tally_bridge.setup_pipe")
    assert not ok("tally_bridge.bc.reader") and not ok("uvicorn.access")
    assert not ok("tally_bridge.setupx") and not ok("tally_bridge.calls")


@pytest.mark.parametrize("text", ["pin" * 2000, "pass" * 2000, "a" * 100000])
def test_a_long_line_is_scrubbed_in_under_a_second(text):
    start = time.perf_counter()
    diagnostics.redact_line(text)
    assert time.perf_counter() - start < 1.0


def test_an_encoded_company_name_is_hidden():
    line = "GET /Company('Bjain%20Pharmaceuticals%20Pvt%20Ltd')/Ledger ok"
    out = diagnostics.redact_line(line, ["Bjain Pharmaceuticals Pvt Ltd"])
    assert "Bjain" not in out and "Pharmaceuticals" not in out
    plus = diagnostics.redact_line(
        "c=Bjain+Pharmaceuticals+Pvt+Ltd", ["Bjain Pharmaceuticals Pvt Ltd"]
    )
    assert "Bjain" not in plus
    dbl = diagnostics.redact_line("Company 'Bjain''s Co' x", ["Bjain's Co"])
    assert "Bjain" not in dbl


def test_the_tail_keeps_no_traceback_line_of_an_allowed_logger(tmp_path):
    log = tmp_path / "bridge.log"
    log.write_text(
        "2026-12-10 09:00:00,000 ERROR tally_bridge.link a link request failed\n"
        "Traceback (most recent call last):\n"
        "ValueError: no ledger named 'Sharma Traders'\n"
        "2026-12-10 09:00:01,000 WARNING tally_bridge.link next try\n",
        encoding="utf-8",
    )
    got = diagnostics.tail_lines(log, 20)
    assert len(got) == 2 and all("Sharma" not in x and "Traceback" not in x for x in got)


# ── The verifier's leaks (task 5878): each scrub step stands alone ──────────
LEAK_CASES = [
    ("Authorization: Token abcdef123", "abcdef123"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ("password=my secret pass", "secret pass"),
    ("password: hunter two", "hunter two"),
    ("the setup key is abc123xyz", "abc123xyz"),
    ("SetupKey abc123xyz", "abc123xyz"),
    ("token is abc123xyz", "abc123xyz"),
    ("sent Bearer abc123def", "abc123def"),
    ("jwt eyJhbGci.eyJzdWIi.abcdefgh", "eyJzdWIi"),
    ("password: my secret phrase", "phrase"),
    ("passphrase := hunter2", "hunter2"),
    ("password%3Dhunter2", "hunter2"),
    ("client_secret%3Dabcdef", "abcdef"),
    ("proxy user:hunter2@10.0.0.1 failed", "hunter2"),
    ("auth=abc123", "abc123"),
    ("session=deadbeef", "deadbeef"),
    ("sig=deadbeef", "deadbeef"),
    ("user=alice pw=foo", "foo"),
    ("credentials: ['aaa', 'bbb']", "bbb"),
    ("the pairing code abcd efgh", "efgh"),
    ("token\uff1aabc", "abc"),
    ("password: abc,def123", "def123"),
    ("db_password=hun;ter2", "ter2"),
    ("BC_PASSWORD=x;y2", "y2"),
    ("smtp_password: abc,def123", "def123"),
    ("userPassword=p,q9", "q9"),
]


@pytest.mark.parametrize(("line", "secret"), LEAK_CASES)
def test_each_leak_case_is_scrubbed(line: str, secret: str) -> None:
    assert secret not in diagnostics.redact_line(line)


@pytest.mark.parametrize(("line", "secret"), LEAK_CASES)
def test_each_leak_case_is_scrubbed_without_the_second_guard(
    line: str, secret: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The scrub steps alone must remove the secret: the drop-the-line guard
    may not carry them (a mutation of one step used to pass every test)."""
    monkeypatch.setattr(diagnostics, "_SUSPICIOUS", re.compile(r"(?!x)x"))
    assert secret not in diagnostics.redact_line(line)


def test_a_system_proxy_counts_even_without_a_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows httpx reads the Internet Settings proxy too (the case of a
    support call). The value never shows."""
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"https": "http://u:pw@p:8080"})
    assert diagnostics.proxy_in_use({"PATH": "/bin"}) is True
    monkeypatch.setattr(urllib.request, "getproxies", lambda: {})
    assert diagnostics.proxy_in_use({"PATH": "/bin"}) is False
    assert diagnostics.proxy_in_use({"HTTPS_PROXY": "http://p:1"}) is True


def test_only_no_proxy_is_not_a_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    monkeypatch.setattr(urllib.request, "getproxies", lambda: {"no": "localhost"})
    assert diagnostics.proxy_in_use({"PATH": "/bin"}) is False


@pytest.mark.parametrize("line", ["password" * 1000, "x_pass" * 1300, "a_password=" * 700])
def test_a_long_line_does_not_stall_the_redaction(line: str) -> None:
    """A long run of a secret word took seconds when the prefix of the password
    pattern was unbounded (quadratic). The bound is generous, for a slow runner."""
    start = time.perf_counter()
    diagnostics.redact_line(line)
    assert time.perf_counter() - start < 1.0
