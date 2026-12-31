"""The text of a chat attachment, by pure parsing (H-229).

D85 took ``code_task`` from every shared agent. On 2026-10-02 and 2026-10-03
the projects-assistant of a customer org used it on the production host to
read a member's ``.docx``. This module gives that flow back with no code
execution at all: it parses bytes and returns text.

**It never runs in the gateway process** (task 6072). Each reader here runs in a
confined child, through :mod:`acb_skills.attachment_child`. A fence fails when a
caller of ``apps/`` or ``packages/`` calls a reader of this module directly. A
:class:`MemoryError` is the memory cap of that child, so no reader hides it.

The rules, each with a test in ``tests/unit/test_read_attachment.py``,
``tests/unit/test_attachment_xlsx.py`` or
``tests/unit/test_attachment_formats.py``:

* **No subprocess and no code.** ``.docx`` is a zip read with :mod:`zipfile`
  and :mod:`xml.parsers.expat` from the standard library. ``.pdf`` goes
  through ``pypdf``, which is pure Python. Its one subprocess, ``jbig2dec`` for
  a JBIG2 image, is switched off for every parse here
  (``jbig2dec_binary=None``).
* **Bounded.** The input is at most :data:`MAX_FILE_BYTES`. A ``.docx`` reads
  ONE part, the main document, and stops at :data:`MAX_DOCX_XML_BYTES` of
  decompressed XML, so a zip bomb costs no more than that. A PDF reads at most
  :data:`MAX_PDF_PAGES` pages, each stream decompresses to at most
  :data:`PDF_STREAM_LIMIT`, and a page enters a form at most
  :data:`PDF_MAX_FORM_INVOCATIONS` times. Text files keep
  :data:`MAX_TEXT_LINES` lines. The text kept is at most
  :data:`MAX_EXTRACT_CHARS`.
* **A deadline that stops a parse in the middle** (PR #609 fix round 1). A PDF
  checks :data:`DEADLINE_SECONDS` before each operator, through pypdf's
  visitor, also inside a page. A Word part checks it between chunks and
  inside a chunk.
* **The font setup of a PDF page has caps** (fix round 2). pypdf builds every
  font entry before the first operator, where the visitor does not run. So
  each resource dictionary that a page can reach holds at most
  :data:`PDF_MAX_FONTS` entries and :data:`PDF_MAX_FONT_BYTES` of font program
  bytes (:func:`_check_fonts`). A page past a cap is not parsed, and the other
  pages are read. A PDF with no other text raises :class:`FontsRefused`, and
  OCR may then read its pages (``attachment_tools``).
* **A Word part is UTF-8 and has no DTD.** Another encoding is refused before
  the parse, and the parser refuses a DTD and an entity declaration at its
  first event, so no entity is ever expanded. The parse keeps no tree, each
  element costs O(1), and the depth and the element count have caps
  (:data:`MAX_DOCX_DEPTH`, :data:`MAX_DOCX_ELEMENTS`).
* **A clean refusal.** Every failure raises :class:`AttachmentRefused`, with
  a sentence for the member. No parser exception reaches the caller.
* **An Excel workbook takes the Word path** (WS-17 EM-T11b, spec
  ``email_app_master_plan.md`` §10.4.13). A ``.xlsx`` is read with the same
  zip and XML helpers as a ``.docx``, with no ``openpyxl``. Each helper takes
  the format name, so a ``.docx`` keeps each refusal sentence. The reader
  follows the relationships of the workbook, reads only parts in ``xl/``,
  reads each part once, and gives each sheet as rows of cells with a tab
  between two columns. A formula gives its cached value. The caps of a
  workbook stop the read and set ``stopped``: :data:`MAX_XLSX_SHEETS`,
  :data:`MAX_XLSX_ROWS`, :data:`MAX_XLSX_COLUMN`, :data:`MAX_XLSX_CELLS`,
  :data:`MAX_XLSX_STRINGS`, :data:`MAX_XLSX_XML_BYTES` and
  :data:`MAX_EXTRACT_CHARS`. A strings part over
  :data:`MAX_XLSX_STRINGS_BYTES` is refused.
* **HTML is the standard library parser** (EM-T11b). ``html.parser`` with
  ``convert_charrefs=True`` expands no declared entity. The parse drops
  scripts, styles, templates, the head, comments and declarations, and it
  checks the deadline before each chunk.
* **A deck and an OpenDocument file stream** (attachment formats). A
  ``.pptx`` reads each slide in deck order, then its speaker notes, with the
  Word helpers. An ``.odt``, ``.ods`` or ``.odp`` reads ``content.xml`` only.
  Each part unpacks INTO the parse (:func:`_stream_xml`), so a zip bomb stops
  at :data:`MAX_DOCX_XML_BYTES` with ``stopped`` and keeps the text before
  it. :data:`MAX_OFFICE_ELEMENTS` stops a package before :class:`_Guard`
  refuses one part. A spreadsheet keeps the caps of an Excel workbook, and a
  repeated empty cell or row costs nothing.
* **RTF is a small control-word stripper** (:func:`_rtf_text`). It skips
  pictures, objects, field codes and each ``{\\*\\...}`` group, skips the
  bytes of ``\\binN``, and caps the open groups (:data:`MAX_RTF_DEPTH`).
* **An attached mail goes through** :mod:`acb_skills.attachment_mail` (task
  6040). It gives the headers, the names of the files and the body, and it
  holds the caps in front of the standard library parser.
* **A text kind is never parsed.** ``.json``, ``.xml``, ``.yaml`` and the
  rest are lines of text, so an ``.xml`` file loads no DTD and expands no
  entity.
* **The bytes must match the suffix** (:func:`_check_magic`). A renamed file
  gets one sentence, and never reaches a parser of another kind.
* **No control character reaches the model.** Each C0 control but tab, line
  feed and carriage return, and DEL, is deleted from the text of every kind.
  The chat tool puts its DATA note before the text, so an instruction in a
  file stays data (``attachment_tools._render``).
* **An old binary Office file** (``.doc``, ``.xls``, ``.ppt``, ``.msg``) goes
  through :mod:`acb_skills.attachment_old_office` (task 6040). One that does not
  parse gets :func:`unsupported_sentence`, which says how to save it again.
* **A zip is never unpacked.** Its text is the names of its files.

The module reads no file and no context. ``acb_skills.attachment_tools``
finds the file, and gives its bytes to ``acb_skills.attachment_child``.

OCR (WS-67 OA-3) is NOT here, and this module stays free of processes. A
scanned PDF gives page heads and no words here. :func:`text_state` says so,
and ``acb_skills.attachment_ocr`` then reads the pages in a child process.
"""
from __future__ import annotations

import codecs
import functools
import io
import posixpath
import re
import time
import zipfile
from dataclasses import dataclass, replace
from html import unescape
from html.parser import HTMLParser
from typing import Any
from xml.parsers import expat

__all__ = [
    "DEADLINE_SECONDS",
    "KIND_NAMES",
    "LEGACY_OFFICE",
    "MAX_DOCX_PARAGRAPHS",
    "MAX_DOCX_XML_BYTES",
    "MAX_EXTRACT_CHARS",
    "MAX_FILE_BYTES",
    "MAX_OFFICE_ELEMENTS",
    "MAX_PDF_PAGES",
    "MAX_PPTX_PARAGRAPHS",
    "MAX_PPTX_SLIDES",
    "MAX_PPTX_XML_BYTES",
    "MAX_RTF_DEPTH",
    "MAX_TEXT_LINES",
    "MAX_XLSX_CELLS",
    "MAX_XLSX_COLUMN",
    "MAX_XLSX_ROWS",
    "MAX_XLSX_SHEETS",
    "MAX_XLSX_STRINGS",
    "MAX_XLSX_STRINGS_BYTES",
    "MAX_XLSX_XML_BYTES",
    "PAGE_UNREADABLE",
    "PDF_STREAM_LIMIT",
    "READ_SUFFIXES",
    "SUPPORTED_SENTENCE",
    "SUPPORTED_SUFFIXES",
    "TEXT_PREVIEW_SUFFIXES",
    "AttachmentRefused",
    "Extracted",
    "FontsRefused",
    "ReaderBusy",
    "ReaderGaveUp",
    "check_legacy_office",
    "extract_slides",
    "extract_table",
    "extract_text",
    "text_state",
    "unsupported_sentence",
]

#: The cap of a read in the small child: mail, Knowledge, team chats and a chat
#: file. A chat file above it reads on the large path (``attachment_tools``).
MAX_FILE_BYTES = 25 * 1024 * 1024
#: The cap of ONE chat file (task 7362): the upload
#: (``gateway.routes.workspace._MAX_UPLOAD_BYTES``), a file that a tool saves
#: into a chat (``chat_inputs.MAX_INPUT_BYTES``) and the read of it. The browser
#: holds the same number (``chatUpload.ts``). Fences: ``chatUpload.test.ts`` and
#: ``tests/unit/test_chat_file_cap.py``.
CHAT_MAX_FILE_BYTES = 50 * 1024 * 1024
#: The main document part of a ``.docx``, decompressed. The zip-bomb cap.
MAX_DOCX_XML_BYTES = 20 * 1024 * 1024
#: The package relationships part, which names the main part.
MAX_DOCX_RELS_BYTES = 256 * 1024
#: A ``.docx`` with more zip entries than this is not a document.
MAX_ZIP_ENTRIES = 5_000
MAX_DOCX_PARAGRAPHS = 5_000
#: CAPS-4 raised it from 100 (the owner table of task 5428). The read still
#: stops at :data:`MAX_EXTRACT_CHARS` and at :data:`DEADLINE_SECONDS`.
#: Measured 2026-12-06 (``tests/unit/test_caps4_files_attachments.py``).
MAX_PDF_PAGES = 1_000
MAX_TEXT_LINES = 5_000
#: Text kept from one file. The tool shows it a page at a time.
MAX_EXTRACT_CHARS = 2_000_000
#: The decompressed size of one PDF stream. pypdf's own default is 75 MB. A
#: text page's content stream is far smaller. pypdf parses a stream in full
#: before the deadline hook can run, so this cap also bounds how late a
#: parse stops: a 1 MB stream parses in about 0.6 s (measured 2026-10-04).
PDF_STREAM_LIMIT = 1024 * 1024
#: Form XObject entries in one page. pypdf parses a form again at each entry,
#: and its own default is 5,000. A header, a footer or a logo needs few.
PDF_MAX_FORM_INVOCATIONS = 100
#: Font entries in one resource dictionary: a page, or a form that it enters.
#: pypdf builds every entry before the first operator, where the deadline hook
#: does not run (PR #609 fix round 2). Real pages hold 2 to 40 fonts (LaTeX
#: math about 25, office documents about 10). 64 entries that share one font
#: with 65,000 widths take 0.95 s (measured 2026-10-04).
PDF_MAX_FONTS = 64
#: The font program bytes that pypdf parses for one resource dictionary: the
#: ToUnicode CMap of each entry, or the Type1 font file of an entry with none.
#: pypdf parses them again at each entry, with no cache, at about 3 MB/s
#: (measured: a 285 KB CMap in 0.094 s). So 2 MB bounds the font setup of one
#: dictionary to under 1 s, and a shared CMap counts once for each entry.
PDF_MAX_FONT_BYTES = 2 * 1024 * 1024
#: The pages past the font guard after which a PDF with no text is refused, and
#: after which each read stops (task 6040). pypdf keeps what the guard decoded
#: of a page.
_MAX_FONT_PAGES = 5
_MAX_FONT_PAGES_READ = 20
#: The XObject entries that the font walk of one page looks at.
_MAX_XOBJECT_WALK = 2_000
#: A read that the deadline cut inside a form, with less text than this, is
#: refused. With more, it comes back marked ``stopped``.
_MIN_PARTIAL_CHARS = 200
#: Read at each call, so a test can lower it.
DEADLINE_SECONDS = 20.0

#: The line that stands for a PDF page that did not parse. The email text
#: route reads a PDF of only these lines as unreadable (WS-17 EM-T11).
PAGE_UNREADABLE = "(The text of this page could not be read.)"

#: The worksheets that one read takes. More stop the read (EM-T11b).
MAX_XLSX_SHEETS = 50
#: The ``<row>`` elements of one sheet. More end that sheet. CAPS-4 raised it
#: from 5,000 (the owner table of task 5428).
MAX_XLSX_ROWS = 200_000
#: The last column that the reader reads, ``GR``. A cell past it is dropped.
MAX_XLSX_COLUMN = 200
#: The ``<c>`` elements of the whole workbook, empty or not. More stop the
#: read. ``_Guard``'s element cap would refuse a part long before the row and
#: column caps bound it, so this cap turns that refusal into a stop.
#: CAPS-4 raised it from 100,000. The owner table asked 5,000,000, which does
#: not fit: a part of 160,000 rows of two one-letter cells has 1.1 million
#: elements, so :class:`_Guard` (:data:`MAX_DOCX_ELEMENTS`) refuses it whole
#: before 300,000 cells. 250,000 cells hold at most 3 elements each and
#: 200,000 rows, under the guard. The 2,000,000 characters of
#: :data:`MAX_EXTRACT_CHARS` stop a read of numbers at about 200,000 to
#: 275,000 cells first. Peak RSS was 92 MB, 40 MB over the start (measured
#: 2026-12-06, ``tests/unit/test_caps4_files_attachments.py``).
MAX_XLSX_CELLS = 250_000
#: The shared strings that the reader keeps. An index past them is empty.
MAX_XLSX_STRINGS = 100_000
#: The shared strings part, unpacked. A bigger part is refused.
MAX_XLSX_STRINGS_BYTES = 20 * 1024 * 1024
#: The unpacked XML of one workbook, every part that the reader reads. A part
#: that does not fit in what is left stops the read.
MAX_XLSX_XML_BYTES = 60 * 1024 * 1024

#: The text kinds. Each is read as lines of text and never parsed, so an
#: ``.xml`` file expands no entity and loads no DTD (attachment formats).
_TEXT_SUFFIXES = frozenset({
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".log",
    ".ics", ".vcf",
})
_HTML_SUFFIXES = frozenset({".html", ".htm"})
#: An attached mail. ``attachment_mail`` reads it (task 6040).
_MAIL_SUFFIXES = frozenset({".eml"})
#: The old binary Office kinds. ``attachment_old_office`` reads them.
OLD_OFFICE = frozenset({".doc", ".xls", ".ppt", ".msg"})
#: The new Office kinds. With an old file in it, each reads as the old kind.
ZIP_OFFICE = frozenset({".docx", ".xlsx", ".pptx"})
#: The OpenDocument kinds. Each reads ``content.xml`` only.
_ODF_SUFFIXES = frozenset({".odt", ".ods", ".odp"})
#: The kinds that are a zip package. Their bytes start with :data:`_ZIP_MAGIC`.
_ZIP_SUFFIXES = frozenset({".docx", ".xlsx", ".pptx"}) | _ODF_SUFFIXES
SUPPORTED_SUFFIXES = (
    _ZIP_SUFFIXES | frozenset({".pdf", ".rtf"}) | _HTML_SUFFIXES | _TEXT_SUFFIXES
    | _MAIL_SUFFIXES | OLD_OFFICE
)
#: A file with macros has the package of the kind with none. Nothing runs one.
_SAME_KIND = {".docm": ".docx", ".xlsm": ".xlsx", ".pptm": ".pptx"}
#: Each suffix that :func:`extract_text` takes. A reader that decides by the
#: name asks this. The kinds that the sentence below does not name are the files
#: with macros, and ``.zip``, whose text is only the names of its files.
READ_SUFFIXES = SUPPORTED_SUFFIXES | frozenset(_SAME_KIND) | frozenset({".zip"})
#: The ONE sentence that lists the kinds. ``attachment_tools`` and the email
#: text route of the gateway say it too. A test parses it, and it must name
#: each suffix of :data:`SUPPORTED_SUFFIXES` and no other.
SUPPORTED_SENTENCE = (
    "I read .docx, .doc, .xlsx, .xls, .pptx, .ppt, .pdf, .odt, .ods, .odp, .rtf, "
    ".html, .htm, .txt, .md, .csv, .tsv, .json, .xml, .yaml, .yml, .log, .ics, .vcf, "
    ".eml and .msg files."
)
#: The name of each kind, by ``Extracted.kind``. The chat tool and the email
#: assistant show it in the head line of the text.
KIND_NAMES = {
    "docx": "Word document",
    "xlsx": "Excel workbook",
    "pptx": "PowerPoint deck",
    "pdf": "PDF",
    "odt": "OpenDocument text",
    "ods": "OpenDocument spreadsheet",
    "odp": "OpenDocument presentation",
    "rtf": "Rich Text document",
    "html": "web page",
    "txt": "text file",
    "md": "Markdown file",
    "csv": "CSV file",
    "tsv": "TSV file",
    "json": "JSON file",
    "xml": "XML file",
    "yaml": "YAML file",
    "yml": "YAML file",
    "log": "log file",
    "eml": "mail",
    "doc": "Word document",
    "xls": "Excel workbook",
    "ppt": "PowerPoint deck",
    "msg": "Outlook mail",
    "ics": "calendar file",
    "vcf": "contact card",
    "zip": "zip archive",
}
#: The older binary Office kinds, ``(app, new suffix)``. A file of another kind
#: with such a name is read (:func:`_real_kind`), and the suffix is the way out
#: for one that does not read.
LEGACY_OFFICE = {
    ".doc": ("Word", ".docx"),
    ".xls": ("Excel", ".xlsx"),
    ".ppt": ("PowerPoint", ".pptx"),
}


def unsupported_sentence(suffix: str) -> str:
    """The one refusal for a kind that this module does not read.

    It is also the sentence for an older Office file that does not parse. The
    chat upload route says it at upload, and the email text route says it before
    it fetches a byte.
    """
    kind = (suffix or "").lower()
    legacy = LEGACY_OFFICE.get(kind)
    if legacy is not None:
        app, new = legacy
        return (
            f"I could not read this older {app} file ({kind}). It can be damaged, or "
            f"too old. Open it in {app}, save it as {new}, and attach that file."
        )
    if kind in _NEXT_STEPS:
        return _NEXT_STEPS[kind]
    named = f"a {kind} file" if kind else "a file without a type"
    return (
        f"I cannot read {named}. {SUPPORTED_SENTENCE} Save it as one of those "
        "kinds, and attach that file."
    )


#: The kinds that no "save it as" helps, each with its own next step.
_NEXT_STEPS = {
    ".msg": (
        "I could not read this mail file of Outlook (.msg). It can be damaged. Open "
        "it in Outlook, save it as .html, and attach that file."
    ),
    ".zip": (
        "I could not read the names of the files in this .zip file. Unpack it, and "
        "attach the files that you want me to read."
    ),
    **{kind: (
        f"This is a {kind} file, and I do not open one. Unpack it, and attach the "
        "files that you want me to read."
    ) for kind in (".rar", ".7z", ".gz", ".tar")},
    **{kind: (
        f"This file ({kind}) holds the signature or the code of a secure mail, and I "
        "cannot read it. Open the mail in the mail app, and paste the text here."
    ) for kind in (".p7s", ".p7m")},
    ".dat": (
        "I cannot read a .dat file. Outlook can put the files of a mail into one "
        "(winmail.dat). Ask the member to get the mail again as HTML or plain text."
    ),
    **{kind: (
        f"I cannot read {'an' if kind == '.xlsb' else 'a'} {kind} file. Open it in {app}, "
        f"save it as {new}, and attach that file."
    ) for kind, app, new in (
        (".xlsb", "Excel", ".xlsx"), (".numbers", "Numbers", ".xlsx"),
        (".pages", "Pages", ".docx"), (".key", "Keynote", ".pptx"),
        (".dwg", "the app that made it", ".pdf"), (".heic", "a photo app", ".jpg"),
    )},
}


def too_large_sentence() -> str:
    """The refusal for a file over :data:`MAX_FILE_BYTES`."""
    return (
        f"This file is too large. I read files of at most {MAX_FILE_BYTES // 1_048_576} "
        "MB. Attach a smaller file, or a part of it."
    )


def chat_too_large_sentence() -> str:
    """The refusal for a CHAT file over :data:`CHAT_MAX_FILE_BYTES`."""
    return (
        f"This file is too large. I read chat files of at most {CHAT_MAX_FILE_BYTES // 1_048_576} "
        "MB. Attach a smaller file, or a part of it."
    )


#: The bytes of a Word part that the parser takes between two deadline checks.
_CHUNK = 64 * 1024
#: The elements of a Word part between two deadline checks inside a handler.
_CHECK_EVERY = 1024
#: The nesting depth of a Word part. expat keeps one entry for each open
#: element, so depth costs memory: 2.4 M nested empty elements (17 MB of XML,
#: under the part cap) once peaked at 343 MB. Word nests far less than this.
MAX_DOCX_DEPTH = 256
#: The elements of a Word part. A flat part of 4.5 M empty elements once took
#: 10.8 s. The paragraph cap ends a real document long before this.
MAX_DOCX_ELEMENTS = 1_000_000


class AttachmentRefused(ValueError):
    """A file this module will not read. ``str()`` is a sentence for the member."""


class FontsRefused(AttachmentRefused):
    """A PDF whose pages have too many fonts for the text parser (task 6040).

    OCR draws a page in its confined child, and builds no font here. So
    ``attachment_tools`` gives such a PDF to OCR when OCR is on.
    """


class ReaderBusy(str):
    """A refusal that passes with time: the OCR slot was in use.

    It is a ``str``, so each caller that takes a sentence still works. The
    email text route answers ``kind="busy"`` for it (WS-67 OA-3 fix round 2),
    so a reply card does not call the file "a type that cannot be read". No
    caller caches it. A full parse pool keeps its plain sentence, as before
    OA-3.
    """


class ReaderStopped(ReaderBusy):
    """The refusal of a read whose process ended with no answer (task 6072).

    The file or the server can be the cause. So a background caller tries again,
    and it bounds how often.
    """


class ReaderGaveUp(str):
    """The refusal of a read that the time limit or a fault of ours stopped
    (WS-MIQ MIQ-9r). The file or the server can be the cause.

    ⚠️ It is no :class:`ReaderBusy`, so each caller that asks for that one says
    and stores what it did before. A background caller can ask for this kind,
    and try again later. It then bounds how often.
    """


@dataclass(frozen=True)
class Extracted:
    """The text of one file, and how much of the file it covers.

    ``ocr`` is true when ``acb_skills.attachment_ocr`` read the file by OCR
    (WS-67 OA-3). This module never sets it.
    """

    text: str
    kind: str
    unit: str
    read: int
    total: int | None
    stopped: bool
    ocr: bool = False
    #: CAPS-4 fix round 1: ``"text"`` when :data:`MAX_EXTRACT_CHARS` stopped
    #: the read, so the stop line names the text limit. Empty otherwise.
    limit: str = ""


#: A ``[Page N]`` head line of :func:`_page_text`.
_PAGE_HEAD = re.compile(r"\[Page \d+\]")


def text_state(got: Extracted) -> str:
    """``"words"``, ``"none"`` (no text) or ``"unread"`` (no page parsed).

    The ONE rule for "this file gave no text". A line of a PDF is a
    ``[Page N]`` head, :data:`PAGE_UNREADABLE` or words. A PDF of heads only
    has no text layer, and a PDF of placeholders only is ``"unread"``, never
    words. The email text route and ``attachment_ocr`` both ask it.
    """
    if got.kind != "pdf":
        return "words" if got.text.strip() else "none"
    lines = [line.strip() for line in got.text.splitlines()]
    body = [line for line in lines if line and not _PAGE_HEAD.fullmatch(line)]
    if any(line != PAGE_UNREADABLE for line in body):
        return "words"
    return "unread" if body else "none"


_TOO_SLOW = (
    "Reading this file took too long, so I stopped. "
    "Ask the member for a shorter file or a plain text copy."
)


class _Deadline:
    """A wall-clock limit that the parse loops check.

    ``fired`` stays true once a check has refused. pypdf drops an error that
    is raised inside a form, so the PDF loop reads the flag after each page.
    """

    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds
        self.fired = False

    def check(self) -> None:
        if time.monotonic() > self._end:
            self.fired = True
            raise AttachmentRefused(_TOO_SLOW)


def extract_text(data: bytes, suffix: str, *, seconds: float | None = None) -> Extracted:
    """The text of *data*, a file with the name suffix *suffix*.

    *seconds* defaults to :data:`DEADLINE_SECONDS`, read at the call. Raises
    :class:`AttachmentRefused` for a type it does not read, for a file over a
    cap, for a file that does not parse and for a parse past the deadline.
    """
    kind = _SAME_KIND.get(suffix.lower(), suffix.lower())
    if kind not in READ_SUFFIXES:
        raise AttachmentRefused(unsupported_sentence(kind))
    if len(data) > MAX_FILE_BYTES:
        raise AttachmentRefused(too_large_sentence())
    if kind in LEGACY_OFFICE:
        kind = _real_kind(data, kind)
    deadline = _Deadline(DEADLINE_SECONDS if seconds is None else seconds)
    if kind in LEGACY_OFFICE or (
            data.startswith(_OLE_MAGIC) and kind in ZIP_OFFICE | OLD_OFFICE):
        from acb_skills.attachment_old_office import old_text

        got = old_text(data, kind, deadline)
    else:
        _check_magic(data, kind)
        got = _dispatch(data, kind, deadline)
    # No control character reaches the model. A file can hide text behind
    # one, or end a line where no line ends (attachment formats).
    return replace(got, text=got.text.translate(_CONTROLS))


#: What the viewer shows of one sheet, at most (FV-1).
TABLE_MAX_ROWS = 1_000
TABLE_MAX_COLS = 100
#: The answer holds at most this many cells in all sheets, and a CSV line is cut here.
TABLE_MAX_TOTAL_CELLS = 200_000
_CSV_LINE_CHARS = 200_000
TABLE_SUFFIXES = frozenset({".xlsx", ".xls", ".csv", ".tsv", ".ods"})


@dataclass(frozen=True)
class Table:
    """The sheets of one file as a grid. ``stopped`` is true when a cap ended the
    read early, so the grid may miss rows, sheets or columns."""

    sheets: list[dict[str, Any]]
    stopped: bool


def extract_table(
    data: bytes, suffix: str, *, seconds: float | None = None,
    max_rows: int = TABLE_MAX_ROWS, max_cols: int = TABLE_MAX_COLS,
) -> Table:
    """The grid of a workbook (``.xlsx``) or a CSV or TSV file, cut to
    *max_rows* and *max_cols* for each sheet.

    It follows the path of :func:`extract_text` (the same size cap, magic check,
    deadline and parser caps), and the grid comes from the same parse as the
    text of the chat. It raises :class:`AttachmentRefused` as that function does.
    """
    kind = _SAME_KIND.get(suffix.lower(), suffix.lower())
    if kind not in TABLE_SUFFIXES:
        raise AttachmentRefused(unsupported_sentence(kind))
    if len(data) > MAX_FILE_BYTES:
        raise AttachmentRefused(too_large_sentence())
    deadline = _Deadline(DEADLINE_SECONDS if seconds is None else seconds)
    if kind == ".xls":
        kind = _real_kind(data, kind)
        if kind == ".html":  # an export of a bank: a tab ends each cell of a row
            got = _html_text(data, deadline)
            data, kind = got.text.encode("utf-8", "replace"), ".tsv"
        elif kind not in TABLE_SUFFIXES:
            raise AttachmentRefused(_NOT_TABLE)
    if kind == ".xls" or (kind == ".xlsx" and data.startswith(_OLE_MAGIC)):
        from acb_skills.attachment_old_office import xls_book

        book = xls_book(data, kind, deadline, (max_rows, max_cols))
        sheets = [g.table() for g in book.grids or []]
        stopped = book.stopped
    elif kind == ".xlsx":
        _check_magic(data, kind)
        book = _open_book(data, deadline, (max_rows, max_cols))
        sheets = [g.table() for g in book.grids or []]
        stopped = book.stopped
    elif kind == ".ods":
        _check_magic(data, kind)
        got = _odf_text(data, kind, deadline)
        sheets = _ods_tables(got.text, max_rows, max_cols)
        stopped = got.stopped
    else:
        _check_magic(data, kind)
        sheets, stopped = _delimited_table(data, kind, deadline, max_rows, max_cols)
    budget = TABLE_MAX_TOTAL_CELLS
    for sheet in sheets:
        deadline.check()
        sheet["name"] = sheet["name"].translate(_CONTROLS)
        width = len(sheet["rows"][0]) if sheet["rows"] else 0
        keep = max(budget // width, 0) if width else len(sheet["rows"])
        if keep < len(sheet["rows"]):  # the answer holds at most the budget
            sheet["rows"] = sheet["rows"][:keep]
            sheet["cut"] = True
        budget -= width * len(sheet["rows"])
        sheet["rows"] = [[v.translate(_CONTROLS) for v in row] for row in sheet["rows"]]
    return Table(sheets=sheets, stopped=stopped)


def _ods_tables(text: str, max_rows: int, max_cols: int) -> list[dict[str, Any]]:
    """The grids of the text of an OpenDocument spreadsheet (FV-4).

    The reader gives a sheet as ``## Sheet: name`` and then a line for each
    row: the reference of its first value, then one field for each column
    from there. So the grid reads the SAME parse as the chat text, under its
    caps. A value never holds a tab or a line break (``_FLAT``).
    """
    grids: list[_Grid] = []
    for line in text.split("\n"):
        if line.startswith("## Sheet: "):
            grids.append(_Grid(line[len("## Sheet: "):], False, max_rows, max_cols))
            continue
        if not grids:
            continue
        fields = line.split("\t")
        ref = _cell_ref(fields[0])
        if ref is None:
            continue
        col, row = ref
        for offset, value in enumerate(fields[1:]):
            grids[-1].add(row, col + offset, value)
    return [g.table() for g in grids]


def _delimited_table(
    data: bytes, kind: str, deadline: _Deadline, max_rows: int, max_cols: int,
) -> tuple[list[dict[str, Any]], bool]:
    """One sheet from a CSV or TSV file. At most :data:`MAX_XLSX_ROWS` rows
    and :data:`MAX_XLSX_COLUMN` columns are read, and at most
    :data:`MAX_XLSX_CELLS` cells."""
    import csv

    deadline.check()
    text = _decode(data)
    grid = _Grid("Sheet1", False, max_rows, max_cols)
    stopped = False
    cells = 0
    # A line is cut at _CSV_LINE_CHARS, so one row of millions of empty fields
    # cannot become one huge list before the column cap runs (review of FV-1).
    lines = (ln[:_CSV_LINE_CHARS] for ln in text.splitlines(keepends=True))
    reader = csv.reader(lines, delimiter="\t" if kind == ".tsv" else ",")
    try:
        for number, fields in enumerate(reader, start=1):
            if number > MAX_XLSX_ROWS:
                stopped = True
                break
            if number % 256 == 0:
                deadline.check()
            for col, value in enumerate(fields, start=1):
                if col > MAX_XLSX_COLUMN:
                    stopped = True
                    break
                cells += 1
                if cells > MAX_XLSX_CELLS:
                    stopped = True
                    break
                grid.add(number, col, value.translate(_FLAT))
            if cells > MAX_XLSX_CELLS:
                break
    except csv.Error:
        raise AttachmentRefused(_NOT_TABLE) from None
    return [grid.table()], stopped


def _dispatch(data: bytes, kind: str, deadline: _Deadline) -> Extracted:
    if kind == ".docx":
        return _docx_text(data, deadline)
    if kind == ".xlsx":
        return _xlsx_text(data, deadline)
    if kind == ".pptx":
        return _pptx_text(data, deadline)
    if kind in _ODF_SUFFIXES:
        return _odf_text(data, kind, deadline)
    if kind == ".pdf":
        return _pdf_text(data, deadline)
    if kind == ".rtf":
        return _rtf_text(data, deadline)
    if kind in _HTML_SUFFIXES:
        return _html_text(data, deadline)
    if kind in _MAIL_SUFFIXES:
        from acb_skills.attachment_mail import mail_text

        return mail_text(data, deadline)
    if kind == ".zip":
        return _zip_names(data)
    return _plain_text(data, kind, deadline)


#: The C0 controls but tab, line feed and carriage return, and DEL. Each is
#: deleted from the text of every kind, in one linear pass.
_CONTROLS = dict.fromkeys([*(c for c in range(0x20) if c not in (9, 10, 13)), 0x7F])

_UTF8_BOM = bytes([0xEF, 0xBB, 0xBF])
_ZIP_MAGIC = b"PK\x03\x04"
#: An OLE compound file: an older Office file, or a new one with a password.
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
#: An Excel file of version 2 to 5 with no OLE around it.
_BIFF_MAGIC = tuple(bytes([9, version, size, 0]) for version in (0, 2, 4, 8)
                    for size in (4, 6, 8, 16))
#: The starts of binary kinds that a text file never has.
_BINARY_MAGIC = (_ZIP_MAGIC, _OLE_MAGIC, b"%PDF-", b"\x89PNG", b"\xff\xd8\xff")


#: How an HTML file starts, in lower case.
_HTML_STARTS = (b"<html", b"<!doctype html", b"<head", b"<meta", b"<table", b"<style")


def _real_kind(data: bytes, kind: str) -> str:
    """The kind of a file that has an older Office name. A true one keeps it.

    A bank or an ERP system exports a web page, or rows of text, and calls it
    ``.xls``. Word saves an RTF file as ``.doc``. Each of these is a kind that
    this module reads, so the bytes decide. Any other binary file raises
    :class:`AttachmentRefused` with the sentence of :data:`LEGACY_OFFICE`.
    """
    if data.startswith(_OLE_MAGIC) or (kind == ".xls" and data.startswith(_BIFF_MAGIC)):
        return kind
    if data.startswith(_ZIP_MAGIC):
        return LEGACY_OFFICE[kind][1]
    head = _strip_bom(data[:4096]).lstrip()
    if head.startswith(b"{\\rtf"):
        return ".rtf"
    if head[:64].lower().startswith(_HTML_STARTS):
        return ".html"
    if head.startswith(b"<?xml"):
        return ".xml"
    if head.startswith(b"%PDF-"):
        return ".pdf"
    text = data.startswith((b"\xff\xfe", b"\xfe\xff")) or not any(
        c < 0x20 and c not in (9, 10, 12, 13) for c in head)
    if not text or not head:
        raise AttachmentRefused(unsupported_sentence(kind))
    return ".tsv" if kind == ".xls" else ".txt"


def check_legacy_office(data: bytes, suffix: str) -> None:
    """Refuse a binary file that is no Office file, and has an older Office name,
    from its first bytes. The chat upload route calls it. Each other file passes."""
    if suffix.lower() in LEGACY_OFFICE:
        _real_kind(data, suffix.lower())


def _strip_bom(data: bytes) -> bytes:
    """*data* without a leading UTF-8 byte order mark."""
    return data[3:] if data.startswith(_UTF8_BOM) else data


def _kind_name(kind: str) -> str:
    return KIND_NAMES.get(kind.lstrip("."), "file")


def _wrong_content(kind: str) -> str:
    fmt = _kind_name(kind)
    return (
        f"I could not read this file as {_article(fmt)} {fmt}. Its name ends in "
        f"{kind}, but its content is a different kind of file. Open it in the app "
        "that made it, save it again, and attach that file."
    )


def _locked(kind: str) -> str:
    fmt = _kind_name(kind)
    return (
        f"I could not read this file as {_article(fmt)} {fmt}. It has a "
        f"password, or it is an older file with a new name. Ask the member "
        f"to remove the password, or to save it again as {kind}."
    )


def _password(kind: str) -> str:
    fmt = _kind_name(kind)
    return (
        f"This {fmt} has a password, so I cannot read it. Open it with the password, "
        "save it with no password, and attach that file."
    )


_NOT_TABLE = (
    "This file is not a readable table. Open it in a spreadsheet app, save "
    "it as .xlsx, and attach that file."
)
_BINARY_DATA = (
    "This file holds binary data, so it is not a text file. Open it in the "
    "app that made it, save it as PDF or text, and attach that file."
)


def _check_magic(data: bytes, kind: str) -> None:
    """Refuse a file whose first bytes do not match its suffix.

    So a renamed file gets one clear sentence, and never reaches a parser
    that expects another kind. A text kind refuses only the starts of
    :data:`_BINARY_MAGIC`; a NUL byte refuses it later (:func:`_decode`).
    """
    if kind in _ZIP_SUFFIXES or kind == ".zip":
        if data.startswith(_OLE_MAGIC):
            raise AttachmentRefused(_locked(kind))
        empty = kind == ".zip" and data.startswith(b"PK\x05\x06")  # it has no file
        if not data.startswith(_ZIP_MAGIC) and not empty:
            raise AttachmentRefused(_wrong_content(kind))
    elif kind == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise AttachmentRefused(_wrong_content(kind))
    elif kind == ".rtf":
        if not _strip_bom(data[:64]).lstrip().startswith(b"{\\rtf"):
            raise AttachmentRefused(_wrong_content(kind))
    elif data.startswith(_BINARY_MAGIC) or kind in OLD_OFFICE:
        raise AttachmentRefused(_wrong_content(kind))


# ── .zip ─────────────────────────────────────────────────────────────────────

#: The file names of an archive that the text shows.
MAX_ZIP_NAMES = 500
_ZIP_HEAD = (
    "I do not open the files of a .zip file. These are their names. Unpack it, and "
    "attach the files that you want me to read."
)
_ZIP_EMPTY = "This .zip file is empty. Ask the member to make it again, and to attach it."
#: The characters that turn the order of the text, so a name looks like another.
_TURNS = dict.fromkeys(map(ord, "\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
                                "\u2066\u2067\u2068\u2069"))


def _zip_names(data: bytes) -> Extracted:
    """The names of the files of an archive. Nothing is unpacked."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = [i.filename for i in zf.infolist() if not i.is_dir()]
    except MemoryError:
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(unsupported_sentence(".zip")) from None
    shown = [f"- {n.translate(_FLAT).translate(_TURNS)[:200]}" for n in names[:MAX_ZIP_NAMES]]
    return Extracted(
        text="\n".join([_ZIP_HEAD, *shown]) if shown else _ZIP_EMPTY, kind="zip", unit="file name", read=len(shown),
        total=len(names), stopped=len(shown) < len(names),
    )


# ── .txt .md .csv ────────────────────────────────────────────────────────────


def _decode(data: bytes) -> str:
    """Text from bytes: a UTF-16 or UTF-8 byte order mark, else UTF-8."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        text = data.decode("utf-8-sig", errors="replace")
    if "\x00" in text:
        raise AttachmentRefused(_BINARY_DATA)
    return text


def _plain_text(data: bytes, kind: str, deadline: _Deadline) -> Extracted:
    """The lines of a text kind. Nothing parses them: a ``.json``, ``.yaml``
    or ``.xml`` file is its text, so no entity and no DTD is ever read."""
    deadline.check()
    lines = _decode(data).splitlines()
    deadline.check()
    kept = lines[:MAX_TEXT_LINES]
    text = "\n".join(kept)
    clipped = len(text) > MAX_EXTRACT_CHARS
    return Extracted(
        text=text[:MAX_EXTRACT_CHARS], kind=kind.lstrip("."), unit="line",
        read=len(kept), total=len(lines),
        stopped=clipped or len(kept) < len(lines),
    )


# ── .html .htm (WS-17 EM-T11b) ──────────────────────────────────────────────

#: Elements whose content is no text. ``<body>`` ends an unclosed ``<head>``.
_HTML_SKIP = frozenset({"script", "style", "template", "noscript", "svg", "head"})
#: Elements that end a line. A ``td`` or a ``th`` adds a tab.
_HTML_BLOCKS = frozenset({
    "address", "article", "aside", "blockquote", "br", "caption", "dd", "details",
    "dialog", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p",
    "pre", "section", "summary", "table", "tbody", "tfoot", "thead", "tr", "ul",
})
_HTML_CELLS = frozenset({"td", "th"})
#: Linear: one pass, no backtracking. It runs on the data of one handler call.
_SPACES = re.compile(r"\s+")
#: The characters that ``html.parser`` may hold for one construct that it has
#: not closed, a tag or a comment. Past this, the reader drops the construct
#: and goes on after its end (review round 1, P2). The parser scans its whole
#: buffer again at each feed, so an unclosed tag of 8 MB once took the full
#: deadline. A long inline image (``src="data:..."``) is such a tag too, so the
#: reader cuts it and never refuses the file.
MAX_HTML_HELD = 64 * 1024
#: The decoded characters of one HTML file that the reader parses. Past this,
#: the read stops and sets ``stopped`` (review round 2, P2). The parse costs
#: about 0.8 us for each character of dense tags, so a file at the 25 MB cap
#: held a parse slot for about 19 s. 4 M characters keep the worst case near
#: 3 to 4 s on the dev box.
MAX_HTML_CHARS = 4_000_000
#: The stops of the scan for the end of a start tag: a ``>`` or a quote.
_TAG_STOP = re.compile("[>\"']")
#: The name of a start tag, as ``html.parser`` reads it.
_TAG_NAME = re.compile(r"<([a-zA-Z][^\t\n\r\f />]*)")
_TAG_SPACE = " \t\n\r\f"
#: The end of a comment, for ``html.parser`` and for a browser (round 3).
_COMMENT_END = re.compile(r"--!?>")
#: The window at the end of a feed where ``html.parser`` holds text back
#: for an ``&`` that may start a character reference.
_CHARREF_WINDOW = 64
_NOT_HTML = (
    "I could not read this file as a web page. Ask the member for a PDF or a "
    "text copy."
)


class _Html(HTMLParser):
    """The text of an HTML file, a line for each block.

    ``convert_charrefs=True`` expands only the fixed character references of
    HTML, never an entity that the file declares. A comment, a declaration
    and a processing instruction are no text, because the class does not
    handle them. A handler raises :class:`_Stop` at :data:`MAX_TEXT_LINES`
    lines or :data:`MAX_EXTRACT_CHARS` characters.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.chars = 0
        self.stopped = False
        self._line: list[str] = []
        self._line_len = 0
        self._ends_space = True
        self._skip: dict[str, int] = {}
        self._skipped = 0
        self._in_subset = False

    def _skipping(self) -> bool:
        return self._skipped > 0

    def end_line(self) -> None:
        """Close the line. Linear in its length (review round 1, P0).

        A regex such as `` *\\t *`` is quadratic on a line of spaces with no
        tab, and it holds the GIL inside one C call, where no deadline check
        runs. A split, a strip of each field and a join are each one pass.
        """
        raw = "".join(self._line)
        line = "\t".join(field.strip(" ") for field in raw.split("\t")).strip(" \t")
        self._line, self._line_len, self._ends_space = [], 0, True
        if not line:
            return
        if len(self.lines) >= MAX_TEXT_LINES:
            self.stopped = True
            raise _Stop
        self.lines.append(line)
        self.chars += len(line) + 1

    def handle_decl(self, decl: str) -> None:
        """A declaration is no text. ``html.parser`` ends one at its first
        ``>``, so the tail of an internal subset (``... ]>``) would read as
        text. The reader drops data up to ``]>`` or the next start tag."""
        if "[" in decl and "]" not in decl:
            self._in_subset = True

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self._in_subset = False
        if tag in _HTML_SKIP:
            self._skip[tag] = self._skip.get(tag, 0) + 1
            self._skipped += 1
            return
        if tag == "body":
            self._skipped -= self._skip.pop("head", 0)
        if self._skipping():
            return
        if tag in _HTML_CELLS:
            self._add("\t")
        elif tag in _HTML_BLOCKS:
            self.end_line()

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        if tag not in _HTML_SKIP and not self._skipping() and tag in _HTML_BLOCKS:
            self.end_line()

    def handle_endtag(self, tag: str) -> None:
        if tag in _HTML_SKIP:
            if self._skip.get(tag, 0) > 0:
                self._skip[tag] -= 1
                self._skipped -= 1
            return
        if not self._skipping() and tag in _HTML_BLOCKS:
            self.end_line()

    def handle_data(self, data: str) -> None:
        if self._in_subset:
            end = data.find("]>")
            if end < 0:
                return
            self._in_subset = False
            data = data[end + 2:]
        if not self._skipping():
            self._add(_SPACES.sub(" ", data))

    def _add(self, text: str) -> None:
        """Add *text* to the line. A space never follows a space, and a line
        never starts with one, so a line holds no run of spaces."""
        if text[:1] == " " and self._ends_space:
            text = text[1:]
        if not text:
            return
        self._line.append(text)
        self._line_len += len(text)
        self._ends_space = text[-1] == " "
        if self.chars + self._line_len >= MAX_EXTRACT_CHARS:
            self.stopped = True
            self.end_line()
            raise _Stop


def _start_tag_end(text: str, start: int, limit: int) -> int:
    """The index after the ``>`` that ends the start tag at *start*, else -1.

    Linear: the scan jumps from one ``>`` or quote to the next. A quote opens
    a value only after ``=``, as in ``html.parser``, and the same quote ends
    it. So a ``>`` inside a quoted value does not end the tag (round 2, P3).
    The scan stops at *limit*.
    """
    i = start + 1
    while True:
        found = _TAG_STOP.search(text, i, limit)
        if found is None:
            return -1
        j = found.start()
        if text[j] == ">":
            return j + 1
        k = j - 1
        while k >= i and text[k] in _TAG_SPACE:
            k -= 1
        if k >= i and text[k] == "=":
            close = text.find(text[j], j + 1, limit)
            if close < 0:
                return -1
            i = close + 1
        else:
            i = j + 1


def _enter_raw_text(page: _Html, tag: str) -> None:
    """Put *page* into the raw text mode of *tag*, as its start tag would."""
    if tag in page.CDATA_CONTENT_ELEMENTS:
        page.set_cdata_mode(tag)
    elif tag in getattr(page, "RCDATA_CONTENT_ELEMENTS", ()):
        page.set_cdata_mode(tag, escapable=True)


def _cut_held(page: _Html, text: str, pos: int, held: int, limit: int) -> int:
    """Drop the construct that *page* holds, and return where to feed next.

    The cut follows the state of the parser (review round 2, P1):

    * In the raw text of ``<script>``, ``<style>``, ``<title>`` or
      ``<textarea>``, the feed goes on AT the end tag that the parser looks
      for, so the parser closes the element. A cut of text that a member
      can see, the text of a ``<textarea>``, sets ``stopped``.
    * A comment ends at ``-->`` or ``--!>``.
    * Visible text that the parser holds back for an ``&`` goes to the text
      handler, up to that ``&``, and the feed goes on there (round 3).
    * A start tag ends at its first ``>`` outside quotes. The reader then
      calls the start handler with no attributes, so the element counts. A
      ``<script>`` or a ``<style>`` puts the parser into its raw text mode.
    * Any other construct ends at ``>``, a marked section at ``]]>``.

    Each search is one linear pass over the text after the construct, and it
    stops at *limit*, the input cap. A cut that cannot find the end, or that
    disagrees with the parser, drops the rest of the held text and sets
    ``stopped``.
    """
    start = pos - held
    page.rawdata = ""
    elem = page.cdata_elem
    if elem:
        if elem not in _HTML_SKIP:
            page.stopped = True
        found = page.interesting.search(text, max(start, pos - len(elem) - 3), limit)
        if found is None:
            page.stopped = True
            return limit
        return found.start()
    if text.startswith("<!--", start):
        found = _COMMENT_END.search(text, pos - 3, limit)
        if found is None:
            page.stopped = True
            return limit
        return found.end()
    if text[start] != "<" and text.find("<", start, pos) < 0:
        amp = text.rfind("&", max(start + 1, pos - _CHARREF_WINDOW), pos)
        cut = amp if amp > start else pos
        page.handle_data(unescape(text[start:cut]))
        return cut
    name = _TAG_NAME.match(text, start)
    if name is not None:
        end = _start_tag_end(text, start, limit)
        if end < 0:
            page.stopped = True
            return limit
        if end < pos:
            page.stopped = True
            end = pos
        tag = name.group(1).lower()
        page.handle_starttag(tag, [])
        _enter_raw_text(page, tag)
        return end
    if text[start] != "<":  # held page text with a tag in it: say that it was cut
        page.stopped = True
    marker = "]]>" if text.startswith("<![", start) else ">"
    end = text.find(marker, pos - len(marker) + 1, limit)
    if end < 0:
        page.stopped = True
        return limit
    return end + len(marker)


def _feed_bounded(page: _Html, text: str, deadline: _Deadline) -> None:
    """Feed *text* to *page* in chunks, with a deadline check before each.

    The parse takes at most :data:`MAX_HTML_CHARS` characters, and more set
    ``stopped`` (review round 2, P2). After each chunk, the parser holds at
    most :data:`MAX_HTML_HELD` characters of a construct that it has not
    closed. Past that, :func:`_cut_held` drops the construct, so no feed
    scans more than two chunks, and the work stays linear (round 1, P2).
    """
    limit = min(len(text), MAX_HTML_CHARS)
    if len(text) > limit:
        page.stopped = True
    pos = 0
    while pos < limit:
        deadline.check()
        end = min(pos + _CHUNK, limit)
        page.feed(text[pos:end])
        pos = end
        held = len(page.rawdata)
        if held > MAX_HTML_HELD:
            pos = _cut_held(page, text, pos, held, limit)
    deadline.check()
    page.close()


def _html_text(data: bytes, deadline: _Deadline) -> Extracted:
    """The text of an HTML file, decoded as a text file is.

    The text goes to the parser in chunks of :data:`_CHUNK` characters, with
    a deadline check before each one (:func:`_feed_bounded`).
    """
    text = _decode(data)
    try:
        lines, stopped = html_to_lines(text, deadline)
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_NOT_HTML) from None
    return Extracted(
        text="\n".join(lines)[:MAX_EXTRACT_CHARS], kind="html", unit="line",
        read=len(lines), total=None if stopped else len(lines), stopped=stopped,
    )


def html_to_lines(text: str, deadline: _Deadline) -> tuple[list[str], bool]:
    """The lines of the HTML *text*, and whether a cap stopped the read. The
    HTML of an attached mail goes through it too (``attachment_mail``)."""
    page = _Html()
    try:
        _feed_bounded(page, text, deadline)
        page.end_line()
    except _Stop:
        pass
    return page.lines, page.stopped


# ── .docx ───────────────────────────────────────────────────────────────────

#: The format names that the shared zip and XML helpers take (EM-T11b). The
#: first word is the app that saves the file.
_WORD = "Word document"
_EXCEL = "Excel workbook"
_RTF = "Rich Text document"


def _article(fmt: str) -> str:
    return "an" if fmt[:1] in "AEIOU" else "a"


def _not_readable(fmt: str) -> str:
    return (
        f"I could not read this file as {_article(fmt)} {fmt}. If it has a password, "
        "ask the member to remove it, or to attach a PDF or a text copy."
    )


def _not_utf8(fmt: str) -> str:
    return (
        f"This {fmt} is not stored as UTF-8, so I did not read it. Ask the "
        f"member to save it again from {fmt.split()[0]}, or to attach a PDF."
    )


def _too_complex(fmt: str) -> str:
    return (
        f"This {fmt} holds too many parts, or nests them too deeply, so I "
        "did not read it. Ask the member for a PDF or a text copy."
    )


def _too_large(fmt: str) -> str:
    return (
        f"This {fmt} is too large once unpacked, so I did not read it. Attach a "
        "smaller file, or a PDF of it."
    )


#: The sentences of a ``.docx``, the same as before EM-T11b.
_NOT_WORD = _not_readable(_WORD)
_NOT_UTF8 = _not_utf8(_WORD)
_TOO_COMPLEX = _too_complex(_WORD)
_OFFICE_DOCUMENT = "/officeDocument"
_ENCODING_RE = re.compile(rb"""encoding\s*=\s*["']([^"']*)["']""")
#: The run marks that stand for a character in the text.
_MARKS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}


class _Stop(Exception):  # a signal to end the parse, not an error
    """A handler raises it to end the parse at a cap."""


def _local(tag: object) -> str:
    """An XML name without its namespace. Strict and transitional OOXML agree."""
    return str(tag).rsplit("}", 1)[-1]


def _read_part(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, cap: int, fmt: str = _WORD,
) -> bytes:
    """At most *cap* decompressed bytes of one part, or a refusal.

    The read asks for ``cap + 1`` bytes, so a part that declares a small size
    and holds more still stops at the cap. :mod:`zipfile` also stops at the
    declared size and checks the CRC there. *fmt* names the format in each
    refusal.
    """
    if info.flag_bits & 0x1:
        raise AttachmentRefused(_not_readable(fmt))
    if info.file_size > cap:
        raise AttachmentRefused(_too_large(fmt))
    with zf.open(info) as fh:
        out = fh.read(cap + 1)
    if len(out) > cap:
        raise AttachmentRefused(_too_large(fmt))
    return out


def _require_utf8(xml: bytes, fmt: str = _WORD) -> None:
    """A Word part is UTF-8. Any other encoding is refused before the parse.

    A UTF-16 or UTF-32 part hides an ASCII search for a DTD, and a parser
    then expands its entities (PR #609 review, P1). So a byte order mark of
    either, a NUL in the first bytes, or a declaration that names another
    encoding, each refuse the part.
    """
    head = xml[:4]
    if head.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in head:
        raise AttachmentRefused(_not_utf8(fmt))
    body = xml[3:] if xml.startswith(b"\xef\xbb\xbf") else xml
    if body.startswith(b"<?xml"):
        end = body.find(b"?>", 0, 512)
        found = _ENCODING_RE.search(body[: end if end != -1 else 512])
        if found and found.group(1).strip().lower() not in (b"utf-8", b"utf8"):
            raise AttachmentRefused(_not_utf8(fmt))


def _no_dtd(fmt: str, *_args: object) -> None:
    """A Word or Excel part has no DTD. The parser refuses one at its first event."""
    raise AttachmentRefused(_not_readable(fmt))


class _Guard:
    """The caps of every Word part, in front of the part's own handler.

    Each element counts toward :data:`MAX_DOCX_ELEMENTS`, and each open one
    toward :data:`MAX_DOCX_DEPTH`. Past either cap the parse refuses, so expat
    never holds more than that many open elements. The deadline is checked
    every :data:`_CHECK_EVERY` elements, inside one chunk too.
    """

    def __init__(self, handler: Any, deadline: _Deadline, fmt: str = _WORD) -> None:
        self._handler = handler
        self._deadline = deadline
        self._fmt = fmt
        self._depth = 0
        self._count = 0
        self.text = handler.text

    def start(self, name: str, attrs: dict[str, str]) -> None:
        self._depth += 1
        self._count += 1
        if self._depth > MAX_DOCX_DEPTH or self._count > MAX_DOCX_ELEMENTS:
            raise AttachmentRefused(_too_complex(self._fmt))
        if self._count % _CHECK_EVERY == 0:
            self._deadline.check()
        self._handler.start(name, attrs)

    def end(self, name: str) -> None:
        self._depth -= 1
        self._handler.end(name)


def _parse_xml(xml: bytes, handler: Any, deadline: _Deadline, fmt: str = _WORD) -> None:
    """Feed one Word or Excel part to *handler*: ``start``, ``end`` and ``text``.

    The part must be UTF-8 (:func:`_require_utf8`), and the parser decodes it
    as UTF-8 whatever it declares. The parser refuses a DTD and an entity
    declaration at the first event, so no entity is ever expanded, in any
    encoding. :class:`_Guard` caps the depth and the element count. The bytes
    go in chunks, with a deadline check between two. A handler ends the
    parse early with :class:`_Stop`. *fmt* names the format in each refusal.
    """
    _require_utf8(xml, fmt)
    parser = _new_parser(handler, deadline, fmt)
    try:
        for at in range(0, len(xml), _CHUNK):
            deadline.check()
            parser.Parse(xml[at:at + _CHUNK], False)
        parser.Parse(b"", True)
    except _Stop:
        return


def _new_parser(handler: Any, deadline: _Deadline, fmt: str) -> Any:
    """The ONE expat parser of a package part, with *handler* behind
    :class:`_Guard`.

    It refuses a DTD and an entity declaration at the first event, and an
    external entity reference too. With no DTD, no entity exists to expand,
    and expat fetches nothing. Fence: ``test_attachment_formats.py``
    ``TestTheEntityRule``.
    """
    guard = _Guard(handler, deadline, fmt)
    parser = expat.ParserCreate(encoding="UTF-8", namespace_separator="}")
    refuse = functools.partial(_no_dtd, fmt)
    parser.StartDoctypeDeclHandler = refuse
    parser.EntityDeclHandler = refuse
    parser.ExternalEntityRefHandler = refuse
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    parser.buffer_text = True
    parser.StartElementHandler = guard.start
    parser.EndElementHandler = guard.end
    parser.CharacterDataHandler = guard.text
    return parser


def _stream_xml(
    zf: zipfile.ZipFile, info: zipfile.ZipInfo, handler: Any, deadline: _Deadline,
    fmt: str, cap: int,
) -> tuple[int, bool]:
    """Parse one part AS IT UNPACKS: ``(bytes read, whether the cap cut it)``.

    The part never sits in memory whole. The parse takes at most *cap*
    unpacked bytes, and then it stops with no refusal, so a zip bomb costs
    *cap* bytes of parse and one chunk of memory, and the text before the cut
    stays (attachment formats). The checks of :func:`_parse_xml` all hold:
    UTF-8 only, no DTD, :class:`_Guard`, and a deadline check per chunk. A
    handler ends the parse early with :class:`_Stop`.
    """
    if info.flag_bits & 0x1:
        raise AttachmentRefused(_not_readable(fmt))
    parser = _new_parser(handler, deadline, fmt)
    read = 0
    try:
        with zf.open(info) as fh:
            while True:
                deadline.check()
                chunk = fh.read(min(_CHUNK, cap - read + 1))
                if not chunk:
                    break
                if read == 0:
                    _require_utf8(chunk, fmt)
                if read + len(chunk) > cap:
                    parser.Parse(chunk[:cap - read], False)
                    return cap, True
                read += len(chunk)
                parser.Parse(chunk, False)
        parser.Parse(b"", True)
    except _Stop:
        pass
    return read, False


class _Rels:
    """Each relationship of a rels part, in order (EM-T11b).

    ``target`` is the target of the first ``officeDocument`` relationship, the
    main part, as before. ``found`` holds each relationship that names a
    target: its ``Id``, ``Type``, ``Target`` and ``TargetMode``.
    """

    def __init__(self) -> None:
        self.target: str | None = None
        self.found: list[dict[str, str]] = []

    def start(self, _name: str, attrs: dict[str, str]) -> None:
        if not attrs.get("Target"):
            return
        self.found.append({
            k: str(attrs.get(k, "")) for k in ("Id", "Type", "Target", "TargetMode")
        })
        if self.target is None and str(attrs.get("Type", "")).endswith(_OFFICE_DOCUMENT):
            self.target = str(attrs["Target"]).lstrip("/")

    def end(self, _name: str) -> None:
        return None

    def text(self, _data: str) -> None:
        return None


def _main_part(
    zf: zipfile.ZipFile, deadline: _Deadline,
    default: str = "word/document.xml", fmt: str = _WORD,
) -> zipfile.ZipInfo:
    """The main part, named by ``_rels/.rels``, else *default*."""
    name = default
    try:
        rels = zf.getinfo("_rels/.rels")
    except KeyError:
        rels = None
    if rels is not None:
        found = _Rels()
        _parse_xml(_read_part(zf, rels, MAX_DOCX_RELS_BYTES, fmt), found, deadline, fmt)
        name = found.target or name
    try:
        return zf.getinfo(name)
    except KeyError:
        raise AttachmentRefused(_not_readable(fmt)) from None


class _Body:
    """The lines of a document body, in order. A table row is one line.

    A paragraph inside a text box ends before the paragraph that holds it, so
    it comes first. A tab stop of a paragraph's properties (``w:tabs``) is
    no text.

    Every event costs O(1), and depth does not change that: a part of 100,000
    nested paragraphs once took 313 s, because each close summed every open
    paragraph (PR #609 fix round 1). It keeps no tree. :class:`_Guard` caps
    the depth, the element count and the time.
    """

    #: Elements whose text is no text. A PowerPoint field (``a:fld``) is a
    #: slide number or a date, so the deck reader mutes it.
    _MUTED: frozenset[str] = frozenset()

    def __init__(self, max_paragraphs: int | None = None) -> None:
        self.lines: list[str] = []
        self.chars = 0
        self.paragraphs = 0
        self.clipped = False
        self._max_paragraphs = MAX_DOCX_PARAGRAPHS if max_paragraphs is None else max_paragraphs
        self._muted = 0
        self._rows: list[list[str]] = []
        self._cells: list[list[str]] = []
        self._paras: list[list[str]] = []
        self._para_chars: list[int] = []
        self._in_text = 0
        self._in_tabs = 0
        self._pending = 0

    def full(self) -> bool:
        return (self.clipped or self.paragraphs >= self._max_paragraphs
                or self.chars >= MAX_EXTRACT_CHARS)

    def _emit(self, line: str) -> None:
        if line:
            self.lines.append(line)
            self.chars += len(line) + 1

    def start(self, name: str, _attrs: dict[str, str]) -> None:
        local = _local(name)
        if local == "p":
            self._paras.append([])
            self._para_chars.append(0)
        elif local == "t":
            self._in_text += 1
        elif local in self._MUTED:
            self._muted += 1
        elif local in ("tabs", "tabLst"):
            self._in_tabs += 1
        elif local in _MARKS and self._paras and not self._in_tabs:
            self._paras[-1].append(_MARKS[local])
        elif local == "tbl":
            self._rows.append([])
            self._cells.append([])
        elif local == "tr" and self._rows:
            self._rows[-1] = []
        elif local == "tc" and self._cells:
            self._cells[-1] = []

    def text(self, data: str) -> None:
        if self._in_text and self._paras and not self._muted:
            self._paras[-1].append(data)
            self._para_chars[-1] += len(data)
            self._pending += len(data)
            if self.chars + self._pending >= MAX_EXTRACT_CHARS:
                self.clipped = True
                raise _Stop

    def _end_paragraph(self) -> None:
        self.paragraphs += 1
        text = "".join(self._paras.pop()).strip()
        held = self._para_chars.pop()
        if self._cells:
            # The text of a cell stays charged until its outermost row is
            # kept, so a wide row cannot pass the char cap (PR #781 review).
            self._cells[-1].append(text)
            return
        self._pending -= held
        self._emit(text)

    def _end_row(self) -> None:
        row = " | ".join(self._rows[-1])
        if len(self._cells) > 1:
            self._cells[-2].append(row)
        else:
            self._emit(row)
            self._pending = sum(self._para_chars)

    def end(self, name: str) -> None:
        local = _local(name)
        if local == "t":
            self._in_text = max(0, self._in_text - 1)
        elif local in self._MUTED:
            self._muted = max(0, self._muted - 1)
        elif local in ("tabs", "tabLst"):
            self._in_tabs = max(0, self._in_tabs - 1)
        elif local == "p" and self._paras:
            self._end_paragraph()
        elif local == "tc" and self._cells and self._rows:
            self._rows[-1].append(" ".join(t for t in self._cells[-1] if t))
        elif local == "tr" and self._rows:
            self._end_row()
        elif local == "tbl" and self._rows:
            self._rows.pop()
            self._cells.pop()
            if not self._cells:
                self._pending = sum(self._para_chars)
        if self.full():
            raise _Stop

    def flush(self) -> None:
        """Keep the text of the paragraphs that a clip cut off."""
        for buf in self._paras:
            self._emit("".join(buf).strip())
        self._paras.clear()
        self._para_chars.clear()
        self._pending = 0


def _docx_text(data: bytes, deadline: _Deadline) -> Extracted:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                raise AttachmentRefused(_NOT_WORD)
            xml = _read_part(zf, _main_part(zf, deadline), MAX_DOCX_XML_BYTES)
        body = _Body()
        _parse_xml(xml, body, deadline)
        if body.clipped:
            body.flush()
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_NOT_WORD) from None
    stopped = body.full()
    return Extracted(
        text="\n".join(body.lines)[:MAX_EXTRACT_CHARS], kind="docx", unit="paragraph",
        read=body.paragraphs, total=None if stopped else body.paragraphs, stopped=stopped,
    )


# ── .xlsx (WS-17 EM-T11b) ────────────────────────────────────────────────────

_WORKSHEET = "/worksheet"
_SHARED_STRINGS = "/sharedStrings"
_REF_RE = re.compile(r"([A-Za-z]{1,3})([0-9]{1,7})")
#: ASCII digits only. ``str.isdigit`` takes ``²``, and ``int`` refuses it.
_ROW_RE = re.compile(r"[0-9]{1,7}")
_INDEX_RE = re.compile(r"[0-9]{1,9}")
#: A tab, and each line break of ``str.splitlines``, in a value or a sheet
#: name becomes one space. So no value can start a line such as ``## Sheet:``
#: (review round 1, P3: U+2028, U+2029, NEL, VT, FF and FS, GS and RS too).
_LINE_BREAKS = "\n\r\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
_FLAT = str.maketrans(dict.fromkeys("\t" + _LINE_BREAKS, " "))


def _column_name(col: int) -> str:
    """``1`` is ``A``, ``27`` is ``AA``."""
    out = ""
    while col > 0:
        col, rem = divmod(col - 1, 26)
        out = chr(65 + rem) + out
    return out


def _cell_ref(ref: str) -> tuple[int, int] | None:
    """``(column, row)`` of a reference such as ``B3``, else ``None``."""
    found = _REF_RE.fullmatch(ref or "")
    if not found:
        return None
    col = 0
    for ch in found.group(1).upper():
        col = col * 26 + ord(ch) - 64
    return col, int(found.group(2))


def _attr(attrs: dict[str, str], local: str) -> str | None:
    """The attribute *local*, matched by its local name, whatever its namespace."""
    for name, value in attrs.items():
        if _local(name) == local:
            return str(value)
    return None


class _Workbook:
    """The worksheets of ``workbook.xml``, in order: name, hidden and part.

    It keeps only an entry whose rel id names a worksheet part in *parts*,
    and only the first entry for each part. It stops after
    :data:`MAX_XLSX_SHEETS` + 1 parts, so a workbook of a million entries
    keeps no more than that.
    """

    def __init__(self, parts: dict[str, str]) -> None:
        self._parts = parts
        self._kept: set[str] = set()
        self.sheets: list[tuple[str, bool, str]] = []

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if _local(name) != "sheet":
            return
        part = self._parts.get(_attr(attrs, "id") or "")
        if part is None or part in self._kept:
            return
        self._kept.add(part)
        state = (_attr(attrs, "state") or "").lower()
        self.sheets.append(
            (_attr(attrs, "name") or "", state in ("hidden", "veryhidden"), part)
        )
        if len(self.sheets) > MAX_XLSX_SHEETS:
            raise _Stop

    def end(self, _name: str) -> None:
        return None

    def text(self, _data: str) -> None:
        return None


class _Strings:
    """The shared strings, in order, at most :data:`MAX_XLSX_STRINGS`.

    A string is its ``<t>`` text, also the ``<t>`` of each ``<r>`` run. The
    ``<t>`` of a phonetic run (``<rPh>``) is no text.
    """

    def __init__(self) -> None:
        self.items: list[str] = []
        self.stopped = False
        self._buf: list[str] | None = None
        self._phonetic = 0
        self._in_text = False

    def start(self, name: str, _attrs: dict[str, str]) -> None:
        local = _local(name)
        if local == "si":
            if len(self.items) >= MAX_XLSX_STRINGS:
                self.stopped = True
                raise _Stop
            self._buf = []
        elif local == "rPh":
            self._phonetic += 1
        elif local == "t":
            self._in_text = self._buf is not None and not self._phonetic

    def text(self, data: str) -> None:
        if self._in_text and self._buf is not None:
            self._buf.append(data)

    def end(self, name: str) -> None:
        local = _local(name)
        if local == "t":
            self._in_text = False
        elif local == "rPh":
            self._phonetic = max(0, self._phonetic - 1)
        elif local == "si" and self._buf is not None:
            self.items.append("".join(self._buf))
            self._buf = None


class _Grid:
    """The cells of one worksheet, cut to the preview size, as one parse sees them.

    It keeps a cell only in the first ``max_rows`` rows and ``max_cols``
    columns. It counts the last used row and column of the whole sheet.
    """

    def __init__(self, name: str, hidden: bool, max_rows: int, max_cols: int) -> None:
        self.name = name
        self.hidden = hidden
        self.max_rows = max_rows
        self.max_cols = max_cols
        self.cells: dict[int, dict[int, str]] = {}
        self.last_row = 0
        self.last_col = 0

    def add(self, row: int, col: int, value: str) -> None:
        if not value:
            return
        self.last_row = max(self.last_row, row)
        self.last_col = max(self.last_col, col)
        if row <= self.max_rows and col <= self.max_cols:
            self.cells.setdefault(row, {})[col] = value

    def table(self) -> dict[str, Any]:
        # Only the used part of the cut: a stray cell far away must not make
        # the answer a block of empty strings (review of FV-1).
        rows_n = min(self.last_row, self.max_rows)
        cols_n = min(self.last_col, self.max_cols)
        used_rows = [r for r in self.cells if r <= rows_n]
        used_cols = [c for row in self.cells.values() for c in row if c <= cols_n]
        shown_rows = max(used_rows, default=0)
        shown_cols = max(used_cols, default=0)
        rows = [
            [self.cells.get(r, {}).get(c, "") for c in range(1, shown_cols + 1)]
            for r in range(1, shown_rows + 1)
        ]
        return {
            "name": self.name, "hidden": self.hidden, "rows": rows,
            "total_rows": self.last_row, "total_cols": self.last_col,
            "cut": self.last_row > shown_rows or self.last_col > shown_cols,
        }


class _Book:
    """The text of a workbook so far, and the caps that stop the whole read."""

    def __init__(self, strings: list[str]) -> None:
        self.strings = strings
        self.lines: list[str] = []
        self.chars = 0
        self.cells = 0
        self.values = 0
        self.stopped = False
        self.done = False
        #: The grid of each sheet, filled by the SAME parse as the text when
        #: a caller asks for it (:func:`extract_table`). ``None`` costs nothing.
        self.grids: list[_Grid] | None = None

    def emit(self, line: str) -> None:
        self.lines.append(line)
        self.chars += len(line) + 1

    def stop_all(self) -> None:
        self.stopped = True
        self.done = True
        raise _Stop


class _Sheet:
    """The rows of one worksheet as lines, one value for each column.

    A line starts with the reference of its first value and a tab, and one tab
    separates two columns, so an empty cell between two values is an empty
    field. The parse ends at ``</sheetData>``. Each ``<c>`` counts toward
    :data:`MAX_XLSX_CELLS`, and the char cap is checked after each cell, so a
    read can stop in the middle of a row.
    """

    def __init__(self, book: _Book, title: str, grid: _Grid | None = None) -> None:
        self._book = book
        self._grid = grid
        self._title: str | None = title
        self._in_data = False
        self._rows = 0
        self._last_row = 0
        self._row: list[str] | None = None
        self._row_num: int | None = None
        self._line_len = 0
        self._last_col = 0
        self._prev_value_col = 0
        self._cell: tuple[int, int | None, str] | None = None
        self._v: list[str] = []
        self._is: list[str] = []
        self._in_v = False
        self._in_t = False
        self._in_is = 0
        self._phonetic = 0

    def _pending(self) -> int:
        title = len(self._title) + 1 if self._title is not None else 0
        return self._book.chars + title + self._line_len + 1

    def _flush_row(self) -> None:
        if not self._row:
            return
        if self._title is not None:
            self._book.emit(self._title)
            self._title = None
        self._book.emit("".join(self._row))
        self._row = []
        self._line_len = 0

    def start(self, name: str, attrs: dict[str, str]) -> None:
        local = _local(name)
        if local == "sheetData":
            self._in_data = True
        elif not self._in_data:
            return
        elif local == "row":
            self._start_row(attrs)
        elif local == "c" and self._row is not None:
            self._start_cell(attrs)
        elif self._cell is None:
            return
        elif local == "v":
            self._in_v = True
        elif local == "is":
            self._in_is += 1
        elif local == "rPh":
            self._phonetic += 1
        elif local == "t":
            self._in_t = bool(self._in_is) and not self._phonetic

    def _start_row(self, attrs: dict[str, str]) -> None:
        self._rows += 1
        if self._rows > MAX_XLSX_ROWS:
            self._book.stopped = True
            raise _Stop
        raw = _attr(attrs, "r") or ""
        self._row_num = int(raw) if _ROW_RE.fullmatch(raw) else None
        self._row = []
        self._line_len = 0
        self._last_col = 0

    def _start_cell(self, attrs: dict[str, str]) -> None:
        self._book.cells += 1
        if self._book.cells > MAX_XLSX_CELLS:
            self._flush_row()
            self._book.stop_all()
        ref = _cell_ref(_attr(attrs, "r") or "")
        col = ref[0] if ref else self._last_col + 1
        self._v, self._is = [], []
        if col <= self._last_col:
            self._cell = (0, None, "")  # not after the column before it: dropped
            return
        if col > MAX_XLSX_COLUMN:
            # Past column GR: dropped. The column still moves, so a later cell
            # with no `r` is past GR too (review round 1, P3).
            self._book.stopped = True
            self._last_col = col
            self._cell = (0, None, "")
            return
        self._cell = (col, ref[1] if ref else None, _attr(attrs, "t") or "")

    def text(self, data: str) -> None:
        if self._in_v:
            self._v.append(data)
        elif self._in_t:
            self._is.append(data)

    def _value(self, kind: str) -> str:
        raw = "".join(self._v)
        if kind == "s":
            index = raw.strip()
            if not _INDEX_RE.fullmatch(index) or int(index) >= len(self._book.strings):
                return ""
            return self._book.strings[int(index)]
        if kind == "inlineStr":
            return "".join(self._is)
        if kind == "b":
            if not raw.strip():
                return ""
            return "TRUE" if raw.strip().lower() in ("1", "true") else "FALSE"
        return raw

    def _end_cell(self) -> None:
        col, row_num, kind = self._cell or (0, None, "")
        self._cell = None
        self._in_v = self._in_t = False
        if not col or self._row is None:
            return
        self._last_col = col
        value = self._value(kind).translate(_FLAT)
        if self._grid is not None and value:
            at = self._row_num if self._row_num is not None else row_num
            self._grid.add(at if at is not None else self._last_row + 1, col, value)
        if not value:
            return
        if not self._row:
            if self._row_num is None:
                self._row_num = row_num if row_num is not None else self._last_row + 1
            head = f"{_column_name(col)}{self._row_num}"
            self._row.append(head)
            self._line_len = len(head)
            gap = 1
        else:
            gap = col - self._prev_value_col
        self._row.append("\t" * gap + value)
        self._line_len += gap + len(value)
        self._prev_value_col = col
        self._book.values += 1
        if self._pending() >= MAX_EXTRACT_CHARS:
            self._flush_row()
            self._book.stop_all()

    def end(self, name: str) -> None:
        local = _local(name)
        if not self._in_data:
            return
        if local == "sheetData":
            self._flush_row()
            raise _Stop
        if local == "v":
            self._in_v = False
        elif local == "t":
            self._in_t = False
        elif local == "is":
            self._in_is = max(0, self._in_is - 1)
        elif local == "rPh":
            self._phonetic = max(0, self._phonetic - 1)
        elif local == "c":
            self._end_cell()
        elif local == "row" and self._row is not None:
            self._last_row = self._row_num if self._row_num is not None else self._last_row + 1
            self._flush_row()
            self._row = None


def _xl_part(name: str, prefix: str = "xl/", fmt: str = _EXCEL) -> str:
    """*name* when it is a normal path inside *prefix*, else a refusal."""
    norm = posixpath.normpath(name)
    if norm != name or not norm.startswith(prefix):
        raise AttachmentRefused(_not_readable(fmt))
    return norm


def _target(base_dir: str, target: str, prefix: str = "xl/", fmt: str = _EXCEL) -> str:
    """The part that a relationship names, inside *prefix* (``xl/``).

    A target that starts with ``/`` starts at the package root. Any other
    target starts at the folder of the part that holds the relationship.
    """
    joined = target.lstrip("/") if target.startswith("/") else posixpath.join(base_dir, target)
    return _xl_part(posixpath.normpath(joined), prefix, fmt)


class _Budget:
    """The unpacked XML that one package may read: a workbook
    (:data:`MAX_XLSX_XML_BYTES`) or a deck (:data:`MAX_PPTX_XML_BYTES`)."""

    def __init__(
        self, zf: zipfile.ZipFile, total: int | None = None, fmt: str = _EXCEL,
    ) -> None:
        self._zf = zf
        self._fmt = fmt
        # Read at each call, so a test can lower the cap.
        self.left = MAX_XLSX_XML_BYTES if total is None else total

    def read(self, info: zipfile.ZipInfo, cap: int) -> bytes | None:
        """The bytes of *info*, or ``None`` when they do not fit what is left.

        A part over its own *cap* is refused, as a Word part is.
        """
        if info.file_size > cap:
            raise AttachmentRefused(_too_large(self._fmt))
        if info.file_size > self.left:
            return None
        data = _read_part(self._zf, info, min(cap, self.left), self._fmt)
        self.left -= len(data)
        return data


def _getinfo(zf: zipfile.ZipFile, name: str) -> zipfile.ZipInfo | None:
    try:
        return zf.getinfo(name)
    except KeyError:
        return None


def _book_parts(
    zf: zipfile.ZipFile, deadline: _Deadline, budget: _Budget,
) -> tuple[list[tuple[str, bool, str]], str | None, set[str]]:
    """``([(title, hidden, sheet part)], strings part, parts read)``.

    Each sheet comes in the order of the workbook, with its worksheet part.
    An entry whose relationship is not a worksheet, is external or names no
    part is skipped. The strings part comes from its relationship, else from
    the usual name.
    """
    main = _xl_part(_main_part(zf, deadline, "xl/workbook.xml", _EXCEL).filename)
    folder = posixpath.dirname(main)
    rels_name = posixpath.join(folder, "_rels", posixpath.basename(main) + ".rels")
    seen = {main, rels_name}
    rels = _Rels()
    rels_info = _getinfo(zf, rels_name)
    if rels_info is not None:
        _parse_xml(_read_budgeted(budget, rels_info, MAX_DOCX_RELS_BYTES), rels, deadline,
                   _EXCEL)
    by_id: dict[str, str] = {}
    strings: str | None = None
    for rel in rels.found:
        if rel["TargetMode"].lower() == "external":
            continue
        if rel["Type"].endswith(_WORKSHEET):
            by_id.setdefault(rel["Id"], _target(folder, rel["Target"]))
        elif rel["Type"].endswith(_SHARED_STRINGS) and strings is None:
            strings = _target(folder, rel["Target"])
    if strings is None and _getinfo(zf, "xl/sharedStrings.xml") is not None:
        strings = "xl/sharedStrings.xml"
    main_info = _getinfo(zf, main)
    if main_info is None:
        raise AttachmentRefused(_not_readable(_EXCEL))
    # Only a part that the zip holds, and that is not another part of the
    # book, counts toward the bound of `_Workbook` (review round 1, P3).
    usable = {
        rid: part for rid, part in by_id.items()
        if part not in seen and part != strings and _getinfo(zf, part) is not None
    }
    workbook = _Workbook(usable)
    _parse_xml(_read_budgeted(budget, main_info, MAX_DOCX_XML_BYTES), workbook, deadline,
               _EXCEL)
    return workbook.sheets, strings, seen


def _read_budgeted(budget: _Budget, info: zipfile.ZipInfo, cap: int) -> bytes:
    """The workbook or its rels part. These come first, so they always fit."""
    part = budget.read(info, cap)
    if part is None:
        raise AttachmentRefused(_too_large(_EXCEL))
    return part


def _open_book(
    data: bytes, deadline: _Deadline, grid_size: tuple[int, int] | None = None,
) -> _Book:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                raise AttachmentRefused(_not_readable(_EXCEL))
            return _read_book(zf, deadline, grid_size)
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_not_readable(_EXCEL)) from None


def _xlsx_text(data: bytes, deadline: _Deadline) -> Extracted:
    book = _open_book(data, deadline)
    return Extracted(
        text="\n".join(book.lines)[:MAX_EXTRACT_CHARS], kind="xlsx", unit="cell",
        read=book.values, total=None if book.stopped else book.values,
        stopped=book.stopped,
    )


def _read_book(
    zf: zipfile.ZipFile, deadline: _Deadline, grid_size: tuple[int, int] | None = None,
) -> _Book:
    """Each worksheet, in order, under the caps. Each part is read once."""
    budget = _Budget(zf)
    sheets, strings_name, seen = _book_parts(zf, deadline, budget)
    strings = _Strings()
    if strings_name is not None and strings_name not in seen:
        seen.add(strings_name)
        info = _getinfo(zf, strings_name)
        raw = None if info is None else budget.read(info, MAX_XLSX_STRINGS_BYTES)
        if info is not None and raw is None:
            book = _Book([])
            book.stopped = True
            return book
        if raw is not None:
            _parse_xml(raw, strings, deadline, _EXCEL)
    book = _Book(strings.items)
    book.stopped = strings.stopped
    if grid_size is not None:
        book.grids = []
    read = 0
    for name, hidden, part in sheets:
        if part in seen:
            continue
        seen.add(part)
        info = _getinfo(zf, part)
        if info is None:
            continue
        read += 1
        if read > MAX_XLSX_SHEETS:
            book.stopped = True
            break
        xml = budget.read(info, MAX_DOCX_XML_BYTES)
        if xml is None:
            book.stopped = True
            break
        title = f"## Sheet: {name.translate(_FLAT)}{' (hidden)' if hidden else ''}"
        grid = None
        if book.grids is not None and grid_size is not None:
            grid = _Grid(name.translate(_FLAT), hidden, *grid_size)
            book.grids.append(grid)
        _parse_xml(xml, _Sheet(book, title, grid), deadline, _EXCEL)
        if book.done:
            break
    return book


# ── .pptx (attachment formats) ───────────────────────────────────────────────

_POWERPOINT = "PowerPoint deck"
_SLIDE_REL = "/slide"
_NOTES_REL = "/notesSlide"
#: The slides that one read takes, in the order of the deck. More stop it.
MAX_PPTX_SLIDES = 500
#: The paragraphs of a whole deck, notes too. More stop the read. A slide
#: holds many empty paragraphs, so this is higher than the Word cap.
MAX_PPTX_PARAGRAPHS = 20_000
#: The unpacked XML of one deck, every part that the reader reads. A part
#: that does not fit stops the read where the budget ends.
MAX_PPTX_XML_BYTES = 60 * 1024 * 1024
#: The elements of the content parts of one package, a deck or an
#: OpenDocument file. More stop the read and set ``stopped``. It is under
#: :data:`MAX_DOCX_ELEMENTS`, so the read stops before :class:`_Guard`
#: refuses one part.
MAX_OFFICE_ELEMENTS = 500_000


class _Counted:
    """A handler with one count of elements for a whole package.

    Past :data:`MAX_OFFICE_ELEMENTS` it sets ``stopped`` and ends the parse.
    """

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.elements = 0
        self.stopped = False
        self.text = inner.text

    def start(self, name: str, attrs: dict[str, str]) -> None:
        self.elements += 1
        if self.elements > MAX_OFFICE_ELEMENTS:
            self.stopped = True
            raise _Stop
        self.inner.start(name, attrs)

    def end(self, name: str) -> None:
        self.inner.end(name)


class _Drawing(_Body):
    """The text of a slide or a notes page. DrawingML names its paragraph,
    run text, break and table as Word does (``p``, ``t``, ``br``, ``tbl``,
    ``tr``, ``tc``), so the Word body reads it. A field is muted.

    ``levels`` holds the bullet level (``a:pPr lvl``, 0 to 8) of each line in
    ``lines``, so a viewer can keep the nesting (FV-2). The text is the same.
    """

    _MUTED = frozenset({"fld"})

    def __init__(self, max_paragraphs: int | None = None) -> None:
        super().__init__(max_paragraphs)
        self.levels: list[int] = []
        self._para_levels: list[int] = []
        self._emit_level = 0

    def start(self, name: str, attrs: dict[str, str]) -> None:
        local = _local(name)
        if local == "p":
            self._para_levels.append(0)
        elif local == "pPr" and self._para_levels:
            raw = _attr(attrs, "lvl") or ""
            if _INDEX_RE.fullmatch(raw):
                self._para_levels[-1] = min(int(raw), 8)
        super().start(name, attrs)

    def _end_paragraph(self) -> None:
        self._emit_level = self._para_levels.pop() if self._para_levels else 0
        super()._end_paragraph()
        self._emit_level = 0

    def _emit(self, line: str) -> None:
        if line:
            super()._emit(line)
            self.levels.append(self._emit_level)


class _SlideIds:
    """The relationship id of each slide in ``presentation.xml``, in order.

    It keeps at most :data:`MAX_PPTX_SLIDES` + 1 ids, so a list of a million
    entries costs no more than that.
    """

    def __init__(self) -> None:
        self.ids: list[str] = []

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if _local(name) != "sldId":
            return
        # The plain ``id`` is a number. The relationship id is ``r:id``.
        rid = next((str(v) for k, v in attrs.items() if "}" in k and _local(k) == "id"), "")
        if rid:
            self.ids.append(rid)
        if len(self.ids) > MAX_PPTX_SLIDES:
            raise _Stop

    def end(self, _name: str) -> None:
        return None

    def text(self, _data: str) -> None:
        return None


def _rels_of(
    zf: zipfile.ZipFile, part: str, deadline: _Deadline, budget: _Budget,
) -> list[dict[str, str]]:
    """The relationships of *part* that are not external, in order."""
    folder = posixpath.dirname(part)
    info = _getinfo(zf, posixpath.join(folder, "_rels", posixpath.basename(part) + ".rels"))
    if info is None:
        return []
    raw = budget.read(info, MAX_DOCX_RELS_BYTES)
    if raw is None:
        return []
    rels = _Rels()
    _parse_xml(raw, rels, deadline, _POWERPOINT)
    return [r for r in rels.found if r["TargetMode"].lower() != "external"]


def _slide_parts(zf: zipfile.ZipFile, deadline: _Deadline, budget: _Budget) -> list[str]:
    """The slide parts of the deck, in the order of ``presentation.xml``,
    each once. A target outside ``ppt/`` is refused."""
    main = _xl_part(
        _main_part(zf, deadline, "ppt/presentation.xml", _POWERPOINT).filename,
        "ppt/", _POWERPOINT,
    )
    folder = posixpath.dirname(main)
    by_id: dict[str, str] = {}
    for rel in _rels_of(zf, main, deadline, budget):
        if rel["Type"].endswith(_SLIDE_REL):
            by_id.setdefault(rel["Id"], _target(folder, rel["Target"], "ppt/", _POWERPOINT))
    info = _getinfo(zf, main)
    raw = None if info is None else budget.read(info, MAX_DOCX_XML_BYTES)
    if raw is None:
        raise AttachmentRefused(_not_readable(_POWERPOINT))
    order = _SlideIds()
    _parse_xml(raw, order, deadline, _POWERPOINT)
    parts: list[str] = []
    for rid in order.ids:
        part = by_id.get(rid)
        if part is not None and part not in parts:
            parts.append(part)
    return parts


class _Deck:
    """One deck read: the text, the slides read, and the stops."""

    def __init__(self) -> None:
        self.body = _Drawing(MAX_PPTX_PARAGRAPHS)
        self.counted = _Counted(self.body)
        self.slides = 0
        self.cut = False
        #: For each slide: the index of its ``## Slide`` line, and the index
        #: of its ``### Notes`` line or ``None``. The structured read (FV-2)
        #: cuts ``body.lines`` at these, so it reads the same parse.
        self.heads: list[list[int | None]] = []

    def full(self) -> bool:
        return self.cut or self.counted.stopped or self.body.full()

    def part(
        self, zf: zipfile.ZipFile, name: str, deadline: _Deadline, budget: _Budget,
    ) -> None:
        """Parse one slide or notes part into the deck, inside the budget.

        A part that the budget or :data:`MAX_DOCX_XML_BYTES` cuts stops the
        read (a zip bomb). The text before the cut stays.
        """
        info = _getinfo(zf, name)
        if info is None:
            return
        cap = min(MAX_DOCX_XML_BYTES, budget.left)
        used, cut = _stream_xml(zf, info, self.counted, deadline, _POWERPOINT, cap)
        budget.left -= used
        self.cut = self.cut or cut


def _read_deck(zf: zipfile.ZipFile, deadline: _Deadline, deck: _Deck) -> int:
    """Each slide in order, then its notes. Returns the count of slides."""
    budget = _Budget(zf, MAX_PPTX_XML_BYTES, _POWERPOINT)
    parts = _slide_parts(zf, deadline, budget)
    total = len(parts)
    over = total > MAX_PPTX_SLIDES
    parts = parts[:MAX_PPTX_SLIDES]
    for number, part in enumerate(parts, 1):
        deck.heads.append([len(deck.body.lines), None])
        deck.body._emit(f"## Slide {number}")
        deck.part(zf, part, deadline, budget)
        deck.slides = number
        if deck.full():
            break
        notes = [
            _target(posixpath.dirname(part), r["Target"], "ppt/", _POWERPOINT)
            for r in _rels_of(zf, part, deadline, budget) if r["Type"].endswith(_NOTES_REL)
        ]
        if notes and notes[0] not in parts:
            head = len(deck.body.lines)
            deck.body._emit("### Notes")
            deck.heads[-1][1] = head
            deck.part(zf, notes[0], deadline, budget)
            if len(deck.body.lines) == head + 1:  # a notes page with no text
                deck.body.lines.pop()
                deck.body.levels.pop()
                deck.body.chars -= len("### Notes") + 1
                deck.heads[-1][1] = None
        if deck.full():
            break
    deck.cut = deck.cut or over
    return total


def _open_deck(data: bytes, deadline: _Deadline) -> tuple[_Deck, int]:
    """One capped read of a deck. Returns the deck and its slide count."""
    deck = _Deck()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                raise AttachmentRefused(_not_readable(_POWERPOINT))
            total = _read_deck(zf, deadline, deck)
        deck.body.flush()
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_not_readable(_POWERPOINT)) from None
    return deck, total


def _pptx_text(data: bytes, deadline: _Deadline) -> Extracted:
    """The text of each slide in order, then its speaker notes.

    The zip and XML helpers of a Word document, with no new dependency. Each
    part unpacks into the parse (:func:`_stream_xml`), inside one budget of
    :data:`MAX_PPTX_XML_BYTES`. A bomb, :data:`MAX_OFFICE_ELEMENTS`,
    :data:`MAX_PPTX_PARAGRAPHS`, :data:`MAX_PPTX_SLIDES` and
    :data:`MAX_EXTRACT_CHARS` each stop the read and set ``stopped``.
    """
    deck, total = _open_deck(data, deadline)
    stopped = deck.full()
    return Extracted(
        text="\n".join(deck.body.lines)[:MAX_EXTRACT_CHARS], kind="pptx", unit="slide",
        read=deck.slides, total=total, stopped=stopped,
    )


#: The slides that the viewer shows, at most (FV-2).
SLIDES_MAX_SHOWN = 200
SLIDE_SUFFIXES = frozenset({".pptx", ".odp", ".ppt"})


@dataclass(frozen=True)
class Slides:
    """A deck as slides: ``number``, ``title``, ``paragraphs`` (``text`` and
    ``level``) and ``notes`` for each. ``total`` is the slide count of the
    deck, and ``stopped`` says that a cap ended the read early."""

    slides: list[dict[str, Any]]
    total: int
    stopped: bool


def _odp_slides(got: Extracted, max_slides: int) -> Slides:
    """The slides of the text of an OpenDocument presentation (FV-4). The
    reader gives ``## Slide N``, the paragraphs, and ``### Notes`` and the
    notes. Bullet levels are not in that text, so every level is 0."""
    slides: list[dict[str, Any]] = []
    notes_on = False
    for line in got.text.split("\n"):
        if line.startswith("## Slide "):
            slides.append({"number": len(slides) + 1, "paras": [], "notes": []})
            notes_on = False
        elif not slides:
            continue
        elif line == "### Notes":
            notes_on = True
        else:
            slides[-1]["notes" if notes_on else "paras"].append(line.translate(_CONTROLS))
    shown = [
        {
            "number": s["number"],
            "title": s["paras"][0] if s["paras"] else "",
            "paragraphs": [{"text": t, "level": 0} for t in s["paras"][1:]],
            "notes": s["notes"],
        }
        for s in slides[:max_slides]
    ]
    return Slides(slides=shown, total=len(slides), stopped=got.stopped)


def extract_slides(
    data: bytes, suffix: str = ".pptx", *, seconds: float | None = None,
    max_slides: int = SLIDES_MAX_SHOWN,
) -> Slides:
    """The slides of a deck, from the SAME parse as :func:`extract_text`.

    The title of a slide is its first line of text. The size cap, the magic
    check, the deadline and the refusal sentences are those of
    :func:`extract_text`.
    """
    kind = suffix.lower()
    if kind not in SLIDE_SUFFIXES:
        raise AttachmentRefused(unsupported_sentence(kind))
    if len(data) > MAX_FILE_BYTES:
        raise AttachmentRefused(too_large_sentence())
    if kind == ".ppt":
        kind = _real_kind(data, kind)
    deadline = _Deadline(DEADLINE_SECONDS if seconds is None else seconds)
    if kind == ".ppt" or data.startswith(_OLE_MAGIC):
        from acb_skills.attachment_old_office import old_text

        got = old_text(data, kind, deadline)
        if got.kind != "ppt":
            raise AttachmentRefused(_wrong_content(kind))
        return _odp_slides(got, max_slides)
    if kind not in SLIDE_SUFFIXES:
        raise AttachmentRefused(_wrong_content(".ppt"))
    _check_magic(data, kind)
    if kind == ".odp":
        got = _odf_text(data, kind, deadline)
        return _odp_slides(got, max_slides)
    deck, total = _open_deck(data, deadline)
    lines, levels = deck.body.lines, deck.body.levels
    slides: list[dict[str, Any]] = []
    for i, (head, notes_at) in enumerate(deck.heads[:max_slides]):
        end = deck.heads[i + 1][0] if i + 1 < len(deck.heads) else len(lines)
        body_end = notes_at if notes_at is not None else end
        paragraphs = [
            {"text": lines[j].translate(_CONTROLS), "level": levels[j]}
            for j in range(head + 1, body_end)
        ]
        notes = [] if notes_at is None else [
            lines[j].translate(_CONTROLS) for j in range(notes_at + 1, end)
        ]
        slides.append({
            "number": i + 1,
            "title": paragraphs[0]["text"] if paragraphs else "",
            "paragraphs": paragraphs[1:],
            "notes": notes,
        })
    return Slides(slides=slides, total=total, stopped=deck.full())


@functools.cache
def refusal_sentences() -> frozenset[str]:
    """Each sentence that a reader of this module can refuse a file with.

    ``attachment_child`` takes a refusal of its child only when it is one of
    these, so a child can give the model no words of its own (task 6072).
    Fence: ``test_attachment_child.py``, which fails on a sentence off the list.
    """
    formats = {*KIND_NAMES.values(), _WORD, _EXCEL, _POWERPOINT, _RTF}
    kinds = READ_SUFFIXES | TABLE_SUFFIXES
    return frozenset({
        _TOO_SLOW, _NOT_TABLE, _BINARY_DATA, _NOT_HTML, _NOT_PDF, _PDF_PASSWORD,
        _TOO_MANY_FONTS, too_large_sentence(),
        *(say(f) for f in formats
          for say in (_not_readable, _not_utf8, _too_complex, _too_large)),
        *(say(k) for k in kinds for say in (unsupported_sentence, _wrong_content, _locked, _password)),
    })


#: The kinds that the viewer shows as plain text (FV-4).
TEXT_PREVIEW_SUFFIXES = frozenset({".odt"}) | OLD_OFFICE


# ── .pdf ────────────────────────────────────────────────────────────────────

_NOT_PDF = (
    "I could not read this file as a PDF. Ask the member for another copy, "
    "or for a Word or text version."
)

#: The pypdf limits for every parse here. ``jbig2dec_binary=None`` is the one
#: that matters most: it is the only path in pypdf that starts a subprocess.
_PDF_CONFIG = {
    "jbig2dec_binary": None,
    "disable_legacy_handling": True,
    "maximum_declared_stream_length": PDF_STREAM_LIMIT,
    "array_based_stream_maximum_output_length": PDF_STREAM_LIMIT,
    "lzw_maximum_output_length": PDF_STREAM_LIMIT,
    "run_length_maximum_output_length": PDF_STREAM_LIMIT,
    "zlib_maximum_output_length": PDF_STREAM_LIMIT,
    "image_maximum_buffer_size": PDF_STREAM_LIMIT,
    "xform_maximum_invocations_per_extraction": PDF_MAX_FORM_INVOCATIONS,
}


def _open_pdf(data: bytes) -> Any:
    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted:
        try:
            opened = reader.decrypt("")
        except Exception:  # a cipher that pypdf cannot run is a lock too
            opened = 0
        if not opened:
            raise AttachmentRefused(_PDF_PASSWORD)
    return reader


_PDF_PASSWORD = (
    "This PDF has a password, so I cannot read it. Ask the member "
    "to attach a copy without one."
)

_TOO_MANY_FONTS = (
    "This PDF has too many fonts, or too much font data, so I did not read it. "
    "Ask the member to print it to a new PDF, or for a text copy."
)


def _resolve(obj: Any) -> Any:
    """*obj* with an indirect reference followed, or ``None``."""
    try:
        return obj.get_object() if obj is not None else None
    except MemoryError:
        raise
    except Exception:  # a broken reference is no font
        return None


def _font_bytes(font: Any, sizes: dict[int, int]) -> int:
    """The font program bytes that pypdf parses for one font entry.

    That is the entry's ToUnicode CMap, or for a Type1 font with none, its
    font file. *sizes* keeps each stream's size by object, so a stream that
    many entries share decodes once here.
    """
    from pypdf.generic import DictionaryObject, StreamObject

    if not isinstance(font, DictionaryObject):
        return 0
    target = _resolve(font.get("/ToUnicode"))
    if target is None and font.get("/Subtype") == "/Type1":
        descriptor = _resolve(font.get("/FontDescriptor"))
        if isinstance(descriptor, DictionaryObject):
            target = _resolve(descriptor.get("/FontFile"))
    if not isinstance(target, StreamObject):
        return 0
    key = id(target)
    if key not in sizes:
        try:
            sizes[key] = len(target.get_data())
        except MemoryError:  # the cap of the child (task 6072)
            raise
        except Exception:  # pypdf fails this font at once, so it costs nothing
            sizes[key] = 0
    return sizes[key]


def _check_fonts(page: Any, deadline: _Deadline) -> None:
    """Refuse a page whose font setup the deadline could not stop in time, with
    :class:`FontsRefused`.

    pypdf builds every font entry of a page, and of each form it enters,
    before the first operator, and the deadline hook runs only between
    operators (PR #609 fix round 2). So this walks the page's resources and
    the resources of every form it can reach, and refuses a dictionary with
    more than :data:`PDF_MAX_FONTS` entries or :data:`PDF_MAX_FONT_BYTES`
    of font program bytes.
    """
    from pypdf.generic import DictionaryObject, StreamObject

    sizes: dict[int, int] = {}
    seen: set[int] = set()
    stack = [_resolve(page.get_inherited("/Resources", None))]
    walked = 0
    while stack:
        deadline.check()
        resources = stack.pop()
        if not isinstance(resources, DictionaryObject):
            continue
        fonts = _resolve(resources.get("/Font"))
        if isinstance(fonts, DictionaryObject):
            if len(fonts) > PDF_MAX_FONTS:
                raise FontsRefused(_TOO_MANY_FONTS)
            size = 0
            for name in fonts:  # it stops at the cap, so a refused page decodes 3 MB
                size += _font_bytes(_resolve(fonts[name]), sizes)
                if size > PDF_MAX_FONT_BYTES:
                    raise FontsRefused(_TOO_MANY_FONTS)
        xobjects = _resolve(resources.get("/XObject"))
        if not isinstance(xobjects, DictionaryObject):
            continue
        for name in xobjects:
            walked += 1
            if walked > _MAX_XOBJECT_WALK:
                raise FontsRefused(_TOO_MANY_FONTS)
            form = _resolve(xobjects[name])
            if (isinstance(form, StreamObject) and form.get("/Subtype") == "/Form"
                    and id(form) not in seen):
                seen.add(id(form))
                stack.append(_resolve(form.get("/Resources")))


def _page_text(pages: Any, index: int, deadline: _Deadline) -> tuple[str, int]:
    """One page's text and its count of characters.

    A page that does not parse says so, and the rest go on. pypdf calls the
    visitor before each operator, also before the ``Do`` that enters a form
    XObject. So the deadline stops a page in the middle (PR #609 review, P1).
    pypdf drops an error raised inside a form, so the stop takes effect at
    the next operator of the page, after at most one stream parse, which
    :data:`PDF_STREAM_LIMIT` bounds. :func:`_check_fonts` bounds the font
    setup that runs before the first operator.
    """

    def _visit(*_args: Any) -> None:
        deadline.check()

    try:
        _check_fonts(pages[index], deadline)
        text = (pages[index].extract_text(visitor_operand_before=_visit) or "").strip()
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # one bad page is not a bad file
        text = PAGE_UNREADABLE
    head = f"[Page {index + 1}]"
    return (f"{head}\n{text}" if text else head), len(text)


def _pdf_text(data: bytes, deadline: _Deadline) -> Extracted:
    import pypdf

    parts: list[str] = []
    chars = 0
    words = 0
    fonts: FontsRefused | None = None
    heavy = 0
    try:
        with pypdf.apply_configuration(**_PDF_CONFIG):
            pages = _open_pdf(data).pages
            total = len(pages)
            for index in range(min(total, MAX_PDF_PAGES)):
                deadline.check()
                try:
                    part, count = _page_text(pages, index, deadline)
                except FontsRefused as exc:  # this page only (task 6040)
                    fonts, heavy = exc, heavy + 1
                    if heavy >= _MAX_FONT_PAGES and not words:
                        raise
                    part, count = f"[Page {index + 1}]\n{PAGE_UNREADABLE}", 0
                parts.append(part)
                words += count
                chars += len(part) + 1
                # A stop inside a form leaves the page short, with no error
                # (PR #609 fix round 2, P2). Little text is a refusal.
                if deadline.fired and words < _MIN_PARTIAL_CHARS:
                    raise AttachmentRefused(_TOO_SLOW)
                if (deadline.fired or chars >= MAX_EXTRACT_CHARS
                        or heavy >= _MAX_FONT_PAGES_READ):
                    break
        if fonts is not None and not words:
            raise fonts
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_NOT_PDF) from None
    read = len(parts)
    text = "\n".join(parts)
    # The char cap can cut the last page read, so "every page read" is not
    # "every word read" (PR #609 review, P2). Nor is a page the deadline cut.
    return Extracted(
        text=text[:MAX_EXTRACT_CHARS], kind="pdf", unit="page", read=read, total=total,
        stopped=read < total or deadline.fired or len(text) > MAX_EXTRACT_CHARS,
        limit="text" if chars >= MAX_EXTRACT_CHARS and not deadline.fired else "",
    )


# ── .odt .ods .odp (attachment formats) ──────────────────────────────────────

_ODF_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0}"
_ODF_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
_ODF_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0}"
_ODF_DRAW = "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0}"
_ODF_PRES = "urn:oasis:names:tc:opendocument:xmlns:presentation:1.0}"
_ODF_BODY = _ODF_OFFICE + "body"
_ODF_PARAS = frozenset({_ODF_TEXT + "p", _ODF_TEXT + "h"})
_ODF_CELLS = frozenset({_ODF_TABLE + "table-cell", _ODF_TABLE + "covered-table-cell"})
_ODF_MARKS = frozenset({_ODF_TEXT + "s", _ODF_TEXT + "tab", _ODF_TEXT + "line-break"})
#: Elements whose text is no text: a comment, tracked deleted text, and the
#: number of a note.
_ODF_MUTED = frozenset({
    _ODF_OFFICE + "annotation", _ODF_TEXT + "tracked-changes", _ODF_TEXT + "note-citation",
})
#: The ``mimetype`` entry of each kind. A file of another kind is refused.
_ODF_MIME = {
    ".odt": "application/vnd.oasis.opendocument.text",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
    ".odp": "application/vnd.oasis.opendocument.presentation",
}
#: The spaces that one ``text:s`` adds at most. Its count is the file's word.
_MAX_ODF_SPACES = 64
#: The characters of a sheet name that the head line keeps. The name is an
#: attribute, so the char cap of the text does not see it.
_MAX_SHEET_NAME = 256
_REPEAT_RE = re.compile(r"[0-9]{1,9}")


def _repeat(attrs: dict[str, str], local: str) -> int:
    """A ``number-*-repeated`` count, at least 1. The reader never expands
    it past a cap: an empty cell repeated 16,384 times only moves the column."""
    raw = _attr(attrs, local) or ""
    return max(1, int(raw)) if _REPEAT_RE.fullmatch(raw) else 1


class _OdfBody:
    """The paragraphs of a text document or a presentation, in order.

    A table row is one line, its cells joined by `` | ``, as in a Word
    document. A presentation starts each page with ``## Slide N`` and its
    speaker notes with ``### Notes``. Each event costs O(1). It raises
    :class:`_Stop` at the paragraph cap or :data:`MAX_EXTRACT_CHARS`.
    """

    def __init__(self, slides: bool) -> None:
        self.lines: list[str] = []
        self.chars = 0
        self.paragraphs = 0
        self.pages = 0
        self.clipped = False
        self._slides = slides
        self._max = MAX_PPTX_PARAGRAPHS if slides else MAX_DOCX_PARAGRAPHS
        self._in_body = 0
        self._muted = 0
        self._paras: list[list[str]] = []
        self._para_chars: list[int] = []
        self._pending = 0
        self._rows: list[list[str]] = []
        self._cells: list[list[str]] = []
        self._notes_at: int | None = None

    def full(self) -> bool:
        return self.clipped or self.paragraphs >= self._max or self.chars >= MAX_EXTRACT_CHARS

    def _emit(self, line: str) -> None:
        if line:
            self.lines.append(line)
            self.chars += len(line) + 1

    def _add(self, text: str) -> None:
        if not self._paras:
            return
        self._paras[-1].append(text)
        self._para_chars[-1] += len(text)
        self._pending += len(text)
        if self.chars + self._pending >= MAX_EXTRACT_CHARS:
            self.clipped = True
            raise _Stop

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if name == _ODF_BODY:
            self._in_body += 1
        elif not self._in_body:
            return
        elif name in _ODF_MUTED:
            self._muted += 1
        elif self._muted:
            return
        elif name in _ODF_PARAS:
            self._paras.append([])
            self._para_chars.append(0)
        elif name in _ODF_MARKS:
            self._mark(name, attrs)
        elif name == _ODF_TABLE + "table":
            self._rows.append([])
            self._cells.append([])
        elif name == _ODF_TABLE + "table-row" and self._rows:
            self._rows[-1] = []
        elif name in _ODF_CELLS and self._cells:
            self._cells[-1] = []
        elif self._slides and name == _ODF_DRAW + "page":
            self.pages += 1
            self._emit(f"## Slide {self.pages}")
        elif self._slides and name == _ODF_PRES + "notes":
            self._notes_at = len(self.lines)
            self._emit("### Notes")

    def _mark(self, name: str, attrs: dict[str, str]) -> None:
        if name == _ODF_TEXT + "s":
            self._add(" " * min(_repeat(attrs, "c"), _MAX_ODF_SPACES))
        elif name == _ODF_TEXT + "tab":
            self._add("\t")
        else:
            self._add("\n")

    def text(self, data: str) -> None:
        if self._in_body and not self._muted:
            self._add(_SPACES.sub(" ", data))

    def end(self, name: str) -> None:
        if name == _ODF_BODY:
            self._in_body = max(0, self._in_body - 1)
        elif name in _ODF_MUTED:
            self._muted = max(0, self._muted - 1)
        elif self._muted or not self._in_body:
            return
        elif name in _ODF_PARAS and self._paras:
            self._end_paragraph()
        elif name in _ODF_CELLS and self._cells and self._rows:
            self._rows[-1].append(" ".join(t for t in self._cells[-1] if t))
        elif name == _ODF_TABLE + "table-row" and self._rows:
            self._end_row()
        elif name == _ODF_TABLE + "table" and self._rows:
            self._rows.pop()
            self._cells.pop()
            if not self._cells:
                self._pending = sum(self._para_chars)
        elif name == _ODF_PRES + "notes" and self._notes_at is not None:
            if len(self.lines) == self._notes_at + 1:  # notes with no text
                self.chars -= len(self.lines.pop()) + 1
            self._notes_at = None
        if self.full():
            raise _Stop

    def _end_row(self) -> None:
        if not any(self._rows[-1]):
            return
        row = " | ".join(self._rows[-1])
        if len(self._cells) > 1:
            self._cells[-2].append(row)
        else:
            self._emit(row)
            self._pending = sum(self._para_chars)

    def _end_paragraph(self) -> None:
        self.paragraphs += 1
        text = "".join(self._paras.pop()).strip()
        held = self._para_chars.pop()
        if self._cells:
            # The text of a cell stays charged until its outermost row is
            # kept, so a wide row cannot pass the char cap (PR #781 review).
            self._cells[-1].append(text)
            return
        self._pending -= held
        self._emit(text)

    def flush(self) -> None:
        """Keep the text of the paragraphs that a stop cut off."""
        for buf in self._paras:
            self._emit("".join(buf).strip())
        self._paras.clear()
        self._para_chars.clear()
        self._pending = 0


class _OdsBook:
    """The rows of each sheet of a spreadsheet, as an Excel workbook gives
    them: a line starts with the reference of its first value, and a tab
    separates two columns.

    The caps of a workbook hold: :data:`MAX_XLSX_SHEETS`,
    :data:`MAX_XLSX_ROWS`, :data:`MAX_XLSX_COLUMN`, :data:`MAX_XLSX_CELLS`
    and :data:`MAX_EXTRACT_CHARS`. A repeated cell or row is written once for
    each copy, and each copy counts toward the caps. An empty one only moves
    the column or the row, so the 16,384 empty cells that end a real row cost
    nothing.
    """

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.chars = 0
        self.cells = 0
        self.values = 0
        self.stopped = False
        self._in_body = 0
        self._muted = 0
        self._tables = 0
        self._sheets = 0
        self._title: str | None = None
        self._rows = 0
        self._row_num = 0
        self._row: list[tuple[int, str]] | None = None
        self._row_repeat = 1
        self._col = 0
        self._cell: tuple[int, int] | None = None
        self._paras: list[str] = []
        self._buf: list[str] = []
        self._pending = 0

    def _stop(self) -> None:
        self.stopped = True
        raise _Stop

    def start(self, name: str, attrs: dict[str, str]) -> None:
        if name == _ODF_BODY:
            self._in_body += 1
        elif not self._in_body:
            return
        elif name in _ODF_MUTED:
            self._muted += 1
        elif self._muted:
            return
        elif name == _ODF_TABLE + "table":
            self._tables += 1
            if self._tables == 1:
                self._start_sheet(attrs)
        elif self._tables != 1:
            return
        elif name == _ODF_TABLE + "table-row":
            self._rows += 1
            if self._rows > MAX_XLSX_ROWS:
                self._stop()
            self._row, self._row_repeat = [], _repeat(attrs, "number-rows-repeated")
            self._col = 0
        elif name in _ODF_CELLS and self._row is not None:
            self._count_cell()
            self._cell = (self._col + 1, _repeat(attrs, "number-columns-repeated"))
            self._paras = []
        elif name in _ODF_PARAS and self._cell is not None:
            self._buf = []
        elif name in _ODF_MARKS:
            self._add(" ")

    def _start_sheet(self, attrs: dict[str, str]) -> None:
        self._sheets += 1
        if self._sheets > MAX_XLSX_SHEETS:
            self._stop()
        name = (_attr(attrs, "name") or "")[:_MAX_SHEET_NAME]
        self._title = f"## Sheet: {name.translate(_FLAT)}"
        self._rows = self._row_num = 0

    def _count_cell(self) -> None:
        self.cells += 1
        if self.cells > MAX_XLSX_CELLS:
            self._stop()

    def _add(self, text: str) -> None:
        if self._cell is None:
            return
        self._buf.append(text)
        self._pending += len(text)
        if self.chars + self._pending >= MAX_EXTRACT_CHARS:
            self._stop()

    def text(self, data: str) -> None:
        if self._in_body and not self._muted:
            self._add(data)

    def end(self, name: str) -> None:
        if name == _ODF_BODY:
            self._in_body = max(0, self._in_body - 1)
        elif name in _ODF_MUTED:
            self._muted = max(0, self._muted - 1)
        elif self._muted or not self._in_body:
            return
        elif name == _ODF_TABLE + "table":
            self._tables = max(0, self._tables - 1)
        elif self._tables != 1:
            return
        elif name in _ODF_PARAS and self._cell is not None:
            self._paras.append("".join(self._buf))
            self._buf = []
        elif name in _ODF_CELLS and self._cell is not None:
            self._end_cell()
        elif name == _ODF_TABLE + "table-row" and self._row is not None:
            self._end_row()

    def _end_cell(self) -> None:
        first, repeat = self._cell or (0, 1)
        self._cell = None
        self._col = first + repeat - 1
        value = " ".join(p for p in self._paras if p).translate(_FLAT).strip()
        if not value or self._row is None:
            return
        last = min(self._col, MAX_XLSX_COLUMN)
        if self._col > MAX_XLSX_COLUMN:
            self.stopped = True  # a value past column GR is dropped
        for col in range(first, last + 1):
            if col > first:
                self._count_cell()
                # Each copy of a repeated cell costs its characters BEFORE
                # the row keeps it (review of PR #781, P0). ``_add`` charged
                # the first copy only, so 200 copies of a 1.99 M value once
                # made a line of 400 M characters.
                self._pending += len(value) + 1
                if self.chars + self._pending >= MAX_EXTRACT_CHARS:
                    self._cut_row()
            self._row.append((col, value))

    def _cut_row(self) -> None:
        """Keep the row so far, inside the budget, and stop the read."""
        if self._row:
            self._emit(self._line(self._row_num + 1), len(self._row))
        self._stop()

    def _room(self) -> int:
        title = len(self._title) + 1 if self._title is not None else 0
        return max(0, MAX_EXTRACT_CHARS - self.chars - title - 1)

    def _line(self, row_num: int) -> str:
        """The row as one line, at most the room left in the budget."""
        cells = self._row or []
        limit = self._room()
        out = [f"{_column_name(cells[0][0])}{row_num}"]
        size = len(out[0])
        prev = cells[0][0] - 1
        for col, value in cells:
            if size > limit:
                break
            out.append("\t" * (col - prev) + value)
            size += col - prev + len(value)
            prev = col
        return "".join(out)[:limit + 1]

    def _end_row(self) -> None:
        first = self._row_num + 1
        self._row_num += self._row_repeat
        if self._row:
            copies = min(self._row_repeat, MAX_XLSX_ROWS - self._rows + 1)
            for i in range(copies):
                if i:
                    self._rows += 1
                    for _ in self._row:
                        self._count_cell()
                self._emit(self._line(first + i), len(self._row))
            if copies < self._row_repeat:
                self._stop()
        self._row = None
        self._pending = 0

    def _emit(self, line: str, values: int) -> None:
        """Keep *line*. A line past the budget is cut, and the read stops."""
        room = self._room()
        if self._title is not None:
            self.lines.append(self._title)
            self.chars += len(self._title) + 1
            self._title = None
        cut = len(line) > room
        line = line[:room]
        self.lines.append(line)
        self.chars += len(line) + 1
        self.values += values
        if cut or self.chars >= MAX_EXTRACT_CHARS:
            self._stop()


def _check_odf_type(zf: zipfile.ZipFile, kind: str) -> None:
    """Refuse an OpenDocument file of another kind, by its ``mimetype``."""
    info = _getinfo(zf, "mimetype")
    if info is None:
        return
    raw = _read_part(zf, info, 256, _kind_name(kind)).decode("ascii", "replace").strip()
    if not raw.startswith(_ODF_MIME[kind]):
        raise AttachmentRefused(_wrong_content(kind))


def _odf_text(data: bytes, kind: str, deadline: _Deadline) -> Extracted:
    """The text of an OpenDocument file: ``content.xml`` and nothing else.

    The part unpacks into the parse (:func:`_stream_xml`), so a bomb stops
    at :data:`MAX_DOCX_XML_BYTES` with ``stopped``. :data:`MAX_OFFICE_ELEMENTS`
    stops it too. A text file and a presentation read as paragraphs, a
    spreadsheet as rows under the caps of an Excel workbook.
    """
    fmt = _kind_name(kind)
    handler: _OdfBody | _OdsBook = _OdsBook() if kind == ".ods" else _OdfBody(kind == ".odp")
    counted = _Counted(handler)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if len(zf.infolist()) > MAX_ZIP_ENTRIES:
                raise AttachmentRefused(_not_readable(fmt))
            _check_odf_type(zf, kind)
            info = _getinfo(zf, "content.xml")
            if info is None:
                raise AttachmentRefused(_not_readable(fmt))
            _used, cut = _stream_xml(zf, info, counted, deadline, fmt, MAX_DOCX_XML_BYTES)
        if isinstance(handler, _OdfBody):
            handler.flush()
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_not_readable(fmt)) from None
    text = "\n".join(handler.lines)[:MAX_EXTRACT_CHARS]
    if isinstance(handler, _OdsBook):
        stopped = cut or counted.stopped or handler.stopped
        return Extracted(text=text, kind="ods", unit="cell", read=handler.values,
                         total=None if stopped else handler.values, stopped=stopped)
    stopped = cut or counted.stopped or handler.full()
    slides = kind == ".odp"
    read = handler.pages if slides else handler.paragraphs
    return Extracted(text=text, kind=kind.lstrip("."), unit="slide" if slides else "paragraph",
                     read=read, total=None if stopped else read, stopped=stopped)


# ── .rtf (attachment formats) ────────────────────────────────────────────────

#: The open groups of an RTF file. More refuse it.
MAX_RTF_DEPTH = 256
#: One token of RTF, by bytes: a control word with its number, a ``\'hh``
#: byte, a control symbol, a brace, a run of text, or line ends. Each
#: branch is bounded or one plain class, so the match is linear.
_RTF_TOKEN = re.compile(
    rb"\\([a-zA-Z]{1,32})(-?[0-9]{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])"
    rb"|([{}])|([^\\{}\r\n]+)|[\r\n]+|\\"
)
#: The groups whose content is no text: tables of fonts, colours and
#: styles, metadata, pictures, objects, field codes, headers and footers.
_RTF_SKIP = frozenset({
    b"fonttbl", b"colortbl", b"stylesheet", b"info", b"pict", b"object", b"objdata",
    b"objclass", b"themedata", b"colorschememapping", b"datastore", b"latentstyles",
    b"listtable", b"listoverridetable", b"rsidtbl", b"generator", b"xmlnstbl", b"mmathPr",
    b"fldinst", b"filetbl", b"revtbl", b"header", b"headerl", b"headerr", b"headerf",
    b"footer", b"footerl", b"footerr", b"footerf", b"bkmkstart", b"bkmkend", b"sp",
    b"shppict", b"nonshppict", b"pgdsctbl", b"userprops", b"xform",
})
_RTF_WORDS = {
    b"par": "\n", b"line": "\n", b"sect": "\n", b"page": "\n", b"row": "\n",
    b"cell": " | ", b"tab": "\t", b"emdash": "\u2014", b"endash": "\u2013",
    b"bullet": "\u2022", b"lquote": "\u2018", b"rquote": "\u2019",
    b"ldblquote": "\u201c", b"rdblquote": "\u201d", b"emspace": " ", b"enspace": " ",
}
_RTF_SYMBOLS = {
    b"\\": "\\", b"{": "{", b"}": "}", b"~": "\u00a0", b"_": "-", b"\n": "\n", b"\r": "\n",
}


def _rtf_codec(param: bytes | None) -> str:
    """The codec of ``\\ansicpgN``, else ``cp1252``. Only digits reach it."""
    name = f"cp{abs(int(param))}" if param else "cp1252"
    try:
        codecs.lookup(name)
    except LookupError:
        return "cp1252"
    return name


class _Rtf:
    """The state of one RTF read. It keeps text, never a tree."""

    def __init__(self) -> None:
        self.out: list[str] = []
        self.chars = 0
        self.stopped = False
        self.codec = "cp1252"
        self.skipping = False
        self.uc = 1
        self.fallback = 0
        self.stack: list[tuple[bool, int]] = []
        self.pend = bytearray()

    def put(self, text: str) -> None:
        """Add *text*, after the code page bytes that wait before it."""
        if self.pend:
            raw, self.pend = bytes(self.pend), bytearray()
            self._keep(raw.decode(self.codec, "replace"))
        self._keep(text)

    def _keep(self, text: str) -> None:
        if text:
            self.out.append(text)
            self.chars += len(text)
            if self.chars >= MAX_EXTRACT_CHARS:
                self.stopped = True

    def raw(self, data: bytes) -> None:
        """Bytes of text in the code page, less the fallback of a ``\\u``."""
        drop = min(self.fallback, len(data))
        self.fallback -= drop
        if not self.skipping:
            self.pend += data[drop:]
            if len(self.pend) >= _CHUNK:
                self.put("")

    def word(self, word: bytes, param: bytes | None) -> None:
        if word == b"ansicpg":
            self.codec = _rtf_codec(param)
        elif word == b"uc" and param:
            self.uc = max(0, min(int(param), 8))
        elif word == b"u" and param:
            if not self.skipping:
                self.put(chr(int(param) % 0x10000))
            self.fallback = self.uc
        elif not self.skipping and word in _RTF_WORDS:
            self.put(_RTF_WORDS[word])

    def group(self, brace: bytes) -> None:
        if brace == b"{":
            self.stack.append((self.skipping, self.uc))
            if len(self.stack) > MAX_RTF_DEPTH:
                raise AttachmentRefused(_too_complex(_RTF))
        elif self.stack:
            self.skipping, self.uc = self.stack.pop()
        self.fallback = 0


def _rtf_text(data: bytes, deadline: _Deadline) -> Extracted:
    """The text of an RTF file, by a small control-word stripper.

    It runs nothing and embeds nothing: a picture, an object, a field code
    and every ``{\\*\\...}`` group are skipped whole, and ``\\binN`` skips N
    raw bytes. ``\\'hh`` decodes in the code page of ``\\ansicpg``, and
    ``\\uN`` is one character. Caps: :data:`MAX_RTF_DEPTH` open groups (more
    refuse), :data:`MAX_EXTRACT_CHARS` and :data:`MAX_TEXT_LINES` (more
    stop), and a deadline check every :data:`_CHECK_EVERY` tokens.
    """
    data = _strip_bom(data)
    state = _Rtf()
    pos, end, tokens, fresh = 0, len(data), 0, False
    while pos < end and not state.stopped:
        tokens += 1
        if tokens % _CHECK_EVERY == 0:
            deadline.check()
        m = _RTF_TOKEN.match(data, pos)
        if m is None:  # the last branch takes a lone backslash, so never
            break
        pos = m.end()
        word, param, hexa, symbol, brace, run = m.groups()
        first, fresh = fresh, brace == b"{"
        if brace is not None:
            state.group(brace)
        elif word == b"bin":
            pos += max(0, int(param or 0))
        elif word is not None:
            if first and word in _RTF_SKIP:
                state.skipping = True
            else:
                state.word(word, param)
        elif symbol is not None:
            if first and symbol == b"*":
                state.skipping = True
            elif not state.skipping and symbol in _RTF_SYMBOLS:
                state.put(_RTF_SYMBOLS[symbol])
        elif hexa is not None:
            state.raw(bytes([int(hexa, 16)]))
        elif run is not None:
            state.raw(run)
    deadline.check()
    state.put("")
    text = "".join(state.out).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    lines = [line.rstrip() for line in text.split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    head = next((i for i, line in enumerate(lines) if line), len(lines))
    lines = lines[head:]
    kept = lines[:MAX_TEXT_LINES]
    stopped = state.stopped or len(kept) < len(lines)
    return Extracted(
        text="\n".join(kept)[:MAX_EXTRACT_CHARS], kind="rtf", unit="line",
        read=len(kept), total=None if stopped else len(kept), stopped=stopped,
    )
