"""The document draft of an API template (API-8a S4a, task 4739, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.14, "Discovery (S4)". The
admin gives the https address of an OpenAPI document. The draft route
(``POST /integrations/api/org/draft`` in
``routes/integrations_api_connect.py``) checks the address, spends the
limits, and then calls this module. It fetches the document ONCE, parses it
safely and converts it to a DRAFT in the wire shape of
``api_org_templates.plan_connect``. Nothing is saved, and no model is called.

**The fetch** (:func:`fetch_document`). One GET through
``outbound_guard.request_https`` with :data:`DOCUMENT_MAX_BYTES` and
:data:`DOCUMENT_TOTAL_S`. The request holds ``Accept`` only: no sign-in
header, no cookie and no key. The guard refuses a private or local address
and a redirect, and it reads raw bytes, so no answer is decompressed. This
file is the one file outside ``crm_sources/salesforce/`` that passes a cap to
the guard (fence: ``tests/unit/test_outbound_guard_cap.py``).

**The parse** (:func:`parse_document`, in a worker thread). JSON goes through
``json.loads``. YAML goes first through the C event parser of PyYAML, and an
anchor or an alias is refused, so a billion-laughs document never expands.
Then ``CSafeLoader`` loads it. The tree has a depth of at most
:data:`MAX_DEPTH` and at most :data:`MAX_NODES` nodes.

**The converter** (:func:`draft_from_document`) is pure. It reads ``get``
operations only, resolves a ``$ref`` only as a local ``#/`` pointer in at most
:data:`MAX_REF_STEPS` steps, maps each parameter to a preset, and keeps an op
only when it passes ``template.preset_operation`` and ``validate_org`` alone.
It NEVER reads a ``description``. A test candidate is an op with no path key
and no required query key, and a draft with none is 422 ``no_test_op``.
Each cost has a bound before the work: a long number scalar of YAML, the
nodes of a JSON text, the length of a ``$ref``, the ``$ref`` steps of one
document and the names of a ``security`` list. ``routes/integrations.py``
``_openapi_to_tool_defs`` is not used: it takes each method, copies
third-party text and has no cap.

A refusal raises :class:`Refused`, whose code and extra keys hold no input
value: no path, no query and no text of the document. This module reads no
environment and imports no ``acb_skills.integrations``
(``tests/unit/test_api_no_env_credentials.py``). Fences:
``tests/unit/test_api_discovery_draft.py`` and
``tests/unit/test_api_discovery_r8.py`` (R8).
"""

from __future__ import annotations

import datetime
import ipaddress
import itertools
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
import yaml

from gateway import outbound_guard
from gateway.connections import api as api_templates
from gateway.connections.api.template import (
    _SEGMENT,
    MAX_ORG_OPS,
    MAX_ORG_QUERY_KEYS,
    MAX_TEXT,
    ORG_KEY_HEADERS,
    PRIVATE_SUFFIXES,
    SignIn,
    Template,
    TemplateError,
    _check_origin,
    _check_text,
    preset_operation,
    validate_org,
)
from gateway.connections.api_org_templates import (
    MAX_SOURCE_URL,
    ORG_TEMPLATE_LIMITS,
    REGION,
    plain_https_url,
    template_id_of,
    text_ok,
)

# ── The constants ───────────────────────────────────────────────────────────

#: The largest document that the fetch reads (§2.14, step 2).
DOCUMENT_MAX_BYTES = 4 * 1024 * 1024
#: The seconds of the whole fetch: the lookup and the read of the answer.
DOCUMENT_TOTAL_S = 20.0
#: The ``Accept`` header of the fetch, and its only header.
ACCEPT = "application/json, application/yaml, text/yaml, */*;q=0.1"

#: The deepest tree, and the most nodes of a tree. A key is a node too.
MAX_DEPTH = 64
MAX_NODES = 200_000

#: The converter stops after this many path items or operations.
MAX_PATH_ITEMS = 2_000
MAX_OPERATIONS = 5_000
#: The most steps of one ``$ref`` chain.
MAX_REF_STEPS = 8
#: The longest ``$ref``. A longer one, or one with more than
#: :data:`MAX_DEPTH` parts, is ``bad_ref`` before the converter splits it.
MAX_REF_CHARS = 256
#: The most ``$ref`` steps that one document may cost in all. Past it, the
#: converter stops the walk and the answer says ``truncated``.
MAX_REF_RESOLUTIONS = 20_000
#: The most requirements of one ``security`` list that the converter reads,
#: and the most scheme names that it reads from them.
MAX_REQUIREMENTS = 50
MAX_SCHEME_NAMES = 20
#: A YAML scalar longer than this that resolves as a number or a time (plain,
#: or with an explicit ``!!int``, ``!!float`` or ``!!timestamp`` tag) is
#: ``document_unsafe``. The constructor of PyYAML is quadratic for a base-60
#: number, and a worker thread cannot be cancelled.
MAX_NUMBER_CHARS = 64
#: The most entries of ``dropped`` in the answer. ``counts`` holds the total.
MAX_DROPPED = 50
#: The largest draft, as ``json.dumps`` writes it with ASCII escapes. The
#: connect body (the draft, ``approved``, ``test_op``, the host and the key)
#: must fit ``api_org_templates.MAX_BODY_BYTES`` (64 KiB), and the answer of
#: the draft route must stay under 64 KiB.
DRAFT_MAX_BYTES = 48 * 1024

#: The limits of the draft route (§2.14 "The limits").
DISCOVER_NAMESPACE = "api-discover"
DISCOVER_DAILY_CAP = 30
DISCOVER_DAILY_CODE = "discover_daily_cap"
DISCOVER_DAILY_COUNTER = "org"

#: The query keys that take the ``page_size`` preset when they are integers.
PAGE_SIZE_NAMES: frozenset[str] = frozenset({"limit", "per_page", "page_size", "pageSize", "count"})
#: The closed list of ``kind`` of a 422 ``sign_in_unsupported``.
UNSUPPORTED_KINDS: tuple[str, ...] = (
    "key_query", "basic", "oauth2", "openid", "header", "undefined")
#: The one summary of a document draft. The converter copies no summary of
#: the document into it.
DRAFT_SUMMARY = "Read operations from an OpenAPI document."

_HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
_OPENAPI_3 = re.compile(r"3\.[01](?:\.[0-9]{1,3})?(?:-[0-9A-Za-z.]{1,32})?")
_OP_NAME = re.compile(r"[a-z][a-z0-9_]{0,47}")
_PLACEHOLDER = re.compile(r"\{([^{}/]{1,128})\}")
_PATH_KEY = re.compile(r"[a-z_][a-z0-9_]{0,63}")
_QUERY_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_WORD = re.compile(r"[a-z_]{1,32}")
_SERVER_NETLOC = re.compile(r"[A-Za-z0-9.-]{1,253}")
_SCALARS = (str, int, float, bool, type(None), bytes, datetime.date, datetime.datetime)
_NUMBER_TAGS = frozenset({"tag:yaml.org,2002:int", "tag:yaml.org,2002:float",
                          "tag:yaml.org,2002:timestamp"})
#: Each character that a YAML number or time can hold (YAML 1.1: base 2, 8,
#: 10, 16 and 60, a float with an exponent, and a timestamp).
_NUMBER_CHARS = "0123456789+-._:abcdefABCDEFxXoOtTzZ \t"
#: The longest text that the resolver patterns read. A longer text of
#: :data:`_NUMBER_CHARS` only is refused with no pattern.
MAX_RESOLVER_CHARS = 4096
_JSON_STRING = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')
_JSON_SPACE = re.compile(r"[ \t\r\n]+")


def _number_resolvers() -> dict[str | None, list[re.Pattern[str]]]:
    """The implicit resolvers of PyYAML that make a number or a time, by the
    first character that each one reads (as ``Resolver.resolve`` looks them
    up)."""
    found: dict[str | None, list[re.Pattern[str]]] = {}
    for first, pairs in yaml.resolver.Resolver.yaml_implicit_resolvers.items():
        for tag, regexp in pairs:
            if tag in _NUMBER_TAGS:
                found.setdefault(first, []).append(regexp)
    return found


_NUMBER_RESOLVERS = _number_resolvers()


class Refused(Exception):
    """A refusal of the draft route. ``status`` is the HTTP status, ``code``
    names the reason, and ``extra`` holds a status number or a closed
    ``kind``. No field holds an input value."""

    def __init__(self, status: int, code: str, /, **extra: Any) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.extra = extra

    def detail(self) -> dict[str, Any]:
        """The ``detail`` of the HTTP answer: the code and the extra keys."""
        return {"code": self.code, **self.extra}


class _Drop(Exception):
    """An op that leaves the draft. ``reason`` is a closed code."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _Spent(Exception):
    """The document spent :data:`MAX_REF_RESOLUTIONS`. The walk stops."""


# ── Step 1: the address ─────────────────────────────────────────────────────


def check_document_url(value: object) -> str:
    """*value* when it is a document address, else 400 ``bad_document_url``.

    The one rule of ``api_org_templates.plain_https_url``: exactly
    ``https://``, no user name, no port, no query, no fragment, at most 500
    characters, and ``text_ok``. No lookup runs. The value comes back
    unchanged, so the draft holds it as ``source_url``.
    """
    if not isinstance(value, str) or not plain_https_url(value, MAX_SOURCE_URL):
        raise Refused(400, "bad_document_url")
    return value


def read_body(raw: bytes) -> str:
    """The checked ``document_url`` of a draft body. The body is JSON with
    the one key ``document_url`` (S4b adds ``name``). A bad body is 422
    ``bad_body``, and no 422 echoes a value."""
    data: Any = None
    if len(raw) <= 4096:
        try:
            data = json.loads(raw) if raw else None
        except (ValueError, UnicodeDecodeError, RecursionError):
            data = None
    if not isinstance(data, dict) or set(data) != {"document_url"}:
        raise Refused(422, "bad_body")
    return check_document_url(data["document_url"])


# ── Step 2: the one fetch ───────────────────────────────────────────────────


async def fetch_document(url: str) -> bytes:
    """The bytes of the document at *url*, through the ONE guard call.

    A redirect is 400 ``document_redirects``, and each other refusal of the
    guard is 400 ``untrusted_document_host``. A timeout, a host name that
    does not resolve, or a fault of the transport is 502
    ``document_unreachable``. A status that is not 2xx is
    502 ``document_unreachable`` with the status only. A ``Content-Encoding``
    that is not identity, or HTML, is 415 ``bad_document_type``. A cut answer
    is 413 ``document_too_large``. No refusal holds the path, the query or
    the body.
    """
    try:
        answer = await outbound_guard.request_https(
            "GET", url, headers={"Accept": ACCEPT},
            max_bytes=DOCUMENT_MAX_BYTES, total_s=DOCUMENT_TOTAL_S)
    except outbound_guard.OutboundRefused as exc:
        reason = str(exc.reason or "")
        if reason.startswith("redirect"):
            raise Refused(400, "document_redirects") from None
        if reason in ("timeout", "unresolvable"):
            raise Refused(502, "document_unreachable") from None
        raise Refused(400, "untrusted_document_host") from None
    except (httpx.HTTPError, OSError):
        raise Refused(502, "document_unreachable") from None
    if not answer.is_success:
        raise Refused(502, "document_unreachable", status=int(answer.status_code))
    coding = str(answer.headers.get("content-encoding") or "").strip().lower()
    if coding not in ("", "identity"):
        raise Refused(415, "bad_document_type")
    media = str(answer.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if media in _HTML_TYPES:
        raise Refused(415, "bad_document_type")
    if answer.cut:
        raise Refused(413, "document_too_large")
    return bytes(answer.body)


# ── Step 3: the safe parse (in a worker thread) ─────────────────────────────


def parse_document(body: bytes) -> Any:
    """The tree of *body*: JSON when it starts with ``{`` or ``[``, else YAML.

    A YAML anchor or alias, a depth past :data:`MAX_DEPTH`, more than
    :data:`MAX_NODES` nodes, or JSON nested past the recursion limit is 422
    ``document_unsafe``. Text that does not parse is 422 ``not_openapi``. A
    huge integer passes the digit limit of Python and raises ``ValueError``,
    so it is 422 ``not_openapi`` too.
    """
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Refused(422, "not_openapi") from None
    if text.lstrip()[:1] in ("{", "["):
        if json_node_count(text) > MAX_NODES:
            raise Refused(422, "document_unsafe")
        try:
            tree = json.loads(text)
        except RecursionError:
            raise Refused(422, "document_unsafe") from None
        except ValueError:
            raise Refused(422, "not_openapi") from None
    else:
        tree = _load_yaml(text)
    check_tree(tree)
    return tree


def json_node_count(text: str) -> int:
    """The nodes of a JSON text, counted on the text before ``json.loads``
    builds a tree, so a document of 200,001 nodes costs no tree in memory.

    Each string becomes ``""`` and the white space goes. Then the count is
    the commas, the colons (the keys), the opening brackets and the root,
    less the empty containers. For valid JSON it is the count of
    :func:`check_tree` exactly. Each step is a regular expression or a
    ``str.count``, so the cost is linear.
    """
    bare = _JSON_SPACE.sub("", _JSON_STRING.sub('""', text))
    empty = bare.count("[]") + bare.count("{}")
    return (bare.count(",") + bare.count(":") + bare.count("[") + bare.count("{") + 1
            - empty)


def _number_scalar(event: Any) -> bool:
    """True for a scalar event that the constructor would build as a number
    or a time: an explicit tag of :data:`_NUMBER_TAGS`, or a plain scalar
    that an implicit resolver of a number or a time matches.

    A text with a character outside :data:`_NUMBER_CHARS` is never a number
    or a time, and ``str.strip`` finds that with no allocation. Past
    :data:`MAX_RESOLVER_CHARS`, a text of those characters only counts as a
    number without the regular expression, because the repeat of a resolver
    pattern keeps a mark for each ``:1`` part (300 MB for 4 MiB).
    """
    if event.tag in _NUMBER_TAGS:
        return True
    value = event.value
    # The C parser gives ``""`` for a plain scalar, and the Python one ``None``.
    if event.style not in (None, "") or not event.implicit[0] or not value:
        return False
    resolvers = _NUMBER_RESOLVERS.get(value[0], []) + _NUMBER_RESOLVERS.get(None, [])
    if not resolvers or value.strip(_NUMBER_CHARS):
        return False
    if len(value) > MAX_RESOLVER_CHARS:
        return True
    return any(regexp.match(value) for regexp in resolvers)


def _load_yaml(text: str) -> Any:
    if not hasattr(yaml, "CSafeLoader"):
        # No libyaml: the event scan cannot run, so no YAML is read.
        raise Refused(415, "bad_document_type")
    scan_yaml(text)
    try:
        return yaml.load(text, Loader=yaml.CSafeLoader)
    except RecursionError:
        raise Refused(422, "document_unsafe") from None
    except (yaml.YAMLError, ValueError, TypeError, OverflowError):
        raise Refused(422, "not_openapi") from None


def scan_yaml(text: str) -> None:
    """Read the events of *text* with the C parser, and build nothing.

    An anchor or an alias is 422 ``document_unsafe``, so no node is shared
    and no walk can expand. The scan also counts the depth and the nodes,
    so a deep or huge document stops before the loader builds a tree. A
    scalar longer than :data:`MAX_NUMBER_CHARS` that would be built as a
    number or a time is ``document_unsafe`` too, because the constructor is
    quadratic for a base-60 number such as ``1:1:1``. Each regular
    expression of a resolver is linear, so the check is linear.
    """
    loader = yaml.CSafeLoader(text)
    depth = nodes = 0
    try:
        while loader.check_event():
            event = loader.get_event()
            if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
                raise Refused(422, "document_unsafe")
            if isinstance(event, yaml.SequenceStartEvent | yaml.MappingStartEvent):
                depth += 1
                nodes += 1
                if depth > MAX_DEPTH:
                    raise Refused(422, "document_unsafe")
            elif isinstance(event, yaml.SequenceEndEvent | yaml.MappingEndEvent):
                depth -= 1
            elif isinstance(event, yaml.ScalarEvent):
                nodes += 1
                if len(event.value) > MAX_NUMBER_CHARS and _number_scalar(event):
                    raise Refused(422, "document_unsafe")
            if nodes > MAX_NODES:
                raise Refused(422, "document_unsafe")
    except yaml.YAMLError:
        raise Refused(422, "not_openapi") from None
    finally:
        loader.dispose()


def check_tree(tree: Any) -> None:
    """A tree of at most :data:`MAX_DEPTH` levels and :data:`MAX_NODES`
    nodes, of JSON values only. Else 422 ``document_unsafe``. The walk uses
    a list, never recursion."""
    nodes = 0
    stack: list[tuple[Any, int]] = [(tree, 1)]
    while stack:
        node, depth = stack.pop()
        nodes += 1
        if isinstance(node, dict):
            if depth > MAX_DEPTH:
                raise Refused(422, "document_unsafe")
            nodes += len(node)
            stack.extend((value, depth + 1) for value in node.values())
        elif isinstance(node, list):
            if depth > MAX_DEPTH:
                raise Refused(422, "document_unsafe")
            stack.extend((value, depth + 1) for value in node)
        elif not isinstance(node, _SCALARS):
            raise Refused(422, "document_unsafe")
        if nodes > MAX_NODES:
            raise Refused(422, "document_unsafe")


# ── The draft ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Draft:
    """A draft that the converter made, and the facts of the answer."""

    draft: dict[str, Any]
    template_id: str
    host: str
    document_host: str
    test_op_candidates: tuple[str, ...]
    dropped: tuple[dict[str, Any], ...]
    truncated: bool
    seen: int
    kept: int
    dropped_count: int

    def answer(self, *, replaces_existing: bool) -> dict[str, Any]:
        """The answer of the draft route: the contract of S5 (§2.14)."""
        return {
            "draft": self.draft,
            "test_op_candidates": list(self.test_op_candidates),
            "document_host": self.document_host,
            "host_differs": self.host != self.document_host,
            "guessed": False,
            "dropped": [dict(d) for d in self.dropped],
            "truncated": self.truncated,
            "counts": {"seen": self.seen, "kept": self.kept, "dropped": self.dropped_count},
            "replaces_existing": bool(replaces_existing),
            "suggested_document_url": None,
        }


def build_draft(body: bytes, document_url: str) -> Draft:
    """:func:`parse_document`, then :func:`draft_from_document`. The route
    runs it in a worker thread."""
    return draft_from_document(parse_document(body), document_url=document_url)


def draft_from_document(document: Any, *, document_url: str) -> Draft:
    """The draft of a parsed OpenAPI document (§2.14). Pure: no I/O.

    The order: the version (422 ``not_openapi``), the host (422
    ``no_usable_server``), the id (409 ``id_reserved``), then the ops and the
    sign-in. With no op left, the answer is 422 ``sign_in_unsupported`` when
    an op left for its sign-in, else 422 ``no_operations``. With no test
    candidate (an op with no path key and no required query key), the answer
    is 422 ``no_test_op``, because the connect needs a test read. Both carry
    ``dropped``: the op names and the codes, and no text of the document.
    """
    url = check_document_url(document_url)
    if not isinstance(document, dict):
        raise Refused(422, "not_openapi")
    version = _version(document)
    paths = document.get("paths")
    if not isinstance(paths, dict):
        raise Refused(422, "not_openapi")
    document_host = (urlsplit(url).hostname or "").lower()
    host, base = _server(document, version, url)
    refs = _Refs(document)
    signs = _SignIns(document, version, refs)
    template_id = _template_id(document, host)
    if template_id in api_templates.TEMPLATES:
        raise Refused(409, "id_reserved")
    label = _label(document, template_id)
    ops = _Ops(refs=refs, signs=signs, global_auth=signs.global_auth(), version=version,
               base=base, template_id=template_id, label=label, host=host)
    draft: dict[str, Any] = {
        "service_id": template_id, "label": label, "summary": DRAFT_SUMMARY, "host": host,
        "sign_in": dict(_LARGEST_SIGN_IN), "source": "openapi", "source_url": url,
        "operations": [],
    }
    ops.budget = DRAFT_MAX_BYTES - _size(draft)
    ops.run(paths)
    if not ops.kept:
        if ops.unsupported_kind is not None:
            raise Refused(422, "sign_in_unsupported", kind=ops.unsupported_kind)
        raise Refused(422, "no_operations", dropped=list(ops.dropped))
    candidates = tuple(op["name"] for op in ops.kept if op["name"] in ops.candidates)
    if not candidates:
        raise Refused(422, "no_test_op", dropped=list(ops.dropped))
    draft["sign_in"] = dict(ops.sign_in or _NONE)
    draft["operations"] = ops.kept
    return Draft(
        draft=draft, template_id=template_id, host=host, document_host=document_host,
        test_op_candidates=candidates, dropped=tuple(ops.dropped), truncated=ops.truncated,
        seen=ops.seen, kept=len(ops.kept), dropped_count=ops.dropped_count,
    )


def _size(value: Any) -> int:
    """The bytes of *value* as a client writes it: ``json.dumps`` with ASCII
    escapes and spaces. It is never smaller than ``stored_size``."""
    return len(json.dumps(value).encode("ascii"))


def _version(document: Mapping[str, Any]) -> str:
    openapi, swagger = document.get("openapi"), document.get("swagger")
    if isinstance(openapi, str) and _OPENAPI_3.fullmatch(openapi):
        return "3"
    if swagger == "2.0":
        return "2"
    raise Refused(422, "not_openapi")


# ── The host ────────────────────────────────────────────────────────────────


def _public_name(host: str) -> bool:
    """True for a bare public host name: no IP, no ``xn--`` label, no
    private last label, and an origin that passes ``_check_origin``."""
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    labels = host.split(".")
    if any(label.startswith("xn--") for label in labels) or labels[-1] in PRIVATE_SUFFIXES:
        return False
    try:
        _check_origin("server", f"https://{host}")
    except TemplateError:
        return False
    return True


def _usable_server(raw: object, document_url: str) -> tuple[str, str] | None:
    """The host and the base path of one server URL, or ``None`` to skip it.

    A relative URL resolves against the document address, so it takes the
    host of the document. A usable URL is https, with no port, no user name,
    no template variable, no query, no fragment and a public host name.
    """
    if (not isinstance(raw, str) or len(raw) > 2000 or not raw.isprintable()
            or any(ch.isspace() for ch in raw) or any(ch in raw for ch in "{}\\@?#")):
        return None
    absolute = urljoin(document_url, raw or "/")
    try:
        parts = urlsplit(absolute)
    except ValueError:
        return None
    if (parts.scheme != "https" or parts.query or parts.fragment
            or not _SERVER_NETLOC.fullmatch(parts.netloc)):
        return None
    host = parts.netloc.lower()
    if not _public_name(host):
        return None
    return host, parts.path.rstrip("/")


def _server(document: Mapping[str, Any], version: str, document_url: str) -> tuple[str, str]:
    """The draft host and the base path: the first usable server (§2.14)."""
    if version == "3":
        servers = document.get("servers")
        entries = servers if isinstance(servers, list) and servers else [{"url": "/"}]
        for entry in entries:
            found = _usable_server(entry.get("url") if isinstance(entry, dict) else None,
                                   document_url)
            if found is not None:
                return found
        raise Refused(422, "no_usable_server")
    schemes = document.get("schemes")
    host, base = document.get("host"), document.get("basePath", "")
    if (isinstance(schemes, list) and schemes and "https" not in schemes) or not isinstance(base, str):
        raise Refused(422, "no_usable_server")
    if base and not base.startswith("/"):
        raise Refused(422, "no_usable_server")
    if host is None:
        found = _usable_server(base or "/", document_url)
    elif isinstance(host, str) and host and "/" not in host:
        found = _usable_server(f"https://{host}{base}", document_url)
    else:
        found = None
    if found is None:
        raise Refused(422, "no_usable_server")
    return found


# ── The sign-in ─────────────────────────────────────────────────────────────


def _scheme(scheme: object) -> tuple[dict[str, str] | None, str | None]:
    """The draft sign-in of one security scheme, or ``None`` with the
    ``kind`` of :data:`UNSUPPORTED_KINDS`. An unknown scheme is ``(None,
    None)``."""
    if not isinstance(scheme, dict):
        return None, None
    kind = scheme.get("type")
    if kind == "apiKey":
        where, name = scheme.get("in"), scheme.get("name")
        if where == "header" and isinstance(name, str):
            for header in ORG_KEY_HEADERS:
                if name.lower() == header.lower():
                    return {"kind": "key_header", "header": header}, None
        return None, "key_query" if where == "query" else "header"
    if kind == "http":
        named = str(scheme.get("scheme") or "").lower()
        if named == "bearer":
            return {"kind": "key_header", "header": "Authorization", "scheme": "Bearer"}, None
        return None, "basic" if named == "basic" else "header"
    if kind == "basic":
        return None, "basic"
    if kind == "oauth2":
        return None, "oauth2"
    if kind == "openIdConnect":
        return None, "openid"
    return None, "header"


_NONE: dict[str, str] = {"kind": "none"}
#: The largest sign-in of a draft, for the size budget before the walk.
_LARGEST_SIGN_IN: dict[str, str] = {"kind": "key_header", "header": "Authorization",
                                    "scheme": "Bearer"}


@dataclass(frozen=True)
class _Unsupported:
    """A requirement that no draft sign-in can meet. ``kind`` is of
    :data:`UNSUPPORTED_KINDS`."""

    kind: str


def _requirement_names(security: list[Any]) -> tuple[list[str], bool]:
    """The scheme names of a ``security`` list, in order, and True when an
    empty requirement makes the sign-in optional. It reads at most
    :data:`MAX_REQUIREMENTS` requirements and :data:`MAX_SCHEME_NAMES`
    names, so the cost stays fixed."""
    names: list[str] = []
    seen: set[str] = set()
    optional = False
    for requirement in security[:MAX_REQUIREMENTS]:
        if not isinstance(requirement, dict):
            continue
        optional = optional or not requirement
        for name in itertools.islice(requirement, MAX_SCHEME_NAMES):
            if isinstance(name, str) and name not in seen and len(names) < MAX_SCHEME_NAMES:
                seen.add(name)
                names.append(name)
    return names, optional


class _SignIns:
    """The security schemes of one document, and the sign-in of a
    requirement (§2.14 "The sign-in"). Each scheme maps once."""

    def __init__(self, document: Mapping[str, Any], version: str, refs: _Refs) -> None:
        if version == "3":
            components = document.get("components")
            schemes = components.get("securitySchemes") if isinstance(components, dict) else None
        else:
            schemes = document.get("securityDefinitions")
        self.schemes: Mapping[str, Any] = schemes if isinstance(schemes, dict) else {}
        self.security = document.get("security")
        self.refs = refs
        self.cache: dict[str, tuple[dict[str, str] | None, str]] = {}

    def scheme(self, name: str) -> tuple[dict[str, str] | None, str]:
        """The draft sign-in of the scheme *name*, or ``None`` with its
        unsupported kind. A name with no definition is ``undefined``."""
        if name not in self.cache:
            raw = self.schemes.get(name)
            try:
                scheme = self.refs.resolve(raw) if raw is not None else None
            except _Drop:
                scheme = {"type": "unknown"}
            found, kind = _scheme(scheme)
            self.cache[name] = (found, kind or "undefined")
        return self.cache[name]

    def effective(self, names: list[str], optional: bool) -> dict[str, str] | _Unsupported:
        """The first scheme of *names* that maps. With none, ``none`` when no
        name was given or the sign-in is optional, else :class:`_Unsupported`
        with the kind of the first name."""
        unsupported: str | None = None
        for name in names:
            found, kind = self.scheme(name)
            if found is not None:
                return found
            unsupported = unsupported or kind
        if unsupported is None or optional:
            return _NONE
        return _Unsupported(unsupported)

    def of(self, security: Any) -> dict[str, str] | _Unsupported:
        """The sign-in of a ``security`` list of an op or of the document."""
        return self.effective(*_requirement_names(security))

    def global_auth(self) -> dict[str, str] | _Unsupported:
        """The sign-in that an op with no ``security`` of its own takes: the
        top-level ``security``, or each defined scheme when it has none."""
        if isinstance(self.security, list):
            return self.of(self.security)
        names = [n for n in itertools.islice(self.schemes, MAX_SCHEME_NAMES) if isinstance(n, str)]
        return self.effective(names, False)


# ── The id and the label ────────────────────────────────────────────────────


def _plain(value: object) -> bool:
    """True for a text that the draft may hold: ``text_ok``, not empty, and
    the plain-field rule of ``validate`` (no URL, host, header or secret)."""
    if not isinstance(value, str) or not text_ok(value) or not value.strip():
        return False
    try:
        _check_text("draft", value)
    except TemplateError:
        return False
    return True


def _template_id(document: Mapping[str, Any], host: str) -> str:
    info = document.get("info")
    title = info.get("title") if isinstance(info, dict) else None
    found = template_id_of(title) if isinstance(title, str) else None
    if found is None:
        found = template_id_of(f"api_{host.split('.')[0]}")
    if found is None:  # an LDH label always gives an id; kept for safety
        raise Refused(422, "not_openapi")
    return found


def _label(document: Mapping[str, Any], template_id: str) -> str:
    info = document.get("info")
    title = info.get("title") if isinstance(info, dict) else None
    if _plain(title):
        return str(title)
    made = template_id.replace("_", " ").strip().capitalize()
    return made if _plain(made) else "Api"


# ── The ops ─────────────────────────────────────────────────────────────────


class _Refs:
    """The ``$ref`` steps of one document, with one budget for all of them."""

    def __init__(self, document: Any) -> None:
        self.document = document
        self.used = 0

    def resolve(self, node: Any) -> Any:
        """*node* with each ``$ref`` followed, as a local ``#/`` pointer, in
        at most :data:`MAX_REF_STEPS` steps. An external ref, a loop or a
        missing target raises :class:`_Drop`. A ref longer than
        :data:`MAX_REF_CHARS`, or with more than :data:`MAX_DEPTH` parts, is
        ``bad_ref`` before the split. Each step spends one of
        :data:`MAX_REF_RESOLUTIONS`, and past it :class:`_Spent` stops the
        walk. No ref causes a request."""
        steps = 0
        while isinstance(node, dict) and "$ref" in node:
            steps += 1
            if steps > MAX_REF_STEPS:
                raise _Drop("ref_loop")
            self.used += 1
            if self.used > MAX_REF_RESOLUTIONS:
                raise _Spent
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise _Drop("external_ref")
            if len(ref) > MAX_REF_CHARS or ref.count("/") > MAX_DEPTH:
                raise _Drop("bad_ref")
            node = self.document
            for raw in ref[2:].split("/"):
                part = raw.replace("~1", "/").replace("~0", "~")
                if isinstance(node, dict) and part in node:
                    node = node[part]
                elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
                    node = node[int(part)]
                else:
                    raise _Drop("bad_ref")
        return node


def _snake(value: str) -> str:
    """*value* in snake case, ASCII only."""
    out = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value)
    out = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", out)
    out = re.sub(r"[^A-Za-z0-9]+", "_", out).strip("_").lower()
    return re.sub(r"_+", "_", out)


def _op_name(operation_id: object, segments: list[str]) -> str:
    """``operationId`` in snake case, or ``get_`` plus the path segments."""
    if isinstance(operation_id, str) and len(operation_id) <= 256:
        name = _snake(operation_id)[:48].rstrip("_")
        if _OP_NAME.fullmatch(name):
            return name
    parts = [_snake(s.strip("{}")) for s in segments]
    name = "_".join(["get", *[p for p in parts if p]])[:48].rstrip("_")
    return name if _OP_NAME.fullmatch(name) else "get_op"


def _schema_of(refs: _Refs, version: str, param: Mapping[str, Any]) -> Mapping[str, Any]:
    if version == "2":
        return param
    schema = refs.resolve(param.get("schema"))
    return schema if isinstance(schema, dict) else {}


def _type_of(schema: Mapping[str, Any]) -> str | None:
    kind = schema.get("type")
    if isinstance(kind, list):
        named = [k for k in kind if k != "null"]
        kind = named[0] if len(named) == 1 else None
    return kind if isinstance(kind, str) else None


def _preset(place: str, name: str, schema: Mapping[str, Any]) -> str | None:
    """The preset of one parameter by the table of §2.14, or ``None``."""
    kind = _type_of(schema)
    if place == "path":
        return {"integer": "number", "string": "id"}.get(kind or "")
    if kind == "integer":
        return "page_size" if name in PAGE_SIZE_NAMES else "number"
    if kind == "boolean":
        return "word"
    if kind == "string":
        if schema.get("format") == "date":
            return "date"
        enum = schema.get("enum")
        if (isinstance(enum, list) and enum
                and all(isinstance(v, str) and _WORD.fullmatch(v) for v in enum)):
            return "word"
        return "search_word"
    return None


@dataclass
class _Candidate:
    base_name: str
    path: str
    title: str | None
    path_keys: dict[str, str]
    query_keys: dict[str, str]
    #: True when the op has a required query key. The draft does not hold
    #: it (``OP_KEYS`` is closed), but such an op is no test candidate.
    needs_query: bool = False

    @property
    def testable(self) -> bool:
        """The test read sends no argument, so only an op with no path key
        and no required query key can be the test op."""
        return not self.path_keys and not self.needs_query


@dataclass
class _Ops:
    """The walk of ``paths``: the kept ops, the dropped ops, the counts and
    the one sign-in of the draft."""

    refs: _Refs
    signs: _SignIns
    global_auth: dict[str, str] | _Unsupported
    version: str
    base: str
    template_id: str
    label: str
    host: str
    budget: int = DRAFT_MAX_BYTES
    kept: list[dict[str, Any]] = field(default_factory=list)
    #: The names of the kept ops that can be the test op.
    candidates: set[str] = field(default_factory=set)
    dropped: list[dict[str, Any]] = field(default_factory=list)
    dropped_count: int = 0
    seen: int = 0
    truncated: bool = False
    used: int = 0
    replaced: bool = False
    #: The sign-in of the first kept op that signs in. ``None`` until then.
    sign_in: dict[str, str] | None = None
    #: The kind of the first op that left for its sign-in.
    unsupported_kind: str | None = None

    def drop(self, op: str | None, reason: str) -> None:
        self.dropped_count += 1
        if len(self.dropped) < MAX_DROPPED:
            name = op if isinstance(op, str) and _OP_NAME.fullmatch(op) else None
            self.dropped.append({"op": name, "reason": reason})

    def run(self, paths: Mapping[str, Any]) -> None:
        try:
            self._walk(paths)
        except _Spent:
            self.truncated = True

    def _walk(self, paths: Mapping[str, Any]) -> None:
        items = operations = 0
        for raw_path, item in paths.items():
            if items >= MAX_PATH_ITEMS or operations >= MAX_OPERATIONS:
                self.truncated = True
                return
            items += 1
            try:
                item = self.refs.resolve(item)
            except _Drop as exc:
                self.seen += 1
                self.drop(None, exc.reason)
                continue
            if not isinstance(item, dict):
                continue
            operations += sum(1 for method in _METHODS if method in item)
            op = item.get("get")
            if not isinstance(op, dict):
                continue
            self.seen += 1
            self.one(raw_path, item, op)

    def _full_and_settled(self) -> bool:
        """True when no later op can enter the draft: it holds 50 ops, and
        it holds a test candidate or the 50th op was already replaced."""
        return len(self.kept) >= MAX_ORG_OPS and (self.replaced or bool(self.candidates))

    def one(self, raw_path: object, item: Mapping[str, Any], op: Mapping[str, Any]) -> None:
        if self._full_and_settled():
            # No work for an op that cannot enter: no ref is followed.
            self.drop(_op_name(op.get("operationId"), _segments(raw_path)), "too_many_ops")
            return
        try:
            found = self.candidate(raw_path, item, op)
        except _Drop as exc:
            self.drop(_op_name(op.get("operationId"), _segments(raw_path)), exc.reason)
            return
        full = len(self.kept) >= MAX_ORG_OPS
        if full and not found.testable:
            self.drop(found.base_name, "too_many_ops")
            return
        own = op.get("security")
        auth = self.signs.of(own) if isinstance(own, list) else self.global_auth
        if isinstance(auth, _Unsupported):
            self.unsupported_kind = self.unsupported_kind or auth.kind
            self.drop(found.base_name, "sign_in_unsupported")
            return
        signs_in = auth.get("kind") != "none"
        if signs_in and self.sign_in is not None and auth != self.sign_in:
            self.drop(found.base_name, "sign_in_differs")
            return
        out = self.kept[-1] if full else None
        names = {k["name"] for k in self.kept if k is not out}
        name = _unique(found.base_name, names)
        title = found.title or _title_of(name)
        try:
            operation = preset_operation(name, found.path, title, found.path_keys, found.query_keys)
            validate_org(self._alone(operation, auth), api_templates.CLIENT_HOSTS)
        except TemplateError as exc:
            self.drop(name, f"rule_{exc.rule}")
            return
        entry = {"name": name, "path": found.path, "title": title,
                 "path_keys": dict(found.path_keys), "query_keys": dict(found.query_keys)}
        size = _size(entry) + 2
        freed = _size(out) + 2 if out is not None else 0
        if self.used - freed + size > self.budget:
            self.drop(name, "too_large")
            return
        if out is not None:
            self.kept.pop()
            self.candidates.discard(out["name"])
            self.used -= freed
            self.drop(out["name"], "too_many_ops")
            self.replaced = True
        self.kept.append(entry)
        if found.testable:
            self.candidates.add(name)
        if signs_in and self.sign_in is None:
            self.sign_in = dict(auth)
        self.used += size

    def _alone(self, operation: Any, auth: Mapping[str, str]) -> Template:
        """The op in a template of its own, as the loader builds one."""
        return Template(
            id=self.template_id, label=self.label, summary=DRAFT_SUMMARY,
            hosts=((REGION, f"https://{self.host}"),),
            sign_in=SignIn(kind=auth["kind"], header=auth.get("header", ""),
                           scheme=auth.get("scheme", "")),
            context=(), operations=(operation,), limits=ORG_TEMPLATE_LIMITS, version=1)

    def candidate(self, raw_path: object, item: Mapping[str, Any],
                  op: Mapping[str, Any]) -> _Candidate:
        """The path, the keys and the title of one GET op, or :class:`_Drop`."""
        if (not isinstance(raw_path, str) or not raw_path.startswith("/")
                or raw_path.endswith("/") or len(raw_path) > MAX_TEXT):
            raise _Drop("bad_path")
        renamed: dict[str, str] = {}
        segments: list[str] = [s for s in self.base[1:].split("/")] if self.base else []
        for segment in raw_path[1:].split("/"):
            whole = _PLACEHOLDER.fullmatch(segment)
            if whole:
                key = _snake(whole.group(1))
                key = f"p_{key}" if key[:1].isdigit() else key
                if not _PATH_KEY.fullmatch(key) or key in renamed.values():
                    raise _Drop("bad_path")
                renamed[whole.group(1)] = key
                segment = "{" + key + "}"
            segments.append(segment)
        if not all(_SEGMENT.fullmatch(s) for s in segments):
            raise _Drop("bad_path")
        path = "/" + "/".join(segments)
        if len(path) > MAX_TEXT:
            # The connect plan holds each text of a draft to MAX_TEXT.
            raise _Drop("bad_path")
        path_keys, required, optional = self.params(item, op, renamed)
        if len(required) > MAX_ORG_QUERY_KEYS:
            raise _Drop("too_many_query_keys")
        query = (required + optional)[:MAX_ORG_QUERY_KEYS]
        summary = op.get("summary")
        return _Candidate(
            base_name=_op_name(op.get("operationId"), raw_path[1:].split("/")), path=path,
            title=str(summary) if _plain(summary) and len(str(summary)) <= MAX_TEXT else None,
            path_keys=path_keys, query_keys=dict(query), needs_query=bool(required))

    def params(self, item: Mapping[str, Any], op: Mapping[str, Any], renamed: dict[str, str],
               ) -> tuple[dict[str, str], list[tuple[str, str]], list[tuple[str, str]]]:
        """The path keys, the required query keys and the optional query
        keys. The op's own parameters take the place of those of the path
        item with the same name and place."""
        merged: dict[tuple[str, str], Mapping[str, Any]] = {}
        for source in (item.get("parameters"), op.get("parameters")):
            for raw in source if isinstance(source, list) else []:
                param = self.refs.resolve(raw)
                if isinstance(param, dict) and isinstance(param.get("name"), str):
                    merged[(param["name"], str(param.get("in")))] = param
        path_keys: dict[str, str] = {}
        required: list[tuple[str, str]] = []
        optional: list[tuple[str, str]] = []
        for (name, place), param in merged.items():
            needed = place == "path" or param.get("required") is True
            if place == "path":
                if name not in renamed:
                    continue
                preset = _preset("path", name, _schema_of(self.refs, self.version, param))
                if preset is None:
                    raise _Drop("no_preset")
                path_keys[renamed[name]] = preset
            elif place == "query":
                schema = _schema_of(self.refs, self.version, param)
                preset = _preset("query", name, schema) if _QUERY_KEY.fullmatch(name) else None
                if preset is None:
                    if needed:
                        raise _Drop("no_preset")
                    continue
                (required if needed else optional).append((name, preset))
            elif needed:
                raise _Drop("header_param" if place in ("header", "cookie") else "no_preset")
        if set(path_keys) != set(renamed.values()):
            raise _Drop("no_preset")
        return path_keys, required, optional


def _segments(raw_path: object) -> list[str]:
    return raw_path[1:].split("/") if isinstance(raw_path, str) and raw_path.startswith("/") else []


def _unique(name: str, taken: set[str]) -> str:
    """*name*, or *name* with ``_2``, ``_3`` and so on when it is taken."""
    if name not in taken:
        return name
    base = name[:44].rstrip("_")
    number = 2
    while f"{base}_{number}" in taken:
        number += 1
    return f"{base}_{number}"


def _title_of(name: str) -> str:
    """A title made from an op name, when the document gives no plain one."""
    made = name.replace("_", " ").strip().capitalize()
    return made if _plain(made) else "Read operation."


__all__ = [
    "ACCEPT",
    "DISCOVER_DAILY_CAP",
    "DISCOVER_DAILY_CODE",
    "DISCOVER_DAILY_COUNTER",
    "DISCOVER_NAMESPACE",
    "DOCUMENT_MAX_BYTES",
    "DOCUMENT_TOTAL_S",
    "DRAFT_MAX_BYTES",
    "DRAFT_SUMMARY",
    "MAX_DEPTH",
    "MAX_DROPPED",
    "MAX_NODES",
    "MAX_OPERATIONS",
    "MAX_PATH_ITEMS",
    "MAX_REF_STEPS",
    "PAGE_SIZE_NAMES",
    "UNSUPPORTED_KINDS",
    "Draft",
    "Refused",
    "build_draft",
    "check_document_url",
    "check_tree",
    "draft_from_document",
    "fetch_document",
    "parse_document",
    "read_body",
    "scan_yaml",
]
