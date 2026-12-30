"""BC-OP-2: a fake Business Central server on 127.0.0.1 (§3.8.15.8, "CI").

No Windows host runs a real BC for CI. This fake plays the parts of BC
that the reader needs, from the SYNTHETIC fixtures under
``apps/connectors/tally_bridge/fixtures/bc/``:

- the API v2.0 paths ``companies`` and ``companies(<id>)/<entity>``, for
  each entity of ``API_ENTITIES`` (BC-OP-3 adds all but ``customers``),
- the OData V4 paths ``Company`` and ``Company('<name>')/<service name>``,
- ``companies(<id>)/<document entity>(<id>)/<line entity>``, the lines of one
  document,
- ``$filter`` (``eq``, ``ge``, ``le``, ``gt``, ``contains``, ``startswith``,
  ``and``, ``or``), ``$select``, ``$orderby``, ``$top`` and ``@odata.nextLink``
  paging. A ``$select`` of a field that the entity does not have is a 400,
- HTTP Basic, and Negotiate (NTLM) through the ``pyspnego`` acceptor,
- 401 for a wrong key, 405 with the API off, 429 with ``Retry-After``,
- TLS with a certificate that a test gives.

It runs uvicorn in a thread, on a real socket, so the NTLM handshake and the
TLS pin run on real connections. ``seen`` keeps each request.

BC-Q10: the ``pyspnego`` acceptor DOES accept NTLM on Linux, with the
``NTLM_USER_FILE`` store. So the fake runs a live handshake, and needs no
recorded one.
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import socket
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

REPO = Path(__file__).resolve().parents[2]
FIXTURES = REPO / "apps" / "connectors" / "tally_bridge" / "fixtures" / "bc"

INSTANCE = "BC230"
USER = "BCREADER"
KEY = "SYNTHETIC-key-7Qm2+vX9/aL0="
DOMAIN = "OFFICE"
WIN_USER = "bcreader"
WIN_PASSWORD = "SYNTHETIC-Passw0rd!"


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


#: The API v2.0 entities of the fake. Each one has ``SYNTHETIC_api_<entity>.json``.
API_ENTITIES = (
    "customers",
    "vendors",
    "items",
    "generalLedgerEntries",
    "salesOrders",
    "salesInvoices",
    "salesCreditMemos",
    "purchaseOrders",
    "purchaseInvoices",
    "purchaseCreditMemos",
    "trialBalances",
    "companyInformation",
    "salesOrderLines",
    "salesInvoiceLines",
    "salesCreditMemoLines",
    "purchaseOrderLines",
    "purchaseInvoiceLines",
    "purchaseCreditMemoLines",
)
#: The OData V4 service names of the fake. Each one has ``SYNTHETIC_odata_<service>.json``.
ODATA_SERVICES = ("CustomerLedgerEntries", "VendorLedgerEntries")

_DATE_FILTER = re.compile(r"dateFilter (?:eq|le|ge|lt|gt) ([0-9]{4}-[0-9]{2}-[0-9]{2})")


# -- a small $filter evaluator ------------------------------------------------

_TOKEN = re.compile(
    r"\s*(?:(?P<str>'(?:[^']|'')*')|(?P<punct>[(),])|(?P<word>[A-Za-z_][A-Za-z0-9_]*)"
    r"|(?P<lit>[0-9][0-9.:T-]*))"
)


class FilterError(ValueError):
    pass


def _tokens(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    pos = 0
    while pos < len(text):
        if text[pos:].strip() == "":
            break
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            raise FilterError(f"bad filter at {pos}")
        kind = m.lastgroup or ""
        out.append((kind, m.group(kind)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, text: str) -> None:
        self.toks = _tokens(text)
        self.i = 0

    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or (value is not None and tok[1] != value):
            raise FilterError(f"expected {value}")
        self.i += 1
        return tok

    def parse(self):
        node = self.or_expr()
        if self.peek() is not None:
            raise FilterError("trailing text")
        return node

    def or_expr(self):
        node = self.and_expr()
        while self.peek() == ("word", "or"):
            self.take()
            node = ("or", node, self.and_expr())
        return node

    def and_expr(self):
        node = self.atom()
        while self.peek() == ("word", "and"):
            self.take()
            node = ("and", node, self.atom())
        return node

    def value(self) -> Any:
        kind, text = self.take()
        if kind == "str":
            return text[1:-1].replace("''", "'")
        if kind == "word" and text in ("true", "false"):
            return text == "true"
        if kind == "lit":
            return text if "-" in text else float(text)
        raise FilterError(f"bad value {text}")

    def atom(self):
        tok = self.peek()
        if tok == ("punct", "("):
            self.take()
            node = self.or_expr()
            self.take(")")
            return node
        kind, word = self.take()
        if kind != "word":
            raise FilterError("expected a name")
        if word in ("contains", "startswith"):
            self.take("(")
            _, fld = self.take()
            self.take(",")
            val = self.value()
            self.take(")")
            return (word, fld, val)
        op = self.take()[1]
        if op not in ("eq", "ne", "ge", "le", "gt", "lt"):
            raise FilterError(f"bad operator {op}")
        return (op, word, self.value())


def _match(node: Any, row: dict[str, Any]) -> bool:
    op = node[0]
    if op == "and":
        return _match(node[1], row) and _match(node[2], row)
    if op == "or":
        return _match(node[1], row) or _match(node[2], row)
    fld, val = node[1], node[2]
    have = row.get(fld)
    if op == "contains":
        return isinstance(have, str) and val.lower() in have.lower()
    if op == "startswith":
        return isinstance(have, str) and have.lower().startswith(val.lower())
    if isinstance(val, float) and isinstance(have, int | float):
        have = float(have)
    if op == "eq":
        return have == val
    if op == "ne":
        return have != val
    if have is None:
        return False
    return {"ge": have >= val, "le": have <= val, "gt": have > val, "lt": have < val}[op]


def two_field_or(node: Any) -> bool:
    """True when an ``or`` joins conditions on two fields. Microsoft ("Using
    Filter Expressions in OData URIs"): BC answers it with an error."""

    def fields(n: Any) -> set[str]:
        return fields(n[1]) | fields(n[2]) if n[0] in ("and", "or") else {n[1]}

    if node[0] == "or" and len(fields(node)) > 1:
        return True
    return node[0] in ("and", "or") and (two_field_or(node[1]) or two_field_or(node[2]))


def apply_filter(text: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    node = _Parser(text).parse()
    return [r for r in rows if _match(node, r)]


# -- the server ---------------------------------------------------------------


@dataclass
class Seen:
    path: str
    raw_path: str
    raw_query: str
    query: dict[str, str]
    headers: dict[str, str]
    client: tuple[str, int]
    method: str = "GET"


@dataclass
class FakeBc:
    """One BC server instance. Change a knob between requests in a test."""

    instance: str = INSTANCE
    auth: str = "basic"  # basic or windows
    api: bool = True  # False: API v2.0 answers 404 (BC 14 to 16)
    api_off: bool = False  # True: API v2.0 answers 405
    odata_off: bool = False  # True: OData V4 answers 405
    services: set[str] = field(default_factory=lambda: {"CustomerLedgerEntries"})
    max_page: int = 20_000  # the ODataServicesMaxPageSize of the server
    extra_customers: int = 0  # generated rows after the fixture rows
    delay_s: float = 0.0
    #: A delay for each path that ends with the key, for one slow entity.
    delay_paths: dict[str, float] = field(default_factory=dict)
    bad_body: bool = False
    #: True: an ``or`` over two fields answers 400, as BC does. False only for
    #: the older ``query`` tests of ``bc_customers``, ``bc_vendors`` and ``bc_items``.
    strict_or: bool = False
    next_link_to: str | None = None  # a foreign nextLink, for the refusal
    #: True: the nextLink holds the decoded path, with a raw space, a raw quote
    #: and raw characters outside ASCII, as a BC server may send it. False:
    #: the path exactly as the client sent it, with its encoding.
    raw_next_link: bool = False
    #: More OData companies and their ledger rows, for one test.
    extra_ledger: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    forced: deque[tuple[int, dict[str, str]]] = field(default_factory=deque)
    certfile: str | None = None
    keyfile: str | None = None
    seen: list[Seen] = field(default_factory=list)
    #: The client ports of each Negotiate step, for the one-connection rule.
    handshake_ports: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._companies = fixture("SYNTHETIC_api_companies.json")["value"]
        #: A test may give short company rows, and the entity keeps its fields.
        self._company_fields = {k for r in self._companies for k in r}
        self._customers = fixture("SYNTHETIC_api_customers.json")
        #: The rows of each API entity. A test may change them.
        self.api_rows = {e: fixture(f"SYNTHETIC_api_{e}.json") for e in API_ENTITIES}
        self._odata_companies = fixture("SYNTHETIC_odata_companies.json")["value"]
        self._ledger = fixture("SYNTHETIC_odata_CustomerLedgerEntries.json")
        #: The rows of each OData V4 service, by company name.
        self.odata_rows = {
            s: fixture(f"SYNTHETIC_odata_{s}.json")["by_company"] for s in ODATA_SERVICES
        }
        self._contexts: dict[tuple[str, int], Any] = {}
        self._signed_in: set[tuple[str, int]] = set()
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._ntlm_dir: str | None = None
        self._old_ntlm: str | None = None
        self.url = ""

    # -- life ---------------------------------------------------------------

    def start(self) -> str:
        app = Starlette(routes=[Route("/{path:path}", self._handle, methods=["GET", "POST"])])
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(
            app,
            log_level="warning",
            ssl_certfile=self.certfile,
            ssl_keyfile=self.keyfile,
            timeout_keep_alive=30,
            lifespan="off",
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        self._thread.start()
        for _ in range(200):
            if self._server.started:
                break
            time.sleep(0.02)
        scheme = "https" if self.certfile else "http"
        self.url = f"{scheme}://127.0.0.1:{port}"
        if self.auth == "windows":
            self._ntlm_dir = tempfile.mkdtemp(prefix="bcfake-")
            path = os.path.join(self._ntlm_dir, "ntlm_users")
            Path(path).write_text(f"{DOMAIN}:{WIN_USER}:{WIN_PASSWORD}\n", encoding="utf-8")
            self._old_ntlm = os.environ.get("NTLM_USER_FILE")
            os.environ["NTLM_USER_FILE"] = path
        return self.url

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=10)
        if self._ntlm_dir is not None:
            if self._old_ntlm is None:
                os.environ.pop("NTLM_USER_FILE", None)
            else:
                os.environ["NTLM_USER_FILE"] = self._old_ntlm

    # -- auth ---------------------------------------------------------------

    def _check_auth(self, request: Request, conn: tuple[str, int]) -> Response | None:
        header = request.headers.get("authorization", "")
        if self.auth == "basic":
            want = "Basic " + base64.b64encode(f"{USER}:{KEY}".encode()).decode()
            if header == want:
                return None
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="BC"'})
        return self._negotiate(header, conn)

    def _negotiate(self, header: str, conn: tuple[str, int]) -> Response | None:
        import spnego
        from spnego.exceptions import SpnegoError

        scheme, _, data = header.partition(" ")
        if scheme.lower() not in ("negotiate", "ntlm") or not data:
            if conn in self._signed_in:
                return None  # NTLM signs in the connection, not the request
            return Response(status_code=401, headers={"WWW-Authenticate": "Negotiate"})
        self.handshake_ports.append(conn[1])
        ctx = self._contexts.get(conn)
        if ctx is None or ctx.complete:
            ctx = spnego.server(protocol="negotiate")
            self._contexts[conn] = ctx
            self._signed_in.discard(conn)
        try:
            out = ctx.step(base64.b64decode(data))
        except SpnegoError:
            self._contexts.pop(conn, None)
            return Response(status_code=401, headers={"WWW-Authenticate": "Negotiate"})
        if not ctx.complete:
            token = base64.b64encode(out or b"").decode()
            return Response(status_code=401, headers={"WWW-Authenticate": f"Negotiate {token}"})
        self._signed_in.add(conn)
        return None

    # -- one request --------------------------------------------------------

    async def _handle(self, request: Request) -> Response:
        client = request.client
        conn = (client.host, client.port) if client else ("", 0)
        raw_query = request.scope.get("query_string", b"").decode("latin-1")
        self.seen.append(
            Seen(
                path=request.url.path,
                raw_path=request.scope.get("raw_path", b"").decode("latin-1"),
                raw_query=raw_query,
                query=dict(parse_qsl(raw_query, keep_blank_values=True)),
                headers={k.lower(): v for k, v in request.headers.items()},
                client=conn,
                method=request.method,
            )
        )
        if request.method != "GET":
            return Response(status_code=405)
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        for end, seconds in self.delay_paths.items():
            if request.url.path.endswith(end):
                await asyncio.sleep(seconds)
        if self.forced:
            status, headers = self.forced.popleft()
            return Response(status_code=status, headers=headers)
        refused = self._check_auth(request, conn)
        if refused is not None:
            return refused
        if self.bad_body:
            return Response("<html>not json</html>", media_type="text/html")
        return self._route(request, raw_query)

    def _route(self, request: Request, raw_query: str) -> Response:
        path = request.url.path
        prefix = f"/{self.instance}/"
        if not path.casefold().startswith(prefix.casefold()):  # BC ignores the case
            return Response(status_code=404)
        rest = path[len(prefix) :]
        query = dict(parse_qsl(raw_query, keep_blank_values=True))
        if rest.startswith("api/v2.0/"):
            if self.api_off:
                return Response(status_code=405)
            if not self.api:
                return Response(status_code=404)
            return self._api(request, rest[len("api/v2.0/") :], query)
        if rest.startswith("ODataV4/"):
            if self.odata_off:
                return Response(status_code=405)
            return self._odata(request, rest[len("ODataV4/") :], query)
        return Response(status_code=404)

    def _api(self, request: Request, rest: str, query: dict[str, str]) -> Response:
        if rest == "companies":
            return self._list(request, self._companies, query, self._company_fields)
        child = re.fullmatch(
            r"companies\(([0-9a-fA-F-]{36})\)/([A-Za-z]+)\(([0-9a-fA-F-]{36})\)/([A-Za-z]+)", rest
        )
        if child:
            company, parent, row_id, lines = child.groups()
            held = self.api_rows.get(lines)
            parents = self.api_rows.get(parent, {}).get("value", [])
            if held is None or lines != parent[:-1] + "Lines" or company != held["company_id"]:
                return Response(status_code=404)
            if row_id not in {r["id"] for r in parents}:
                return Response(status_code=404)
            rows = [r for r in held["value"] if r["documentId"] == row_id]
            return self._list(request, rows, query)
        m = re.fullmatch(r"companies\(([0-9a-fA-F-]{36})\)/([A-Za-z]+)", rest)
        if not m:
            return Response(status_code=404)
        company, entity = m.group(1).lower(), m.group(2)
        if company not in {c["id"] for c in self._companies}:
            return Response(status_code=404)
        if entity != "customers":
            return self._entity(request, company, entity, query)
        rows = self._customers["value"] if company == self._customers["company_id"] else []
        rows = list(rows) + [
            {
                "id": f"00000000-0000-4000-8000-{n:012d}",
                "number": f"Z{n:05d}",
                "displayName": f"SYNTHETIC Filler {n:05d}",
                "balanceDue": 0,
                "creditLimit": 0,
                "currencyCode": "INR",
                "blocked": " ",
            }
            for n in range(self.extra_customers)
        ]
        return self._list(request, rows, query)

    def _odata(self, request: Request, rest: str, query: dict[str, str]) -> Response:
        if rest == "Company":
            return self._list(request, self._odata_companies, query)
        m = re.fullmatch(r"Company\('(.*)'\)/([A-Za-z_]+)", rest, re.S)
        if not m:
            return Response(status_code=404)
        name = m.group(1).replace("''", "'")
        if name not in {c["Name"] for c in self._odata_companies} | set(self.extra_ledger):
            return Response(status_code=404)
        service = m.group(2)
        if service not in self.services:
            return Response(status_code=404)
        if service == "CustomerLedgerEntries":
            rows = self._ledger["by_company"].get(name) or self.extra_ledger.get(name, [])
        else:
            rows = self.odata_rows.get(service, {}).get(name, [])
        return self._list(request, rows, query)

    def _entity(
        self, request: Request, company: str, entity: str, query: dict[str, str]
    ) -> Response:
        """An API entity other than ``customers``, from its SYNTHETIC file."""
        held = self.api_rows.get(entity)
        if held is None:
            return Response(status_code=404)
        if company != held["company_id"]:
            return self._list(request, [], query)
        if entity != "trialBalances":
            return self._list(request, held["value"], query)
        # trialBalances: the balance at the asked date is the newest snapshot on
        # or before it. Each row then carries that date in ``dateFilter``, so
        # an ``eq`` and an ``le`` on it both match. The operator stays open
        # until the recorder proves it (§3.8.15.5).
        asked = max(_DATE_FILTER.findall(query.get("$filter", "")), default=None)
        dates = sorted(d for d in held["by_date"] if asked is None or d <= asked)
        if not dates:
            return self._list(request, [], query)
        rows = [
            {**r, "dateFilter": asked or dates[-1]} for r in held["by_date"][dates[-1]]
        ]
        return self._list(request, rows, query)

    def _list(
        self,
        request: Request,
        rows: list[dict[str, Any]],
        query: dict[str, str],
        fields: frozenset[str] | set[str] = frozenset(),
    ) -> Response:
        held = {k for r in rows for k in r} | fields
        asked = [*query.get("$select", "").split(","), query.get("$orderby", "").split(" ")[0]]
        if rows and any(f and f not in held for f in asked):
            return JSONResponse({"error": {"code": "BadRequest", "message": "no such field"}}, 400)
        try:
            if "$filter" in query:
                if self.strict_or and two_field_or(_Parser(query["$filter"]).parse()):
                    raise FilterError("or over two fields")
                rows = apply_filter(query["$filter"], rows)
        except FilterError as exc:
            return JSONResponse({"error": {"code": "BadRequest", "message": str(exc)}}, 400)
        if "$orderby" in query:
            field_name, _, way = query["$orderby"].partition(" ")

            def key(r: dict[str, Any]) -> tuple[bool, Any]:
                # Text before numbers, so one odd value in a number field sorts.
                return (not isinstance(r[field_name], str), r[field_name])

            rows = sorted(rows, key=key, reverse=way == "desc")
        if "$top" in query:
            rows = rows[: int(query["$top"])]
        skip = int(query.get("$skiptoken", "0") or 0)
        size = self.max_page
        prefer = request.headers.get("prefer", "")
        m = re.search(r"odata\.maxpagesize=(\d+)", prefer)
        if m:
            size = min(size, int(m.group(1)))
        page = rows[skip : skip + size]
        if "$select" in query:
            keep = query["$select"].split(",")
            page = [{k: r[k] for k in keep if k in r} for r in page]
        body: dict[str, Any] = {"@odata.context": "SYNTHETIC", "value": page}
        if skip + size < len(rows):
            if self.next_link_to is not None:
                body["@odata.nextLink"] = self.next_link_to
            else:
                kept = [
                    (k, v)
                    for k, v in parse_qsl(request.scope["query_string"].decode())
                    if k != "$skiptoken"
                ]
                text = "&".join(f"{k}={quote(v, safe=',')}" for k, v in kept)
                path = (
                    request.url.path
                    if self.raw_next_link
                    else request.scope["raw_path"].decode("latin-1")
                )
                body["@odata.nextLink"] = (
                    f"{str(request.base_url).rstrip('/')}{path}?{text}&$skiptoken={skip + size}"
                )
        return JSONResponse(body)


def self_signed_cert(folder: Path, name: str = "bc") -> tuple[str, str, bytes]:
    """A self-signed certificate for 127.0.0.1. Returns the cert path, the key
    path and the DER bytes of the certificate."""
    import datetime
    import ipaddress

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bc-synthetic.test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_path = folder / f"{name}.crt"
    key_path = folder / f"{name}.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return str(cert_path), str(key_path), cert.public_bytes(serialization.Encoding.DER)
