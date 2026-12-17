"""The text of an old Office file: .doc, .xls, .ppt and .msg (task 6040).

:func:`acb_skills.attachment_text.extract_text` calls :func:`old_text` for a
file that starts as an OLE compound file, and for an ``.xls`` with no OLE
around it. ``olefile`` opens the compound file, and ``xlrd`` reads a workbook.
Both are pure Python with a BSD license. The Word, PowerPoint and Outlook
readers here follow the open specifications of Microsoft (MS-DOC, MS-PPT,
MS-MSG). They read text only, and they run no macro and follow no link.

**It runs in the confined child only** (``attachment_text_worker.py``), under
its memory cap, its CPU cap and its kill at the deadline. Neither library has a
deadline of its own, so that kill is the bound of a slow file. Each fault of a
parser is one refusal. A :class:`MemoryError` is the cap of the child, so it
goes through.

The streams decide the kind, not the name. So a ``.docx`` that is an old Word
file reads too, and a file with a password says so.

Fence: ``tests/unit/test_attachment_old_office.py``.
"""
from __future__ import annotations

import contextlib
import datetime
import io
import re
import struct
from collections.abc import Iterator
from typing import Any

from acb_skills import attachment_mail
from acb_skills import attachment_text as at
from acb_skills.attachment_text import (
    _NOT_TABLE,
    OLD_OFFICE,
    AttachmentRefused,
    Extracted,
    _locked,
    _password,
    _wrong_content,
    unsupported_sentence,
)

__all__ = ["old_text", "xls_book"]

#: The stream that names each kind.
_STREAMS = (
    ("WordDocument", ".doc"), ("Workbook", ".xls"), ("Book", ".xls"),
    ("PowerPoint Document", ".ppt"), ("__properties_version1.0", ".msg"),
)


def _u16(data: Any, at_: int) -> int:
    return int(struct.unpack_from("<H", data, at_)[0])


def _u32(data: Any, at_: int) -> int:
    return int(struct.unpack_from("<I", data, at_)[0])


def _damaged(kind: str) -> str:
    return unsupported_sentence(kind) if kind in OLD_OFFICE else _locked(kind)


def _secret(kind: str) -> str:
    return _password(kind) if kind in OLD_OFFICE else _locked(kind)


def _stream(ole: Any, name: str) -> bytes:
    return bytes(ole.openstream(name).read())


def _opened(data: bytes, kind: str) -> tuple[Any, str]:
    """The compound file *data*, and the kind that its streams say."""
    import olefile

    ole = olefile.OleFileIO(io.BytesIO(data))
    if ole.exists("EncryptedPackage"):  # a new Office file with a password
        raise AttachmentRefused(_secret(kind))
    real = next((k for name, k in _STREAMS if ole.exists(name)), "")
    if not real:
        raise AttachmentRefused(_damaged(kind))
    if (real == ".msg") != (kind == ".msg"):
        raise AttachmentRefused(_wrong_content(kind))
    return ole, real


def old_text(data: bytes, kind: str, deadline: at._Deadline) -> Extracted:
    """The text of the old Office file *data*, whose name ends in *kind*."""
    try:
        if not data.startswith(at._OLE_MAGIC):
            return _xls_text(data, deadline)
        ole, real = _opened(data, kind)
        if real == ".doc":
            return _doc_text(ole, deadline)
        if real == ".ppt":
            return _ppt_text(ole, deadline)
        if real == ".msg":
            return _msg_text(ole, deadline)
        return _xls_text(data, deadline)
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_damaged(kind)) from None


# ── .xls ─────────────────────────────────────────────────────────────────────


class _Quiet:
    """Where ``xlrd`` writes its notes. Its default is stdout, the answer."""

    def write(self, _text: str) -> None:
        return


def xls_book(
    data: bytes, kind: str, deadline: at._Deadline, grid_size: tuple[int, int] | None = None,
) -> at._Book:
    """The sheets of an old workbook, as the reader of an .xlsx gives them."""
    try:
        if data.startswith(at._OLE_MAGIC) and _opened(data, kind)[1] != ".xls":
            raise AttachmentRefused(_NOT_TABLE)
        return _read_xls(data, deadline, grid_size)
    except (AttachmentRefused, MemoryError):
        raise
    except Exception:  # every parser failure is one clean refusal
        raise AttachmentRefused(_damaged(kind)) from None


def _xls_text(data: bytes, deadline: at._Deadline) -> Extracted:
    book = _read_xls(data, deadline)
    return Extracted(
        text="\n".join(book.lines)[:at.MAX_EXTRACT_CHARS], kind="xls", unit="cell",
        read=book.values, total=None if book.stopped else book.values, stopped=book.stopped,
    )


def _read_xls(
    data: bytes, deadline: at._Deadline, grid_size: tuple[int, int] | None = None,
) -> at._Book:
    import xlrd

    try:
        source = xlrd.open_workbook(
            file_contents=data, logfile=_Quiet(), on_demand=True, ragged_rows=True)
    except xlrd.XLRDError as exc:
        if "encrypted" in str(exc):
            raise AttachmentRefused(_password(".xls")) from None
        raise
    _mark_hours(source)
    book = at._Book([])
    if grid_size is not None:
        book.grids = []
    for index in range(source.nsheets):
        deadline.check()
        if index >= at.MAX_XLSX_SHEETS:
            book.stopped = True
            break
        sheet = source.sheet_by_index(index)
        name, hidden = sheet.name.translate(at._FLAT), sheet.visibility != 0
        grid = None
        if book.grids is not None and grid_size is not None:
            grid = at._Grid(name, hidden, *grid_size)
            book.grids.append(grid)
        title = f"## Sheet: {name}{' (hidden)' if hidden else ''}"
        for number in range(sheet.nrows):
            if number % 256 == 0:
                deadline.check()
            row = _xls_row(sheet, number, source.datemode)
            book.cells += len(row)
            if len(row) > at.MAX_XLSX_COLUMN:
                book.stopped = True
                del row[at.MAX_XLSX_COLUMN:]
            used = [col for col, value in enumerate(row) if value]
            if not used:
                continue
            for col in used:
                if grid is not None:
                    grid.add(number + 1, col + 1, row[col])
            if title:
                book.emit(title)
                title = ""
            book.emit(f"{at._column_name(used[0] + 1)}{number + 1}\t"
                      + "\t".join(row[used[0]:used[-1] + 1]))
            book.values += len(used)
            if book.cells > at.MAX_XLSX_CELLS or book.chars > at.MAX_EXTRACT_CHARS:
                book.stopped = True
                return book
        source.unload_sheet(index)
    return book


#: A number format of elapsed time, and the kind of cell that it makes here.
_ELAPSED = re.compile(r"\[(?:h+|m+|s+)\]", re.IGNORECASE)
_DURATION = 16


def _mark_hours(source: Any) -> None:
    """Make a total of hours its own kind of cell. ``xlrd`` calls it a date.

    A built-in format of Excel in Chinese, Japanese, Korean or Thai has no text.
    A fault here leaves the dates as ``xlrd`` gives them, and the file reads."""
    with contextlib.suppress(Exception):
        for xf in source.xf_list:
            form = source.format_map.get(xf.format_key)
            if form is not None and form.format_str and _ELAPSED.search(form.format_str):
                source._xf_index_to_xl_type_map[xf.xf_index] = _DURATION


def _xls_row(sheet: Any, number: int, datemode: int) -> list[str]:
    """The cells of one row as text. A date comes out as a date."""
    import xlrd

    out: list[str] = []
    for kind, value in zip(sheet.row_types(number), sheet.row_values(number), strict=True):
        if kind == xlrd.XL_CELL_DATE:
            out.append(_xls_date(value, datemode))
        elif kind == _DURATION:
            out.append(_xls_hours(value))
        elif kind == xlrd.XL_CELL_BOOLEAN:
            out.append("TRUE" if value else "FALSE")
        elif kind == xlrd.XL_CELL_ERROR:
            out.append(xlrd.error_text_from_code.get(value, "#ERROR"))
        elif kind == xlrd.XL_CELL_NUMBER:
            out.append(_number(value))
        else:
            out.append(str(value).translate(at._FLAT))
    return out


def _number(value: float) -> str:
    return str(int(value)) if value == value // 1 and abs(value) < 1e15 else repr(value)


def _xls_hours(days: float) -> str:
    """A duration in days, as ``25:30`` or ``25:30:15``."""
    seconds = round(abs(days) * 86400)
    text = f"{'-' if days < 0 else ''}{seconds // 3600}:{seconds // 60 % 60:02}"
    return f"{text}:{seconds % 60:02}" if seconds % 60 else text


def _xls_date(value: float, datemode: int) -> str:
    import xlrd

    try:
        when = xlrd.xldate.xldate_as_datetime(value, datemode).replace(microsecond=0)
    except (ValueError, OverflowError):
        return _number(value)
    if value < 1:
        return str(when.time())
    return str(when if when.time() != datetime.time() else when.date())


# ── .doc (MS-DOC) ────────────────────────────────────────────────────────────

#: The bits of ``FibBase``: a fast save, a password, and which table stream.
_COMPLEX, _ENCRYPTED, _TABLE_1 = 0x0004, 0x0100, 0x0200
#: ``nFib`` of Word 97. A lower one is Word 6 or Word 95, with no piece table.
_WORD_97 = 0xC1
#: The parts of the text in their order, with their lengths from 0x4C of the
#: file header. A part with no title here is not shown, as in a ``.docx``.
_DOC_PARTS = ("", "Footnotes", None, None, "Comments", "Endnotes", "Text boxes", None)
#: The mark of the end of a table row, in the place of Word's 0x07. It is the
#: one control that Word does not use.
_ROW_END = 0x1D
#: ``sprmPFTtp`` with 1: the paragraph is the end of a table row.
_TTP = b"\x17\x24\x01"
#: ``sprmCFRMarkDel``: the run is a deletion that Word still tracks.
_MARK_DEL = 0x0800
#: The same on a whole piece, in the short form (``Prm0``): property 0x41 with 1.
_PIECE_DEL = 0x0100 | 0x41 << 1
#: The size of the value of a property, by the top bits of its number. Type 6
#: starts with its own size.
_SPRM_SIZES = (1, 1, 2, 4, 2, 2, 0, 3)
#: What stands for a deleted byte. Word uses no such character, in one byte or
#: in two, so the count of a part stays right.
_DELETED = b"\0"
_MAYBE_DELETED = (
    "(This document can hold words that were deleted with Track Changes. I cannot "
    "tell which ones, so check each important word in Word.)"
)
#: A field: the code goes, the result stays. A pass takes the innermost ones.
_FIELD = re.compile("\x13[^\x13\x14\x15]*(?:\x14([^\x13\x14\x15]*))?\x15")
_DOC_CHARS = {0x07: "\t", _ROW_END: "\n", 0x0B: "\n", 0x0C: "\n", 0x0D: "\n",
              0x1E: "-", 0x1F: None, 0xFFFC: None}


def _doc_text(ole: Any, deadline: at._Deadline) -> Extracted:
    word = bytearray(_stream(ole, "WordDocument"))
    flags = _u16(word, 0x0A)
    if flags & _ENCRYPTED:
        raise AttachmentRefused(_password(".doc"))
    stopped, known = False, False
    if _u16(word, 2) < _WORD_97:
        if flags & _COMPLEX:
            raise AttachmentRefused(_damaged(".doc"))
        parts = [("", word[_u32(word, 0x18):_u32(word, 0x1C)].decode("cp1252", "replace"))]
    else:
        table = _stream(ole, "1Table" if flags & _TABLE_1 else "0Table")
        try:
            _drop_deleted(word, table, deadline)
            known = True
        except (struct.error, IndexError, ValueError):
            pass  # the first line of the text says it
        _mark_rows(word, table, deadline)
        parts, stopped = _doc_parts(word, table, deadline)
    lines: list[str] = []
    for title, text in parts:
        deadline.check()
        text = text.replace("\0", "")
        for _ in range(8):
            text, found = _FIELD.subn(lambda m: m.group(1) or "", text)
            if not found:
                break
        if chr(_ROW_END) not in text:  # no row says its end: an empty cell is rare
            text = text.replace("\x07\x07", "\n")
        kept = [ln.rstrip() for ln in text.translate(_DOC_CHARS).split("\n")]
        kept = [ln for ln in kept if ln.translate(at._CONTROLS).strip()]
        if title and kept:
            lines.append(f"[{title}]")
        lines += kept
    text = "\n".join([_MAYBE_DELETED, *lines] if lines and not known else lines)
    return Extracted(
        text=text[:at.MAX_EXTRACT_CHARS], kind="doc", unit="paragraph", read=len(lines),
        total=None if stopped else len(lines),
        stopped=stopped or len(text) > at.MAX_EXTRACT_CHARS,
    )


def _doc_parts(
    word: bytearray, table: bytes, deadline: at._Deadline,
) -> tuple[list[tuple[str, str]], bool]:
    """The parts of a Word 97 file, through its piece table, and whether a cap
    cut them. Each piece is cp1252 or UTF-16, so all of it becomes UTF-16: then
    the count of a part is a count of two bytes."""
    start, size = _u32(word, 0x1A2), _u32(word, 0x1A6)
    clx = table[start:start + size]
    pos = 0
    props: list[bytes] = []
    while clx[pos] == 1:
        props.append(clx[pos + 3:pos + 3 + _u16(clx, pos + 1)])
        pos += 3 + _u16(clx, pos + 1)
    if clx[pos] != 2:
        raise AttachmentRefused(_damaged(".doc"))
    plc = clx[pos + 5:pos + 5 + _u32(clx, pos + 1)]
    count = (len(plc) - 4) // 12
    units = bytearray()
    stopped = False
    for i in range(count):
        if i % 256 == 0:
            deadline.check()
        chars = _u32(plc, 4 * i + 4) - _u32(plc, 4 * i)
        where = _u32(plc, 4 * (count + 1) + 8 * i + 2)
        room = at.MAX_EXTRACT_CHARS - len(units) // 2
        if chars < 0 or chars > room:
            stopped = True
            chars = max(0, min(chars, room))
        if where & 0x40000000:
            where = (where & 0x3FFFFFFF) // 2
            raw = word[where:where + chars].decode("cp1252", "replace").encode("utf-16-le")
        else:
            raw = bytes(word[where:where + 2 * chars])
        prop = _u16(plc, 4 * (count + 1) + 8 * i + 6)
        if prop == _PIECE_DEL or (
                prop & 1 and prop >> 1 < len(props) and _deleted(props[prop >> 1])):
            raw = _DELETED * len(raw)  # a fast save puts the mark on the piece
        units += raw
        if len(raw) < 2 * chars or stopped:
            stopped = True
            break
    parts: list[tuple[str, str]] = []
    at_ = 0
    for i, title in enumerate(_DOC_PARTS):
        end = at_ + 2 * _u32(word, 0x4C + 4 * i)
        if title is not None:
            parts.append((title, units[at_:end].decode("utf-16-le", "replace")))
        at_ = end
    return parts, stopped


def _drop_deleted(word: bytearray, table: bytes, deadline: at._Deadline) -> None:
    """Put :data:`_DELETED` for each byte of *word* that Word tracks as deleted.

    The pages of the character properties name the runs. They are 512 bytes
    each. A page that does not read raises. Hidden text stays, as in a ``.docx``."""
    start, size = _u32(word, 0xFA), _u32(word, 0xFE)
    plc = table[start:start + size]
    count = (len(plc) - 4) // 8
    if count < 1:
        raise ValueError("no pages")
    for i in range(count):
        if i % 256 == 0:
            deadline.check()
        base = 512 * (_u32(plc, 4 * (count + 1) + 4 * i) & 0x3FFFFF)
        page = bytes(word[base:base + 512])
        runs = page[511]
        for run in range(runs):
            prop = 2 * page[4 * (runs + 1) + run]
            if prop and _deleted(page[prop + 1:prop + 1 + page[prop]]):
                first = _u32(page, 4 * run)
                last = min(_u32(page, 4 * run + 4), len(word))
                word[first:last] = _DELETED * (last - first)


def _deleted(props: bytes) -> bool:
    """Whether a list of properties says that its text is deleted."""
    found, pos = False, 0
    while pos + 2 < len(props):
        sprm = _u16(props, pos)
        if sprm == _MARK_DEL:
            found = props[pos + 2] == 1
        pos += 2 + (_SPRM_SIZES[sprm >> 13] or 1 + props[pos + 2])
    return found


def _mark_rows(word: bytearray, table: bytes, deadline: at._Deadline) -> None:
    """Put :data:`_ROW_END` for the 0x07 that ends each table row of *word*.

    Word ends a cell and a row with the same character. Only the properties of
    the paragraph tell them apart, and the pages of them are 512 bytes each. A
    wrong page marks nothing, and the text stays."""
    start, size = _u32(word, 0x102), _u32(word, 0x106)
    plc = table[start:start + size]
    count = (len(plc) - 4) // 8
    for i in range(count):
        if i % 256 == 0:
            deadline.check()
        base = 512 * (_u32(plc, 4 * (count + 1) + 4 * i) & 0x3FFFFF)
        page = bytes(word[base:base + 512])
        if len(page) < 512 or 4 + 17 * page[511] > 511:
            continue
        runs = page[511]
        for run in range(runs):
            prop = 2 * page[4 * (runs + 1) + 13 * run]
            if not prop:
                continue
            size, begin = 2 * page[prop] - 1, prop + 1
            if not page[prop] and begin < 511:
                size, begin = 2 * page[begin], prop + 2
            mark = _u32(page, 4 * run)
            if _TTP in page[begin:begin + size] and word[mark:mark + 1] == b"\x07":
                word[mark] = _ROW_END


# ── .ppt (MS-PPT) ────────────────────────────────────────────────────────────

#: The record types that the reader knows.
_DOCUMENT, _SLIDE, _NOTES, _NOTES_ATOM = 1000, 1006, 1008, 1009
_SLIDE_LIST, _SLIDE_PERSIST = 4080, 1011
_OUTLINE_REF, _TEXT_CHARS, _TEXT_BYTES = 3998, 4000, 4008
_USER_EDIT, _PERSIST_DIR = 4085, 6002
#: The token of ``Current User`` in a deck with a password.
_PPT_ENCRYPTED = 0xF3D1C4DF
_MAX_DEPTH = 16


class _Deck:
    """The records of one deck."""

    def __init__(self, data: bytes, deadline: at._Deadline) -> None:
        self.data = data
        self.deadline = deadline
        self.seen = 0

    def children(self, start: int, end: int) -> Iterator[tuple[int, int, int, int]]:
        """``(instance, type, body start, body end)`` of each record in a range.
        The instance is -1 for a record that holds bytes and no records."""
        end = min(end, len(self.data))
        while start + 8 <= end:
            self.seen += 1
            if self.seen % 1024 == 0:
                self.deadline.check()
            head, kind, size = struct.unpack_from("<HHI", self.data, start)
            body, start = start + 8, min(start + 8 + size, end)
            yield (head >> 4 if head & 0xF == 0xF else -1), kind, body, start

    def record(self, start: int, kind: int) -> tuple[int, int]:
        """The body of the record at *start*, when it has the type *kind*."""
        _inst, found, body, end = next(self.children(start, len(self.data)))
        if found != kind:
            raise ValueError("another record")
        return body, end

    def text(self, kind: int, body: int, end: int) -> str | None:
        if kind == _TEXT_CHARS:
            return self.data[body:end].decode("utf-16-le", "replace")
        if kind == _TEXT_BYTES:
            return self.data[body:end].decode("latin-1")
        return None

    def texts(self, body: int, end: int, outline: list[str], depth: int = 0) -> Iterator[str]:
        """The text of a slide, in order. A title can be in the *outline* of the
        deck, and then the slide holds its number there."""
        for inst, kind, start, stop in self.children(body, end):
            if inst >= 0 and depth < _MAX_DEPTH:
                yield from self.texts(start, stop, outline, depth + 1)
            elif kind == _OUTLINE_REF:
                number = _u32(self.data, start)
                yield outline[number] if number < len(outline) else ""
            else:
                yield self.text(kind, start, stop) or ""

    def persist(self, edit: int) -> tuple[dict[int, int], int]:
        """Where each object of the newest save is, and the number of the
        document. Each save adds an edit, so an older one never wins."""
        where: dict[int, int] = {}
        document = 0
        done: set[int] = set()
        while edit and edit not in done:
            self.deadline.check()
            done.add(edit)
            body, _end = self.record(edit, _USER_EDIT)
            document = document or _u32(self.data, body + 16)
            at_, stop = self.record(_u32(self.data, body + 12), _PERSIST_DIR)
            while at_ + 4 <= stop:
                entry = _u32(self.data, at_)
                at_ += 4
                for number in range(entry & 0xFFFFF, (entry & 0xFFFFF) + (entry >> 20)):
                    if at_ + 4 > stop:
                        break
                    where.setdefault(number, _u32(self.data, at_))
                    at_ += 4
            edit = _u32(self.data, body + 8)
        return where, document


def _ppt_lines(texts: Iterator[str]) -> list[str]:
    """The lines of a slide. ``*`` is the place of a slide number or a date."""
    return [line.strip() for text in texts if text.strip() != "*"
            for line in re.split("[\r\n\x0b]", text) if line.strip()]


def _ppt_text(ole: Any, deadline: at._Deadline) -> Extracted:
    user = _stream(ole, "Current User")
    if _u32(user, 12) == _PPT_ENCRYPTED:
        raise AttachmentRefused(_password(".ppt"))
    deck = _Deck(_stream(ole, "PowerPoint Document"), deadline)
    where, document = deck.persist(_u32(user, 16))
    slides: list[tuple[int, int, list[str]]] = []
    notes_at: list[int] = []
    for inst, kind, body, end in deck.children(*deck.record(where[document], _DOCUMENT)):
        if kind != _SLIDE_LIST or inst not in (0, 2):
            continue
        for _inst, part, start, stop in deck.children(body, end):
            if part == _SLIDE_PERSIST and inst == 0:
                slides.append((_u32(deck.data, start), _u32(deck.data, start + 12), []))
            elif part == _SLIDE_PERSIST:
                notes_at.append(_u32(deck.data, start))
            elif inst == 0 and slides:
                text = deck.text(part, start, stop)
                if text is not None:
                    slides[-1][2].append(text)
    if not slides:
        raise AttachmentRefused(_damaged(".ppt"))
    lines: list[str] = []
    chars = read = 0
    notes = _ppt_notes(deck, where, notes_at)
    stopped = False
    for number, (ref, slide_id, outline) in enumerate(slides, start=1):
        if (number > at.MAX_PPTX_SLIDES or len(lines) > at.MAX_PPTX_PARAGRAPHS
                or chars > at.MAX_EXTRACT_CHARS):
            stopped = True
            break
        body, end = deck.record(where[ref], _SLIDE)
        new = [f"## Slide {number}", *_ppt_lines(deck.texts(body, end, outline))]
        if notes.get(slide_id):
            new += ["### Notes", *notes[slide_id]]
        lines += new
        chars += sum(len(line) + 1 for line in new)
        read += 1
    if len(lines) == read:  # a deck of pictures: no head counts as a word
        lines = []
    return Extracted(text="\n".join(lines)[:at.MAX_EXTRACT_CHARS], kind="ppt", unit="slide",
                     read=read, total=len(slides), stopped=stopped)


def _ppt_notes(deck: _Deck, where: dict[int, int], refs: list[int]) -> dict[int, list[str]]:
    """The speaker notes, by the id of their slide."""
    notes: dict[int, list[str]] = {}
    for ref in refs[:at.MAX_PPTX_SLIDES]:
        body, end = deck.record(where[ref], _NOTES)
        slide = next((_u32(deck.data, start) for _i, kind, start, _e
                      in deck.children(body, end) if kind == _NOTES_ATOM), None)
        if slide is not None:
            notes[slide] = _ppt_lines(deck.texts(body, end, []))
    return notes


# ── .msg (MS-MSG) ────────────────────────────────────────────────────────────

#: The numbers of the properties that the reader shows.
_SUBJECT, _BODY, _HTML, _RTF = "0037", "1000", "1013", "1009"
_FROM_NAME, _FROM_MAIL, _FROM_SMTP, _TO, _CC = "0C1A", "0C1F", "5D01", "0E04", "0E03"
_FILE_NAMES = ("3707", "3704", "3001")
#: The numbers of the code pages and the times in the stream of fixed values.
#: The first code page is of the text, and the second is of the HTML.
_TEXT_PAGE, _HTML_PAGE = 0x3FFD0003, 0x3FDE0003
_TIMES = (0x00390040, 0x0E060040)
#: The charset that a page of HTML names.
_CHARSET = re.compile(rb"charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE)
#: The names of the code pages of Windows that Python calls something else.
_PAGE_NAMES = {65001: "utf-8", 20127: "ascii", 20866: "koi8-r", 21866: "koi8-u",
               51932: "euc-jp", 51949: "euc-kr", 54936: "gb18030", 50220: "iso-2022-jp",
               **{28590 + n: f"iso8859-{n}" for n in range(1, 16)}}
_NO_PLAIN = (
    "(The text of this mail is in a form that I cannot read. Ask the member to open "
    "it in Outlook, to save it as .html, and to attach that file.)"
)


def _msg_fixed(ole: Any) -> dict[int, bytes]:
    """The values of fixed size of the mail, by their tag."""
    raw = _stream(ole, "__properties_version1.0")
    return {_u32(raw, i): raw[i + 8:i + 16] for i in range(32, len(raw) - 15, 16)}


def _page_codec(page: int) -> str:
    return attachment_mail._codec(_PAGE_NAMES.get(page, f"cp{page}"))


def _msg_text(ole: Any, deadline: at._Deadline) -> Extracted:
    fixed = _msg_fixed(ole)
    pages = {tag: _u32(fixed[tag], 0) for tag in (_TEXT_PAGE, _HTML_PAGE) if tag in fixed}
    codec = _page_codec(pages.get(_TEXT_PAGE) or pages.get(_HTML_PAGE) or 1252)

    def _prop(number: str, folder: str = "") -> str:
        for form, coding in (("001F", "utf-16-le"), ("001E", codec)):
            name = f"{folder}__substg1.0_{number}{form}"
            if ole.exists(name):
                return _stream(ole, name).decode(coding, "replace").rstrip("\x00")
        return ""

    reader = attachment_mail._Reader(deadline)
    sender = _prop(_FROM_NAME)
    mail = _prop(_FROM_SMTP) or _prop(_FROM_MAIL)
    if "@" in mail and mail != sender and not mail.startswith("/"):
        sender = f"{sender} <{mail}>"
    when = next((_msg_time(fixed[tag]) for tag in _TIMES if tag in fixed), "")
    for title, value in (("From", sender), ("To", _prop(_TO)), ("Cc", _prop(_CC)),
                         ("Date", when), ("Subject", _prop(_SUBJECT))):
        line = " ".join(value.split())[:attachment_mail._SHOWN_HEADER]
        if line:
            reader.add(f"{title}: {line}")
    names: list[str] = []
    for kid in ole.root.kids:
        if kid.name.startswith("__attach_version1.0_"):
            name = next((n for p in _FILE_NAMES if (n := _prop(p, f"{kid.name}/"))), "")
            names.append(" ".join(name.split())[:attachment_mail._SHOWN_NAME] or "a file")
    if names:
        more = len(names) - attachment_mail.MAX_MAIL_FILES
        names = names[:attachment_mail.MAX_MAIL_FILES] + ([f"and {more} more"] if more > 0 else [])
        reader.add("Files in this mail: " + "; ".join(names))
    reader.add("")
    body = "\n".join(ln.rstrip() for ln in _prop(_BODY).splitlines()).strip()
    if not body and (html := _prop(_HTML) or _msg_html(ole, pages.get(_HTML_PAGE), codec)):
        lines, reader.stopped = at.html_to_lines(html[:at.MAX_HTML_CHARS], deadline)
        body = "\n".join(lines)
    if not body:
        compressed = ole.exists(f"__substg1.0_{_RTF}0102")
        body = _NO_PLAIN if compressed else attachment_mail._EMPTY_BODY
    reader.add(body)
    return Extracted(text="\n".join(reader.out)[:at.MAX_EXTRACT_CHARS].strip(), kind="msg",
                     unit="mail", read=1, total=1, stopped=reader.stopped)


def _msg_html(ole: Any, page: int | None, codec: str) -> str:
    """The HTML bytes of the mail. They follow the code page of the HTML, then
    the charset that they name, then the *codec* of the text."""
    name = f"__substg1.0_{_HTML}0102"
    raw = _stream(ole, name) if ole.exists(name) else b""
    named = _CHARSET.search(raw[:4096])
    if page:
        codec = _page_codec(page)
    elif named:
        codec = attachment_mail._codec(named.group(1).decode("ascii", "replace"))
    return raw.decode(codec, "replace")


def _msg_time(raw: bytes) -> str:
    """A time of Windows, in tenths of a microsecond since 1601, as UTC."""
    try:
        when = datetime.datetime(1601, 1, 1) + datetime.timedelta(
            microseconds=int.from_bytes(raw[:8], "little") // 10)
    except OverflowError:
        return ""
    return f"{when:%Y-%m-%d %H:%M} UTC"
