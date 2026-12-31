"""The pure half of the catalog ingest (WS-STU PUB-2a-3, task 5600, ``app_store.md`` §6.2).

Code: ``packages/acb_common/acb_common/app_release.py``. The tag, the assets
and the strict JSON are ``test_app_release_format.py``. The tables and the
sync are ``test_app_release_ingest.py`` and ``test_app_release_ingest_r8.py``
(PUB-2a-4). The end of this file pins the pure checks that the sync calls.

1. The safe unzip: a path escape, a link, a special file, a nested archive,
   a duplicate name, encryption, another method, a header that disagrees,
   a zip bomb and text that is not UTF-8 are each refused, in memory.
2. The size and the SHA-256 of the zip (a bad hash writes no version).
3. The source: the publisher, the repository, the proof and ``app_root``.
4. The commit: each zip file is the file of the tree at ``commit`` (G6).
5. The folder: the paths of §5.1, the key shapes, the listing, the one join
   and the one validator, the draft store rules, the caps and the kit.
6. The version: it rises, it never changes, and deprecate before removal.
7. The golden release passes ``check_release`` from end to end.

Each test names the reason code it pins. Mutation: remove that check -> red.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import io
import json
import stat
import struct
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from acb_common import app_release as ar
from acb_common.app_release import PriorVersion, ReleaseRefused, ReleaseSource

_ROOT = Path(__file__).resolve().parents[2]
_GOLDEN = _ROOT / "tests" / "fixtures" / "app_release"
_TODAY = date(2026, 12, 8)
_SLUG, _VERSION = "hello-visits", "1.0.0"
_ZIP = f"{_SLUG}-{_VERSION}.zip"


def _refused(code: str, fn: Any, *args: Any, **kwargs: Any) -> ReleaseRefused:
    with pytest.raises(ReleaseRefused) as info:
        fn(*args, **kwargs)
    assert info.value.code == code, info.value.code
    return info.value


def _golden_files() -> dict[str, bytes]:
    base = _GOLDEN / "folder"
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()}


def _golden_source() -> dict[str, Any]:
    return json.loads((_GOLDEN / "source.json").read_text(encoding="utf-8"))


def _source(**changes: Any) -> ReleaseSource:
    return dataclasses.replace(ReleaseSource(**_golden_source()["source"]), **changes)


def _release(**changes: Any) -> ar.Release:
    release = ar.parse_release_json((_GOLDEN / "assets" / "release.json").read_bytes())
    return dataclasses.replace(release, **changes)


def _zip(entries: list[tuple[str | zipfile.ZipInfo, bytes]],
         method: int = zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, body in entries:
            info = name if isinstance(name, zipfile.ZipInfo) else zipfile.ZipInfo(name)
            if not isinstance(name, zipfile.ZipInfo):
                info.compress_type = method
                info.create_system = 3
                info.external_attr = 0o100644 << 16
            zf.writestr(info, body)
    return buf.getvalue()


def _mode(name: str, mode: int) -> zipfile.ZipInfo:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = mode << 16
    return info


def _patch_name(data: bytes, old: bytes, new: bytes, *, local: bool, central: bool) -> bytes:
    """Replace the name *old* with *new* (same length) in the local header,
    the central directory, or both."""
    assert len(old) == len(new)
    out = bytearray(data)
    lpos = data.index(b"PK\x03\x04")
    cpos = data.index(b"PK\x01\x02")
    if local:
        at = data.index(old, lpos)
        out[at:at + len(old)] = new
    if central:
        at = data.index(old, cpos)
        out[at:at + len(old)] = new
    return bytes(out)


def _patch_flags(data: bytes, bits: int) -> bytes:
    out = bytearray(data)
    for sig, at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        pos = data.index(sig)
        (flags,) = struct.unpack_from("<H", out, pos + at)
        struct.pack_into("<H", out, pos + at, flags | bits)
    return bytes(out)


def _patch_size(data: bytes, size: int, *, local: bool, central: bool) -> bytes:
    out = bytearray(data)
    if local:
        struct.pack_into("<I", out, data.index(b"PK\x03\x04") + 22, size)
    if central:
        struct.pack_into("<I", out, data.index(b"PK\x01\x02") + 24, size)
    return bytes(out)


_OK = b"export const a = 1;\n"


# ── 1. the safe unzip ──────────────────────────────────────────────────────


def test_a_plain_zip_reads_in_memory() -> None:
    assert ar.read_zip(_zip([("lib/a.ts", _OK), ("app.json", b"{}")])) == {
        "lib/a.ts": _OK, "app.json": b"{}"}
    assert ar.read_zip(_zip([("lib/a.ts", _OK)], zipfile.ZIP_STORED)) == {"lib/a.ts": _OK}


def test_zip_too_large() -> None:
    _refused("zip_too_large", ar.read_zip, b"PK\x03\x04" + b"\x00" * ar.MAX_ZIP_BYTES)


@pytest.mark.parametrize("data", [b"", b"not a zip", b"PK\x03\x04garbage",
                                  b"junk" + b"PK\x03\x04"])
def test_zip_invalid(data: bytes) -> None:
    _refused("zip_invalid", ar.read_zip, data)


def test_a_zip_with_bytes_before_it_is_invalid() -> None:
    _refused("zip_invalid", ar.read_zip, b"#!/bin/sh\n" + _zip([("lib/a.ts", _OK)]))


def test_zip_too_many_entries() -> None:
    entries = [(f"lib/f{i}.ts", b"x") for i in range(ar.MAX_ENTRIES + 1)]
    _refused("zip_too_many_entries", ar.read_zip, _zip(entries, zipfile.ZIP_STORED))
    assert len(ar.read_zip(_zip(entries[:ar.MAX_ENTRIES], zipfile.ZIP_STORED))) == ar.MAX_ENTRIES


@pytest.mark.parametrize("name", ["/abs.ts", "../x.ts", "lib/../x.ts", "lib\\x.ts", "C:/x.ts",
                                  "c:x.ts", "lib/./x.ts", "lib//x.ts", "lib/.hidden.ts",
                                  ".github/x.ts", "lib/a b.ts", "lib/\u00e9.ts",
                                  "a/" * 8 + "x.ts", "l" * 201, "lib/x\x01.ts"])
def test_zip_path_unsafe(name: str) -> None:
    _refused("zip_path_unsafe", ar.read_zip, _zip([(name, _OK)]))


def test_a_nul_in_a_zip_name_is_unsafe() -> None:
    data = _patch_name(_zip([("lib/a_b.ts", _OK)]), b"a_b", b"a\x00b", local=True, central=True)
    _refused("zip_path_unsafe", ar.read_zip, data)


def test_zip_link() -> None:
    _refused("zip_link", ar.read_zip, _zip([(_mode("lib/a.ts", stat.S_IFLNK | 0o777),
                                              b"/etc/passwd")]))


@pytest.mark.parametrize("mode", [stat.S_IFDIR | 0o755, stat.S_IFIFO | 0o644,
                                  stat.S_IFCHR | 0o644, stat.S_IFBLK | 0o644,
                                  stat.S_IFSOCK | 0o644])
def test_zip_special_file(mode: int) -> None:
    _refused("zip_special_file", ar.read_zip, _zip([(_mode("lib/a.ts", mode), b"")]))


def test_a_directory_entry_is_a_special_file() -> None:
    _refused("zip_special_file", ar.read_zip, _zip([("lib/", b""), ("lib/a.ts", _OK)]))
    dos = zipfile.ZipInfo("lib/a.ts")
    dos.external_attr = 0x10
    _refused("zip_special_file", ar.read_zip, _zip([(dos, b"")]))


@pytest.mark.parametrize(("name", "body"), [
    ("lib/a.ts", b"PK\x03\x04rest"), ("lib/a.ts", b"\x1f\x8b\x08\x00"),
    ("lib/a.ts", b"BZh91AY"), ("lib/a.ts", b" " * 257 + b"ustar"),
    ("lib/inner.zip", b"text"), ("lib/x.tar", b"text"),
])
def test_zip_nested_archive(name: str, body: bytes) -> None:
    _refused("zip_nested_archive", ar.read_zip, _zip([(name, body)]))


def test_a_real_inner_zip_is_a_nested_archive() -> None:
    inner = _zip([("lib/a.ts", _OK)])
    _refused("zip_nested_archive", ar.read_zip, _zip([("lib/a.ts", inner)]))


def test_zip_duplicate_name() -> None:
    with pytest.warns(UserWarning):
        data = _zip([("lib/a.ts", _OK), ("lib/a.ts", _OK)])
    _refused("zip_duplicate_name", ar.read_zip, data)
    _refused("zip_duplicate_name", ar.read_zip, _zip([("lib/a.ts", _OK), ("lib/A.ts", _OK)]))
    _refused("zip_duplicate_name", ar.read_zip, _zip([("Lib/a.ts", _OK), ("lib/a.ts", _OK)]))


def test_zip_encrypted() -> None:
    _refused("zip_encrypted", ar.read_zip, _patch_flags(_zip([("lib/a.ts", _OK)]), 0x1))
    _refused("zip_encrypted", ar.read_zip, _patch_flags(_zip([("lib/a.ts", _OK)]), 0x40))


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_zip_method(method: int) -> None:
    _refused("zip_method", ar.read_zip, _zip([("lib/a.ts", _OK)], method))


def test_zip_header_mismatch_on_the_name() -> None:
    """The central directory says ``lib/a.ts`` and the local header says
    ``lib/b.ts``. A reader that trusts one of them reads another file."""
    data = _patch_name(_zip([("lib/a.ts", _OK)]), b"lib/a.ts", b"lib/b.ts",
                       local=True, central=False)
    _refused("zip_header_mismatch", ar.read_zip, data)


def test_zip_header_mismatch_on_the_size() -> None:
    data = _patch_size(_zip([("lib/a.ts", _OK)]), 5, local=False, central=True)
    _refused("zip_header_mismatch", ar.read_zip, data)
    data = _patch_size(_zip([("lib/a.ts", _OK)]), 5, local=True, central=False)
    _refused("zip_header_mismatch", ar.read_zip, data)


def test_zip_header_mismatch_on_the_flags() -> None:
    data = bytearray(_zip([("lib/a.ts", _OK)]))
    pos = data.index(b"PK\x03\x04")
    (flags,) = struct.unpack_from("<H", data, pos + 6)
    struct.pack_into("<H", data, pos + 6, flags | 0x0800)
    _refused("zip_header_mismatch", ar.read_zip, bytes(data))


def test_a_header_that_says_the_file_is_larger_than_its_bytes_is_refused() -> None:
    data = _patch_size(_zip([("lib/a.ts", _OK)], zipfile.ZIP_STORED), len(_OK) + 10,
                       local=True, central=True)
    with pytest.raises(ReleaseRefused) as info:
        ar.read_zip(data)
    assert info.value.code in ("zip_header_mismatch", "zip_invalid", "zip_layout")


def test_zip_unpacked_too_large_stops_a_zip_bomb() -> None:
    """Twice the cap in spaces deflates to a few KiB. The read stops at the cap."""
    bomb = _zip([("lib/a.ts", b" " * (2 * ar.MAX_UNPACKED_BYTES))])
    assert len(bomb) < 16 * 1024
    _refused("zip_unpacked_too_large", ar.read_zip, bomb)


def test_zip_unpacked_too_large_counts_across_files() -> None:
    half = b" " * (ar.MAX_UNPACKED_BYTES // 2 + 1)
    _refused("zip_unpacked_too_large", ar.read_zip, _zip([("lib/a.ts", half), ("lib/b.ts", half)]))


def test_a_header_that_lies_small_cannot_unpack_more() -> None:
    """A header that says 10 bytes over a deflate stream of twice the cap: the read
    stops at 11 bytes, and refuses the header."""
    data = _zip([("lib/a.ts", b" " * (2 * ar.MAX_UNPACKED_BYTES))])
    data = _patch_size(data, 10, local=True, central=True)
    _refused("zip_header_mismatch", ar.read_zip, data)


# ── 1b. one reading for each tool (fix round 1, P2-1) ─────────────────────


def _end_record(data: bytes) -> int:
    return data.rindex(b"PK\x05\x06")


def test_bytes_after_the_end_record_are_a_layout_refusal() -> None:
    _refused("zip_layout", ar.read_zip, _zip([("lib/a.ts", _OK)]) + b"tail")


def test_a_zip_comment_is_a_layout_refusal() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(_mode("lib/a.ts", 0o100644), _OK)
        zf.comment = b"note"
    _refused("zip_layout", ar.read_zip, buf.getvalue())


def test_an_entry_comment_is_a_layout_refusal() -> None:
    info = _mode("lib/a.ts", 0o100644)
    info.comment = b"note"
    _refused("zip_layout", ar.read_zip, _zip([(info, _OK)]))


def test_a_gap_before_the_central_directory_is_a_layout_refusal() -> None:
    """Bytes between the last entry and the central directory, with the
    offset in the end record moved over them. Python reads the zip, and
    the gap can hold a second local header that another tool reads."""
    data = _zip([("lib/a.ts", _OK)])
    cd = data.index(b"PK\x01\x02")
    gap = b"PK\x03\x04" + b"\x00" * 26
    out = bytearray(data[:cd] + gap + data[cd:])
    end = _end_record(bytes(out))
    (offset,) = struct.unpack_from("<I", out, end + 16)
    struct.pack_into("<I", out, end + 16, offset + len(gap))
    assert zipfile.ZipFile(io.BytesIO(bytes(out))).read("lib/a.ts") == _OK
    _refused("zip_layout", ar.read_zip, bytes(out))


def test_a_gap_between_two_entries_is_a_layout_refusal() -> None:
    data = _zip([("lib/a.ts", _OK), ("lib/b.ts", _OK)])
    second = data.index(b"PK\x03\x04", 4)
    out = bytearray(data[:second] + b"\x00" * 8 + data[second:])
    # Move the local offset of the second entry and the central directory.
    cd = bytes(out).index(b"PK\x01\x02")
    cd2 = bytes(out).index(b"PK\x01\x02", cd + 4)
    (off,) = struct.unpack_from("<I", out, cd2 + 42)
    struct.pack_into("<I", out, cd2 + 42, off + 8)
    end = _end_record(bytes(out))
    (offset,) = struct.unpack_from("<I", out, end + 16)
    struct.pack_into("<I", out, end + 16, offset + 8)
    assert zipfile.ZipFile(io.BytesIO(bytes(out))).read("lib/b.ts") == _OK
    _refused("zip_layout", ar.read_zip, bytes(out))


def test_a_deflate_stream_that_ends_before_its_size_is_a_layout_refusal() -> None:
    """The stream ends early, and bytes follow it inside ``compress_size``.
    Python ignores them, and another tool can read them."""
    import zlib

    co = zlib.compressobj(9, zlib.DEFLATED, -15)
    payload = co.compress(_OK) + co.flush() + b"hidden"
    data = bytearray(_zip([("lib/a.ts", payload)], zipfile.ZIP_STORED))
    lpos, cpos = data.index(b"PK\x03\x04"), data.index(b"PK\x01\x02")
    for pos, method_at, crc_at, usize_at in ((lpos, 8, 14, 22), (cpos, 10, 16, 24)):
        struct.pack_into("<H", data, pos + method_at, zipfile.ZIP_DEFLATED)
        struct.pack_into("<I", data, pos + crc_at, zlib.crc32(_OK))
        struct.pack_into("<I", data, pos + usize_at, len(_OK))
    assert zipfile.ZipFile(io.BytesIO(bytes(data))).read("lib/a.ts") == _OK
    _refused("zip_layout", ar.read_zip, bytes(data))


def test_a_stored_entry_has_equal_sizes() -> None:
    data = _patch_size(_zip([("lib/a.ts", _OK)], zipfile.ZIP_STORED), len(_OK) - 1,
                       local=True, central=True)
    _refused("zip_header_mismatch", ar.read_zip, data)


@pytest.mark.parametrize("header_id", [0x7075, 0x6375])
def test_a_unicode_name_extra_field_is_ambiguous(header_id: int) -> None:
    """Info-ZIP tools read the path of a 0x7075 field over the header name."""
    info = _mode("lib/a.ts", 0o100644)
    name = b"lib/b.ts"
    info.extra = struct.pack("<HHB", header_id, 5 + len(name), 1) + struct.pack(
        "<I", zlib_crc(b"lib/a.ts")) + name
    _refused("zip_name_ambiguous", ar.read_zip, _zip([(info, _OK)]))


def zlib_crc(data: bytes) -> int:
    import zlib

    return zlib.crc32(data)


def test_a_name_that_the_reader_changed_is_ambiguous() -> None:
    """Python cuts a name at a NUL, and on Windows it turns ``\\`` into ``/``.
    The path check refuses both on Linux first, so this pins the helper."""
    info = zipfile.ZipInfo("lib/a.ts")
    info.orig_filename = "lib\\a.ts"
    _refused("zip_name_ambiguous", ar._check_names, info)
    ar._check_names(zipfile.ZipInfo("lib/a.ts"))


def test_an_extra_field_that_runs_past_its_end_is_a_layout_refusal() -> None:
    info = zipfile.ZipInfo("lib/a.ts")
    info.extra = struct.pack("<HH", 0x5455, 9) + b"\x00"
    _refused("zip_layout", ar._check_names, info)


class _Stream(io.RawIOBase):
    """A file with no seek. ``zipfile`` then writes a data descriptor."""

    def __init__(self) -> None:
        self.data = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, b: Any) -> int:
        self.data += b
        return len(b)


def _streamed(entries: list[tuple[str, bytes]]) -> bytes:
    out = _Stream()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, body in entries:
            zf.writestr(_mode(name, 0o100644), body)
    return bytes(out.data)


def test_a_zip_with_data_descriptors_reads() -> None:
    """A writer to a stream (``zip -``, Node ``archiver``) puts the CRC and
    the sizes after the data. The reader allows it."""
    data = _streamed([("lib/a.ts", _OK), ("app.json", b"{}")])
    assert all(i.flag_bits & 0x8 for i in zipfile.ZipFile(io.BytesIO(data)).infolist())
    assert ar.read_zip(data) == {"lib/a.ts": _OK, "app.json": b"{}"}


def test_a_data_descriptor_that_disagrees_is_refused() -> None:
    data = bytearray(_streamed([("lib/a.ts", _OK)]))
    desc = data.index(b"PK\x07\x08")
    data[desc + 4] ^= 1  # the CRC of the descriptor
    _refused("zip_header_mismatch", ar.read_zip, bytes(data))


# ── 1c. one parser of the central directory (fix round 2) ──────────────────


def _local(name: bytes, body: bytes) -> bytes:
    import zlib

    return struct.pack("<4sHHHHHIIIHH", b"PK\x03\x04", 20, 0, 0, 0, 0x21, zlib.crc32(body),
                       len(body), len(body), len(name), 0) + name + body


def _central(name: bytes, body: bytes, offset: int, extra: bytes = b"") -> bytes:
    import zlib

    return struct.pack("<4sHHHHHHIIIHHHHHII", b"PK\x01\x02", 0x314, 20, 0, 0, 0, 0x21,
                       zlib.crc32(body), len(body), len(body), len(name), len(extra), 0, 0, 0,
                       0o100644 << 16, offset) + name + extra


_VISIBLE = b"export const a = 1;\n"
_HIDDEN = b"export const a = 2;\n"


def _zip64_shadow() -> bytes:
    """The verifier's case. The classic central record A of ``lib/a.ts``
    points inside its own extra field, at a hidden local header. That extra
    field also holds a central record B (offset 0), a ZIP64 end record that
    names B, and a ZIP64 locator. The classic end record names A. Python
    ``zipfile`` follows the ZIP64 records and reads B, so it sees the
    visible bytes. A classic reader follows A and sees the hidden bytes."""
    name = b"lib/a.ts"
    out = _local(name, _VISIBLE)
    a_start = len(out)
    hidden_at = a_start + 46 + len(name)
    hidden_local = _local(name, _HIDDEN)
    b_at = hidden_at + len(hidden_local)
    record_b = _central(name, _VISIBLE, 0)
    z64_at = b_at + len(record_b)
    z64 = struct.pack("<4sQHHIIQQQQ", b"PK\x06\x06", 44, 45, 45, 0, 0, 1, 1, len(record_b), b_at)
    locator = struct.pack("<4sIQI", b"PK\x06\x07", 0, z64_at, 1)
    record_a = _central(name, _HIDDEN, hidden_at, hidden_local + record_b + z64 + locator)
    out += record_a
    return out + struct.pack("<4sHHHHIIH", b"PK\x05\x06", 0, 0, 1, 1, len(record_a), a_start, 0)


def test_a_zip64_shadow_directory_is_refused() -> None:
    data = _zip64_shadow()
    assert zipfile.ZipFile(io.BytesIO(data)).read("lib/a.ts") == _VISIBLE
    _refused("zip_zip64", ar.read_zip, data)


def test_a_zip64_end_record_with_no_locator_is_refused() -> None:
    data = _zip64_shadow().replace(b"PK\x06\x07", b"XX\x06\x07")
    _refused("zip_zip64", ar.read_zip, data)


def test_the_shadow_with_no_zip64_record_is_a_layout_refusal() -> None:
    """With no ZIP64 record, the one parser reads A. Its offset points into
    its own extra field, so the entries do not cover the zip."""
    data = _zip64_shadow().replace(b"PK\x06\x07", b"XX\x06\x07").replace(
        b"PK\x06\x06", b"XX\x06\x06")
    with pytest.raises(ReleaseRefused) as info:
        ar.read_zip(data)
    assert info.value.code in ("zip_layout", "zip_header_mismatch")


def test_read_zip_builds_no_zipfile_view(monkeypatch: Any) -> None:
    """The class, not the case: no second parser reads the central directory."""

    def refuse(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("read_zip opened zipfile.ZipFile")

    monkeypatch.setattr(ar.zipfile, "ZipFile", refuse)
    data = (_GOLDEN / "assets" / _ZIP).read_bytes()
    assert set(ar.read_zip(data)) == set(_golden_files())


@pytest.mark.parametrize("where", ["central", "local"])
def test_a_zip64_extra_field_is_refused(where: str) -> None:
    """P3-a: the 0x0001 extra field changes the sizes for a ZIP64 reader."""
    extra = struct.pack("<HHQ", 0x0001, 8, len(_OK))
    data = bytearray(_zip([("lib/a.ts", _OK)], zipfile.ZIP_STORED))
    if where == "central":
        info = _mode("lib/a.ts", 0o100644)
        info.extra = extra
        data = bytearray(_zip([(info, _OK)], zipfile.ZIP_STORED))
    else:
        # Grow the local header only, and move the central directory.
        lpos = data.index(b"PK\x03\x04")
        (name_len,) = struct.unpack_from("<H", data, lpos + 26)
        struct.pack_into("<H", data, lpos + 28, len(extra))
        at = lpos + 30 + name_len
        data[at:at] = extra
        end = _end_record(bytes(data))
        (offset,) = struct.unpack_from("<I", data, end + 16)
        struct.pack_into("<I", data, end + 16, offset + len(extra))
    _refused("zip_zip64", ar.read_zip, bytes(data))


@pytest.mark.parametrize("bit", [0x0010, 0x0020, 0x2000, 0x0100])
def test_zip_flag_unknown(bit: int) -> None:
    """P3-b: only 0x2, 0x4, 0x8 and 0x800 may be set."""
    _refused("zip_flag_unknown", ar.read_zip, _patch_flags(_zip([("lib/a.ts", _OK)]), bit))


def test_the_local_flags_equal_the_central_flags() -> None:
    data = bytearray(_zip([("lib/a.ts", _OK)]))
    pos = data.index(b"PK\x03\x04")
    (flags,) = struct.unpack_from("<H", data, pos + 6)
    struct.pack_into("<H", data, pos + 6, flags ^ 0x0002)
    _refused("zip_header_mismatch", ar.read_zip, bytes(data))


def test_the_golden_zip_covers_each_byte() -> None:
    data = (_GOLDEN / "assets" / _ZIP).read_bytes()
    assert set(ar.read_zip(data)) == set(_golden_files())


@pytest.mark.parametrize("body", [b"\xff\xfe\x00", b"a\x00b", b"\xc3\x28"])
def test_zip_not_text(body: bytes) -> None:
    _refused("zip_not_text", ar.read_zip, _zip([("lib/a.ts", body)]))


# ── 2. the size and the hash ───────────────────────────────────────────────


def test_the_golden_zip_matches_its_size_and_hash() -> None:
    ar.check_zip_bytes(_release(), (_GOLDEN / "assets" / _ZIP).read_bytes())


def test_size_mismatch() -> None:
    data = (_GOLDEN / "assets" / _ZIP).read_bytes()
    _refused("size_mismatch", ar.check_zip_bytes, _release(), data + b"\x00")


def test_sha256_mismatch() -> None:
    data = bytearray((_GOLDEN / "assets" / _ZIP).read_bytes())
    data[-1] ^= 1
    _refused("sha256_mismatch", ar.check_zip_bytes, _release(), bytes(data))


def test_check_zip_bytes_refuses_a_zip_past_the_cap() -> None:
    big = b"x" * (ar.MAX_ZIP_BYTES + 1)
    _refused("zip_too_large", ar.check_zip_bytes, _release(size=len(big)), big)


# ── 3. the source ──────────────────────────────────────────────────────────


def test_the_golden_release_fits_its_source() -> None:
    ar.check_source(_release(), "aroh", _source())


@pytest.mark.parametrize("changes", [
    {"tier": "partner"}, {"publisher": "Aroh"}, {"repository_id": 0},
    {"repository_id": True}, {"repository": "no-slash"}, {"app_root": "apps"},
    {"app_root": "apps/hello-visits"}, {"proof_type": "sigstore"},
    {"proof_type": "none"},  # a key with the proof none
    {"tier": "community", "publisher": "aroh"},
    {"tier": "community", "publisher": "metorite"},
    {"tier": "aroh", "publisher": "acme"},
    {"public_key": None}, {"public_key": "short"},
])
def test_source_invalid(changes: dict[str, Any]) -> None:
    _refused("source_invalid", ar.check_source_record, _source(**changes))


def test_a_source_that_declares_an_attestation_is_proof_unsupported() -> None:
    _refused("proof_unsupported", ar.check_source_record,
             _source(proof_type="github_attestation", public_key=None))


def test_publisher_mismatch() -> None:
    """A Community source cannot declare ``aroh`` in its release or listing."""
    community = _source(tier="community", publisher="acme")
    _refused("publisher_mismatch", ar.check_source, _release(), None, community)
    _refused("publisher_mismatch", ar.check_source, _release(publisher="acme"), "aroh",
             community)
    ar.check_source(_release(publisher="acme"), "acme", community)


def test_repository_mismatch() -> None:
    _refused("repository_mismatch", ar.check_source, _release(repository="Other/aroh-apps"),
             "aroh", _source())
    # GitHub names compare with no case.
    ar.check_source(_release(repository="hathi-labs/AROH-apps"), "aroh", _source())


def test_proof_mismatch() -> None:
    _refused("proof_mismatch", ar.check_source, _release(proof_type="none", key_id=None),
             "aroh", _source())
    _refused("proof_mismatch", ar.check_source, _release(key_id="0" * 16), "aroh", _source())
    other = base64.b64encode(hashlib.sha256(b"other").digest()).decode()
    _refused("proof_mismatch", ar.check_source, _release(), "aroh", _source(public_key=other))


def test_the_app_root_is_apps_slug_or_empty() -> None:
    assert ar.app_root(_source(), "hello-visits") == "apps/hello-visits"
    assert ar.app_root(_source(app_root=""), "hello-visits") == ""
    _refused("source_invalid", ar.app_root, _source(app_root="x"), "hello-visits")


# ── 4. the commit (G6) ─────────────────────────────────────────────────────


def test_the_golden_zip_is_the_tree_at_the_commit() -> None:
    tree = _golden_source()["tree"]
    shas = ar.check_commit_tree(_golden_files(), tree, "apps/hello-visits")
    assert shas["app.json"] == tree["apps/hello-visits/app.json"]


def test_commit_mismatch_on_changed_bytes() -> None:
    """A workflow that changes a file before it zips it cannot release it."""
    files = _golden_files()
    files["lib/format.ts"] += b"// changed\n"
    _refused("commit_mismatch", ar.check_commit_tree, files, _golden_source()["tree"],
             "apps/hello-visits")


def test_commit_mismatch_on_a_file_outside_the_tree() -> None:
    files = {**_golden_files(), "lib/extra.ts": _OK}
    _refused("commit_mismatch", ar.check_commit_tree, files, _golden_source()["tree"],
             "apps/hello-visits")


def test_commit_mismatch_on_the_wrong_root() -> None:
    _refused("commit_mismatch", ar.check_commit_tree, _golden_files(), _golden_source()["tree"],
             "")


def test_the_commit_check_goes_one_way() -> None:
    files = _golden_files()
    del files["AGENTS.md"]
    ar.check_commit_tree(files, _golden_source()["tree"], "apps/hello-visits")


# ── 5. the folder ──────────────────────────────────────────────────────────


def test_the_golden_folder_passes() -> None:
    folder = ar.check_folder(_release(), _golden_files(), _TODAY)
    assert folder.manifest["id"] == "hello-visits" and folder.kit_version == "1"
    assert set(folder.files) == {"AGENTS.md", "listing.json", "lib/format.ts", "screens/Board.tsx"}
    assert "object:visit" in folder.components


@pytest.mark.parametrize("path", ["README.md", "tests/data.json", "data/sub/x.json",
                                  "skill/notes.md", "pages/x.json", "screens/X.tsx",
                                  "modules/x/main.py", "docs/a.png"])
def test_path_not_allowed(path: str) -> None:
    files = {**_golden_files(), path: b"x"}
    _refused("path_not_allowed", ar.check_folder, _release(), files, _TODAY)


def test_screen_source_at_another_path_is_allowed() -> None:
    """G8: the draft store keeps ``lib/util.ts`` as screen source."""
    files = {**_golden_files(), "lib/util.ts": _OK, "pages/parts/Row.tsx": _OK}
    ar.check_folder(_release(), files, _TODAY)


def test_path_refused() -> None:
    """A path that §5.1 allows, and that a rule of the draft store refuses."""
    files = {**_golden_files(), "Lib/a.ts": _OK, "lib/b.ts": _OK}
    _refused("path_refused", ar.check_folder, _release(), files, _TODAY)
    files = {**_golden_files(), "logic/bad/notes.txt": b"x"}
    _refused("path_refused", ar.check_folder, _release(), files, _TODAY)


@pytest.mark.parametrize("text", ["const k = 'sk-" + "a" * 40 + "';\n",
                                  "-----BEGIN PRIVATE KEY-----\nMIIE\n"],
                         ids=["api-key", "private-key"])
def test_key_shape_in_a_file(text: str) -> None:
    files = {**_golden_files(), "lib/key.ts": text.encode()}
    _refused("key_shape", ar.check_folder, _release(), files, _TODAY)


def test_key_shape_in_a_path() -> None:
    files = {**_golden_files(), "lib/AKIAABCDEFGHIJKLMNOP.ts": _OK}
    _refused("key_shape", ar.check_folder, _release(), files, _TODAY)


def test_ordinary_code_with_a_token_word_is_not_a_key() -> None:
    files = {**_golden_files(), "lib/auth.ts": b"type T = { token: string; password: string };\n"}
    ar.check_folder(_release(), files, _TODAY)


def test_a_folder_json_file_with_a_duplicate_key_is_refused() -> None:
    """``json.loads`` keeps the last value. A reader would see one value and
    the join would take another."""
    files = _golden_files()
    files["app.json"] = files["app.json"].replace(b'"name": "Hello visits"',
                                                  b'"name": "Hello visits", "name": "Other"')
    _refused("json_duplicate_key", ar.check_folder, _release(), files, _TODAY)


def test_a_folder_json_file_with_nan_is_refused() -> None:
    files = _golden_files()
    files["data/visit.json"] = files["data/visit.json"].replace(b'"label": "Visit"',
                                                                b'"label": "Visit", "n": NaN')
    _refused("json_bad_number", ar.check_folder, _release(), files, _TODAY)


def test_json_bad_text_in_a_folder_json_file() -> None:
    """P2-3: ``data/*.json`` and ``app.json`` hold text that a later slice
    stores. A NUL or a lone half of a UTF-16 pair is refused there too."""
    files = _golden_files()
    files["data/visit.json"] = files["data/visit.json"].replace(b'"label": "Visit"',
                                                                b'"label": "Vis\\ud800it"')
    _refused("json_bad_text", ar.check_folder, _release(), files, _TODAY)
    files = _golden_files()
    files["app.json"] = files["app.json"].replace(b'"name": "Hello visits"',
                                                  b'"name": "Hello\\u0000visits"')
    _refused("json_bad_text", ar.check_folder, _release(), files, _TODAY)


def test_an_escaped_key_in_a_folder_json_file_is_a_key_shape() -> None:
    """P2-2: the raw text holds ``\\u0073k-``, and the decoded text holds a key."""
    files = _golden_files()
    files["data/visit.json"] = files["data/visit.json"].replace(
        b'"label": "Visit"', b'"label": "\\u0073k-' + b"a" * 40 + b'"')
    _refused("key_shape", ar.check_folder, _release(), files, _TODAY)


def test_an_escaped_key_in_listing_json_is_a_key_shape() -> None:
    files = _golden_files()
    files["listing.json"] = files["listing.json"].replace(
        b'"First release."', b'"\\u0073k-' + b"a" * 40 + b'"')
    _refused("key_shape", ar.check_folder, _release(), files, _TODAY)


def test_listing_missing() -> None:
    files = _golden_files()
    del files["listing.json"]
    _refused("listing_missing", ar.check_folder, _release(), files, _TODAY)


@pytest.mark.parametrize(("key", "value"), [
    ("version", "1.0.1"), ("kit", ("1", "2")), ("changelog", "Other."), ("licence", "Apache-2.0"),
    ("publisher", "acme"),
])
def test_listing_mismatch(key: str, value: Any) -> None:
    _refused("listing_mismatch", ar.check_folder, _release(**{key: value}), _golden_files(),
             _TODAY)


def _with_listing(**changes: Any) -> dict[str, bytes]:
    files = _golden_files()
    doc = json.loads(files["listing.json"])
    doc.update(changes)
    files["listing.json"] = json.dumps(doc).encode()
    return files


def test_listing_key_unknown() -> None:
    _refused("listing_key_unknown", ar.check_folder, _release(),
             _with_listing(locked=["object:nope"]), _TODAY)
    _refused("listing_key_unknown", ar.check_folder, _release(),
             _with_listing(deprecated=["view:gone"]), _TODAY)


def test_folder_invalid_from_the_validator() -> None:
    files = _golden_files()
    app = json.loads(files["app.json"])
    app["purpose"] = 5
    files["app.json"] = json.dumps(app).encode()
    refused = _refused("folder_invalid", ar.check_folder, _release(), files, _TODAY)
    assert refused.problems and refused.problems[0]["file"] == "app.json"


def test_folder_invalid_from_the_join() -> None:
    files = _golden_files()
    files["data/visit.json"] = b"{"
    _refused("json_syntax", ar.check_folder, _release(), files, _TODAY)
    files = _golden_files()
    del files["app.json"]
    _refused("folder_invalid", ar.check_folder, _release(), files, _TODAY)


def test_app_id_mismatch() -> None:
    files = _golden_files()
    app = json.loads(files["app.json"])
    app["id"] = "other-app"
    files["app.json"] = json.dumps(app).encode()
    _refused("app_id_mismatch", ar.check_folder, _release(), files, _TODAY)


def test_a_release_may_not_name_graphics() -> None:
    """STU-ART (task 6523). A release holds text files only, so a map of graphics is refused."""
    files = _golden_files()
    app = json.loads(files["app.json"])
    app["assets"] = {"logo_small": {"stamp": "a" * 64, "kind": "icon"}}
    files["app.json"] = json.dumps(app).encode()
    _refused("assets_unsupported", ar.check_folder, _release(), files, _TODAY)


def test_files_too_large() -> None:
    """The ``browser`` kind holds 5 MiB of source."""
    files = {**_golden_files(), "lib/big.ts": b"// " + b"x" * (5 * 1024 * 1024) + b"\n"}
    _refused("files_too_large", ar.check_folder, _release(), files, _TODAY)


def test_files_too_large_by_count() -> None:
    files = {**_golden_files(), **{f"lib/f{i}.ts": _OK for i in range(2001)}}
    _refused("files_too_large", ar.check_folder, _release(), files, _TODAY)


def test_manifest_too_large() -> None:
    files = _golden_files()
    app = json.loads(files["app.json"])
    files["app.json"] = json.dumps(app).encode()
    for i in range(60):
        obj = {"name": f"o{i}", "label": "L" * 100,
               "fields": [{"key": f"f{j}", "type": "text", "label": "Label " * 75}
                          for j in range(40)]}
        files[f"data/o{i}.json"] = json.dumps(obj).encode()
    _refused("manifest_too_large", ar.check_folder, _release(), files, _TODAY)


def test_kit_unsupported() -> None:
    release = _release(kit=("2", "3"))
    files = _with_listing(kit={"min": "2", "max": "3"})
    _refused("kit_unsupported", ar.check_folder, release, files, _TODAY)
    _refused("kit_unsupported", ar.check_kit, ("1", "1"), date(2026, 1, 1))
    assert ar.check_kit(("1", "9"), _TODAY) == "1"


def test_a_folder_file_that_is_not_utf8_is_refused() -> None:
    files = {**_golden_files(), "lib/x.ts": b"\xff"}
    _refused("zip_not_text", ar.check_folder, _release(), files, _TODAY)


def test_the_ingest_uses_the_one_join_and_the_one_validator(monkeypatch: Any) -> None:
    """§9: the ingest calls ``studio_folder.join_folder``, which runs
    ``validate_manifest`` with no catalog."""
    from acb_common import studio_folder

    seen: list[Any] = []
    real = studio_folder.validate_manifest

    def spy(doc: Any, **kwargs: Any) -> Any:
        seen.append(kwargs.get("catalog"))
        return real(doc, **kwargs)

    monkeypatch.setattr(studio_folder, "validate_manifest", spy)
    ar.check_folder(_release(), _golden_files(), _TODAY)
    assert seen == [None]
    assert ar.join_folder is studio_folder.join_folder


# ── 6. the version ─────────────────────────────────────────────────────────

_COMPONENTS = ("object:visit", "view:visits")


def _prior(version: str, sha: str = "a" * 64, components: tuple[str, ...] = _COMPONENTS,
           deprecated: tuple[str, ...] = ()) -> PriorVersion:
    return PriorVersion(version=version, sha256=sha, components=components, deprecated=deprecated)


def test_a_first_version_is_new() -> None:
    assert ar.check_version("1.0.0", "b" * 64, _COMPONENTS, []) is True


def test_an_already_staged_version_is_not_new_and_no_refusal() -> None:
    """G2: the same slug, version and SHA-256 write nothing."""
    assert ar.check_version("1.0.0", "a" * 64, _COMPONENTS, [_prior("1.0.0")]) is False


def test_version_changed() -> None:
    _refused("version_changed", ar.check_version, "1.0.0", "b" * 64, _COMPONENTS,
             [_prior("1.0.0")])


@pytest.mark.parametrize("version", ["0.9.9", "1.1.9"])
def test_version_not_higher(version: str) -> None:
    prior = [_prior("1.0.0", "c" * 64), _prior("1.2.0", "d" * 64)]
    _refused("version_not_higher", ar.check_version, version, "b" * 64, _COMPONENTS, prior)


def test_a_higher_version_rises_above_each_stored_version() -> None:
    prior = [_prior("1.2.0"), _prior("1.10.0", "c" * 64)]
    _refused("version_not_higher", ar.check_version, "1.9.0", "b" * 64, _COMPONENTS, prior)
    assert ar.check_version("1.10.1", "b" * 64, _COMPONENTS, prior) is True


def test_a_stored_version_with_a_huge_number_is_never_a_value_error() -> None:
    """P1-1: a stored version that is no version is not a refusal and no crash."""
    prior = [_prior("1." + "9" * 5000 + ".0")]
    assert ar.check_version("1.1.0", "b" * 64, _COMPONENTS, prior) is True
    _refused("version_not_higher", ar.check_version, "1.0." + "1" * 5000, "b" * 64,
             _COMPONENTS, [_prior("1.0.0")])


def test_component_removed() -> None:
    _refused("component_removed", ar.check_version, "1.1.0", "b" * 64, ("object:visit",),
             [_prior("1.0.0")])


def test_a_deprecated_component_may_leave() -> None:
    prior = [_prior("1.0.0", deprecated=("view:visits",))]
    assert ar.check_version("1.1.0", "b" * 64, ("object:visit",), prior) is True


def test_the_deprecate_rule_is_the_rule_of_the_bundles() -> None:
    from acb_common.studio_templates import bundles

    assert ar.undeclared_removals is bundles.undeclared_removals
    assert bundles.undeclared_removals(["a", "b", "c"], ["b"], ["a"]) == ["c"]


# ── 7. the golden release from end to end ──────────────────────────────────


def _assets() -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in (_GOLDEN / "assets").iterdir()}


def _check(**changes: Any) -> ar.CheckedRelease:
    golden = _golden_source()
    args: dict[str, Any] = {"tag": golden["tag"], "assets": _assets(), "source": _source(),
                            "tree": golden["tree"], "prior": [], "today": _TODAY}
    args.update(changes)
    return ar.check_release(**args)


def test_the_golden_release_passes_from_end_to_end() -> None:
    checked = _check()
    assert checked.new is True and checked.release.slug == _SLUG
    assert len(checked.signature or b"") == 64
    assert checked.folder.listing.version == _VERSION
    assert set(checked.files_sha1) == set(_golden_files())


def test_the_golden_signature_verifies_with_the_source_key() -> None:
    """Slice D checks the signature in the Console. This pins that the
    golden is signed over the exact bytes of release.json, with the key of
    the source row, so slice D has a real case."""
    ed = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    key = ed.Ed25519PublicKey.from_public_bytes(ar.decode_public_key(_source().public_key))
    signature = ar.decode_signature(_assets()["release.json.sig"])
    key.verify(signature, _assets()["release.json"])


def test_check_release_refuses_a_moved_tag() -> None:
    _refused("tag_mismatch", _check, tag="hello-visits@1.0.1",
             assets={**{k: v for k, v in _assets().items() if not k.endswith(".zip")},
                     "hello-visits-1.0.1.zip": _assets()[_ZIP]})


def test_zip_name_mismatch() -> None:
    doc = json.loads(_assets()["release.json"])
    doc["zip"] = "other.zip"
    assets = {**_assets(), "release.json": json.dumps(doc).encode()}
    _refused("zip_name_mismatch", _check, assets=assets)


def test_check_release_refuses_a_missing_signature() -> None:
    assets = _assets()
    del assets["release.json.sig"]
    _refused("asset_missing", _check, assets=assets)


def test_check_release_refuses_a_bad_hash_before_it_unzips() -> None:
    assets = _assets()
    assets[_ZIP] = assets[_ZIP][:-1] + bytes([assets[_ZIP][-1] ^ 1])
    _refused("sha256_mismatch", _check, assets=assets)


def test_check_release_refuses_a_tree_of_another_commit() -> None:
    tree = dict(_golden_source()["tree"])
    tree["apps/hello-visits/app.json"] = "0" * 40
    _refused("commit_mismatch", _check, tree=tree)


def test_check_release_refuses_a_listing_of_another_publisher() -> None:
    """The release says ``acme``, and so does the source. The listing in
    the zip says ``aroh``. The listing check refuses it, so a Community
    source cannot ship a card that says Aroh."""
    community = _source(tier="community", publisher="acme")
    doc = json.loads(_assets()["release.json"])
    doc["publisher"] = "acme"
    assets = {**_assets(), "release.json": json.dumps(doc).encode()}
    _refused("listing_mismatch", _check, assets=assets, source=community)


def test_check_release_reports_an_already_staged_version() -> None:
    sha = json.loads(_assets()["release.json"])["sha256"]
    checked = _check(prior=[PriorVersion("1.0.0", sha, (), ())])
    assert checked.new is False


def test_nothing_in_the_check_writes_to_a_disk(monkeypatch: Any, tmp_path: Path) -> None:
    """The unzip works in memory. A write to a file fails the test."""
    import builtins

    real_open = builtins.open

    def guarded(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        assert not any(c in mode for c in "wax+"), f"a write to {file}"
        return real_open(file, mode, *args, **kwargs)

    assets = _assets()
    monkeypatch.setattr(builtins, "open", guarded)
    _check(assets=assets)


# --- the checks that the Console ingest calls (PUB-2a-4, task 5601) ---------


def _sig() -> bytes:
    return (_GOLDEN / "assets" / "release.json.sig").read_bytes()


def _data() -> bytes:
    return (_GOLDEN / "assets" / "release.json").read_bytes()


def test_check_signature_passes_the_raw_key_the_raw_signature_and_the_exact_bytes() -> None:
    seen: list[tuple[bytes, bytes, bytes]] = []

    def verify(key: bytes, signature: bytes, data: bytes) -> bool:
        seen.append((key, signature, data))
        return True

    ar.check_signature(_data(), _sig(), _source(), verify)
    key, signature, data = seen[0]
    assert key == base64.b64decode(_golden_source()["source"]["public_key"])
    assert len(key) == 32 and len(signature) == 64
    assert data is not None and data == _data()


def test_check_signature_refuses_a_false_answer() -> None:
    _refused("signature_invalid", ar.check_signature, _data(), _sig(), _source(),
             lambda *_: False)


def test_check_signature_refuses_an_answer_that_is_not_true() -> None:
    """A verifier that answers a value that is not ``True`` (such as None
    from a function that forgot its return) refuses."""
    _refused("signature_invalid", ar.check_signature, _data(), _sig(), _source(),
             lambda *_: None)


def test_check_signature_refuses_a_malformed_signature_before_the_verifier() -> None:
    def verify(*_: bytes) -> bool:
        raise AssertionError("the verifier ran")

    _refused("signature_malformed", ar.check_signature, _data(), b"not base64!", _source(),
             verify)


def test_check_signature_does_nothing_for_the_proof_none() -> None:
    def verify(*_: bytes) -> bool:
        raise AssertionError("the verifier ran")

    ar.check_signature(_data(), b"", _source(proof_type="none", public_key=None), verify)


def test_check_commit_place() -> None:
    release = _release()
    ar.check_commit_place(release, release.commit, True)
    _refused("tag_moved", ar.check_commit_place, release, "f" * 40, True)
    _refused("tag_moved", ar.check_commit_place, release, None, True)
    _refused("commit_not_default", ar.check_commit_place, release, release.commit, False)
    _refused("commit_not_default", ar.check_commit_place, release, release.commit, 1)


def test_check_slug_owner() -> None:
    ar.check_slug_owner(None, 7)
    ar.check_slug_owner(7, 7)
    _refused("slug_owned", ar.check_slug_owner, 8, 7)


def test_check_one_app() -> None:
    one = _source(app_root="")
    ar.check_one_app(one, "a", ())
    ar.check_one_app(one, "a", ("a",))
    _refused("source_one_app", ar.check_one_app, one, "b", ("a",))
    ar.check_one_app(_source(), "b", ("a",))
