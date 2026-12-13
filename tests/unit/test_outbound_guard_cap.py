"""The answer cap and the time cap of a guard call (WS-MIR MIR-1a, SA6).

Spec: ``project-docs/specs/crm_connectors.md`` §4.1 (Egress) and §7.1 SA6.

* The default stays 64 KiB in 10 seconds for every caller that sets no cap.
* ``request_https`` and ``send`` take keyword-only ``max_bytes`` and
  ``total_s``. A value past ``MAX_ANSWER_CEILING`` or ``TOTAL_CEILING_S``, or
  off its type, raises ``ValueError`` before a lookup or a socket.
* ``total_s`` lifts both time caps: the deadline of ``request_https`` and the
  timeout of ``send``.
* With ``max_bytes``, the request asks for ``Accept-Encoding: identity``.
* ``request_https`` passes a cap to ``send`` only when the caller sets it, so
  an older double of ``send`` still serves every other caller.
* A scan: only files under ``crm_sources/salesforce/`` and the files of
  :data:`CAP_FILES` pass ``max_bytes`` or ``total_s`` to a guard call. One is
  ``connections/api_discovery.py`` (API-8a S4a, ``api_connections.md`` §2.14,
  OT16). Another is ``maps/openrouteservice.py``, the road route of STU-MAPS
  MAPS-2 D5 (task 6250): 2 MiB in 15 seconds. A plant in a copy proves that
  the scan sees it.

Every request passes the REAL guard over an ``httpx.MockTransport``. No test
needs DNS or a socket.
"""

from __future__ import annotations

import ast
import asyncio
import math
from pathlib import Path
from typing import Any

import httpx
import pytest
from gateway import outbound_guard as g

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps" / "services" / "gateway" / "gateway"
#: The one folder whose files may pass a cap.
CAP_DIR = "crm_sources/salesforce/"
#: The one file outside :data:`CAP_DIR` that may pass a cap: the fetch of an
#: OpenAPI document (API-8a S4a, 4 MiB in 20 seconds).
CAP_FILE = "connections/api_discovery.py"
#: The one egress seam of an API call (API-10c-P, task 5396). It passes the
#: raw cap of an op with a projection only: the gateway keeps the projected
#: fields of each row before the 64 KiB answer cap of the op
#: (``template.Projection.raw_cap``, at most ``template.MAX_RAW_CAP``).
EGRESS_FILE = "connections/api_egress.py"
#: The adapter of the road route (STU-MAPS MAPS-2 D5, task 6250). A route answer
#: with its line and its steps is larger than the 64 KiB default: 2 MiB in 15 s.
ROUTE_FILE = "maps/openrouteservice.py"
#: The files outside :data:`CAP_DIR` that may pass a cap.
CAP_FILES = frozenset({CAP_FILE, EGRESS_FILE, ROUTE_FILE})


def _allowed(found: str) -> bool:
    """True for a ``<file>:<line>`` of a file that may pass a cap. The file
    must be one of :data:`CAP_FILES` exactly, or under :data:`CAP_DIR`."""
    rel = found.rsplit(":", 1)[0]
    return rel in CAP_FILES or rel.startswith(CAP_DIR)

PUBLIC_IP = "93.184.216.34"
URL = "https://api.example.test/data"
REAL_CLIENT = httpx.AsyncClient


class _Chunks(httpx.AsyncByteStream):
    """A body that arrives in chunks of 16 KiB, as from a socket."""

    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self) -> Any:
        for at in range(0, len(self.body), 16 * 1024):
            yield self.body[at:at + 16 * 1024]


class Wire:
    """The mock transport under the real guard. It records each request and
    the keyword arguments of each client."""

    def __init__(self, body: bytes) -> None:
        self.body = body
        self.requests: list[httpx.Request] = []
        self.clients: list[dict[str, Any]] = []
        self.lookups: list[str] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, stream=_Chunks(self.body))


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> Wire:
    w = Wire(b"x" * (200 * 1024))

    def _resolve(host: str, port: int) -> list[str]:
        w.lookups.append(host)
        return [PUBLIC_IP]

    def _client(*args: Any, **kwargs: Any) -> httpx.AsyncClient:
        w.clients.append(dict(kwargs))
        kwargs["transport"] = httpx.MockTransport(w.handle)
        return REAL_CLIENT(*args, **kwargs)

    monkeypatch.setattr(g, "_resolve", _resolve)
    monkeypatch.setattr(g, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(httpx, "AsyncClient", _client)
    return w


# ── The default stays ───────────────────────────────────────────────────────


def test_the_default_constants_hold() -> None:
    assert g.MAX_ANSWER_BYTES == 64 * 1024
    assert g.TOTAL_TIMEOUT_S == 10.0
    assert g.MAX_ANSWER_CEILING == 8 * 1024 * 1024
    assert g.TOTAL_CEILING_S == 150.0


async def test_a_call_with_no_cap_reads_64_kib(wire: Wire) -> None:
    answer = await g.request_https("GET", URL)
    assert len(answer.body) == g.MAX_ANSWER_BYTES
    assert answer.cut is True
    target = await g.check_url(URL)
    sent = await g.send(target, "GET")
    assert len(sent.body) == g.MAX_ANSWER_BYTES and sent.cut is True


async def test_a_call_with_no_cap_keeps_its_own_encoding(wire: Wire) -> None:
    await g.request_https("GET", URL, headers={"Accept-Encoding": "gzip"})
    assert wire.requests[-1].headers["accept-encoding"] == "gzip"


async def test_a_call_with_no_cap_keeps_ten_seconds(wire: Wire) -> None:
    await g.request_https("GET", URL)
    timeout = wire.clients[-1]["timeout"]
    assert timeout.read == g.TOTAL_TIMEOUT_S


# ── A cap in its range ──────────────────────────────────────────────────────


async def test_a_cap_reads_the_whole_answer_under_it(wire: Wire) -> None:
    answer = await g.request_https("GET", URL, max_bytes=256 * 1024)
    assert len(answer.body) == 200 * 1024
    assert answer.cut is False


async def test_a_cap_cuts_an_answer_past_it(wire: Wire) -> None:
    wire.body = b"y" * (300 * 1024)
    answer = await g.request_https("GET", URL, max_bytes=256 * 1024)
    assert len(answer.body) == 256 * 1024
    assert answer.cut is True


async def test_a_cap_at_the_ceiling_is_allowed(wire: Wire) -> None:
    answer = await g.request_https(
        "GET", URL, max_bytes=g.MAX_ANSWER_CEILING, total_s=g.TOTAL_CEILING_S)
    assert len(answer.body) == 200 * 1024


async def test_a_cap_asks_for_no_coding(wire: Wire) -> None:
    await g.request_https("GET", URL, headers={"accept-encoding": "gzip"}, max_bytes=1024)
    sent = wire.requests[-1].headers
    assert sent.get_list("accept-encoding") == ["identity"]


async def test_total_s_lifts_both_time_caps(wire: Wire, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    real = asyncio.timeout

    def _timeout(delay: float | None) -> asyncio.Timeout:
        seen.append(float(delay or 0))
        return real(delay)

    monkeypatch.setattr(g.asyncio, "timeout", _timeout)
    await g.request_https("GET", URL, total_s=120)
    # The deadline of request_https and the timeout of send. The lookup of
    # check_url keeps its own 10 seconds.
    assert seen.count(120.0) == 2, seen
    assert wire.clients[-1]["timeout"].read == 120.0
    seen.clear()
    await g.request_https("GET", URL)
    assert 120.0 not in seen and set(seen) == {g.TOTAL_TIMEOUT_S}


# ── A cap out of its range ──────────────────────────────────────────────────

BAD_BYTES = [g.MAX_ANSWER_CEILING + 1, 0, -1, True, 1.5, "1024", 10**12]
BAD_SECONDS = [g.TOTAL_CEILING_S + 1, 0, -1, math.nan, math.inf, True, "10"]


@pytest.mark.parametrize("value", BAD_BYTES, ids=repr)
async def test_a_bad_max_bytes_raises_before_a_lookup_or_a_socket(wire: Wire, value: Any) -> None:
    with pytest.raises(ValueError, match="max_bytes"):
        await g.request_https("GET", URL, max_bytes=value)
    target = g.Target(url=httpx.URL(URL), host="api.example.test", ip=PUBLIC_IP)
    with pytest.raises(ValueError, match="max_bytes"):
        await g.send(target, "GET", max_bytes=value)
    assert wire.lookups == [] and wire.requests == [] and wire.clients == []


@pytest.mark.parametrize("value", BAD_SECONDS, ids=repr)
async def test_a_bad_total_s_raises_before_a_lookup_or_a_socket(wire: Wire, value: Any) -> None:
    with pytest.raises(ValueError, match="total_s"):
        await g.request_https("GET", URL, total_s=value)
    target = g.Target(url=httpx.URL(URL), host="api.example.test", ip=PUBLIC_IP)
    with pytest.raises(ValueError, match="total_s"):
        await g.send(target, "GET", total_s=value)
    assert wire.lookups == [] and wire.requests == [] and wire.clients == []


def test_the_caps_are_keyword_only() -> None:
    import inspect

    for fn in (g.request_https, g.send):
        params = inspect.signature(fn).parameters
        for name in ("max_bytes", "total_s"):
            assert params[name].kind is inspect.Parameter.KEYWORD_ONLY
            assert params[name].default is None


# ── request_https passes a cap only when it is set ──────────────────────────


async def test_an_older_double_of_send_still_serves_a_call_with_no_cap(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """The doubles in ``_api_call_fakes.py`` and ``test_agent_oauth_server.py``
    take no cap. A call that sets none must not pass one."""
    calls: list[str] = []

    async def old_send(target: g.Target, method: str, *, headers: Any = None,
                       content: Any = None, json: Any = None) -> g.Answer:
        calls.append(method)
        return g.Answer(status_code=200, body=b"{}")

    monkeypatch.setattr(g, "_resolve", lambda host, port: [PUBLIC_IP])
    monkeypatch.setattr(g, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(g, "send", old_send)
    answer = await g.request_https("GET", URL)
    assert answer.status_code == 200 and calls == ["GET"]


async def test_a_set_cap_reaches_send(monkeypatch: pytest.MonkeyPatch) -> None:
    got: list[dict[str, Any]] = []

    async def new_send(target: g.Target, method: str, **kwargs: Any) -> g.Answer:
        got.append(kwargs)
        return g.Answer(status_code=200, body=b"{}")

    monkeypatch.setattr(g, "_resolve", lambda host, port: [PUBLIC_IP])
    monkeypatch.setattr(g, "_is_local_address", lambda _a: False)
    monkeypatch.setattr(g, "send", new_send)
    await g.request_https("GET", URL, max_bytes=2048)
    await g.request_https("GET", URL, total_s=30)
    assert got[0]["max_bytes"] == 2048 and "total_s" not in got[0]
    assert got[1]["total_s"] == 30 and "max_bytes" not in got[1]


# ── The scan: only the Salesforce adapter passes a cap ──────────────────────

#: The guard functions that take a cap.
_GUARD_CALLS = frozenset({"request_https", "send", "request"})
_CAP_KEYWORDS = frozenset({"max_bytes", "total_s"})


def _guard_names(tree: ast.AST) -> frozenset[str]:
    """Each name that ``from gateway.outbound_guard import ...`` binds to a
    guard function, ``as`` names included."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("outbound_guard"):
            for alias in node.names:
                if alias.name in _GUARD_CALLS:
                    names.add(alias.asname or alias.name)
    return frozenset(names)


def cap_calls(root: Path) -> list[str]:
    """Each guard call under *root* that passes a cap, as ``<file>:<line>``."""
    found: list[str] = []
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(root).as_posix()
        if rel == "outbound_guard.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bound = _guard_names(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_guard = (
                (isinstance(func, ast.Attribute) and func.attr in _GUARD_CALLS
                 and isinstance(func.value, ast.Name) and func.value.id in ("outbound_guard", "g"))
                or (isinstance(func, ast.Name) and func.id in bound))
            if is_guard and any(k.arg in _CAP_KEYWORDS for k in node.keywords):
                found.append(f"{rel}:{node.lineno}")
    return found


def test_only_the_salesforce_adapter_and_the_document_fetch_pass_a_cap() -> None:
    """OT16 (API-8a S4a): exactly ``connections/api_discovery.py`` and
    ``crm_sources/salesforce/`` pass a cap. Mutation: pass ``max_bytes`` in
    any other gateway file, and this fails."""
    found = cap_calls(GATEWAY)
    outside = [f for f in found if not _allowed(f)]
    assert outside == [], outside
    # Not vacuous: the adapter's one door passes both caps, and so does the
    # one fetch of the document draft, and the one call of the road route.
    assert any(f.startswith(CAP_DIR + "client.py") for f in found), found
    assert [f for f in found if f.startswith(CAP_FILE + ":")], found
    assert [f for f in found if f.startswith(ROUTE_FILE + ":")], found


@pytest.mark.parametrize("found", [
    "connections/api_discovery.py.bak:3", "connections/api_discovery_two.py:3",
    "connections/x/api_discovery.py:3", "routes/integrations_api_connect.py:9",
    "maps/street_map.py:4", "routes/maps.py:7", "maps/openrouteservice_two.py:2",
])
def test_the_allow_list_names_the_one_file_exactly(found: str) -> None:
    assert not _allowed(found)
    assert _allowed("connections/api_discovery.py:12")
    assert _allowed("maps/openrouteservice.py:220")
    assert _allowed("crm_sources/salesforce/client.py:40")


@pytest.mark.parametrize("snippet", [
    "from gateway import outbound_guard\n\n\nasync def f():\n"
    "    return await outbound_guard.request_https('GET', 'u', max_bytes=1)\n",
    "from gateway.outbound_guard import request_https as r\n\n\nasync def f():\n"
    "    return await r('GET', 'u', total_s=1)\n",
    "from gateway import outbound_guard\n\n\nasync def f(t):\n"
    "    return await outbound_guard.send(t, 'GET', max_bytes=1)\n",
])
def test_a_planted_cap_outside_the_adapter_is_found(tmp_path: Path, snippet: str) -> None:
    root = tmp_path / "gateway"
    (root / "crm_sources" / "salesforce").mkdir(parents=True)
    (root / "routes").mkdir()
    (root / "crm_sources" / "salesforce" / "client.py").write_text(snippet, encoding="utf-8")
    assert cap_calls(root) == ["crm_sources/salesforce/client.py:5"]
    (root / "routes" / "planted.py").write_text(snippet, encoding="utf-8")
    assert "routes/planted.py:5" in cap_calls(root)
