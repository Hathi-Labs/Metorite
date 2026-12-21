"""Task 6227: the email assistant reads a mail attachment of more than 15 MB.

``EMAIL_LARGE_ATTACHMENT_READ_ORGS`` turns it on for each listed organization.
With it off, the text route answers 413 above 15 MB, as before. With it on:

* a file of at most 100 MB reads, and a larger one is still 413;
* the file goes to a temp file, and the feeder of the child copies it in
  chunks, so the gateway never holds it whole;
* the SAME confined child of task 6072 reads it, with larger caps that its spec
  carries, and it still refuses a file past them;
* one large read runs at a time, and a read with no slot answers busy at once;
* no bytes cache and no OCR for a large file;
* the temp file goes on success and on error;
* the text pages through ``offset``, as a small file does.

R7 fence of the flag: ``tests/unit/test_flag_reload.py`` (its reader table).

Run::

    uv run pytest tests/unit/test_email_attachment_large_read.py -v -rs
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pymupdf = pytest.importorskip("pymupdf", reason="MuPDF builds the real PDF")

from acb_common import get_settings  # noqa: E402
from acb_skills import attachment_child as ac  # noqa: E402
from acb_skills import attachment_ocr, child_confine  # noqa: E402
from acb_skills import attachment_text as at  # noqa: E402
from email_ingestion.providers import base as provider_base  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from gateway.routes.email.transport import attachments as m  # noqa: E402

from tests.unit.test_email_attachment_text import (  # noqa: E402
    ATT_ID,
    ORG_A,
    _Harness,
    _unbound,  # noqa: F401 - the autouse fixture of the harness
    _user,
)

MB = 1024 * 1024
needs_landlock = pytest.mark.skipif(
    sys.platform != "linux" or child_confine.landlock_abi() < ac.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: this box is not Linux or has no Landlock, so the real child reads nothing",
)


# ── The files ────────────────────────────────────────────────────────────────


def _text_file(size: int) -> bytes:
    """A plain text file of *size* bytes, in lines of words."""
    line = b"The quarterly figures of the north plant, line of words.\n"
    return (line * (size // len(line) + 1))[:size]


def _big_pdf(pages: int, pad: int, words: bool = True) -> bytes:
    """A PDF with *pages* pages of text, and an embedded file of *pad* bytes
    that no page draws. With *words* False the pages hold no text, as a scan."""
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page()
        if words:
            for row in range(40):
                page.insert_text(
                    (40, 40 + row * 18),
                    f"Page {n + 1} row {row + 1}: the order of steel bars for the site.",
                )
    doc.embfile_add("pad.bin", os.urandom(pad))
    return doc.tobytes()


# ── The harness ──────────────────────────────────────────────────────────────


async def _chat(**kw: Any) -> m.AttachmentTextModel:
    """The read of the chat: a request of the route, which reads large files."""
    return await m.attachment_text(ATT_ID, _user(), large_read=True, **kw)


async def _drafter(**kw: Any) -> m.AttachmentTextModel:
    """The read of the reply drafter (``draft_files._read_text``): a direct call."""
    return await m.attachment_text(ATT_ID, _user(), ocr=False, **kw)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    """Each test starts with the flag off, the large slot free, and no hold."""
    monkeypatch.setattr(get_settings(), "email_large_attachment_read_orgs", "", raising=False)
    m._READING.clear()
    yield
    m._READING.clear()
    assert m._LARGE_READS.acquire(blocking=False), "a large read kept its slot"
    m._LARGE_READS.release()


def _flag_on(monkeypatch, value: str = ORG_A) -> None:
    monkeypatch.setattr(get_settings(), "email_large_attachment_read_orgs", value, raising=False)


class _Saves:
    """A provider session whose provider can save in chunks, and a record."""

    def __init__(self, monkeypatch, harness: _Harness) -> None:
        self.saves = 0
        self.gets = 0
        self.chunks: list[int] = []
        self.on_save: BaseException | None = None
        saves = self

        class _Provider:
            async def get_attachment(self, _msg: str, _att: str) -> bytes:
                saves.gets += 1
                harness.provider_calls += 1
                return harness.payload

            async def save_attachment(
                self, _msg: str, _att: str, out: Any, *, max_bytes: int
            ) -> int:
                saves.saves += 1
                if saves.on_save is not None:
                    raise saves.on_save

                async def _parts():
                    data = harness.payload
                    for at_ in range(0, len(data), provider_base.SAVE_CHUNK):
                        saves.chunks.append(min(provider_base.SAVE_CHUNK, len(data) - at_))
                        yield data[at_ : at_ + provider_base.SAVE_CHUNK]

                return await provider_base.write_chunks(_parts(), out, max_bytes)

        @asynccontextmanager
        async def _provider_session(*_a: Any, **_k: Any):
            yield SimpleNamespace(provider=_Provider())

        monkeypatch.setattr(m, "provider_session", _provider_session)


def _temp_files(monkeypatch) -> list[Path]:
    """Record the path of each temp file that the route makes."""
    made: list[Path] = []
    real = m.tempfile.mkstemp

    def _spy(*a: Any, **k: Any) -> tuple[int, str]:
        fd, name = real(*a, **k)
        made.append(Path(name))
        return fd, name

    monkeypatch.setattr(m.tempfile, "mkstemp", _spy)
    return made


def _no_ocr(monkeypatch) -> None:
    async def _never(*_a: Any, **_k: Any) -> Any:
        pytest.fail("a large file went to OCR")

    monkeypatch.setattr(attachment_ocr, "ocr_bounded", _never)


# ── 1. The flag and the caps ─────────────────────────────────────────────────


class TestTheFlag:
    async def test_flag_off_a_16_mb_file_is_413_as_before(self, monkeypatch) -> None:
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        saves = _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413
        assert "15 MB" in err.value.detail
        assert (saves.saves, saves.gets, h.redis.calls) == (0, 0, [])

    async def test_flag_off_bytes_over_15_mb_are_413_as_before(self, monkeypatch) -> None:
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB), size=10)
        _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413
        assert "15 MB" in err.value.detail

    async def test_flag_on_for_another_org_is_413(self, monkeypatch) -> None:
        _flag_on(monkeypatch, "22222222-2222-4222-8222-222222222222")
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413

    async def test_flag_on_over_100_mb_is_413_before_the_fetch(self, monkeypatch) -> None:
        _flag_on(monkeypatch, "*")
        h = _Harness(
            monkeypatch, filename="big.pdf", payload=b"x", size=m.MAX_LARGE_TEXT_INPUT_BYTES + 1
        )
        saves = _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413
        assert "100 MB" in err.value.detail
        assert (saves.saves, saves.gets, h.redis.calls) == (0, 0, [])

    async def test_flag_on_a_save_past_the_cap_is_413(self, monkeypatch) -> None:
        """The stored size said 16 MB, and the provider sent more than the cap."""
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "MAX_LARGE_TEXT_INPUT_BYTES", 17 * MB)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(18 * MB), size=16 * MB)
        _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413
        assert made and not any(p.exists() for p in made)

    async def test_flag_on_wrong_size_bytes_over_the_cap_are_413(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "MAX_LARGE_TEXT_INPUT_BYTES", 16 * MB)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(17 * MB), size=10)
        _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 413

    def test_the_reader_fails_closed(self, monkeypatch) -> None:
        assert not m.large_read_on(ORG_A)
        _flag_on(monkeypatch)
        assert m.large_read_on(ORG_A) and m.large_read_on(ORG_A.upper())
        assert not m.large_read_on(None) and not m.large_read_on("")
        _flag_on(monkeypatch, "*")
        assert m.large_read_on("33333333-3333-4333-8333-333333333334")

        def _broken() -> Any:
            raise RuntimeError("no settings")

        monkeypatch.setattr("acb_common.get_settings", _broken)
        assert not m.large_read_on(ORG_A)


# ── 2. The large read through the route ──────────────────────────────────────


@needs_landlock
class TestTheLargeRead:
    async def test_flag_on_a_16_mb_file_reads(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        _no_ocr(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        saves = _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        got = await _chat()
        assert got.kind == "txt", got.reason
        assert got.text.startswith("The quarterly figures")
        assert saves.saves == 1 and saves.gets == 0
        assert max(saves.chunks) <= provider_base.SAVE_CHUNK
        # No bytes cache at all: no read and no write of the binary pool.
        assert h.redis.calls == []
        assert len(made) == 1 and not made[0].exists()

    async def test_flag_on_wrong_size_bytes_read_through_the_large_path(
        self,
        monkeypatch,
    ) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB), size=10)
        saves = _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        got = await _chat()
        assert got.kind == "txt"
        assert saves.gets == 1 and saves.saves == 0
        assert len(made) == 1 and not made[0].exists()
        writes = [c for c in h.redis.calls if c[0] == "setex"]
        assert writes == [], "a file over 15 MB went into the bytes cache"

    async def test_a_40_mb_pdf_reads_in_parts(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        _no_ocr(monkeypatch)
        data = _big_pdf(pages=60, pad=40 * MB)
        assert len(data) > 40 * MB
        h = _Harness(monkeypatch, filename="drawings.pdf", payload=data)
        saves = _Saves(monkeypatch, h)
        started = time.monotonic()
        first = await _chat()
        assert time.monotonic() - started < 45
        assert first.kind == "pdf", first.reason
        assert first.text.startswith("[Page 1]\nPage 1 row 1")
        assert first.truncated and first.next_offset == m.MAX_TEXT_OUTPUT_CHARS
        # The next part comes from the text cache, with no second download.
        second = await _chat(offset=first.next_offset)
        assert second.offset == first.next_offset and second.text
        assert saves.saves == 1
        assert h.redis.calls == []

    async def test_a_large_scan_has_no_text_layer_and_no_ocr(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        _no_ocr(monkeypatch)
        data = _big_pdf(pages=3, pad=16 * MB, words=False)
        h = _Harness(monkeypatch, filename="scan.pdf", payload=data)
        _Saves(monkeypatch, h)
        got = await _chat()
        assert got.kind == "no_text"
        assert got.reason == m._LARGE_NO_TEXT_REASON
        assert "too large to OCR" in got.reason


# ── 3. The slot, the temp file and the faults ────────────────────────────────


class TestTheSlot:
    async def test_a_busy_slot_answers_busy_and_does_not_hang(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "LARGE_READ_WAIT_S", 0.3)
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        saves = _Saves(monkeypatch, h)
        assert m._LARGE_READS.acquire(blocking=False)
        try:
            started = time.monotonic()
            got = await _chat()
            took = time.monotonic() - started
        finally:
            m._LARGE_READS.release()
        assert got.kind == "busy"
        assert got.reason == m._LARGE_BUSY_REASON
        assert "Try again in a minute" in got.reason
        assert took < 2.0
        assert saves.saves == 0
        assert not m._READING, "the hold of the member stayed taken"

    async def test_a_read_waits_for_a_slot_that_frees_soon(self, monkeypatch) -> None:
        monkeypatch.setattr(m, "LARGE_READ_WAIT_S", 2.0)
        assert m._LARGE_READS.acquire(blocking=False)
        loop = asyncio.get_running_loop()
        loop.call_later(0.3, m._LARGE_READS.release)
        assert await m._large_slot()
        m._LARGE_READS.release()


class TestTheTempFile:
    async def test_it_goes_when_the_download_fails(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        saves = _Saves(monkeypatch, h)
        saves.on_save = RuntimeError("provider down")
        made = _temp_files(monkeypatch)
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 502
        assert len(made) == 1 and not made[0].exists()
        assert not m._READING

    async def test_it_goes_when_the_parse_fails(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        seen: list[tuple[bool, int]] = []

        async def _boom(
            path: Path, size: int, suffix: str, *, on_worker_done=None, seconds=None
        ) -> Any:
            # The contract of parse_large_bounded: on_worker_done runs, also on a raise.
            seen.append((Path(path).exists(), size))
            on_worker_done()
            raise RuntimeError("parse bug")

        monkeypatch.setattr(m, "parse_large_bounded", _boom)
        with pytest.raises(RuntimeError):
            await _chat()
        assert seen == [(True, 16 * MB)]
        assert len(made) == 1 and not made[0].exists()

    async def test_a_large_read_takes_the_bytes_cache_never(self, monkeypatch) -> None:
        """A fake parse: the route gives the path and the size, never bytes."""
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        _Saves(monkeypatch, h)
        _no_ocr(monkeypatch)
        got_args: list[Any] = []

        async def _fake(
            path: Path, size: int, suffix: str, *, on_worker_done=None, seconds=None
        ) -> Any:
            got_args.append((type(path), size, suffix, Path(path).stat().st_size))
            if on_worker_done is not None:
                on_worker_done()
            return at.Extracted(
                text="hello", kind="txt", unit="line", read=1, total=1, stopped=False
            )

        monkeypatch.setattr(m, "parse_large_bounded", _fake)
        monkeypatch.setattr(m, "parse_bounded", lambda *_a, **_k: pytest.fail("small parse"))
        got = await _chat()
        assert got.text == "hello"
        assert got_args == [(type(Path("x")), 16 * MB, ".txt", 16 * MB)]
        assert h.redis.calls == []


# ── 4. The child and its feeder ──────────────────────────────────────────────


class _Stdin:
    def __init__(self) -> None:
        self.writes: list[int] = []
        self.data = io.BytesIO()
        self.closed = False

    def write(self, chunk: bytes) -> int:
        self.writes.append(len(chunk))
        self.data.write(chunk)
        return len(chunk)

    def close(self) -> None:
        self.closed = True


class TestTheFeeder:
    def test_a_path_is_fed_in_chunks(self, tmp_path) -> None:
        body = os.urandom(3 * attachment_ocr.FEED_CHUNK + 17)
        path = tmp_path / "file.bin"
        path.write_bytes(body)
        stdin = _Stdin()
        attachment_ocr._feed_blocking(stdin, path)
        assert stdin.closed
        assert stdin.data.getvalue() == body
        assert max(stdin.writes) <= attachment_ocr.FEED_CHUNK
        assert len(stdin.writes) == 4

    def test_bytes_are_fed_as_before(self) -> None:
        stdin = _Stdin()
        attachment_ocr._feed_blocking(stdin, b"abc")
        assert stdin.writes == [3] and stdin.closed

    def test_a_child_that_stopped_reading_is_no_error(self, tmp_path) -> None:
        path = tmp_path / "file.bin"
        path.write_bytes(b"x" * 10)

        class _Gone(_Stdin):
            def write(self, chunk: bytes) -> int:
                raise BrokenPipeError

        stdin = _Gone()
        attachment_ocr._feed_blocking(stdin, path)
        assert stdin.closed


class TestTheSpec:
    def _specs(self, monkeypatch) -> list[dict[str, Any]]:
        import json

        specs: list[dict[str, Any]] = []
        code = 'import sys; sys.stdin.buffer.read(); print(\'{"fault": "failed"}\')'

        def _argv(spec: dict[str, Any]) -> list[str]:
            specs.append(json.loads(json.dumps(spec)))
            return [sys.executable, "-I", "-c", code]

        monkeypatch.setattr(ac, "_argv", _argv)
        return specs

    def test_the_small_spec_is_as_before(self, monkeypatch) -> None:
        specs = self._specs(monkeypatch)
        with pytest.raises(at.AttachmentRefused):
            ac.extract_text(b"hello", ".txt")
        assert specs == [
            {
                "op": "text",
                "suffix": ".txt",
                "seconds": at.DEADLINE_SECONDS,
                "memory_bytes": ac.MEMORY_BYTES,
                "cpu_seconds": ac.CPU_SECONDS,
                "landlock_abi": ac.LANDLOCK_ABI,
            }
        ]
        assert at.MAX_FILE_BYTES == 25 * MB

    def test_the_large_spec_carries_the_larger_caps(self, monkeypatch, tmp_path) -> None:
        specs = self._specs(monkeypatch)
        path = tmp_path / "f.txt"
        path.write_bytes(b"hello")
        with pytest.raises(at.AttachmentRefused):
            ac.extract_text_file(path, 5, ".txt")
        assert specs == [
            {
                "op": "text",
                "suffix": ".txt",
                "seconds": ac.LARGE_DEADLINE_SECONDS,
                "memory_bytes": ac.LARGE_MEMORY_BYTES,
                "cpu_seconds": ac.LARGE_CPU_SECONDS,
                "landlock_abi": ac.LANDLOCK_ABI,
                "max_file_bytes": ac.LARGE_MAX_FILE_BYTES,
            }
        ]
        assert ac.LARGE_MEMORY_BYTES > ac.MEMORY_BYTES
        assert ac.LARGE_CPU_SECONDS > ac.CPU_SECONDS

    def test_a_file_over_the_large_cap_starts_no_child(self, monkeypatch, tmp_path) -> None:
        monkeypatch.setattr(ac, "_argv", lambda _s: pytest.fail("a child started"))
        path = tmp_path / "f.txt"
        path.write_bytes(b"x")
        with pytest.raises(at.AttachmentRefused, match="at most 100 MB"):
            ac.extract_text_file(path, ac.LARGE_MAX_FILE_BYTES + 1, ".txt")
        with pytest.raises(at.AttachmentRefused):
            ac.extract_text_file(path, 1, ".exe")


@needs_landlock
class TestTheRealChild:
    def test_the_child_reads_past_25_mb_only_on_the_large_path(self, tmp_path) -> None:
        body = _text_file(at.MAX_FILE_BYTES + MB)
        with pytest.raises(at.AttachmentRefused, match="at most 25 MB"):
            ac.extract_text(body, ".txt")
        path = tmp_path / "big.txt"
        path.write_bytes(body)
        got = ac.extract_text_file(path, len(body), ".txt")
        assert got.kind == "txt" and got.text.startswith("The quarterly figures")

    def test_the_child_refuses_past_the_cap_of_its_spec(self, monkeypatch, tmp_path) -> None:
        """The child itself stops at ``max_file_bytes``, whatever the parent said."""
        monkeypatch.setitem(ac.LARGE_LIMITS, "max_file_bytes", MB)
        path = tmp_path / "big.txt"
        path.write_bytes(_text_file(2 * MB))
        with pytest.raises(at.AttachmentRefused) as err:
            ac.extract_text_file(path, 10, ".txt")
        assert str(err.value) == at.too_large_sentence()


# ── 5. The Gmail decoder and the chunk writer ────────────────────────────────


async def _chunks(data: bytes, size: int):
    for at_ in range(0, len(data), size):
        yield data[at_ : at_ + size]


class TestTheProviderSave:
    @pytest.mark.parametrize("size", [1, 3, 7, 64, 4096])
    async def test_the_base64_field_decodes_in_parts(self, size) -> None:
        import base64

        body = os.urandom(10_000)
        answer = (
            b'{\n  "attachmentId": "ANGjdJ8x-long_id",\n  "size": 10000,\n  "data": "'
            + base64.urlsafe_b64encode(body)
            + b'"\n}'
        )
        out = b"".join([p async for p in provider_base.base64_field(_chunks(answer, size), "data")])
        assert out == body

    async def test_a_missing_field_raises(self) -> None:
        with pytest.raises(ValueError):
            async for _ in provider_base.base64_field(_chunks(b'{"size": 3}', 4), "data"):
                pass
        with pytest.raises(ValueError):
            async for _ in provider_base.base64_field(_chunks(b'{"data": "QUJD', 4), "data"):
                pass

    async def test_write_chunks_stops_past_the_cap(self) -> None:
        out = io.BytesIO()
        with pytest.raises(provider_base.ProviderFileRefused) as err:
            await provider_base.write_chunks(_chunks(b"x" * 100, 10), out, 55)
        assert err.value.status == 413
        assert len(out.getvalue()) <= 55
        out = io.BytesIO()
        assert await provider_base.write_chunks(_chunks(b"y" * 100, 10), out, 100) == 100


# ── 6. Review round 1: only the chat reads large, within one budget ──────────


def _slot_free() -> bool:
    if not m._LARGE_READS.acquire(blocking=False):
        return False
    m._LARGE_READS.release()
    return True


class TestOnlyTheChatReadsLarge:
    """The reply drafter calls the route directly, and keeps the 413 of main."""

    async def test_the_drafter_gets_413_for_a_20_mb_row(self, monkeypatch) -> None:
        _flag_on(monkeypatch, "*")
        h = _Harness(monkeypatch, filename="big.pdf", payload=b"x", size=20 * MB)
        saves = _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        with pytest.raises(HTTPException) as err:
            await _drafter()
        assert err.value.status_code == 413
        assert "15 MB" in err.value.detail
        assert (saves.saves, saves.gets, made, h.redis.calls) == (0, 0, [], [])
        assert _slot_free()

    async def test_a_direct_call_with_no_keyword_gets_413(self, monkeypatch) -> None:
        _flag_on(monkeypatch, "*")
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=20 * MB)
        saves = _Saves(monkeypatch, h)
        with pytest.raises(HTTPException) as err:
            await m.attachment_text(ATT_ID, _user())
        assert err.value.status_code == 413
        assert saves.saves == 0

    async def test_the_drafter_gets_413_for_wrong_size_bytes(self, monkeypatch) -> None:
        _flag_on(monkeypatch, "*")
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB), size=10)
        _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        with pytest.raises(HTTPException) as err:
            await _drafter()
        assert err.value.status_code == 413
        assert "15 MB" in err.value.detail
        assert made == [] and _slot_free()

    def test_no_request_can_set_the_large_read(self) -> None:
        from fastapi import FastAPI

        app = FastAPI()
        app.include_router(m.router)
        names = {
            p["name"]
            for path in app.openapi()["paths"].values()
            for op in path.values()
            for p in op.get("parameters", [])
        }
        assert "large_read" not in names and "ocr" not in names


class TestTheBudget:
    """One deadline from the start of the route bounds the slot, the fetch and the parse."""

    def test_the_budget_ends_inside_the_tool_timeout(self) -> None:
        assert m.LARGE_ROUTE_BUDGET_S + m._LARGE_PARSE_MARGIN_S <= 55
        assert m.LARGE_MIN_PARSE_S < ac.LARGE_DEADLINE_SECONDS

    async def test_no_time_left_starts_nothing(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "LARGE_ROUTE_BUDGET_S", m.LARGE_MIN_PARSE_S - 1)
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        saves = _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        got = await _chat()
        assert (got.kind, got.reason) == ("busy", m._LARGE_SLOW_REASON)
        assert "Try again in a minute" in got.reason
        assert (saves.saves, made) == (0, [])
        assert _slot_free() and not m._READING

    async def test_a_slow_fetch_leaves_too_little_for_the_parse(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "LARGE_MIN_PARSE_S", 0.5)
        monkeypatch.setattr(m, "LARGE_ROUTE_BUDGET_S", 3.0)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        saves = _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        real = m._save_large

        async def _slow(*a: Any, **k: Any) -> int:
            await asyncio.sleep(0.8)
            return await real(*a, **k)

        monkeypatch.setattr(m, "_save_large", _slow)
        monkeypatch.setattr(
            m, "parse_large_bounded", lambda *_a, **_k: pytest.fail("a parse started")
        )
        got = await _chat()
        assert (got.kind, got.reason) == ("busy", m._LARGE_SLOW_REASON)
        assert saves.saves == 1
        assert len(made) == 1 and not made[0].exists()
        assert _slot_free() and not m._READING

    async def test_the_fetch_gets_what_is_left(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        monkeypatch.setattr(m, "LARGE_ROUTE_BUDGET_S", m.LARGE_MIN_PARSE_S + 0.3)
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)

        async def _never(*_a: Any, **_k: Any) -> int:
            await asyncio.sleep(30)
            return 0

        class _Provider:
            save_attachment = staticmethod(_never)

        @asynccontextmanager
        async def _session(*_a: Any, **_k: Any):
            yield SimpleNamespace(provider=_Provider())

        monkeypatch.setattr(m, "provider_session", _session)
        started = time.monotonic()
        with pytest.raises(HTTPException) as err:
            await _chat()
        assert err.value.status_code == 504
        assert time.monotonic() - started < 2.0
        assert len(made) == 1 and not made[0].exists()
        assert _slot_free() and not m._READING

    async def test_the_parse_gets_what_is_left(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        _Saves(monkeypatch, h)
        got_s: list[float] = []

        async def _fake(
            path: Path, size: int, suffix: str, *, on_worker_done=None, seconds=None
        ) -> Any:
            got_s.append(seconds)
            on_worker_done()
            return at.Extracted(text="hi", kind="txt", unit="line", read=1, total=1, stopped=False)

        monkeypatch.setattr(m, "parse_large_bounded", _fake)
        assert (await _chat()).text == "hi"
        [seconds] = got_s
        assert m.LARGE_MIN_PARSE_S <= seconds <= ac.LARGE_DEADLINE_SECONDS


class TestTheCancel:
    """A cancelled read frees its slot and its temp file."""

    async def test_a_cancel_in_the_fetch(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=b"x", size=16 * MB)
        made = _temp_files(monkeypatch)
        started = asyncio.Event()

        async def _hang(*_a: Any, **_k: Any) -> int:
            started.set()
            await asyncio.sleep(30)
            return 0

        class _Provider:
            save_attachment = staticmethod(_hang)

        @asynccontextmanager
        async def _session(*_a: Any, **_k: Any):
            yield SimpleNamespace(provider=_Provider())

        monkeypatch.setattr(m, "provider_session", _session)
        assert h is not None
        task = asyncio.ensure_future(_chat())
        await asyncio.wait_for(started.wait(), 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(made) == 1 and not made[0].exists()
        assert _slot_free() and not m._READING

    async def test_a_cancel_in_the_parse(self, monkeypatch) -> None:
        _flag_on(monkeypatch)
        h = _Harness(monkeypatch, filename="big.txt", payload=_text_file(16 * MB))
        _Saves(monkeypatch, h)
        made = _temp_files(monkeypatch)
        # A child that takes the file and never answers, in place of the worker.
        code = "import sys, time; sys.stdin.buffer.read(); time.sleep(30)"
        children: list[dict[str, Any]] = []

        def _argv(spec: dict[str, Any]) -> list[str]:
            children.append(spec)
            return [sys.executable, "-I", "-c", code]

        monkeypatch.setattr(ac, "_argv", _argv)
        task = asyncio.ensure_future(_chat())
        for _ in range(100):
            if children:
                break
            await asyncio.sleep(0.05)
        assert children and children[0]["max_file_bytes"] == ac.LARGE_MAX_FILE_BYTES
        await asyncio.sleep(0.3)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        for _ in range(100):  # the worker thread gives the slot back when its child ends
            if _slot_free():
                break
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.05)  # the hold release runs on the loop
        assert _slot_free() and not m._READING
        assert len(made) == 1 and not made[0].exists()


class TestTheChildDoor:
    def test_only_a_path_gets_the_large_caps(self, monkeypatch, tmp_path) -> None:
        specs: list[dict[str, Any]] = []
        code = 'import sys; sys.stdin.buffer.read(); print(\'{"fault": "failed"}\')'

        def _argv(spec: dict[str, Any]) -> list[str]:
            specs.append(dict(spec))
            return [sys.executable, "-I", "-c", code]

        monkeypatch.setattr(ac, "_argv", _argv)
        path = tmp_path / "f.txt"
        path.write_bytes(b"hello")
        for data in (str(path), path):
            with pytest.raises(at.AttachmentRefused):
                ac._read("text", data, ".txt", 5)
        assert "max_file_bytes" not in specs[0]
        assert specs[0]["memory_bytes"] == ac.MEMORY_BYTES
        assert specs[1]["max_file_bytes"] == ac.LARGE_MAX_FILE_BYTES

    def test_the_parse_seconds_reach_the_spec(self, monkeypatch, tmp_path) -> None:
        specs: list[dict[str, Any]] = []
        code = 'import sys; sys.stdin.buffer.read(); print(\'{"fault": "failed"}\')'
        monkeypatch.setattr(
            ac, "_argv", lambda spec: specs.append(dict(spec)) or [sys.executable, "-I", "-c", code]
        )
        path = tmp_path / "f.txt"
        path.write_bytes(b"hello")
        for seconds in (12.0, 500.0):
            with pytest.raises(at.AttachmentRefused):
                ac.extract_text_file(path, 5, ".txt", seconds)
        assert [s["seconds"] for s in specs] == [12.0, ac.LARGE_DEADLINE_SECONDS]
