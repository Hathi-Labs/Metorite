"""TC-1 (task 6033): the WhatsApp "Export chat" parser. Hermetic, invented people.

Code: ``gateway/team_channels/whatsapp_export.py``. Every expected value below
was worked out by hand. India time is UTC+5:30 all year, so a local time
minus 5 h 30 min is the UTC time. The tests pass the zone, so no test reads
the machine's time zone.
"""

from __future__ import annotations

import io
import time
import zipfile
from datetime import UTC, datetime

import pytest
from gateway.team_channels import whatsapp_export as wx
from gateway.team_channels.whatsapp_export import ExportError, parse_chat_text, parse_export

IST = "Asia/Kolkata"
LRM = "\u200e"
NNBSP = "\u202f"


def utc(y, mo, d, h, mi, s=0):
    return datetime(y, mo, d, h, mi, s, tzinfo=UTC)


def parse(text, **kw):
    kw.setdefault("tz", IST)
    return parse_chat_text(text, **kw)


ANDROID = (
    "13/10/26, 09:05 - Messages and calls are end-to-end encrypted.\n"
    "13/10/26, 09:05 - Arun Rao: Hello team\n"
    "second line\n"
    "14/10/26, 16:12 - +91 98765 43210: Lunch?\n"
)

IOS = (
    f"{LRM}[13/10/26, 4:12:03 PM] Arun Rao: Hi: there\n"
    f"[13/10/26, 4:13:00 PM] Bala Iyer: {LRM}image omitted\n"
)


# ---- criterion 1: formats ------------------------------------------------------


def test_android_24h_and_12h_dmy_and_phone_and_system():
    r = parse(ANDROID)
    assert (r.date_order, r.platform, len(r.messages)) == ("dmy", "android", 3)
    sys_, hello, lunch = r.messages
    assert (sys_.kind, sys_.sender, sys_.sent_at) == ("system", None, utc(2026, 10, 13, 3, 35))
    assert (hello.kind, hello.sender, hello.phone) == ("text", "Arun Rao", None)
    assert hello.body == "Hello team\nsecond line"
    assert lunch.sent_at == utc(2026, 10, 14, 10, 42)
    assert lunch.sender == "+91 98765 43210"
    assert lunch.phone == "+919876543210"
    assert lunch.body == "Lunch?"


def test_ios_brackets_seconds_marks_and_colon_in_body():
    r = parse(IOS)
    assert (r.date_order, r.platform) == ("dmy", "ios")
    a, b = r.messages
    assert a.sent_at == utc(2026, 10, 13, 10, 42, 3)
    assert (a.sender, a.body) == ("Arun Rao", "Hi: there")
    assert (b.kind, b.sender, b.body) == ("media", "Bala Iyer", "image omitted")


def test_four_digit_year_and_other_separators():
    for line in (
        "[13.10.2026, 04:12:03 pm] Arun Rao: x",
        "13-10-2026, 4:12 pm - Arun Rao: x",
        "13/10/2026, 16:12 - Arun Rao: x",
    ):
        r = parse(line)
        assert r.date_order == "dmy", line
        assert r.messages[0].sent_at.date().isoformat() == "2026-10-13", line
        assert (r.messages[0].sent_at.hour, r.messages[0].sent_at.minute) == (10, 42), line


def test_narrow_space_before_am_pm():
    ios = parse(f"[13/10/26, 4:12:03{NNBSP}PM] Arun Rao: x")
    android = parse(f"13/10/26, 4:12{NNBSP}pm - Bala Iyer: y")
    assert ios.messages[0].sent_at == utc(2026, 10, 13, 10, 42, 3)
    assert android.messages[0].sent_at == utc(2026, 10, 13, 10, 42)


def test_midnight_and_noon_12h():
    r = parse("13/10/26, 12:05 am - A: x\n13/10/26, 12:05 pm - A: y")
    # 00:05 IST is 18:35 UTC the day before. 12:05 IST is 06:35 UTC.
    assert [m.sent_at for m in r.messages] == [utc(2026, 10, 12, 18, 35), utc(2026, 10, 13, 6, 35)]


def test_zip_with_android_txt_and_ios_chat():
    for name, text in (("WhatsApp Chat with Ops.txt", ANDROID), ("_chat.txt", IOS)):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, text)
            z.writestr("IMG-1.jpg", b"\xff\xd8not text")
        r = parse_export(buf.getvalue(), tz=IST)
        assert r.date_order == "dmy"
        assert len(r.messages) == (3 if name.endswith("Ops.txt") else 2)


def test_bytes_with_bom_and_crlf():
    raw = b"\xef\xbb\xbf" + ANDROID.replace("\n", "\r\n").encode("utf-8")
    r = parse_export(raw, tz=IST)
    assert len(r.messages) == 3
    assert r.messages[1].body == "Hello team\nsecond line"  # no stray carriage return


def test_empty_file():
    r = parse_export(b"", tz=IST)
    assert (r.date_order, r.platform, r.messages) == ("unknown", "unknown", ())
    r2 = parse_export(b"", tz=IST, date_order="mdy")
    assert (r2.date_order, r2.messages) == ("mdy", ())


def test_phone_label_with_spaces_and_direction_marks():
    r = parse("13/10/26, 9:00 am - ‪+91 98765 43210‬: hi")
    m = r.messages[0]
    assert m.sender == "+91 98765 43210"
    assert m.phone == "+919876543210"


def test_sender_label_with_colon_like_characters():
    r = parse("13/10/26, 9:00 am - Arun \uff1a Ops \u2236 lead: hi there")
    m = r.messages[0]
    assert m.sender == "Arun \uff1a Ops \u2236 lead"
    assert m.body == "hi there"
    assert m.phone is None


def test_sender_label_with_emoji():
    r = parse("13/10/26, 9:00 am - Bala \U0001f4ac Iyer: hi")
    assert r.messages[0].sender == "Bala \U0001f4ac Iyer"


# ---- criterion 2: multi-line and look-alike lines ------------------------------


def test_lookalike_lines_stay_in_the_body():
    text = (
        "13/10/26, 9:00 am - Arun Rao: Dates:\n"
        "14/10/26, 99:99 - not a header\n"
        "15/02/26 is the deadline\n"
        "31/02/26, 1:00 pm - nor this\n"
        "\n"
        "13/10/26, 9:01 am - Bala Iyer: ok\n"
    )
    r = parse(text)
    assert r.date_order == "dmy"
    assert len(r.messages) == 2
    assert r.messages[0].body == (
        "Dates:\n14/10/26, 99:99 - not a header\n15/02/26 is the deadline\n31/02/26, 1:00 pm - nor this"
    )
    assert r.messages[1].body == "ok"


def test_caller_order_turns_an_impossible_date_into_body():
    # With dmy, "05/13/26" has month 13, so it is not a header.
    text = "05/01/26, 9:00 am - A: one\n05/13/26, 9:00 am - A: two\n"
    r = parse(text, date_order="dmy")
    assert len(r.messages) == 1
    assert r.messages[0].body == "one\n05/13/26, 9:00 am - A: two"


# ---- criterion 3: fields -------------------------------------------------------


def test_kinds_media_names_deleted_and_edited():
    text = (
        "13/10/26, 9:00 am - Arun Rao: <Media omitted>\n"
        "13/10/26, 9:01 am - Arun Rao: IMG-20261013-WA0001.jpg (file attached)\n"
        f"13/10/26, 9:02 am - Arun Rao: {LRM}<attached: 00000012-PHOTO-2026-10-13.jpg>\n"
        "13/10/26, 9:03 am - Arun Rao: This message was deleted\n"
        "13/10/26, 9:04 am - You deleted this message\n"
        "13/10/26, 9:05 am - Arun Rao: fixed it <This message was edited>\n"
        "13/10/26, 9:06 am - Bala Iyer: sticker omitted\n"
    )
    ms = parse(text).messages
    assert [m.kind for m in ms] == [
        "media",
        "media",
        "media",
        "deleted",
        "deleted",
        "text",
        "media",
    ]
    assert [m.media_name for m in ms[:3]] == [
        None,
        "IMG-20261013-WA0001.jpg",
        "00000012-PHOTO-2026-10-13.jpg",
    ]
    assert (ms[3].sender, ms[4].sender) == ("Arun Rao", None)
    assert (ms[5].body, ms[5].edited) == ("fixed it", True)
    assert [m.edited for m in ms[:5]] == [False] * 5


def test_media_with_caption_keeps_caption_in_body():
    ms = parse("13/10/26, 9:00 am - A: IMG-1.jpg (file attached)\nnice view\n").messages
    assert ms[0].kind == "media"
    assert ms[0].body == "IMG-1.jpg (file attached)\nnice view"


def test_time_zone_is_the_callers():
    # 9:00 in New York on 13 Oct 2026 is UTC-4 (summer time): 13:00 UTC.
    r = parse("13/10/26, 9:00 am - A: x", tz="America/New_York")
    assert r.messages[0].sent_at == utc(2026, 10, 13, 13, 0)


def test_clock_change_gap_and_overlap_do_not_crash():
    # New York, 2026: clocks go forward on 8 Mar (02:30 does not exist) and
    # back on 1 Nov (01:30 happens twice). Both must give a UTC time.
    r = parse("08/03/26, 2:30 am - A: x\n01/11/26, 1:30 am - A: y\n", tz="America/New_York")
    assert [m.sent_at.tzinfo for m in r.messages] == [UTC, UTC]
    assert r.messages[0].sent_at in (utc(2026, 3, 8, 6, 30), utc(2026, 3, 8, 7, 30))
    assert r.messages[1].sent_at in (utc(2026, 11, 1, 5, 30), utc(2026, 11, 1, 6, 30))


def test_bad_time_zone_is_a_typed_error():
    with pytest.raises(ExportError) as e:
        parse("x", tz="Not/AZone")
    assert e.value.code == "bad_timezone"


# ---- criterion 4: date order ---------------------------------------------------


def test_order_dmy_from_a_day_over_12():
    r = parse("13/01/26, 9:00 am - A: x\n")
    assert r.date_order == "dmy"


def test_order_mdy_from_a_second_number_over_12():
    r = parse("01/13/26, 9:00 am - A: x\n")
    assert r.date_order == "mdy"
    assert r.messages[0].sent_at == utc(2026, 1, 13, 3, 30)


def test_ambiguous_file_says_unknown_and_gives_no_messages():
    r = parse("05/01/26, 9:00 am - A: x\n06/01/26, 9:00 am - A: y\n")
    assert r.date_order == "unknown"
    assert r.needs_date_order
    assert r.messages == ()


def test_order_from_the_whole_file_not_the_first_line():
    # dmy: 5 Jan, 6 Jan, 2 Feb. mdy would be May 1, Jun 1, Feb 2: it goes backward.
    r = parse("05/01/26, 9:00 am - A: x\n06/01/26, 9:00 am - A: y\n02/02/26, 9:00 am - A: z\n")
    assert r.date_order == "dmy"
    assert r.messages[0].sent_at == utc(2026, 1, 5, 3, 30)


def test_conflicting_evidence_is_unknown():
    r = parse("13/01/26, 9:00 am - A: x\n01/13/26, 9:00 am - A: y\n")
    assert (r.date_order, r.messages) == ("unknown", ())


def test_caller_order_settles_an_ambiguous_file():
    text = "05/01/26, 9:00 am - A: x\n06/01/26, 9:00 am - A: y\n"
    assert parse(text, date_order="dmy").messages[0].sent_at == utc(2026, 1, 5, 3, 30)
    assert parse(text, date_order="mdy").messages[0].sent_at == utc(2026, 5, 1, 3, 30)


def test_bad_caller_order_is_a_typed_error():
    with pytest.raises(ExportError) as e:
        parse("x", date_order="ymd")
    assert e.value.code == "bad_date_order"


# ---- criterion 5: keys ---------------------------------------------------------


def test_same_message_same_key_across_exporters_and_platforms():
    android = "13/10/26, 4:12 pm - Arun Rao: hello there\n"
    ios_other_person = f"[13/10/26, 4:12:45 PM] ~Arun: {LRM}hello there\n"
    k1 = parse(android).messages[0].key
    k2 = parse(ios_other_person).messages[0].key
    assert k1 == k2
    assert k1.startswith("wa1:") and len(k1) == 36


def test_key_changes_with_minute_and_text():
    base = parse("13/10/26, 4:12 pm - A: hello\n").messages[0].key
    assert parse("13/10/26, 4:13 pm - A: hello\n").messages[0].key != base
    assert parse("13/10/26, 4:12 pm - A: hellO\n").messages[0].key != base


def test_media_key_ignores_wording_and_file_name():
    a = parse("13/10/26, 4:12 pm - A: <Media omitted>\n").messages[0].key
    b = parse(f"[13/10/26, 4:12:09 PM] B: {LRM}image omitted\n").messages[0].key
    c = parse("13/10/26, 4:12 pm - C: IMG-20261013-WA0001.jpg (file attached)\n").messages[0].key
    d = (
        parse(f"[13/10/26, 4:12:09 PM] D: {LRM}<attached: 00000012-PHOTO-2026-10-13.jpg>\n")
        .messages[0]
        .key
    )
    assert a == b == c == d


def test_deleted_key_is_the_same_for_both_wordings():
    a = parse("13/10/26, 4:12 pm - You deleted this message\n").messages[0].key
    b = parse("13/10/26, 4:12 pm - Arun Rao: This message was deleted\n").messages[0].key
    assert a == b


def test_edited_mark_and_hidden_marks_are_not_in_the_key():
    a = parse("13/10/26, 4:12 pm - A: see you\n").messages[0].key
    b = parse(f"13/10/26, 4:12 pm - A: see{LRM} you <This message was edited>\n").messages[0].key
    assert a == b


def test_equal_messages_in_one_minute_get_two_keys_and_agree_across_exports():
    one = (
        "13/10/26, 4:12 pm - A: ok\n13/10/26, 4:12 pm - B: ok\n"
        "13/10/26, 4:30 pm - A: ok\n13/10/26, 4:30 pm - B: ok\n"
    )
    other = one.replace("A:", "Z:").replace("B:", "Y:")
    k1 = [m.key for m in parse(one).messages]
    k2 = [m.key for m in parse(other).messages]
    assert len(set(k1)) == 4
    assert k1 == k2


def test_repeat_edge_marks_the_first_minute_only():
    one = (
        "13/10/26, 4:12 pm - A: ok\n13/10/26, 4:12 pm - A: ok\n"
        "13/10/26, 4:30 pm - A: ok\n13/10/26, 4:30 pm - A: ok\n"
        "13/10/26, 4:31 pm - A: solo\n"
    )
    ms = parse(one).messages
    assert [m.repeat_edge for m in ms] == [True, True, False, False, False]
    # An export that starts in the middle of the 4:12 minute holds one "ok".
    # Its later minutes still agree with the first export.
    tail = "13/10/26, 4:12 pm - A: ok\n" + one.split("\n", 2)[2]
    t = parse(tail).messages
    assert [m.key for m in t[1:]] == [m.key for m in ms[2:]]
    assert t[0].key == ms[0].key  # numbers count from the start of the minute


# ---- criterion 6: limits -------------------------------------------------------


def test_message_limit_is_100000():
    assert wx.MAX_MESSAGES == 100_000


def test_exactly_the_limit_is_read_and_one_more_is_refused(monkeypatch):
    monkeypatch.setattr(wx, "MAX_MESSAGES", 50)
    line = "13/10/26, 9:00 am - A: x\n"
    r = parse(line * 50)
    assert len(r.messages) == 50
    assert len({m.key for m in r.messages}) == 50
    with pytest.raises(ExportError) as e:
        parse(line * 51)
    assert e.value.code == "too_many_messages"


def test_text_over_25_mib_is_refused():
    with pytest.raises(ExportError) as e:
        parse_export(b"a" * (25 * 1024 * 1024 + 1), tz=IST)
    assert e.value.code == "too_large"
    assert wx.MAX_TEXT_BYTES == 25 * 1024 * 1024


def _zip(members, method=zipfile.ZIP_DEFLATED):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", method) as z:
        for name, data in members:
            z.writestr(name, data)
    return buf.getvalue()


def test_zip_bomb_is_refused_by_declared_size():
    bomb = _zip([("_chat.txt", b"\0" * (26 * 1024 * 1024))])
    assert len(bomb) < 200_000  # it is small on the wire
    with pytest.raises(ExportError) as e:
        parse_export(bomb, tz=IST)
    assert e.value.code == "too_large"


def test_zip_that_lies_about_its_size_is_refused_by_counting(monkeypatch):
    # The member says it is small, but the real bytes are over the limit.
    monkeypatch.setattr(wx, "MAX_TEXT_BYTES", 100_000)
    data = _zip([("_chat.txt", b"a" * 150_000)])
    real_open = zipfile.ZipFile.open

    def lying_open(self, name, *a, **kw):
        fp = real_open(self, name, *a, **kw)
        info = name if isinstance(name, zipfile.ZipInfo) else self.getinfo(name)
        info.file_size = 10  # the check on the declared size already ran
        return fp

    monkeypatch.setattr(zipfile.ZipFile, "open", lying_open)
    # Make the declared size pass by lying in the central directory too.
    orig = zipfile.ZipFile.infolist

    def small_infolist(self):
        out = orig(self)
        for i in out:
            i.file_size = 10
        return out

    monkeypatch.setattr(zipfile.ZipFile, "infolist", small_infolist)
    with pytest.raises(ExportError) as e:
        parse_export(data, tz=IST)
    assert e.value.code in ("too_large", "zip_bad")


def test_encrypted_zip_is_refused():
    data = bytearray(_zip([("_chat.txt", ANDROID.encode())]))
    # Set the "encrypted" bit (bit 0 of the flags) in the local and central headers.
    for sig, off in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = data.find(sig)
        data[i + off] |= 0x01
    with pytest.raises(ExportError) as e:
        parse_export(bytes(data), tz=IST)
    assert e.value.code == "zip_encrypted"


def test_zip_with_no_chat_or_two_chats_or_garbage_is_refused():
    with pytest.raises(ExportError) as e:
        parse_export(_zip([("IMG-1.jpg", b"x")]), tz=IST)
    assert e.value.code == "zip_no_chat"
    with pytest.raises(ExportError) as e:
        parse_export(_zip([("a.txt", ANDROID), ("b.txt", ANDROID)]), tz=IST)
    assert e.value.code == "zip_many_chats"
    with pytest.raises(ExportError) as e:
        parse_export(b"PK\x03\x04 this is not a zip", tz=IST)
    assert e.value.code == "zip_bad"


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_a_zip_that_one_read_unpacks_whole_is_refused_unread(method, monkeypatch):
    """``zipfile`` caps the output of one read for DEFLATE only. With these two
    one read unpacks all of it, whatever size the zip declares."""
    bomb = _zip([("_chat.txt", b"\0" * (20 * 1024 * 1024))], method)
    assert len(bomb) < 20_000, "it is small on the wire, and 20 MiB is under the limit"
    # The same zip, which declares 10 bytes in its central directory.
    lie = bytearray(bomb)
    at = lie.index(b"PK\x01\x02") + 24
    lie[at:at + 4] = (10).to_bytes(4, "little")

    def never(*a, **k):
        raise AssertionError("the chat was unpacked")

    monkeypatch.setattr(wx.zipfile.ZipFile, "open", never)
    for data in (bomb, bytes(lie)):
        with pytest.raises(ExportError) as e:
            parse_export(data, tz=IST)
        assert e.value.code == "zip_bad"


@pytest.mark.parametrize("method", [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
def test_a_damaged_zip_is_a_typed_error(method):
    """Each byte of a real zip is damaged in turn, and the zip is cut at each
    place. A decoder has errors of its own, so a fault must never be a plain
    one."""
    chat = "".join(f"13/10/26, 09:{i:02} - Arun: word {i * 7919}\n" for i in range(40))
    data = _zip([("_chat.txt", chat)], method)
    assert len(parse_export(data, tz=IST).messages) == 40
    bad = [data[:i] for i in range(2, len(data))]
    for mask in (0xFF, 0x01):
        bad += [data[:i] + bytes([data[i] ^ mask]) + data[i + 1:] for i in range(2, len(data))]
    codes = set()
    for damaged in bad:
        try:
            parse_export(damaged, tz=IST, date_order="dmy")
        except ExportError as e:
            codes.add(e.code)
    assert "zip_bad" in codes


def test_zip_with_traversal_name_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    data = _zip([("../../evil/_chat.txt", ANDROID), ("/abs/path/IMG-1.jpg", b"x")])
    r = parse_export(data, tz=IST)
    assert len(r.messages) == 3
    assert list(tmp_path.iterdir()) == []
    assert not (tmp_path.parent / "evil").exists()


def test_macosx_resource_entries_are_not_chats():
    data = _zip([("_chat.txt", ANDROID), ("__MACOSX/._chat.txt", b"\0\0")])
    assert len(parse_export(data, tz=IST).messages) == 3


# ---- criterion 7: linear time --------------------------------------------------

_BIG = 25 * 1024 * 1024


@pytest.mark.parametrize(
    "line",
    [
        "1/" * (_BIG // 2),
        "[" * _BIG,
        "13/10/26, 9:00 am - " + "a" * (_BIG - 20),
        "13/10/26, 9:00 am - Arun" + ": " * ((_BIG - 24) // 2),
        LRM * (_BIG // 3),
        "1/1/26, 1:00 " + " " * (_BIG - 13),
    ],
    ids=["slashes", "brackets", "long-body", "colons", "marks", "spaces"],
)
def test_hostile_25mb_line_ends_in_bounded_time(line):
    data = line.encode("utf-8")[:_BIG]
    assert len(data) <= wx.MAX_TEXT_BYTES
    t0 = time.perf_counter()
    r = parse_export(data, tz=IST)
    assert time.perf_counter() - t0 < 20
    assert len(r.messages) <= 1


def test_many_header_like_lines_do_not_blow_up():
    t0 = time.perf_counter()
    text = "13/10/26, 9:00 am - A: x\n" + "99/99/99, 1:00 - y\n" * 100_000
    r = parse(text)
    assert time.perf_counter() - t0 < 20
    assert len(r.messages) == 1


#: Two combining marks in turn. NFC sorts the run, at the square of its length.
_MARK_RUN = "\u0301\u0323"


def test_no_call_of_normalize_is_long(monkeypatch):
    """One call on 65,000 of these marks holds the GIL for 2.4 seconds, and the
    event loop of the gateway with it. Any person of the group can write them."""
    lengths = []
    real = wx.unicodedata.normalize

    def spy(form, s):
        lengths.append(len(s))
        return real(form, s)

    monkeypatch.setattr(wx.unicodedata, "normalize", spy)
    run = _MARK_RUN * 130_000
    r = parse("13/10/26, 9:00 am - Arun: a" + run + "\n13/10/26, 9:01 am - Ben: ok\n")
    assert [m.kind for m in r.messages] == ["text", "text"]
    assert lengths and max(lengths) <= wx.NFC_SLICE == 256
    # The limit on one message comes first, so the rest of the run costs nothing.
    assert sum(lengths) <= wx.MAX_MESSAGE_CHARS


def test_a_run_of_260000_marks_ends(monkeypatch):
    """The same run in the function alone, with no limit of a message before
    it. The whole run in one call takes 37 seconds. The guard catches a hang."""
    t0 = time.perf_counter()
    out = wx._nfc(_MARK_RUN * 130_000)
    assert time.perf_counter() - t0 < 10
    assert len(out) == 260_000


@pytest.mark.parametrize("text", [
    "cafe\u0301 " * 200,
    "x" * 255 + "e\u0301" + "y" * 300,
    "x" * 254 + "e\u0301" + "\u0323 z" * 200,
    "\u0928\u093c " * 300,
    "a" * 1000,
    "",
])
def test_the_slices_give_the_nfc_of_the_whole_text(text):
    assert wx._nfc(text) == wx.unicodedata.normalize("NFC", text)


def test_a_long_message_is_cut_before_any_work(monkeypatch):
    longest = []
    for name in ("_split_sender", "_classify", "_strip_marks"):
        real = getattr(wx, name)

        def spy(s, real=real):
            longest.append(len(s))
            return real(s)

        monkeypatch.setattr(wx, name, spy)
    r = parse("13/10/26, 9:00 am - Arun: " + "a" * 1_000_000 + "\n13/10/26, 9:01 am - B: ok\n")
    assert max(longest) <= wx.MAX_MESSAGE_CHARS
    assert [len(m.body) for m in r.messages] == [wx.MAX_MESSAGE_CHARS - len("Arun: "), 2]
    # The store keeps 65,536 characters of a message, so this cut loses none.
    from gateway.team_channels.ingest import MAX_BODY

    assert wx.MAX_MESSAGE_CHARS >= 2 * MAX_BODY


def test_the_lines_above_the_chat_are_counted_and_never_copied():
    text = "one\n\n  \t\n" + LRM + "\ntwo \n three"
    assert wx._shown_lines(text, len(text)) == 3
    assert wx._shown_lines(text, 3) == 1
    above = "a\n" * 50_000 + "\n" * 50_000 + " " * 50_000 + "\n"
    r = parse(above + "13/10/26, 9:00 am - Arun: x\n")
    assert (r.dropped_lines, len(r.messages)) == (50_000, 1)
    import inspect

    assert ".split(\"\\n\")" not in inspect.getsource(wx), "a list of 12 million lines"


def test_a_zip_with_too_many_entries_is_refused_before_it_is_read(monkeypatch):
    """``ZipFile`` makes an object of each entry before anybody can count."""
    data = _zip([(f"IMG-{i}.jpg", b"") for i in range(4)] + [("_chat.txt", ANDROID)])
    assert len(parse_export(data, tz=IST).messages) == 3
    monkeypatch.setattr(wx, "MAX_ZIP_ENTRIES", 4)

    def never(*a, **k):
        raise AssertionError("the zip was read")

    monkeypatch.setattr(wx.zipfile, "ZipFile", never)
    with pytest.raises(ExportError) as e:
        parse_export(data, tz=IST)
    assert e.value.code == "too_large"


# ---- criterion 8: no logging of content ---------------------------------------


def test_module_has_no_logger_and_repr_hides_content():
    import ast
    import inspect

    tree = ast.parse(inspect.getsource(wx))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name != "logging" for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "logging"
        if isinstance(node, ast.Name):
            assert node.id not in ("print", "logger", "logging")
    m = parse("13/10/26, 9:00 am - Secret Sam: top secret words\n").messages[0]
    shown = repr(m) + repr(parse("13/10/26, 9:00 am - Secret Sam: top secret words\n"))
    assert "Secret" not in shown and "top secret" not in shown
    with pytest.raises(ExportError) as e:
        parse_export(b"PK\x03\x04Secret Sam", tz=IST)
    assert "Secret" not in str(e.value) and "Secret" not in repr(e.value)


# ---- review round: pastes, one style, evidence for the date order, system lines ----

IOS_PASTE_LINE = "[10/10/26, 4:12:03 PM] Arun Rao: old pasted"


def test_paste_in_same_style_stays_in_the_body_of_the_message_before():
    text = (
        "[13/10/26, 4:12:03 PM] Arun Rao: first\n"
        "[13/10/26, 4:13:03 PM] Bala Iyer: second\n"
        f"{IOS_PASTE_LINE}\n"
        "[13/10/26, 4:14:03 PM] Arun Rao: third\n"
    )
    r = parse(text)
    assert (r.date_order, len(r.messages), r.pasted_lines) == ("dmy", 3, 1)
    assert [m.body for m in r.messages] == ["first", f"second\n{IOS_PASTE_LINE}", "third"]


def test_paste_in_other_style_is_body_text_and_does_not_refuse_the_file():
    text = (
        "[13/10/26, 4:12:03 PM] Arun Rao: first\n"
        "[10/12/26, 4:12 PM] Arun: text\n"
        "[13/10/26, 4:13:03 PM] Bala Iyer: second\n"
    )
    r = parse(text)
    assert r.date_order == "dmy"
    assert [m.body for m in r.messages] == ["first\n[10/12/26, 4:12 PM] Arun: text", "second"]
    assert r.pasted_lines == 0


def test_android_paste_of_five_lines_in_the_same_style():
    block = [f"01/10/26, 09:0{i} - Arun Rao: p{i}" for i in range(1, 6)]
    text = (
        "13/10/26, 16:12 - Arun Rao: m1\n"
        + "\n".join(block)
        + "\n13/10/26, 16:20 - Bala Iyer: m2\n"
    )
    r = parse(text)
    assert (len(r.messages), r.pasted_lines) == (2, 5)
    assert r.messages[0].body == "m1\n" + "\n".join(block)
    assert r.messages[1].body == "m2"


def test_one_backward_day_in_a_file_does_not_refuse_it():
    text = (
        "05/01/26, 9:00 am - A: m1\n"
        "06/01/26, 9:00 am - A: m2\n"
        "07/01/26, 9:00 am - A: m3\n"
        "02/01/26, 9:00 am - A: stray\n"
        "13/01/26, 9:00 am - A: m4\n"
        "14/01/26, 9:00 am - A: m5\n"
    )
    r = parse(text)
    assert (r.date_order, len(r.messages), r.pasted_lines) == ("dmy", 5, 1)
    assert r.messages[2].body == "m3\n02/01/26, 9:00 am - A: stray"
    assert r.messages[3].sent_at == utc(2026, 1, 13, 3, 30)


def test_a_real_backward_line_that_nothing_follows_is_a_message():
    r = parse("13/10/26, 9:00 am - A: x\n12/10/26, 9:00 am - A: y\n")
    assert (len(r.messages), r.pasted_lines) == (2, 0)


def test_no_text_is_lost_by_the_paste_and_style_rules():
    odd = [
        "[10/10/26, 4:12 PM] other style",
        "10/10/26, 4:12 pm - dash style",
        IOS_PASTE_LINE,
        "10/14/26, 9:30 am - not a date in dmy",
    ]
    text = (
        "[13/10/26, 4:12:03 PM] Arun Rao: first\n"
        + "\n".join(odd)
        + "\n[13/10/26, 4:15:03 PM] Bala Iyer: second\n"
        "[13/10/26, 4:16:03 PM] Bala Iyer: third\n"
    )
    r = parse(text)
    joined = "\n".join(m.body for m in r.messages)
    for line in odd:
        assert line in joined
    assert len(r.messages) == 3


def test_order_by_majority_and_the_contradicting_line_is_body():
    text = (
        "13/10/26, 9:00 am - A: m1\n"
        "10/14/26, 9:30 am - A: pasted\n"
        "15/10/26, 9:00 am - A: m2\n"
        "16/10/26, 9:00 am - A: m3\n"
    )
    r = parse(text)
    assert (r.date_order, len(r.messages)) == ("dmy", 3)
    assert r.messages[0].body == "m1\n10/14/26, 9:30 am - A: pasted"


def test_sender_with_quotes_keeps_the_sender():
    m = parse('13/10/26, 9:00 am - Acme "Ltd": hi\n').messages[0]
    assert (m.kind, m.sender, m.body) == ("text", 'Acme "Ltd"', "hi")


@pytest.mark.parametrize(
    "line",
    [
        'Arun created group "Ops: Sales"',
        "Arun created group \u201cOps: Sales\u201d",
        "Arun changed the subject from Ops: A to B",
        'Arun changed the group name from "Ops: A" to "B"',
        "Arun added Bala Iyer: Sales",
    ],
)
def test_system_line_with_a_colon_in_the_group_name(line):
    m = parse(f"13/10/26, 9:00 am - {line}\n").messages[0]
    assert (m.kind, m.sender, m.body) == ("system", None, line)


def test_ios_system_mark_with_a_phrase_is_system_but_a_media_mark_is_not():
    text = (
        f"[13/10/26, 4:12:03 PM] Dispatch: {LRM}Messages and calls are end-to-end encrypted.\n"
        f"[13/10/26, 4:13:03 PM] Bala Iyer: {LRM}image omitted\n"
    )
    a, b = parse(text).messages
    assert (a.kind, a.sender) == ("system", None)
    assert (b.kind, b.sender) == ("media", "Bala Iyer")


def test_person_named_ops_sales_stays_a_person():
    m = parse("13/10/26, 9:00 am - Ops: Sales: hello\n").messages[0]
    assert (m.kind, m.sender, m.body) == ("text", "Ops", "Sales: hello")
    n = parse("13/10/26, 9:00 am - Left Bank: hi\n").messages[0]
    assert (n.kind, n.sender) == ("text", "Left Bank")


# ---- review round 2: common style, strict paste run, dropped lines ----


def test_top_of_file_paste_does_not_set_the_style_ios():
    text = (
        "[13/10/26, 4:12 PM] Pasted: x\n"
        "[13/10/26, 4:12:03 PM] Arun Rao: a\n"
        "[13/10/26, 4:13:03 PM] Bala Iyer: b\n"
    )
    r = parse(text)
    assert r.platform == "ios"
    assert [m.body for m in r.messages] == ["a", "b"]
    assert (r.dropped_lines, r.pasted_lines) == (1, 0)


def test_top_of_file_paste_does_not_set_the_style_android():
    text = "13/10/26, 4:12 pm - Pasted: x\n13/10/26, 16:12 - A: a\n13/10/26, 16:13 - B: b\n"
    r = parse(text)
    assert [m.body for m in r.messages] == ["a", "b"]
    assert r.dropped_lines == 1


def test_style_tie_goes_to_the_first_line():
    r = parse("[13/10/26, 4:12:03 PM] A: a\n13/10/26, 16:13 - B: b\n")
    assert r.platform == "ios"
    assert [m.body for m in r.messages] == ["a\n13/10/26, 16:13 - B: b"]


def _run(n, first="13/10/26, 10:00 - A: m1", day="01/10/26", after="13/10/26, 10:05 - B: m2"):
    lines = [first] + [f"{day}, 09:{i:02d} - A: p{i}" for i in range(n)] + [after]
    return parse("\n".join(lines) + "\n")


def test_a_run_of_10_old_lines_that_returns_is_a_paste():
    r = _run(10)
    assert (len(r.messages), r.pasted_lines) == (2, 10)
    assert r.messages[1].body == "m2"


def test_a_run_of_11_old_lines_is_all_real():
    r = _run(11)
    assert (len(r.messages), r.pasted_lines) == (13, 0)


def test_a_real_jump_back_of_two_hours_with_20_messages_is_all_real():
    lines = ["13/10/26, 10:00 - A: m0"] + [f"13/10/26, 08:{i:02d} - B: n{i}" for i in range(20)]
    r = parse("\n".join(lines) + "\n")
    assert (len(r.messages), r.pasted_lines) == (21, 0)
    assert [m.body for m in r.messages[1:4]] == ["n0", "n1", "n2"]


def test_a_short_jump_back_that_does_not_return_is_real():
    lines = ["13/10/26, 10:00 - A: m0"] + [f"13/10/26, 08:0{i} - B: n{i}" for i in range(6)]
    r = parse("\n".join(lines) + "\n")
    assert (len(r.messages), r.pasted_lines) == (7, 0)


def test_dropped_lines_counts_text_above_the_first_header():
    r = parse("hello\n\nworld\n13/10/26, 9:00 am - A: x\n")
    assert (len(r.messages), r.dropped_lines) == (1, 2)
    assert parse("13/10/26, 9:00 am - A: x\n").dropped_lines == 0
    assert parse("hello\n05/01/26, 9:00 am - A: x\n").messages == ()


# ---- TC-L2 (task 6162): more phone languages and body shapes --------------------

_ANCHOR = "25/10/26, 16:00 - Zed: anchor\n"  # a day over 12 settles the date order
_NBSP = "\u00a0"


def _one(body_line, anchor=_ANCHOR):
    """The message after the anchor, for one Android line ``body_line``."""
    r = parse(anchor + "25/10/26, 16:12 - " + body_line + "\n")
    assert len(r.messages) == 2
    return r.messages[1]


@pytest.mark.parametrize(
    "line",
    [
        "25.10.26, 16:12 - Ana: hi",  # German
        "25/10/26, 16:12 - Ana: hi",  # Spanish
        "25/10/2026 16:12 - Ana: hi",  # Portuguese: no comma
        "25/10/26 16.12 - Ana: hi",  # Indonesian: a dot in the time
        "25/10/2026 à 16:12 - Ana: hi",  # French
        "25.10.2026 um 16:12 - Ana: hi",  # German, a word
        "25/10/2026 às 16:12 - Ana: hi",
        "25/10/2026 alle 16:12 - Ana: hi",
        "25/10/2026 kl. 16:12 - Ana: hi",
        f"25/10/2026{_NBSP}à{_NBSP}16:12 - Ana: hi",
        "25/10/26, 4:12 pm - Ana: hi",
        "25/10/26, 4:12 PM - Ana: hi",
        "25/10/26, 4:12 p.m. - Ana: hi",
        "25/10/26, 4:12 p. m. - Ana: hi",
        f"25/10/26, 4:12{_NBSP}p.{_NBSP}m. - Ana: hi",
        f"25/10/26, 4:12{NNBSP}p.{NNBSP}m. - Ana: hi",
        f"[25/10/26, 4:12:03{NNBSP}PM] Ana: hi",
        f"{LRM}[25/10/2026, 16:12:03] Ana: hi",
    ],
)
def test_one_header_in_each_phone_language_reads_as_16_12_ist(line):
    r = parse(line + "\n", date_order="dmy")
    assert len(r.messages) == 1
    m = r.messages[0]
    assert (m.kind, m.sender, m.body) == ("text", "Ana", "hi")
    assert m.sent_at == utc(2026, 10, 25, 10, 42, 3 if "03" in line else 0)


def test_the_connector_word_is_a_closed_set():
    r = parse("25/10/2026 xx 16:12 - Ana: hi\n", date_order="dmy")
    assert r.messages == ()


def test_a_multi_line_message_keeps_a_header_shaped_line_with_an_impossible_date():
    r = parse(
        _ANCHOR
        + "25/10/26, 16:12 - Ana: one\n31/02/26, 16:13 - two\n99/99/26, 1:00 - three\nfour\n"
    )
    assert len(r.messages) == 2
    assert r.messages[1].body == "one\n31/02/26, 16:13 - two\n99/99/26, 1:00 - three\nfour"


@pytest.mark.parametrize(
    "body",
    [
        "Messages and calls are end-to-end encrypted. No one outside of this chat can read them.",
        "Ana added Bob",
        "Bob left",
        'Ana created group "A: B"',
        "Ana changed the group description",
        "Ana changed this group's icon",
        "You're now an admin",
        "Disappearing messages were turned on.",
        "Ana turned on disappearing messages. All new messages will disappear after 7 days.",
        'Ana changed the subject from "A: B" to "C: D"',
        'Ana changed the group name from "A: B" to "C: D"',
        "Ana removed Bob",
        "Bob joined using this group's invite link",
    ],
)
def test_android_system_lines_have_no_sender(body):
    m = _one(body)
    assert (m.kind, m.sender, m.body) == ("system", None, body)


@pytest.mark.parametrize(
    "rest",
    [
        f'{LRM}Ana created group "Ops: Sales"',
        f"{LRM}Ana added Bob",
        f"{LRM}Bob left",
        f"Ops: Sales: {LRM}Messages and calls are end-to-end encrypted. No one outside can read them.",
        f"Ops: Sales: {LRM}Ana changed this group's icon",
    ],
)
def test_ios_system_lines_with_the_mark_have_no_name_as_sender(rest):
    r = parse(f"[25/10/26, 4:12:03 PM] Zed: hi\n[25/10/26, 4:13:03 PM] {rest}\n")
    assert r.messages[1].kind == "system"
    assert r.messages[1].sender is None


@pytest.mark.parametrize(
    "body",
    [
        "This message was deleted",
        "You deleted this message",
        "This message was deleted by admin Bob Rao",
        "This message was deleted.",
        f"{LRM}This message was deleted.",
        f"{LRM}You deleted this message.",
    ],
)
def test_every_deleted_wording_is_kind_deleted_with_one_key(body):
    m = _one(f"Ana: {body}")
    assert m.kind == "deleted"
    assert m.key == _one("Ana: This message was deleted").key


@pytest.mark.parametrize(
    ("body", "name"),
    [
        ("<Media omitted>", None),
        ("null", None),
        ("<View once voice message omitted>", None),
        ("<View once media omitted>", None),
        (f"{LRM}image omitted", None),
        (f"{LRM}sticker omitted", None),
        (f"{LRM}Contact card omitted", None),
        (f"{LRM}GIF omitted", None),
        ("Arun Kumar.vcf (file attached)", "Arun Kumar.vcf"),
    ],
)
def test_placeholder_bodies_are_media(body, name):
    m = _one(f"Ana: {body}")
    assert (m.kind, m.media_name) == ("media", name)


def test_null_inside_a_sentence_is_text():
    assert _one("Ana: null pointer").kind == "text"
    assert _one("Ana: a\nnull").kind == "text"


def test_edited_mark_with_and_without_the_hidden_mark_is_removed():
    for tail in ("<This message was edited>", f"{LRM}<This message was edited>"):
        m = _one(f"Ana: hello {tail}")
        assert (m.edited, m.body) == (True, "hello")


def test_a_poll_is_one_text_message():
    poll = "POLL:\nLunch?\nOPTION: Pizza (2 votes)\nOPTION: Rice (0 votes)"
    r = parse(_ANCHOR + "25/10/26, 16:12 - Ana: " + poll + "\n")
    assert len(r.messages) == 2
    m = r.messages[1]
    assert (m.kind, m.sender) == ("text", "Ana")
    assert m.body == poll


def test_location_and_live_location_are_one_message_each():
    a = _one("Ana: location: https://maps.google.com/?q=12.9,77.6")
    b = _one("Ana: live location shared")
    assert (a.kind, a.body) == ("text", "location: https://maps.google.com/?q=12.9,77.6")
    assert (b.kind, b.sender) == ("text", "Ana")


def test_deleted_by_admin_is_only_one_short_line_with_a_name():
    sentence = "This message was deleted by admin and I asked why"
    m = _one(f"Carl: {sentence}")
    assert (m.kind, m.body) == ("text", sentence)
    # The key is the one that the old parser gave: kind text and the whole text.
    old = wx._norm_text(sentence)
    import hashlib

    base = hashlib.sha256(f"wa1|202610251042|text|{old}".encode()).hexdigest()
    assert m.key == "wa1:" + hashlib.sha256(f"{base}|0".encode()).hexdigest()[:32]
    multi = _one("Carl: This message was deleted by admin Dee\nand more words")
    assert (multi.kind, multi.body) == ("text", "This message was deleted by admin Dee\nand more words")
    assert _one("Carl: This message was deleted by admin Dee").kind == "deleted"
    assert _one("Carl: This message was deleted by admin " + "D" * 65).kind == "text"
