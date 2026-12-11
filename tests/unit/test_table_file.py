"""``gateway.table_file``: the one reader of a CSV or an Excel file (CRX 6a).

A file is outside data. Each test here is a file that a real person can pick, or
one that an attacker makes.
"""

from __future__ import annotations

import io
import zipfile
from datetime import datetime

import pytest
from gateway import table_file as tf


def _xlsx(*rows: list, sheets: tuple[str, ...] = ("Leads",)) -> bytes:
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for title in sheets:
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.mark.parametrize("raw", [
    b"Name,City\r\nAsha,Pune\r\n",
    b"\xef\xbb\xbfName,City\nAsha,Pune\n",
    b"Name;City\nAsha;Pune\n",
    b"Name\tCity\nAsha\tPune\n",
    "Name,City\nAsha,Pune\n".encode("utf-16"),
    b"\n\nName,City\n\n,\nAsha,Pune\n\n",
])
def test_the_shapes_of_one_csv_file_read_the_same(raw: bytes) -> None:
    t = tf.read_table(raw)
    assert list(t.headers) == ["Name", "City"]
    assert len(t.numbers) == len(t.rows)
    assert [list(r) for r in t.rows] == [["Asha", "Pune"]]


def test_a_row_keeps_its_number_of_the_spreadsheet() -> None:
    assert tf.read_table(b"Name\nA\n\n,\nB\n").numbers == (2, 5)
    assert tf.read_table(_xlsx(["Name"], ["A"], [None], ["B"])).numbers == (2, 4)


def test_windows_text_and_quotes() -> None:
    t = tf.read_table('Name,Note\r\nJosé,"a, ""b""\nc"\r\n'.encode("cp1252"))
    assert list(t.rows[0]) == ["José", 'a, "b"\nc']


def test_two_headings_with_one_name_and_none_at_all() -> None:
    t = tf.read_table(b"Phone,Phone,\n1,2,3\n")
    assert len(set(t.headers)) == 3 and all(t.headers)


@pytest.mark.parametrize("raw", [b"", b"\n\n", b"Name,City\n"])
def test_a_file_with_no_rows_is_refused(raw: bytes) -> None:
    with pytest.raises(tf.TableFileError):
        tf.read_table(raw)


@pytest.mark.parametrize(("columns", "ok"), [(tf.MAX_COLUMNS, True), (tf.MAX_COLUMNS + 1, False)])
def test_the_cap_of_the_columns(columns: int, ok: bool) -> None:
    line = ",".join(f"h{i}" for i in range(columns))
    raw = f"{line}\n{line}\n".encode()
    if ok:
        assert len(tf.read_table(raw).headers) == columns
    else:
        with pytest.raises(tf.TableFileError, match="columns"):
            tf.read_table(raw)


def test_the_cap_of_the_rows() -> None:
    raw = ("n\n" + "1\n" * (tf.MAX_ROWS + 1)).encode()
    with pytest.raises(tf.TableFileError, match="10,000"):
        tf.read_table(raw)


def test_excel_gives_dates_numbers_and_the_sheet() -> None:
    raw = _xlsx(["Name", "Day", "Sum"], ["Asha", datetime(2026, 12, 11), 12.5],
                sheets=("One", "Two"))
    t = tf.read_table(raw, sheet="Two")
    assert t.sheet == "Two" and list(t.sheets) == ["One", "Two"]
    assert t.rows[0][0] == "Asha" and str(t.rows[0][1]).startswith("2026-12-11")
    assert t.rows[0][2] == 12.5
    # A sheet that is not there reads the first one, and the answer names it.
    assert tf.read_table(raw, sheet="Three").sheet == "One"


def test_a_formula_with_no_result_is_said() -> None:
    t = tf.read_table(_xlsx(["Name", "Sum"], ["Asha", "=1+1"]))
    assert t.rows[0][1] == tf.NO_RESULT


def _zip(name: str, body: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, body)
    return out.getvalue()


def test_a_zip_bomb_is_refused_before_it_opens(monkeypatch) -> None:
    # A small limit, so a reader with no limit fails here and does not hang.
    assert tf.MAX_UNPACKED <= 64 * 1024 * 1024
    monkeypatch.setattr(tf, "MAX_UNPACKED", 100_000)
    raw = _zip("xl/worksheets/sheet1.xml", b" " * 100_001)
    assert len(raw) < 1000

    def never(*_a, **_k):
        raise AssertionError("the bomb was opened")

    monkeypatch.setattr("openpyxl.load_workbook", never)
    with pytest.raises(tf.TableFileError, match="too large when it is opened"):
        tf.read_table(raw)


@pytest.mark.parametrize("raw", [
    b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600,
    _zip("word/document.xml", b"<x/>"),
    b"PK\x03\x04 not a zip",
    b"%PDF-1.7 \x00\x01\x02",
], ids=["xls", "docx", "no-zip", "pdf"])
def test_a_file_that_is_no_table_is_refused_in_plain_words(raw: bytes) -> None:
    with pytest.raises(tf.TableFileError) as caught:
        tf.read_table(raw)
    assert "Traceback" not in str(caught.value) and len(str(caught.value)) > 10


@pytest.mark.parametrize("bad", [
    b'<!DOCTYPE x [<!ENTITY a "aaaa">]>',
    # Far into the part, and over the edge of one read.
    b"<!--" + b"x" * 5000 + b"-->" + b'<!DOCTYPE x [<!ENTITY a "aaaa">]>',
    b"<!--" + b"x" * (64 * 1024 - 11) + b"-->" + b'<!DOCTYPE x [<!ENTITY a "aaaa">]>',
    "<!DOCTYPE x>".encode("utf-16"),
], ids=["first", "far", "edge", "utf-16"])
def test_a_doctype_is_refused(bad: bytes) -> None:
    good = _xlsx(["Name"], ["Asha"])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(good)) as a, zipfile.ZipFile(out, "w") as b:
        for item in a.namelist():
            body = a.read(item)
            if item.endswith("sheet1.xml"):
                body = bad + body
            b.writestr(item, body)
    with pytest.raises(tf.TableFileError, match="damaged"):
        tf.read_table(out.getvalue())
