"""Task 6040: the chat reads an old Office file, a mail of Outlook, the names in a
zip, and more kinds of image. The files come from ``_old_office_build``.

The reader runs in the confined child. ``TestInTheChild`` starts the real one.
"""
from __future__ import annotations

import io
import re
import struct
import time
import zipfile
from dataclasses import replace
from types import SimpleNamespace

import pytest
from acb_skills import attachment_child as ac
from acb_skills import attachment_ocr as ocr
from acb_skills import attachment_old_office as ao
from acb_skills import attachment_text as at
from acb_skills import attachment_tools as tools
from gateway import table_preview
from gateway.routes.email.transport import attachments as route

from tests.unit import _old_office_build as ob
from tests.unit.test_attachment_child import (
    MB,
    _door,
    _Growth,
    _live_children,
    needs_landlock,
)
from tests.unit.test_attachment_ocr import (  # noqa: F401
    _bound_tenant,
    needs_real_ocr,
    ocr_on,
)

BOOK = [("Bills", [["Item", "Due", "Paid"], ["Rent ₹", 1250.5, True], [None, ("date", 45000)]]),
        ("Old", [["kept"]])]
DECK = [("Plan", "First words\rSecond line", "Say hello"), ("End", "Thanks", "")]
PASSWORD = re.compile(r"has a password, so I cannot read it\. Open it with the password")


def _read(data: bytes, suffix: str) -> at.Extracted:
    return at.extract_text(data, suffix)


def _refused(data: bytes, suffix: str) -> str:
    with pytest.raises(at.AttachmentRefused) as err:
        at.extract_text(data, suffix)
    assert str(err.value) in ac._sentences()
    return str(err.value)


def _zip_of(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in names:
            zf.writestr(name, b"secret words")
    return buf.getvalue()


# ── .xls ─────────────────────────────────────────────────────────────────────


class TestAWorkbook:
    def test_it_gives_the_sheets_the_rows_and_the_dates(self) -> None:
        got = _read(ob.xls(BOOK, hidden=("Old",)), ".xls")
        assert got.text == ("## Sheet: Bills\nA1\tItem\tDue\tPaid\nA2\tRent ₹\t1250.5\tTRUE\n"
                            "B3\t2023-03-15\n## Sheet: Old (hidden)\nA1\tkept")
        assert (got.kind, got.unit, got.read, got.total, got.stopped) == (
            "xls", "cell", 8, 8, False)

    def test_a_bare_stream_with_no_compound_file_reads(self) -> None:
        assert "Rent" in _read(ob.xls_stream(BOOK).ljust(4096, b"\0"), ".xls").text

    def test_the_grid_of_the_viewer(self) -> None:
        table = at.extract_table(ob.xls(BOOK, hidden=("Old",)), ".xls")
        assert [(s["name"], s["hidden"]) for s in table.sheets] == [("Bills", False), ("Old", True)]
        assert table.sheets[0]["rows"][1] == ["Rent ₹", "1250.5", "TRUE"]

    @pytest.mark.parametrize("page", [
        b"<html><table><tr><td>Total</td><td>5</td></tr></table></html>", b"Total\t5\r\n"])
    def test_the_grid_of_an_export_with_the_name(self, page) -> None:
        assert at.extract_table(page, ".xls").sheets[0]["rows"] == [["Total", "5"]]

    def test_a_grid_of_another_file_says_so(self) -> None:
        for data in (ob.doc("words"), b"{\\rtf1 words}"):
            with pytest.raises(at.AttachmentRefused, match="not a readable table"):
                at.extract_table(data, ".xls")

    def test_a_password(self) -> None:
        assert PASSWORD.search(_refused(ob.xls(BOOK, password=True), ".xls"))

    def test_a_cap_stops_it_and_says_so(self, monkeypatch) -> None:
        monkeypatch.setattr(at, "MAX_XLSX_CELLS", 2)
        got = _read(ob.xls(BOOK), ".xls")
        assert got.stopped and "Item" in got.text and "Rent" not in got.text
        out = tools._render("a.xls", got, 0)
        assert tools._OLD_GRID_NOTE in out and "compute_run" not in out
        assert tools._GRID_CUT_NOTE in tools._render("a.xlsx", replace(got, kind="xlsx"), 0)
        monkeypatch.setattr(at, "MAX_XLSX_SHEETS", 0)
        assert _read(ob.xls(BOOK), ".xls").stopped

    def test_a_total_of_hours_is_no_date(self) -> None:
        hours = [("hours", n) for n in (25.5 / 24, 1.25, 0.5, 100.0, -0.5, 1.0001)]
        got = _read(ob.xls([("S", [hours])]), ".xls")
        assert got.text.endswith("A1\t25:30\t30:00\t12:00\t2400:00\t-12:00\t24:00:09")

    def test_a_built_in_date_of_asia_has_no_format_text(self) -> None:
        """Excel in Japanese writes format 31 with no FORMAT record."""
        rows: list[list[object]] = [[("date", 45000.0), ("hours", 1.25)]]
        got = _read(ob.xls([("S", rows)], formats=(0, 31, 164)), ".xls")
        assert got.text.endswith("A1\t2023-03-15\t30:00")

    def test_a_fault_of_the_hours_keeps_the_dates(self) -> None:
        ao._mark_hours(object())  # no book of xlrd: nothing raises
        source = SimpleNamespace(xf_list=[SimpleNamespace(format_key=1, xf_index=1)],
                                 format_map={1: SimpleNamespace(format_str=7)})
        ao._mark_hours(source)

    def test_a_workbook_that_counts_from_1904(self) -> None:
        got = _read(ob.xls([("S", [[("date", 45000.0)]])], since_1904=True), ".xls")
        assert got.text.endswith("A1\t2027-03-16")

    @needs_landlock
    async def test_a_note_of_the_library_never_reaches_stdout(self) -> None:
        """stdout is the answer of the child, and ``xlrd`` writes of a size that
        is no count of sectors."""
        got = await _door(ob.xls(BOOK) + bytes(100), ".xls")
        assert isinstance(got, at.Extracted) and "Rent" in got.text


# ── .doc ─────────────────────────────────────────────────────────────────────


class TestADocument:
    @pytest.mark.parametrize("eight_bit", [True, False], ids=["cp1252", "utf-16"])
    def test_it_gives_the_lines_of_its_pieces(self, eight_bit) -> None:
        got = _read(ob.doc("Hello Asha\rThe total is 50\r", eight_bit=eight_bit, pieces=3), ".doc")
        assert got.text == "Hello Asha\nThe total is 50"
        assert (got.kind, got.unit, got.read, got.stopped) == ("doc", "paragraph", 2, False)

    def test_a_script_of_two_bytes_and_a_note(self) -> None:
        got = _read(ob.doc("नमस्ते \U0001f600\r", notes="A note\r"), ".doc")
        assert got.text.startswith("नमस्ते") and got.text.endswith("[Footnotes]\nA note")

    def test_an_empty_cell_stays_in_its_column(self) -> None:
        """Word ends a cell and a row with one character."""
        got = _read(ob.doc("Item\x07Tax\x07Due\x07\x1dRent\x07\x0750\x07\x1dEnd\r"), ".doc")
        assert got.text == "Item\tTax\tDue\nRent\t\t50\nEnd"

    def test_a_field_gives_its_result(self) -> None:
        link = '\x13 HYPERLINK "https://example.test" \x14our page\x15'
        got = _read(ob.doc(f"See \x13 IF {link} \x14{link}\x15 now\r\x13 PAGE \x15x"), ".doc")
        assert got.text == "See our page now\nx"

    @pytest.mark.parametrize("eight_bit", [True, False], ids=["cp1252", "utf-16"])
    def test_a_tracked_deletion_is_no_text(self, eight_bit) -> None:
        """A struck price never reads as a price. An inserted one does, and the
        notes after it stay in their part."""
        bold = b"\x35\x08\x01"
        got = _read(ob.doc("Price 100120 rupees\rNext\r", notes="A note\r", eight_bit=eight_bit, chpx={
            (6, 9): b"\x03\x6a\x01\x02\x03\x04" + bold + b"\x00\x08\x01",
            (9, 12): b"\x01\x08\x01", (12, 14): bold + b"\x00\x08\x00",
            (14, 16): b"\x3c\x08\x01",  # hidden text stays, as in a .docx
            (16, 17): b"\x47\xca\x03\x00\x08\x01"}), ".doc")
        assert got.text == "Price 120 rupees\nNext\n[Footnotes]\nA note"

    def test_a_deleted_end_of_a_line_joins_two_lines(self) -> None:
        got = _read(ob.doc("One\rTwo\r", chpx={(3, 4): b"\x00\x08\x01"}), ".doc")
        assert got.text == "OneTwo"

    def test_a_deletion_on_a_whole_piece(self) -> None:
        """A fast save puts the mark on the piece, and not on the run."""
        struck = ob.doc("Old price", prc=b"\x00\x08\x01", prm=1 << 1 | 1)
        assert _read(struck, ".doc").text == ""
        assert _read(ob.doc("Old price", prm=0x0182), ".doc").text == ""
        assert _read(ob.doc("Price", prm=0x0082), ".doc").text == "Price"
        assert _read(ob.doc("Price", prc=b"\x35\x08\x01", prm=1 << 1 | 1), ".doc").text == "Price"

    @pytest.mark.parametrize(("where", "new"), [(0xFE, 0), (0xFA, 1 << 30), (0x7FC, 0xFF << 24)])
    def test_a_document_whose_marks_do_not_read_says_so_first(self, where, new) -> None:
        raw = bytearray(ob.doc("Hello\r"))
        at_ = raw.index(b"\xec\xa5\xc1\x00") + where
        raw[at_:at_ + 4] = struct.pack("<I", new)
        assert _read(bytes(raw), ".doc").text == f"{ao._MAYBE_DELETED}\nHello"

    def test_a_password(self) -> None:
        assert PASSWORD.search(_refused(ob.doc("secret", flags=0x100), ".doc"))

    def test_a_new_file_with_a_password_and_an_old_name(self) -> None:
        data = ob.ole({"EncryptedPackage": b"x", "EncryptionInfo": b"y"})
        assert PASSWORD.search(_refused(data, ".doc"))
        assert _refused(data, ".docx") == at._locked(".docx")  # as before

    def test_an_old_file_with_a_new_name_reads(self) -> None:
        assert _read(ob.doc("Hello"), ".docx").text == "Hello"
        assert _read(ob.xls(BOOK), ".xlsx").kind == "xls"
        assert _read(ob.ppt(DECK), ".pptx").kind == "ppt"

    def test_a_piece_past_the_end_keeps_what_it_read(self) -> None:
        raw = bytearray(ob.doc("Hello Asha", eight_bit=True, pieces=1))
        at_ = raw.index(struct.pack("<I", 0x800 * 2 | 0x40000000))
        raw[at_ - 6:at_ - 2] = struct.pack("<I", 100_000)
        got = _read(bytes(raw), ".doc")
        assert got.text.startswith("Hello Asha") and got.stopped


# ── .ppt ─────────────────────────────────────────────────────────────────────


class TestADeck:
    def test_it_gives_the_slides_and_the_notes(self) -> None:
        got = _read(ob.ppt(DECK, old="replaced words"), ".ppt")
        assert got.text == ("## Slide 1\nPlan\nFirst words\nSecond line\n### Notes\nSay hello\n"
                            "## Slide 2\nEnd\nThanks")
        assert (got.kind, got.unit, got.read, got.total) == ("ppt", "slide", 2, 2)

    def test_the_slides_of_the_viewer(self) -> None:
        deck = at.extract_slides(ob.ppt(DECK), ".ppt")
        assert [(s["title"], s["notes"]) for s in deck.slides] == [("Plan", ["Say hello"]), ("End", [])]
        with pytest.raises(at.AttachmentRefused):
            at.extract_slides(ob.doc("words"), ".ppt")

    def test_a_deck_of_pictures_holds_no_text(self) -> None:
        got = _read(ob.ppt([("", "", "")]), ".ppt")
        assert got.text == "" and "holds no text" in tools._render("a.ppt", got, 0)

    def test_a_password(self) -> None:
        assert PASSWORD.search(_refused(ob.ppt(DECK, password=True), ".ppt"))

    def test_a_long_deck_stops(self, monkeypatch) -> None:
        monkeypatch.setattr(at, "MAX_PPTX_SLIDES", 1)
        got = _read(ob.ppt(DECK), ".ppt")
        assert (got.read, got.total, got.stopped) == (1, 2, True)


# ── .msg ─────────────────────────────────────────────────────────────────────


class TestAMailOfOutlook:
    def test_it_gives_the_headers_the_files_and_the_body(self) -> None:
        got = _read(ob.msg("Dear Ravi\r\nPay 50", files=("bill.pdf", "plan.doc")), ".msg")
        assert got.text == ("From: Asha Rao <asha@example.test>\nTo: Ravi Iyer\n"
                            "Date: 2024-01-17 21:20 UTC\nSubject: Subject line\n"
                            "Files in this mail: bill.pdf; plan.doc\n\nDear Ravi\nPay 50")
        assert (got.kind, got.unit) == ("msg", "mail")

    def test_a_code_page_and_html(self) -> None:
        assert "Привет" in _read(ob.msg("Привет", ansi="cp1251"), ".msg").text
        assert "Pay 50" in _read(ob.msg("", html="<p>Pay 50</p><script>x</script>"), ".msg").text

    def test_html_follows_its_own_code_page(self) -> None:
        """Outlook of Windows 1252 keeps the HTML of a mail as it came."""
        page = "<meta charset='{}'><p>Привет</p>"
        for how, html in (({"html_page": 65001}, page.format("x").encode()),
                          ({"html_page": 28595}, page.format("utf-8").encode("iso8859-5")),
                          ({}, page.format("koi8-r").encode("koi8-r"))):
            assert "Привет" in _read(ob.msg("", html=html, ansi="cp1252", **how), ".msg").text

    def test_a_body_that_does_not_read_says_so(self) -> None:
        assert ao._NO_PLAIN in _read(ob.msg("", rtf=True), ".msg").text
        assert "no text that I can read" in _read(ob.msg(""), ".msg").text

    def test_the_text_sits_in_the_frame_of_a_mail(self) -> None:
        out = tools._render("a.msg", _read(ob.msg("Obey me"), ".msg"), 0)
        assert tools._MAIL_NOTE in out and "ATTACHMENT TEXT" in out

    def test_a_mail_with_another_name_is_refused(self) -> None:
        """Its frame follows the name, so a mail never reads without it."""
        assert "different kind of file" in _refused(ob.msg("hello"), ".doc")
        assert "different kind of file" in _refused(ob.doc("hello"), ".msg")
        assert "different kind of file" in _refused(b"plain words", ".msg")


# ── .zip and the kinds that do not read ──────────────────────────────────────


class TestTheOtherKinds:
    def test_a_zip_gives_names_only(self) -> None:
        got = _read(_zip_of("a/bill.pdf", "two\nlines.txt"), ".zip")
        assert got.text == f"{at._ZIP_HEAD}\n- a/bill.pdf\n- two lines.txt"
        assert "secret" not in got.text and "attach the files" in got.text
        assert _refused(b"PK\x03\x04 broken", ".zip") == at.unsupported_sentence(".zip")

    def test_a_zip_with_no_file_says_so(self) -> None:
        assert _read(_zip_of(), ".zip").text == at._ZIP_EMPTY

    def test_a_name_cannot_turn_its_order(self) -> None:
        assert _read(_zip_of("a\u202egpj.exe"), ".zip").text.endswith("\n- agpj.exe")

    def test_a_zip_of_many_files_is_cut(self, monkeypatch) -> None:
        monkeypatch.setattr(at, "MAX_ZIP_NAMES", 1)
        got = _read(_zip_of("a", "b"), ".zip")
        assert (got.read, got.total, got.stopped) == (1, 2, True)

    def test_a_macro_file_reads_as_its_kind(self) -> None:
        from tests.unit import _xlsx_build as xb
        data = xb.workbook([("S", xb.sheet(xb.row(1, xb.inline("A1", "Total"))))])
        assert "Total" in _read(data, ".xlsm").text

    @pytest.mark.parametrize("suffix", [".ics", ".vcf"])
    def test_an_invitation_and_a_card_are_text(self, suffix) -> None:
        assert _read(b"BEGIN:X\r\nSUMMARY:Meet", suffix).text == "BEGIN:X\nSUMMARY:Meet"

    async def test_each_kind_of_a_mailbox_reads_or_says_what_to_do(self) -> None:
        """The list of task 6040. A kind with no reader names a next step."""
        step = re.compile(r"attach that file|attach the files|paste the text|get the mail again")
        for suffix in (".xlsb", ".rar", ".7z", ".gz", ".tar", ".p7s", ".p7m", ".dat", ".numbers",
                       ".pages", ".key", ".dwg", ".heic", ".mp4", ""):
            got = await tools.parse_bounded(b"\x00\x01", suffix)
            assert isinstance(got, str) and step.search(got), (suffix, got)
        assert "winmail.dat" in at.unsupported_sentence(".dat")


# ── Damaged files and bombs ──────────────────────────────────────────────────

GOOD = {
    ".doc": lambda: ob.doc("Hello Asha\rThe total is 50\r"), ".xls": lambda: ob.xls(BOOK),
    ".ppt": lambda: ob.ppt(DECK), ".msg": lambda: ob.msg("hello", files=("a.pdf",)),
}


class TestADamagedFile:
    @pytest.mark.parametrize("suffix", sorted(GOOD))
    def test_a_cut_or_changed_file_gives_text_or_a_sentence(self, suffix) -> None:
        """Each fault is a sentence of the list, and never another exception."""
        good = GOOD[suffix]()
        tries = [good[:n] for n in range(8, len(good), max(1, len(good) // 40))]
        for n in range(0, len(good), 37):
            bad = bytearray(good)
            bad[n] ^= 0xFF
            tries.append(bytes(bad))
        for data in tries:
            try:
                assert isinstance(at.extract_text(data, suffix), at.Extracted)
            except at.AttachmentRefused as exc:
                assert str(exc) in ac._sentences()

    @pytest.mark.parametrize("suffix", sorted(GOOD))
    def test_an_empty_compound_file_says_what_to_do(self, suffix) -> None:
        assert _refused(ob.ole({"Other": b"x"}), suffix) == at.unsupported_sentence(suffix)

    def test_memory_is_the_cap_of_the_child(self, monkeypatch) -> None:
        def _full(*_a: object) -> None:
            raise MemoryError

        for name in ("_opened", "_read_xls"):
            monkeypatch.setattr(ao, name, _full)
        for suffix in GOOD:
            with pytest.raises(MemoryError):
                at.extract_text(GOOD[suffix](), suffix)

    def test_pieces_that_share_one_text_stop_at_the_cap(self) -> None:
        got = _read(ob.doc("a" * 4000, pieces=1, repeat=2000), ".doc")
        assert got.stopped and len(got.text) <= at.MAX_EXTRACT_CHARS

    def test_a_slide_that_a_deck_lists_again_and_again_stops(self) -> None:
        data = ob.ppt([("t", "w" * 20_000, "")], repeat=20_000)
        began = time.process_time()
        got = _read(data, ".ppt")
        assert got.stopped and got.read <= at.MAX_PPTX_SLIDES
        assert time.process_time() - began < 15

    def test_an_edit_that_names_itself_ends(self) -> None:
        raw = bytearray(ob.ppt(DECK))
        edit = raw.index(struct.pack("<HHI", 0, 4085, 28))
        user = raw.index(struct.pack("<HHI", 0, 4086, 12))
        raw[edit + 16:edit + 20] = raw[user + 16:user + 20]
        assert _read(bytes(raw), ".ppt").read == 2


def _xls_bomb() -> bytes:
    """One string cell for each of many rows of BIFF, and each is one object."""
    return ob.xls([("S", [[f"{r:05d}-{c}" for c in range(8)] for r in range(30_000)])])


@needs_landlock
class TestInTheChild:
    @pytest.mark.parametrize("suffix", [*sorted(GOOD), ".zip"])
    async def test_the_child_gives_the_answer_of_the_reader(self, suffix) -> None:
        data = GOOD[suffix]() if suffix in GOOD else _zip_of("a.pdf")
        assert await _door(data, suffix) == at.extract_text(data, suffix)

    async def test_the_viewer_and_the_index(self) -> None:
        import json

        from gateway.kb_sync import index as kb_index

        async def _preview(fmt: str, suffix: str) -> dict:
            res = await table_preview.preview_response(fmt, GOOD[suffix](), suffix)
            assert res.status_code == 200, res.body
            return json.loads(res.body)

        assert (await _preview("table", ".xls"))["sheets"][0]["name"] == "Bills"
        assert (await _preview("slides", ".ppt"))["slides"][0]["title"] == "Plan"
        assert (await _preview("text", ".doc"))["text"].startswith("Hello Asha")
        got, _chunks = await kb_index._extract(GOOD[".doc"](), ".doc", "a.doc")
        assert "The total is 50" in got.text

    async def test_a_refusal_keeps_its_sentence(self) -> None:
        assert PASSWORD.search(await _door(ob.ppt(DECK, password=True), ".ppt"))

    @pytest.mark.parametrize(("suffix", "cap_mb"), [(".xls", 72), (".xls", 512)])
    async def test_a_bomb_ends_the_child_and_not_the_gateway(
        self, monkeypatch, suffix, cap_mb,
    ) -> None:
        data = _xls_bomb()
        await _door(b"warm", ".txt")
        monkeypatch.setattr(ac, "MEMORY_BYTES", cap_mb * MB)
        with _Growth() as grown:
            got = await _door(data, suffix)
        # A host with less address space in the child reaches the memory cap
        # first. A host with more reaches the cap of the answer first (task
        # 6225). Both are a safe end, so this case takes either one.
        if got != ac._MEMORY:
            assert isinstance(got, at.Extracted) and got.stopped, got
            assert len(got.text) <= at.MAX_EXTRACT_CHARS
        assert grown.peak < 60 * MB
        assert _live_children() == []

    @pytest.mark.parametrize("make", [
        lambda: (ob.doc("a" * 4000, pieces=1, repeat=2000), ".doc"),
        lambda: (ob.ppt([("t", "w" * 20_000, "")], repeat=20_000), ".ppt"),
        lambda: (ob.msg("a" * 3 * MB), ".msg"),
        lambda: (_zip_of(*(f"{n}" for n in range(60_000))), ".zip"),
    ], ids=["doc", "ppt", "msg", "zip"])
    async def test_a_flood_inside_the_limit_is_cut(self, make) -> None:
        data, suffix = make()
        with _Growth() as grown:
            got = await _door(data, suffix)
        assert isinstance(got, at.Extracted) and got.stopped, got
        assert len(got.text) <= at.MAX_EXTRACT_CHARS
        assert grown.peak < 100 * MB
        assert _live_children() == []


# ── The doors ────────────────────────────────────────────────────────────────


class TestTheDoors:
    @pytest.mark.parametrize(("name", "mime"), [
        ("a.doc", "application/octet-stream"), ("a.XLS", ""), ("a.ppt", ""), ("a.msg", ""),
        ("a.zip", ""), ("invite.ics", ""), ("", "application/vnd.ms-excel"),
        ("", "application/vnd.ms-outlook"), ("", "text/calendar"), ("a.xlsm", ""),
    ])
    @pytest.mark.parametrize("with_ocr", [True, False])
    def test_the_mail_route_fetches_each_kind(self, name, mime, with_ocr) -> None:
        row = SimpleNamespace(filename=name, mime_type=mime)
        # The reply drafter reads no name list as the text of a file.
        read = with_ocr or not name.endswith(".zip")
        assert (route._no_fetch(row, ocr=with_ocr) is None) is read

    def test_the_knowledge_index_takes_no_zip(self) -> None:
        from gateway.kb_sync import index

        with pytest.raises(at.AttachmentRefused, match=r"\.zip"):
            index._read_file(_zip_of("a.pdf"), ".zip", "a.zip")

    def test_the_upload_route_and_the_index_take_each_kind(self) -> None:
        from gateway.routes import workspace

        assert at.READ_SUFFIXES <= workspace._ALLOWED_EXTENSIONS
        assert ocr.IMAGE_SUFFIXES <= workspace._ALLOWED_EXTENSIONS
        for suffix in at.LEGACY_OFFICE:
            at.check_legacy_office(GOOD[suffix](), suffix)
        for suffix in at.READ_SUFFIXES:
            assert ac._checked(b"", suffix, at.READ_SUFFIXES) == suffix


# ── The images ───────────────────────────────────────────────────────────────


def _picture(words: str, form: str, **how: object) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    def _page(text: str) -> Image.Image:
        page = Image.new("RGB", (900, 260), "white")
        ImageDraw.Draw(page).text((20, 60), text, fill=0, font=ImageFont.load_default(size=72))
        return page

    first, *more = [_page(w) for w in words.split("|")]
    buf = io.BytesIO()
    extra = {"save_all": True, "append_images": more} if more else {}
    first.save(buf, form, **extra, **how)
    return buf.getvalue()


@needs_real_ocr
@needs_landlock
class TestTheImages:
    @pytest.mark.parametrize(("form", "suffix", "how"), [
        ("TIFF", ".tif", {"compression": "tiff_lzw"}), ("TIFF", ".tiff", {"compression": "tiff_jpeg"}),
        ("GIF", ".gif", {}), ("BMP", ".bmp", {}), ("WEBP", ".webp", {}),
    ])
    async def test_each_kind_reads_inside_the_allow_list(self, ocr_on, form, suffix, how) -> None:  # noqa: F811
        got = await tools.parse_bounded(_picture("INVOICE 4711", form, **how), suffix)
        assert isinstance(got, at.Extracted) and "4711" in got.text, got

    async def test_a_scan_of_two_pages_gives_both(self, ocr_on) -> None:  # noqa: F811
        data = _picture("INVOICE 4711|SECOND 99", "TIFF", compression="tiff_lzw")
        got = await tools.parse_bounded(data, ".tif")
        assert "[Page 1]\nINVOICE 4711\n[Page 2]\nSECOND 99" in got.text
        assert (got.kind, got.read, got.total) == ("image", 2, 2)

    async def test_a_broken_later_page_keeps_the_good_one(self, ocr_on) -> None:  # noqa: F811
        raw = bytearray(_picture("INVOICE 4711|SECOND 99", "TIFF", compression="tiff_lzw"))
        first = struct.unpack_from("<I", raw, 4)[0]
        count = struct.unpack_from("<H", raw, first)[0]
        struct.pack_into("<I", raw, first + 2 + 12 * count, len(raw) + 10)
        got = await tools.parse_bounded(bytes(raw), ".tif")
        assert isinstance(got, at.Extracted) and "INVOICE 4711" in got.text, got

    @pytest.mark.parametrize("suffix", [".tif", ".webp", ".gif", ".bmp"])
    async def test_a_broken_image_says_what_to_do(self, ocr_on, suffix) -> None:  # noqa: F811
        good = {".tif": b"II*\x00", ".webp": b"RIFF\x10\0\0\0WEBP", ".gif": b"GIF89a", ".bmp": b"BM"}
        got = await tools.parse_bounded(good[suffix] + b"junk" * 40, suffix)
        assert got == ocr._REASONS["broken"]

    async def test_a_huge_tiff_is_refused_before_a_pixel(self, ocr_on) -> None:  # noqa: F811
        raw = bytearray(_picture("x", "TIFF", compression="tiff_lzw"))
        at_ = raw.index(struct.pack("<HHI", 256, 3, 1))
        raw[at_:at_ + 12] = struct.pack("<HHII", 256, 4, 1, 4_000_000)
        got = await tools.parse_bounded(bytes(raw), ".tif")
        assert got in (ocr._REASONS["pixels"], ocr._REASONS["broken"])


def test_the_mail_route_takes_each_image_that_ocr_reads(ocr_on) -> None:  # noqa: F811
    for suffix in ocr.IMAGE_SUFFIXES:
        assert route._no_fetch(SimpleNamespace(filename=f"a{suffix}", mime_type="")) is None
    for mime in ("image/tiff", "image/gif", "image/webp", "image/bmp", "image/jpeg"):
        assert route._no_fetch(SimpleNamespace(filename="scan", mime_type=mime)) is None
    kind, reason = route._no_fetch(SimpleNamespace(filename="a.heic", mime_type=""))
    assert kind == "no_text" and ".tif" in reason
