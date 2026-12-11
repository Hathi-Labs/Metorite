"""Small old Office files, made in code (task 6040). Each holds only the records
that the reader needs, with made-up words. The real ones come from no customer.
"""
from __future__ import annotations

import struct
from itertools import pairwise

_END, _FREE, _FAT_SECTOR = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD


def ole(streams: dict[str, bytes]) -> bytes:
    """A compound file. A name with ``/`` lies in a storage. Each stream is
    padded to 4096 bytes, so none is in the mini stream."""
    names: list[str] = []
    for name in streams:
        folder = name.rpartition("/")[0]
        if folder and folder not in names:
            names.append(folder)
        names.append(name)
    entries = 1 + len(names)
    dir_sectors = -(-entries // 4)
    bodies = {n: d.ljust(4096, b"\0") for n, d in streams.items()}
    sizes = {n: -(-len(d) // 512) for n, d in bodies.items()}
    used = dir_sectors + sum(sizes.values())
    fat_sectors = 1
    while fat_sectors * 128 < used + fat_sectors:
        fat_sectors += 1
    fat = [_FAT_SECTOR] * fat_sectors

    def chain(count: int) -> int:
        start = len(fat)
        fat.extend([*range(start + 1, start + count), _END])
        return start

    dir_at = chain(dir_sectors)
    starts = {n: chain(c) for n, c in sizes.items()}
    fat += [_FREE] * (fat_sectors * 128 - len(fat))

    number = {name: i for i, name in enumerate(names, start=1)}

    def kids(folder: str) -> list[str]:
        return [n for n in names if n.rpartition("/")[0] == folder]

    def entry(name: str, kind: int, child: int, right: int, start: int, size: int) -> bytes:
        raw = (name + "\0").encode("utf-16-le")
        return (raw.ljust(64, b"\0") + struct.pack("<HBBIII", len(raw), kind, 1, _FREE, right, child)
                + bytes(36) + struct.pack("<IQ", start, size))

    def first(folder: str) -> int:
        inside = kids(folder)
        return number[inside[0]] if inside else _FREE

    table = entry("Root Entry", 5, first(""), _FREE, _END, 0)
    for name in names:
        folder, _, base = name.rpartition("/")
        inside = kids(folder)
        at = inside.index(name) + 1
        right = number[inside[at]] if at < len(inside) else _FREE
        if name in bodies:
            table += entry(base, 2, _FREE, right, starts[name], len(bodies[name]))
        else:
            table += entry(base, 1, first(name), right, 0, 0)
    table += entry("", 0, _FREE, _FREE, 0, 0) * (dir_sectors * 4 - entries)
    head = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(16)
            + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6)
            + struct.pack("<IIIIIIIII", 0, fat_sectors, dir_at, 0, 4096, _END, 0, _END, 0)
            + struct.pack("<109I", *range(fat_sectors), *[_FREE] * (109 - fat_sectors)))
    out = head + struct.pack(f"<{len(fat)}I", *fat) + table
    for data in bodies.values():
        out += data.ljust(-(-len(data) // 512) * 512, b"\0")
    return out


# ── .doc ─────────────────────────────────────────────────────────────────────


def doc(text: str, *, eight_bit: bool = False, notes: str = "", flags: int = 0,
        pieces: int = 2, repeat: int = 1, chpx: dict[tuple[int, int], bytes] | None = None,
        prc: bytes = b"", prm: int = 0) -> bytes:
    """A Word 97 file of *text*, with the characters of Word in it. The end of a
    table row is ``0x1D`` here. *repeat* lists each piece that many times.
    *chpx* is the character properties of some spans. *prc* is a list of them
    that a piece can name, and *prm* is the property of each piece."""
    whole = text + notes
    cells = whole.replace("\x1d", "\x07")
    body = cells.encode("cp1252" if eight_bit else "utf-16-le")
    step, at = (1 if eight_bit else 2), 0x800
    marks = [at + step * i for i, ch in enumerate(whole) if ch == "\x1d"]
    page = bytearray(512)
    edges = sorted({at, *marks, *(m + step for m in marks), at + len(body)})
    runs = len(edges) - 1
    struct.pack_into(f"<{runs + 1}I", page, 0, *edges)
    page[480:486] = b"\x03\x00\x00\x17\x24\x01"
    for i, edge in enumerate(edges[:-1]):
        page[4 * (runs + 1) + 13 * i] = 240 if edge in marks else 0
    page[511] = runs
    cut = len(cells) // pieces
    spans = [(i * cut, (i + 1) * cut if i < pieces - 1 else len(cells))
             for i in range(pieces)] * repeat
    cps, where, total = [0], b"", 0
    for start, stop in spans:
        total += stop - start
        cps.append(total)
        fc = (at + start) * 2 | 0x40000000 if eight_bit else at + 2 * start
        where += struct.pack("<HIH", 0, fc, prm)
    plc = struct.pack(f"<{len(cps)}I", *cps) + where
    clx = b"\x01\x02\x00ab" + b"\x01" + struct.pack("<H", len(prc)) + prc + b"\x02" + struct.pack("<I", len(plc)) + plc
    plc_pages = struct.pack("<III", at, at + len(body), 2)
    chars = bytearray(512)
    spans_of = {(at + step * a, at + step * b): p for (a, b), p in (chpx or {}).items()}
    edges = sorted({at, at + len(body), *(e for span in spans_of for e in span)})
    struct.pack_into(f"<{len(edges)}I", chars, 0, *edges)
    chars[511] = len(edges) - 1
    for i, span in enumerate(pairwise(edges)):
        if grpprl := spans_of.get(span):
            spot = 480 - 32 * i
            chars[4 * len(edges) + i] = spot // 2
            chars[spot:spot + 1 + len(grpprl)] = bytes([len(grpprl)]) + grpprl
    chpx_pages = struct.pack("<III", at, at + len(body), 3)
    word = bytearray(0x800)
    struct.pack_into("<II", word, 0xFA, len(plc_pages) + len(clx), len(chpx_pages))
    word[0x600:0x800] = chars
    struct.pack_into("<HH", word, 0, 0xA5EC, 0xC1)
    struct.pack_into("<H", word, 0x0A, 0x0200 | flags)
    struct.pack_into("<II", word, 0x4C, len(text) * repeat, len(notes))
    struct.pack_into("<II", word, 0x102, 0, len(plc_pages))
    struct.pack_into("<II", word, 0x1A2, len(plc_pages), len(clx))
    word[0x400:0x600] = page
    return ole({"WordDocument": bytes(word) + body, "1Table": plc_pages + clx + chpx_pages})


# ── .xls ─────────────────────────────────────────────────────────────────────


def _biff(kind: int, data: bytes = b"") -> bytes:
    return struct.pack("<HH", kind, len(data)) + data


def xls_stream(sheets: list[tuple[str, list[list[object]]]], *, hidden: tuple[str, ...] = (),
               password: bool = False, since_1904: bool = False,
               formats: tuple[int, ...] = (0, 14, 164)) -> bytes:
    """The BIFF8 bytes of a workbook. A ``("date", n)`` cell is a date, and an
    ``("hours", n)`` cell has the format ``[h]:mm``."""
    def bof(kind: int) -> bytes:
        return _biff(0x809, struct.pack("<HHHHII", 0x600, kind, 0, 1996, 0, 6))

    form = "[h]:mm"
    xf = _biff(0x41E, struct.pack("<HHB", 164, len(form), 0) + form.encode())
    xf += b"".join(_biff(0xE0, struct.pack("<HHH", 0, fmt, 0) + bytes(14)) for fmt in formats)
    xf += _biff(0x22, struct.pack("<H", since_1904))
    bodies = []
    for _name, rows in sheets:
        body = bytearray(bof(0x10))
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                if isinstance(value, str):
                    body += _biff(0x204, struct.pack("<HHHHB", r, c, 0, len(value), 1)
                                  + value.encode("utf-16-le"))
                elif isinstance(value, bool):
                    body += _biff(0x205, struct.pack("<HHHBB", r, c, 0, value, 0))
                elif isinstance(value, tuple):
                    body += _biff(0x203, struct.pack("<HHHd", r, c, 1 + (value[0] == "hours"), value[1]))
                elif value is not None:
                    body += _biff(0x203, struct.pack("<HHHd", r, c, 0, float(value)))  # type: ignore[arg-type]
        bodies.append(bytes(body) + _biff(0x0A))
    start = bof(5) + (_biff(0x2F, bytes(6)) if password else b"") + xf
    size = len(start) + sum(12 + 2 * len(n) for n, _ in sheets) + 4
    globals_ = start
    for (name, _), body in zip(sheets, bodies, strict=True):
        globals_ += _biff(0x85, struct.pack("<IBBBB", size, name in hidden, 0, len(name), 1)
                          + name.encode("utf-16-le"))
        size += len(body)
    return globals_ + _biff(0x0A) + b"".join(bodies)


def xls(sheets: list[tuple[str, list[list[object]]]], **how: object) -> bytes:
    return ole({"Workbook": xls_stream(sheets, **how)})  # type: ignore[arg-type]


# ── .ppt ─────────────────────────────────────────────────────────────────────


def _rec(kind: int, data: bytes, *, inst: int = 0, box: bool = False) -> bytes:
    return struct.pack("<HHI", inst << 4 | (0xF if box else 0), kind, len(data)) + data


def _chars(text: str) -> bytes:
    return _rec(4000, text.encode("utf-16-le"))


def ppt(slides: list[tuple[str, str, str]], *, password: bool = False,
        old: str = "", repeat: int = 1) -> bytes:
    """A deck of ``(title, words, notes)``. The title is in the outline, as
    PowerPoint keeps it. *old* is the words of a slide that a save replaced."""
    body = b""
    where: dict[int, int] = {}

    def keep(number: int, record: bytes) -> None:
        nonlocal body
        where[number] = len(body)
        body += record

    last = 0
    if old:  # an older save, which put the first slide elsewhere
        keep(2, _rec(1006, _rec(0xF00D, _chars(old), box=True), box=True))
        persist_at = len(body)
        body += _rec(6002, struct.pack("<II", 2 | 1 << 20, where[2]))
        last = len(body)
        body += _rec(4085, struct.pack("<IIIIIII", 0, 0, 0, persist_at, 1, 3, 0))
    outline = notes_list = b""
    number = 2
    for i, (title, words, notes) in enumerate(slides):
        slide_id = 256 + i
        box = _rec(0xF00D, _rec(3998, struct.pack("<I", 0)), box=True)
        box += _rec(0xF00D, _rec(4008, words.encode("latin-1")), box=True)
        keep(number, _rec(1006, _rec(1036, box, box=True), box=True))
        outline += (_rec(1011, struct.pack("<IIIII", number, 0, 1, slide_id, 0)) + _chars(title)) * repeat
        number += 1
        if notes:
            keep(number, _rec(1008, _rec(1009, struct.pack("<II", slide_id, 0))
                              + _rec(0xF00D, _chars("*") + _chars(notes), box=True), box=True))
            notes_list += _rec(1011, struct.pack("<IIIII", number, 0, 0, slide_id, 0))
            number += 1
    master = _rec(4080, _rec(1011, bytes(20)) + _chars("Click to edit"), inst=1, box=True)
    lists = master + _rec(4080, outline, box=True) + _rec(4080, notes_list, inst=2, box=True)
    keep(1, _rec(1000, lists, box=True))
    persist_at = len(body)
    body += _rec(6002, struct.pack("<I", 1 | len(where) << 20)
                 + b"".join(struct.pack("<I", where[n]) for n in sorted(where)))
    edit_at = len(body)
    body += _rec(4085, struct.pack("<IIIIIII", 0, 0, last, persist_at, 1, number, 0))
    token = 0xF3D1C4DF if password else 0xE391C05F
    user = _rec(4086, struct.pack("<III", 20, token, edit_at))
    return ole({"PowerPoint Document": body, "Current User": user})


# ── .msg ─────────────────────────────────────────────────────────────────────


def msg(body: str, *, subject: str = "Subject line", files: tuple[str, ...] = (),
        html: str | bytes = "", rtf: bool = False, ansi: str = "",
        html_page: int = 0) -> bytes:
    """A mail of Outlook. *ansi* is a code page, and then no text is Unicode."""
    when = (133_500_000_000_000_000).to_bytes(8, "little")
    fixed = bytes(32) + struct.pack("<II", 0x00390040, 6) + when
    if ansi:
        fixed += struct.pack("<II", 0x3FFD0003, 6) + struct.pack("<Q", int(ansi.removeprefix("cp")))
    if html_page:
        fixed += struct.pack("<IIQ", 0x3FDE0003, 6, html_page)
    form, coding = ("001E", ansi) if ansi else ("001F", "utf-16-le")
    texts = {"0037": subject, "0C1A": "Asha Rao", "5D01": "asha@example.test",
             "0E04": "Ravi Iyer", "1000": body}
    streams = {"__properties_version1.0": fixed}
    streams |= {f"__substg1.0_{n}{form}": t.encode(coding) for n, t in texts.items() if t}
    if html:
        streams["__substg1.0_10130102"] = html if isinstance(html, bytes) else html.encode(
            ansi or "cp1252")
    if rtf:
        streams["__substg1.0_10090102"] = b"compressed"
    for i, name in enumerate(files):
        streams[f"__attach_version1.0_#{i:08X}/__substg1.0_3707{form}"] = name.encode(coding)
    return ole(streams)
