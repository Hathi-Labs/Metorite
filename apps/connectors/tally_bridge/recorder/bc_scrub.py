"""The scrub of the Business Central recorder (BC-OP-5, §3.8.15.8).

The rule is **default deny**. A value stays only when this module names why it
is safe: a boolean, a date, an enum of BC, a currency code, a version. Each
other text becomes a token, each GUID becomes a synthetic GUID, and each
number becomes another number. An equal value becomes an equal token, so the
rows of a recording still agree with each other.

Three things keep their **form**, because the recorder exists to learn it:

- An amount as text, such as ``72,893.84``: the separators and the number of
  digits stay, and each digit changes. A zero stays a zero.
- A company name: each run of letters and digits becomes ``a`` (or ``ü`` for a
  run outside ASCII). Punctuation, spaces and ``%`` with two hex digits stay.
- A ``@odata.nextLink``: the encoding of each character of the company segment,
  the case of the server instance, and whether the host is the configured one.

``check`` reads the scrubbed documents again. When it finds a value that no
rule allows, the recorder writes nothing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import unicodedata
from decimal import Decimal
from typing import Any
from urllib.parse import quote, unquote, urlsplit

#: The instance and the hosts of a recorded link. ``HOST`` is the configured
#: server. ``OTHER_HOST`` is any other place, such as ``PublicODataBaseUrl``.
INSTANCE = "BC230"
HOST = "http://bc.example.invalid"
OTHER_HOST = "http://public.example.invalid"

_GUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_FAKE_GUID = re.compile(r"00000000-0000-4000-9000-[0-9]{12}")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(T[\d:.]+(Z|[+-]\d{2}:\d{2})?)?")
VERSION = re.compile(r"[0-9]{1,6}(\.[0-9]{1,8}){0,4}( W1| [A-Z]{2})?")
_ENUM = re.compile(r"[A-Za-z_][A-Za-z0-9_ ]{0,39}")
_CURRENCY = re.compile(r"[A-Z]{3}")
_AMOUNT_TEXT = re.compile(
    r"[\s\-+(\u2212]*(?:[A-Z]{3}\s?|[\u20b9$\u20ac\u00a3]\s*)?\d[\d.,' \u00a0\u202f]*\)?[-\u2212]?"
    r"(\s*(?:Dr|Cr|[A-Z]{3}))?\s*[\u20b9\u20ac]?"
)
_TOKEN = re.compile(r"SCRUBBED(-[A-Za-z0-9_@.]+-[0-9]+)?")
_KEY = re.compile(r"[@A-Za-z_][A-Za-z0-9_.@]{0,79}")
_ERROR_CODE = re.compile(r"[A-Za-z0-9_.]{1,80}")
_EMAIL = re.compile(r"[^\s\"'<>@]+@[^\s\"'<>@]+\.[A-Za-z]{2,}")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://([^/\"'\s?]+)")

#: The only paths with no company name that a link may hold after its root.
_PLAIN_REST = re.compile(
    r"companies|Company|\$metadata|"
    r"companies(?:\(|%28)00000000-0000-4000-9000-[0-9]{12}(?:\)|%29)/[A-Za-z]{1,60}"
    # The lines of one document: ``salesOrders(<id>)/salesOrderLines``.
    r"(?:(?:\(|%28)00000000-0000-4000-9000-[0-9]{12}(?:\)|%29)/[A-Za-z]{1,60})?"
)
_AMOUNT_KEY = re.compile(r"amount|balance|debit|credit|price|cost|inventory|total|limit|netchange", re.I)
_ENUM_KEYS = frozenset(
    {"status", "blocked", "documentType", "Document_Type", "accountType"}
)
_CURRENCY_KEYS = frozenset({"currencyCode", "Currency_Code"})
_VERSION_KEYS = frozenset({"systemVersion"})
_COMPANY_NAME_KEYS = frozenset({"name", "Name"})


def _is_letter(ch: str) -> bool:
    if ch.isascii():
        return ch.isalnum()
    return unicodedata.category(ch)[0] in ("L", "N", "M")


def _is_hex(units: list[tuple[str, bool]], at: int) -> bool:
    return at < len(units) and units[at][0] in "0123456789abcdefABCDEF"


def _plain_hex(pair: str) -> str:
    """The two hex digits of a ``%XX`` that is part of a name. A link that is
    encoded twice can spell a name this way, so a byte of a letter changes. A
    byte that UTF-8 never holds, such as ``FF``, stays."""
    byte = int(pair, 16)
    if byte < 128:
        return "41" if chr(byte).isalnum() else pair
    if byte <= 0xBF:
        return "BC"
    return "C3" if 0xC2 <= byte <= 0xF4 else pair


def _skeleton(units: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """The form of a name. A unit is a character, and whether it was encoded."""
    out: list[tuple[str, bool]] = []
    run = ""  # the class of the open run of letters: "a", "ü" or none
    i = 0
    while i < len(units):
        ch, encoded = units[i]
        if ch == "%" and _is_hex(units, i + 1) and _is_hex(units, i + 2):
            out.append(units[i])
            pair = _plain_hex(units[i + 1][0] + units[i + 2][0])
            out += [(pair[0], units[i + 1][1]), (pair[1], units[i + 2][1])]
            i, run = i + 3, ""
            continue
        if _is_letter(ch):
            kind = "a" if ch.isascii() else "ü"
            if kind != run:
                out.append((kind, encoded and kind == "ü"))
                run = kind
        else:
            out.append((ch, encoded))
            run = ""
        i += 1
    return out


def _units(segment: str) -> list[tuple[str, bool]]:
    """A path segment as characters. A byte that is not UTF-8 stays as a
    surrogate, so it goes back out as the same ``%XX``."""
    out: list[tuple[str, bool]] = []
    for part in re.split(r"((?:%[0-9A-Fa-f]{2})+)", segment):
        if re.fullmatch(r"(?:%[0-9A-Fa-f]{2})+", part):
            raw = bytes.fromhex(part.replace("%", ""))
            out.extend((c, True) for c in raw.decode("utf-8", "surrogateescape"))
        else:
            out.extend((c, False) for c in part)
    return out


def _emit(units: list[tuple[str, bool]]) -> str:
    out = []
    for ch, encoded in units:
        if "\udc80" <= ch <= "\udcff":
            out.append(f"%{ord(ch) - 0xDC00:02X}")
        elif encoded:
            out.append(quote(ch, safe=""))
        else:
            out.append(ch)
    return "".join(out)


def is_skeleton(name: str) -> bool:
    """True when *name* is a scrubbed company name."""
    m = re.match(r"c[0-9]+", name)
    if not m:
        return False
    rest = re.sub(r"%[0-9A-Fa-f]{2}", "", name[m.end() :])
    return all(ch in ("a", "ü") or not _is_letter(ch) for ch in rest)


class Scrubber:
    """One scrub of one recording. The salt is never written, so a token or a
    digit cannot be turned back into the value of BC."""

    def __init__(self, *, url: str, instance: str, services: tuple[str, ...] = ()) -> None:
        self._here = urlsplit(url)
        self._instance = instance
        self._services = services
        self._salt = secrets.token_bytes(32)
        self._guids: dict[str, str] = {}
        self._tokens: dict[tuple[str, str], str] = {}
        self._skips: dict[str, str] = {}
        self._companies: dict[str, int] = {}

    # -- single values ------------------------------------------------------

    def company(self, name: str) -> str:
        n = self._companies.setdefault(name, len(self._companies) + 1)
        return f"c{n}" + _emit(_skeleton([(c, False) for c in name]))

    def guid(self, value: str) -> str:
        key = value.lower()
        if key not in self._guids:
            self._guids[key] = f"00000000-0000-4000-9000-{len(self._guids) + 1:012d}"
        return self._guids[key]

    def token(self, key: str, value: str) -> str:
        found = self._tokens.get((key, value))
        if found is None:
            n = sum(1 for k, _ in self._tokens if k == key) + 1
            found = self._tokens[(key, value)] = f"SCRUBBED-{key}-{n}"
        return found

    def _stream(self, value: str, size: int) -> list[int]:
        out: list[int] = []
        block = 0
        while len(out) < size:
            out.extend(hmac.new(self._salt, f"{block}:{value}".encode(), hashlib.sha256).digest())
            block += 1
        return out[:size]

    def amount_text(self, value: str) -> str:
        """The same layout with other digits. Zero stays zero."""
        digits = [i for i, c in enumerate(value) if c.isdigit()]
        if all(value[i] == "0" for i in digits):
            return value
        out = list(value)
        for n, (i, byte) in enumerate(zip(digits, self._stream(value, len(digits)), strict=True)):
            out[i] = str(1 + byte % 9) if n == 0 else str(byte % 10)
        return "".join(out)

    def number(self, value: int | float | Decimal) -> int | float:
        """Another number with the same sign and the same kind. Zero stays zero."""
        d = Decimal(str(value))
        if d == 0:
            return 0 if isinstance(value, int) else 0.0
        stream = self._stream(str(d), 4)
        whole = 1000 + int.from_bytes(bytes(stream[:2]), "big") % 9000
        sign = -1 if d < 0 else 1
        if isinstance(value, int):
            return sign * whole
        places = max(1, -int(d.as_tuple().exponent))
        part = int.from_bytes(bytes(stream[2:]), "big") % (10 ** min(places, 4))
        return float(sign * (whole + Decimal(part).scaleb(-min(places, 4))))

    def text(self, key: str, value: str, *, company_row: bool = False) -> str:
        if not value.strip():
            return value
        if company_row and key in _COMPANY_NAME_KEYS:
            return self.company(value)
        if key.startswith("@"):
            return "SCRUBBED"
        if _GUID.fullmatch(value):
            return self.guid(value)
        if _DATE.fullmatch(value):
            return value
        if key in _VERSION_KEYS and VERSION.fullmatch(value):
            return value
        if key in _ENUM_KEYS and _ENUM.fullmatch(value):
            return value
        if key in _CURRENCY_KEYS and _CURRENCY.fullmatch(value):
            return value
        if _AMOUNT_KEY.search(key) and len(value) <= 40 and any(c.isdigit() for c in value):
            # An amount in a form that is not known keeps its marks and its
            # digit layout, because that form is what the recorder must learn.
            if not _AMOUNT_TEXT.fullmatch(value):
                value = "".join("a" if c.isalpha() else c for c in value)
            return self.amount_text(value)
        return self.token(key, value)

    def value(self, key: str, value: Any, *, company_row: bool = False) -> Any:
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, str):
            return self.text(key, value, company_row=company_row)
        if isinstance(value, int | float | Decimal):
            return self.number(value)
        if isinstance(value, list):
            return [self.value(key, v, company_row=company_row) for v in value]
        if isinstance(value, dict):
            return self.row(value, company_row=company_row)
        return "SCRUBBED"

    def row(self, row: dict[str, Any], *, company_row: bool = False) -> dict[str, Any]:
        return {
            k: self.value(k, v, company_row=company_row)
            for k, v in row.items()
            if _KEY.fullmatch(k)
        }

    # -- links --------------------------------------------------------------

    def _instance_form(self, found: str) -> str:
        if found == self._instance:
            return INSTANCE
        return INSTANCE.lower() if found.casefold() == self._instance.casefold() else "OTHER"

    def _query(self, query: str) -> str:
        out = []
        for pair in query.split("&"):
            key, eq, value = pair.partition("=")
            name = unquote(key)
            if name in ("$top", "$skip", "$select", "$orderby"):
                out.append(pair)
            elif name == "$skiptoken":
                held = self._skips.setdefault(unquote(value), f"T{len(self._skips) + 1}")
                out.append(f"{key}{eq}{held}")
            elif name in ("$filter", "aid", "$format", "company"):
                out.append(f"{key}{eq}SCRUBBED")
            else:
                out.append("SCRUBBED")
        return "&".join(out)

    def _rest(self, rest: str, company: str | None) -> str:
        """The part of a path after ``api/v2.0/`` or ``ODataV4/``."""
        m = re.fullmatch(
            r"(Company(?:\(|%28)(?:'|%27))(.*)((?:'|%27)(?:\)|%29))(/[^/]*)?", rest, re.I | re.S
        )
        if m:
            segment = m.group(2)
            name = company
            if name is None:
                name = unquote(segment).replace("''", "'")
            self.company(name)
            scrubbed = f"c{self._companies[name]}" + _emit(_skeleton(_units(segment)))
            service = m.group(4) or ""
            if service[1:] not in self._services:
                service = "/SCRUBBED" if service else ""
            return m.group(1) + scrubbed + m.group(3) + service
        rest = _GUID.sub(lambda g: self.guid(g.group(0)), rest)
        return rest if _PLAIN_REST.fullmatch(rest) else "SCRUBBED"

    def link(self, link: str, *, company: str | None = None) -> str:
        """A ``nextLink``, or the path and query of a request, scrubbed in a way
        that keeps what the reader checks. *company* is the real company name of
        the request that the link answers."""
        place, mark, query = link.partition("?")
        host = ""
        absolute = re.match(r"([A-Za-z][A-Za-z0-9+.-]*://[^/]*)(.*)", place, re.S)
        if absolute:
            there, place = urlsplit(absolute.group(1)), absolute.group(2)
            try:
                same = (
                    there.scheme == self._here.scheme
                    and (there.hostname or "") == (self._here.hostname or "")
                    and port_of(there) == port_of(self._here)
                    and "@" not in there.netloc
                )
            except ValueError:  # a port that is not a number
                same = False
            host = HOST if same else OTHER_HOST
        root = re.search(r"(api/v2\.0|ODataV4)/", place, re.I)
        if root:
            head = [s for s in place[: root.start()].split("/") if s]
            parts = []
            if head:
                parts = ["extra"] * (len(head) - 1) + [self._instance_form(head[-1])]
            lead = "/" if place.startswith("/") else ""
            path = (
                lead
                + "".join(p + "/" for p in parts)
                + root.group(0)
                + self._rest(place[root.end() :], company)
            )
        else:
            # A public base URL can rewrite the path. Keep the slash and the form.
            lead = "/" if place.startswith("/") or host else ""
            path = lead + self._rest(place.lstrip("/"), company)
        return host + path + (mark + self._query(query) if mark else "")

    # -- a whole answer -----------------------------------------------------

    def body(
        self, body: Any, *, company_row: bool, company: str | None
    ) -> dict[str, Any] | None:
        """The parsed JSON body of one answer, or None when it is not an object."""
        if not isinstance(body, dict):
            return None
        out: dict[str, Any] = {}
        for key, value in body.items():
            if key == "@odata.nextLink" and isinstance(value, str):
                out[key] = self.link(value, company=company)
            elif key == "@odata.context":
                out[key] = "SCRUBBED"
            elif key == "value" and isinstance(value, list):
                out[key] = [
                    self.row(r, company_row=company_row) for r in value if isinstance(r, dict)
                ]
            elif key == "error":
                code = value.get("code") if isinstance(value, dict) else None
                out[key] = {
                    "code": code
                    if isinstance(code, str) and _ERROR_CODE.fullmatch(code)
                    else "SCRUBBED"
                }
            elif _KEY.fullmatch(key):
                out[key] = self.value(key, value, company_row=company_row)
        return out


def port_of(parts: Any) -> int:
    return parts.port or (443 if parts.scheme == "https" else 80)


# -- the check ------------------------------------------------------------------


def _allowed(key: str, value: Any, company_row: bool) -> bool:
    if value is None or isinstance(value, bool):
        return True
    if isinstance(value, int | float):
        return abs(value) < 10_000
    if not isinstance(value, str):
        return False
    if not value.strip() or _TOKEN.fullmatch(value) or _FAKE_GUID.fullmatch(value):
        return True
    if _DATE.fullmatch(value):
        return True
    if company_row and key in _COMPANY_NAME_KEYS:
        return is_skeleton(value)
    if key in _VERSION_KEYS:
        return bool(VERSION.fullmatch(value))
    if key in _ENUM_KEYS:
        return bool(_ENUM.fullmatch(value))
    if key in _CURRENCY_KEYS:
        return bool(_CURRENCY.fullmatch(value))
    if not _AMOUNT_KEY.search(key) or len(value) > 40:
        return False
    return bool(_AMOUNT_TEXT.fullmatch(value)) or all(c == "a" for c in value if c.isalpha())


def _walk(value: Any, key: str, where: str, company_row: bool, out: list[str]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _walk(v, k, f"{where}.{k}", company_row, out)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _walk(v, key, f"{where}[{i}]", company_row, out)
    elif not _allowed(key, value, company_row):
        out.append(f"{where}: a value that no rule of the scrub allows")


def _strings(value: Any):
    if isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)
    elif isinstance(value, str):
        yield value


def _link_ok(link: str) -> bool:
    """True when a recorded request or ``nextLink`` has only scrubbed parts."""
    place, _, query = link.partition("?")
    for host in (HOST, OTHER_HOST):
        place = place.removeprefix(host)
    root = re.search(r"(api/v2\.0|ODataV4)/", place, re.I)
    if root:
        if not re.fullmatch(r"/?(?:(?:extra|OTHER|BC230|bc230)/)*", place[: root.start()]):
            return False
        rest = place[root.end() :]
    else:
        rest = place.removeprefix("/")
    named = re.fullmatch(
        r"Company(?:\(|%28)(?:'|%27)(.*)(?:'|%27)(?:\)|%29)(?:/([A-Za-z_]{1,64}))?", rest, re.I | re.S
    )
    if named:
        if not is_skeleton(unquote(named.group(1), errors="replace")):
            return False
    elif rest != "SCRUBBED" and not _PLAIN_REST.fullmatch(rest):
        return False
    for pair in query.split("&") if query else []:
        key, _, value = pair.partition("=")
        name = unquote(key)
        if name in ("$top", "$skip"):
            if not value.isdigit():
                return False
        elif name in ("$select", "$orderby"):
            if not re.fullmatch(r"[A-Za-z0-9_, ]*", unquote(value)):
                return False
        elif name == "$skiptoken":
            if not re.fullmatch(r"T[0-9]+", value):
                return False
        elif pair != "SCRUBBED" and value != "SCRUBBED":
            return False
    return True


def _names(document: dict[str, Any]) -> list[Any]:
    """The company names of a facts file. In a request file the key is a flag."""
    names = document.get("companies")
    return names if isinstance(names, list) else []


def _check_links(document: dict[str, Any]) -> list[str]:
    links = [document.get("request")]
    body = document.get("body")
    if isinstance(body, dict):
        links.append(body.get("@odata.nextLink"))
    links += [x.get("after") for x in document.get("next_links") or []]
    if any(isinstance(x, str) and not _link_ok(x) for x in links):
        return ["a request or a nextLink with a part that is not scrubbed"]
    return []


def _check_body(body: dict[str, Any], company_row: bool) -> list[str]:
    out: list[str] = []
    for key, value in body.items():
        if key == "@odata.nextLink":
            continue
        if key == "error":
            code = value.get("code") if isinstance(value, dict) else None
            if not (isinstance(code, str) and _ERROR_CODE.fullmatch(code)):
                out.append("body.error: not a plain error code")
        elif key == "value":
            _walk(value, key, "body.value", company_row, out)
        elif value != "SCRUBBED":
            _walk(value, key, f"body.{key}", company_row, out)
    return out


#: The recorder writes the values of these keys itself, from a fixed list.
_OWN_KEYS = ("auth", "tls", "mode")


def _bc_text(document: dict[str, Any]) -> list[str]:
    """Each string of a document, less the words that the recorder writes
    itself. So a server named ``bc`` or ``bc230`` does not match a placeholder."""
    out = []
    for value in _strings({k: v for k, v in document.items() if k not in _OWN_KEYS}):
        value = value.replace(HOST, " ").replace(OTHER_HOST, " ")
        value = re.sub(r"SCRUBBED(-[A-Za-z0-9_@.]+-[0-9]+)?", " ", value)
        value = re.sub(r"/(BC230|bc230)/", "/ /", value)
        out.append(value)
    return out


def _holds(texts: list[str], word: str) -> bool:
    whole = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(word)}(?![A-Za-z0-9_])", re.I)
    return any(whole.search(t) for t in texts)


#: The inputs of a call with no value of the customer: the kind and the dates.
PLAIN_ARGS = frozenset({"type", "from_date", "to_date", "date"})


def _check_calls(document: dict[str, Any]) -> list[str]:
    """Each input of a recorded call is a token, a scrubbed company name, or a
    plain input with a plain value."""
    out = []
    for call in document.get("calls") or []:
        for key, value in call.get("args", {}).items():
            if key == "company":
                good = isinstance(value, str) and is_skeleton(value)
            elif key == "type":
                good = isinstance(value, str) and re.fullmatch(r"[a-z_]{1,30}", value)
            elif key in PLAIN_ARGS:
                good = isinstance(value, str) and _DATE.fullmatch(value)
            elif isinstance(value, bool):
                good = True
            elif isinstance(value, int):
                good = value == 0 or key == "limit"
            else:
                held = value if isinstance(value, list) else [value]
                good = all(isinstance(v, str) and v.startswith("SCRUBBED-") for v in held)
            if not good:
                out.append(f"calls: the input {key} is not scrubbed")
    return out


def check(
    document: dict[str, Any],
    forbidden: tuple[str, ...] = (),
    secrets_: tuple[str, ...] = (),
) -> list[str]:
    """Why this document must not be written. An empty list means it may.

    A message names the place and never the value. *secrets_* holds the key.
    *forbidden* holds the user, the host and the company names."""
    out: list[str] = []
    text = json.dumps(document, ensure_ascii=False)
    if _EMAIL.search(text):
        out.append("a mail address")
    for host in _URL.findall(text):
        if not host.endswith(".example.invalid"):
            out.append("a link to a host that is not a placeholder")
    for secret in secrets_:
        # A key matches anywhere. A short one matches as a whole word only.
        found = (
            any(secret.casefold() in s.casefold() for s in _strings(document))
            if len(secret) >= 8
            else _holds(_bc_text(document), secret)
        )
        if secret and found:
            out.append("the key or the password")
    texts = _bc_text(document)
    for n, word in enumerate(forbidden):
        if word and _holds(texts, word):
            out.append(f"forbidden text number {n} (the user, the host or a company name)")
    out += _check_links(document)
    out += _check_calls(document)
    if not all(is_skeleton(n) for n in _names(document) if isinstance(n, str)):
        out.append("companies: a name that is not scrubbed")
    body = document.get("body")
    if isinstance(body, dict):
        out += _check_body(body, bool(document.get("companies")))
    return out
