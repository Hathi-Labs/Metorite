"""Read a Tally answer into an element tree (brief section 5.5).

1. **Encoding.** Read it from the answer: a byte order mark first, then the
   ``charset`` of the Content-Type, then the XML declaration, then UTF-8.
2. **Bad characters.** Remove each control character that XML 1.0 cannot
   hold, both raw and as a character reference such as ``&#4;``.
3. **Undeclared prefixes.** A Tally plug-in can add a tag such as
   ``<UDF:ICICIBANKTRANSID>`` to a collection answer with no ``xmlns:UDF``
   (recorded R12, 2026-12-02). A strict parser refuses an unbound prefix. So
   the root gets a declaration for each prefix that it does not declare.
   The readers never read those tags: they pass over them.
4. **Parse with defusedxml**, which refuses entity and DTD attacks.
5. **Status.** A ``STATUS`` of ``0`` is a refusal by TallyPrime.

The text of a refusal comes from Tally. The tools never show it to the
member as it is: they answer one plain sentence, and the log keeps the text.
"""

from __future__ import annotations

import codecs
import logging
import re
import xml.etree.ElementTree as ET

from defusedxml import ElementTree as SafeET

_RAW_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_CHAR_REF = re.compile(r"&#(x[0-9a-fA-F]+|[0-9]+);")
_DECL = re.compile(rb"^\s*<\?xml[^>]*encoding=[\"']([A-Za-z0-9._-]+)[\"']", re.I)
_DECL_TEXT = re.compile(r"^\s*<\?xml[^>]*\?>")
_CHARSET = re.compile(r"charset=\"?([A-Za-z0-9._-]+)", re.I)
# A prefix on a tag name or an attribute name, such as UDF in <UDF:X> or UDF:X="".
_PREFIX_USE = re.compile(r"(?:</?|\s)([A-Za-z_][A-Za-z0-9_.-]*):[A-Za-z_][A-Za-z0-9_.-]*")
_NAME_AT = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]*")
_DECLARED = re.compile(r"xmlns:([A-Za-z_][A-Za-z0-9_.-]*)\s*=")
_UNDECLARED_NS = "urn:tally-bridge:undeclared:"
log = logging.getLogger("tally_bridge.reader")
_BOMS = (
    # UTF-32 first: its little-endian mark starts with the UTF-16 one.
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


class TallyAnswerError(Exception):
    """An answer that the bridge cannot read, or that Tally marked as failed."""


class TallyRefused(TallyAnswerError):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class TallyNotFound(TallyRefused):
    """TallyPrime has no object of that name or id ("Could not find ...")."""


def refusal(detail: str) -> TallyRefused:
    """The refusal for one error text of TallyPrime."""
    if detail.lower().startswith("could not find"):
        return TallyNotFound(detail)
    return TallyRefused(detail)


def _encoding(body: bytes, content_type: str | None) -> str:
    for bom, name in _BOMS:
        if body.startswith(bom):
            return name
    if content_type:
        m = _CHARSET.search(content_type)
        if m:
            return m.group(1)
    m = _DECL.match(body)
    if m:
        return m.group(1).decode("ascii")
    return "utf-8"


def _fault_kind(exc: ET.ParseError) -> str:
    """The kind of a parse fault, such as "not well-formed (invalid token)",
    without the position that expat appends. It holds no text of the answer."""
    from xml.parsers import expat

    code = getattr(exc, "code", None)
    if isinstance(code, int):
        try:
            return str(expat.ErrorString(code))
        except Exception:  # an unknown code
            pass
    return "unknown"


def _drop_bad_ref(m: re.Match[str]) -> str:
    ref = m.group(1)
    code = int(ref[1:], 16) if ref[0] in "xX" else int(ref)
    surrogate = 0xD800 <= code <= 0xDFFF
    if code in (9, 10, 13) or (32 <= code <= 0x10FFFF and code not in (0xFFFE, 0xFFFF)):
        return "" if surrogate else m.group(0)
    return ""


def _is_utf8(name: str) -> bool:
    try:
        return codecs.lookup(name).name == "utf-8"
    except LookupError:
        return False


def _decode(body: bytes, name: str) -> str:
    """Decode *body* as *name*. CONN-7b: TallyPrime 7.1 sent a ledger list in
    Windows-1252 (a 0xA0 byte, a non-breaking space, inside names), with no
    BOM, while the request said UTF-8. So when UTF-8 fails, the answer is
    read as cp1252. A byte that cp1252 leaves undefined reads as Latin-1."""
    try:
        return body.decode(name)
    except UnicodeDecodeError as exc:
        if not _is_utf8(name):
            raise
        log.warning(
            "The answer is not UTF-8 at byte %d of %d. It is read as Windows-1252.",
            exc.start,
            len(body),
        )
    try:
        return body.decode("cp1252")
    except UnicodeDecodeError:
        return body.decode("latin-1")


def clean(body: bytes, content_type: str | None = None) -> str:
    """The answer as text, with the characters removed that XML cannot hold."""
    name = _encoding(body, content_type)
    try:
        text = _decode(body, name)
    except (LookupError, UnicodeDecodeError) as exc:
        raise TallyAnswerError(f"The answer is not readable as {name}.") from exc
    text = _DECL_TEXT.sub("", text.lstrip("﻿"), count=1)
    text = _RAW_CTRL.sub("", text)
    return _declare_prefixes(_CHAR_REF.sub(_drop_bad_ref, text))


def _root_attrs(text: str) -> tuple[int, int] | None:
    """Where the attributes of the root start tag lie: (start, end).

    A plain scan, linear in the text: it passes over comments, processing
    instructions and a DOCTYPE before the root, and over quoted attribute
    values, where a ``>`` does not end the tag. None when no root reads.
    """
    i, n = 0, len(text)
    while True:
        i = text.find("<", i)
        if i < 0 or i + 1 >= n:
            return None
        if text.startswith("<!--", i):
            end = text.find("-->", i + 4)
            if end < 0:
                return None
            i = end + 3
        elif text[i + 1] in "?!":
            end = text.find(">", i + 2)
            if end < 0:
                return None
            i = end + 1
        else:
            break
    name = _NAME_AT.match(text, i + 1)
    if name is None:
        return None
    start = j = name.end()
    quote = ""
    while j < n:
        ch = text[j]
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch == ">":
            end = j - 1 if text[j - 1] == "/" else j
            return start, end
        j += 1
    return None


def _declare_prefixes(text: str) -> str:
    """Declare on the root each prefix that the root does not declare.

    A declaration deeper in the answer still wins for its own subtree. The
    namespace of an added declaration is a fixed URN, so no answer text ever
    becomes part of a namespace name.
    """
    used = {m.group(1) for m in _PREFIX_USE.finditer(text)} - {"xml", "xmlns"}
    if not used:
        return text
    root = _root_attrs(text)
    if root is None:
        return text
    declared = set(_DECLARED.findall(text, root[0], root[1]))
    missing = sorted(used - declared)
    if not missing:
        return text
    decls = "".join(f' xmlns:{p}="{_UNDECLARED_NS}{p}"' for p in missing)
    return text[: root[0]] + decls + text[root[0] :]


def parse_answer(
    body: bytes, content_type: str | None = None, resp_status: str | None = None
) -> ET.Element:
    """Parse one answer, and raise TallyRefused when it is a refusal.

    *resp_status* is the HTTP header ``RESPSTATUS``: 1 on success and 0 on an
    error (recorded 2026-12-02). A 0 is a refusal, whatever the body holds.
    """
    text = clean(body, content_type)
    if (resp_status or "").strip() == "0":
        raise refusal(_error_text(text))
    try:
        root = SafeET.fromstring(text)
    except ET.ParseError as exc:
        # CONN-7b: the position of the fault, never the text of the answer.
        line, column = getattr(exc, "position", (0, 0))
        log.warning(
            "The answer is not well-formed XML: %s, line %d, column %d, %d characters.",
            _fault_kind(exc),
            line,
            column,
            len(text),
        )
        raise TallyAnswerError("The answer is not well-formed XML.") from exc
    except Exception as exc:  # defusedxml refuses DTDs and entities with its own errors
        raise TallyAnswerError("The answer holds XML that the bridge refuses.") from exc
    check_status(root)
    return root


# Where TallyPrime puts the status of an answer. A STATUS deeper in the data
# can be a field of a record, so the check reads these places only.
_STATUS_AT = ("STATUS", "HEADER/STATUS", "BODY/STATUS", "BODY/DATA/STATUS")
# Where TallyPrime puts a bare <RESPONSE>text</RESPONSE> refusal.
_RESPONSE_AT = (".", "BODY/RESPONSE", "BODY/DATA/RESPONSE")


def _error_text(text: str) -> str:
    """The error text of a refused answer, or a fixed text when none reads."""
    try:
        root = SafeET.fromstring(text)
    except Exception:
        return "RESPSTATUS 0"
    if root.tag == "ERRORMSG" and (root.text or "").strip():
        return (root.text or "").strip()
    return _detail(root) if _detail(root) != "STATUS 0" else "RESPSTATUS 0"


def check_status(root: ET.Element) -> None:
    """Raise TallyRefused when the answer is a refusal.

    A refusal is a root ERRORMSG, a STATUS of 0, any LINEERROR, or a RESPONSE
    that holds only text. TallyPrime 7.1 answered an unknown voucher GUID with
    ``<ERRORMSG>Could not find Voucher:<guid>!</ERRORMSG>`` (recorded R11).
    """
    if root.tag == "ERRORMSG":
        raise refusal((root.text or "").strip() or "ERRORMSG")
    for path in _STATUS_AT:
        status = root.find(path)
        if status is not None and (status.text or "").strip() == "0":
            raise TallyRefused(_detail(root))
    if root.find(".//LINEERROR") is not None:
        raise TallyRefused(_detail(root))
    for path in _RESPONSE_AT:
        el = root if path == "." else root.find(path)
        if el is not None and el.tag == "RESPONSE" and len(el) == 0 and (el.text or "").strip():
            raise refusal((el.text or "").strip())


def _detail(root: ET.Element) -> str:
    for path in (".//LINEERROR", ".//ERRORMSG", ".//DESC", ".//ERROR"):
        el = root.find(path)
        if el is not None and (el.text or "").strip():
            return (el.text or "").strip()
    return "STATUS 0"
