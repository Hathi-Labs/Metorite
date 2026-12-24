"""FILES-1a (task 6748): the type and the name of a file of a group.

Spec: ``project-docs/specs/team_chats.md`` §7.15.3 item 6. Code:
``gateway/team_channels/files.py``. No database.
``test_team_chats_files_r8.py`` holds the door, the removes and the sweep.
"""

from __future__ import annotations

import io
import itertools
import json
import re
import zipfile
from pathlib import Path

import pytest

pytest.importorskip("gateway.team_channels", reason="gateway not installed")

from gateway.routes.team_chats import wa_door
from gateway.team_channels import files

_ROOT = Path(__file__).resolve().parents[2]
_CONTRACT = _ROOT / "apps" / "services" / "wa_group_trial" / "contract" / "v2"


def _zip(name: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(name, "x" * 500)
    return out.getvalue()


_OOXML = "application/vnd.openxmlformats-officedocument."
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 20


@pytest.mark.parametrize(("data", "name", "expected"), [
    (b"\xff\xd8\xff\xe0 photo", None, ("image", "image/jpeg")),
    (b"\x89PNG\r\n\x1a\n rest", "a.pdf", ("image", "image/png")),
    (b"RIFF\0\0\0\0WEBPVP8 ", None, ("image", "image/webp")),
    (b"\0\0\0\x18ftypheic\0\0", None, ("image", "image/heic")),
    (b"%PDF-1.7 rest", "photo.jpg", ("document", "application/pdf")),
    (_zip("word/document.xml"), "x", ("document", _OOXML + "wordprocessingml.document")),
    (_zip("xl/workbook.xml"), "x", ("document", _OOXML + "spreadsheetml.sheet")),
    (_zip("ppt/presentation.xml"), "x", ("document", _OOXML + "presentationml.presentation")),
    (_zip("photos/a.jpg"), "a.docx", ("document", "application/zip")),
    (_OLE, "old.XLS", ("document", "application/vnd.ms-excel")),
    (_OLE, "old.exe", ("document", files.OCTETS)),
    (b"\0\0\0\x18ftypmp42\0\0", None, ("video", "video/mp4")),
    (b"\0\0\0\x18ftyp3gp4\0\0", None, ("video", "video/3gpp")),
    (b"\0\0\0\x18ftypM4A \0\0", None, ("audio", "audio/mp4")),
    (b"OggS rest", None, ("audio", "audio/ogg")),
    (b"ID3\x03 rest", None, ("audio", "audio/mpeg")),
    (b"RIFF\0\0\0\0WAVEfmt ", None, ("audio", "audio/wav")),
    (b"a,b\n1,2\n", "Prices.CSV", ("document", "text/csv")),
    (b"hello", "note.txt", ("document", "text/plain")),
    (b"he\0llo", "note.txt", ("document", files.OCTETS)),
    (b"\xff\xfe\x00", "note.txt", ("document", files.OCTETS)),
    (b"unknown", None, ("document", files.OCTETS)),
], ids=itertools.count())
def test_the_type_comes_from_the_bytes(data, name, expected) -> None:
    assert files.type_of(data, name) == expected


@pytest.mark.parametrize(("data", "name"), [
    (b"<!DOCTYPE html><script>alert(1)</script>", "a.html"),
    (b"<svg xmlns='http://www.w3.org/2000/svg' onload='x()'/>", "a.svg"),
    (b"<?xml version='1.0'?><svg/>", "a.xml"),
    (b"alert(1)", "a.js"),
])
def test_a_type_that_a_browser_runs_only_downloads(data, name) -> None:
    assert files.type_of(data, name) == ("document", files.OCTETS)


def test_the_name_is_a_label_and_no_path() -> None:
    assert files.clean_name("../../etc/pass\nwd\x00") == ".._.._etc_passwd"
    assert files.clean_name("a\u202egpj.exe") == "agpj.exe"
    assert files.clean_name(" \n") is None and files.clean_name(None) is None
    assert len(files.clean_name("a" * 999)) == files.MAX_NAME


def test_one_file_of_the_full_size_fits_each_limit() -> None:
    """The schema, the table and the body cap hold one number, or a file gets a
    422, a CHECK fault or a 413 that nobody asks about again."""
    schema = json.loads((_CONTRACT / "file.schema.json").read_text(encoding="utf-8"))
    chars = -(-files.MAX_BYTES // 3) * 4
    assert schema["properties"]["data"]["maxLength"] == chars
    sql = next(p.read_text(encoding="utf-8") for p in (_ROOT / "infra" / "postgres").glob("*.sql")
               if "CREATE TABLE IF NOT EXISTS team_channel_files " in p.read_text(encoding="utf-8"))
    assert re.search(r"size_bytes BETWEEN 1 AND (\d+)", sql)[1] == str(files.MAX_BYTES)
    # The envelope holds the body in base64 again.
    assert (chars + 2000) * 4 // 3 + 200 < wa_door.MAX_VOICE
