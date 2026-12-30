"""One chat file holds 50 MB (task 7362, ``projects_ai_chat.md`` §22).

The fences (R7):

1. **One number.** The upload route, the save of a tool and the read of the
   chat hold the same 50 MB. The limits of mail, Knowledge, WhatsApp and the
   agent upload stay. ``chatUpload.test.ts`` holds the browser to the number.
2. **The route refuses early and holds little.** A larger file gets a 413 that
   says 50 MB, with no byte of it in memory. At most two large files are in
   memory at one time.
3. **A file above 25 MB reads on the large path.** The tool copies it into a
   temp file of its own, and the child reads that copy with the large caps.
   The bytes of the file never come into this process. One large read runs at
   a time, for the chat and for mail.

Run::

    uv run pytest tests/unit/test_chat_file_cap.py -v -rs
"""
from __future__ import annotations

import asyncio
import io
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("docx", reason="the harness of test_read_attachment builds files")
pytest.importorskip("pymupdf", reason="the harness of test_read_attachment builds files")

from acb_skills import attachment_child as ac
from acb_skills import attachment_text as at
from acb_skills import attachment_tools as tools
from acb_skills import chat_inputs, child_confine
from acb_skills.agent_paths import upload_dir_rel
from fastapi import HTTPException, UploadFile
from gateway.routes import workspace

from tests.unit.test_read_attachment import (
    KEY,
    SID_A,
    _attach,
    _read,
    ws,  # noqa: F401 - the fixture of the harness
)

MB = 1024 * 1024
needs_reader = pytest.mark.skipif(
    sys.platform == "linux" and child_confine.landlock_abi() < ac.LANDLOCK_ABI,
    reason="SKIPPED LOUDLY: this Linux box has no Landlock, so the real child reads nothing",
)


def _csv(size: int) -> bytes:
    head = b"name,hours\n"
    row = b"Priya,12\n"
    return head + row * ((size - len(head)) // len(row) + 1)


@pytest.fixture(autouse=True)
def _gates_free():
    yield
    for gate in (tools.LARGE_READS, tools._SLOTS):
        assert gate.acquire(timeout=60), "a read kept its slot"
        gate.release()


def _temps(monkeypatch) -> list[Path]:
    """Each temp copy that the read makes."""
    made: list[Path] = []
    real = tools._Spool.create

    def _create(self: Any) -> int:
        fd = real(self)
        made.append(self.path)
        return fd

    monkeypatch.setattr(tools._Spool, "create", _create)
    return made


def _specs(monkeypatch) -> list[dict[str, Any]]:
    """The spec of each child. The real child still runs."""
    seen: list[dict[str, Any]] = []
    real = ac._argv

    def _argv(spec: dict[str, Any]) -> list[str]:
        seen.append(dict(spec))
        return real(spec)

    monkeypatch.setattr(ac, "_argv", _argv)
    return seen


# ── 1. One number ───────────────────────────────────────────────────────────


def test_the_chat_cap_is_one_number_and_the_other_caps_stay() -> None:
    from gateway.routes.email.automation import held_card
    from gateway.routes.whatsapp_channel import files

    assert at.CHAT_MAX_FILE_BYTES == 50 * MB
    assert workspace._MAX_UPLOAD_BYTES == at.CHAT_MAX_FILE_BYTES
    assert chat_inputs.MAX_INPUT_BYTES == at.CHAT_MAX_FILE_BYTES
    # A file that uploads must also download, and must fit the large read.
    assert at.CHAT_MAX_FILE_BYTES <= workspace._MAX_FILE_BYTES <= ac.LARGE_MAX_FILE_BYTES
    assert at.MAX_FILE_BYTES == 25 * MB  # mail, Knowledge and team chats
    assert workspace._MAX_AGENT_UPLOAD_BYTES == 25 * MB  # the files of a mail rule
    assert files.MAX_BYTES["document"] == 25 * MB  # WhatsApp
    assert held_card.MAX_FILES_BYTES == 20 * MB  # the files of one mail
    assert "50 MB" in at.chat_too_large_sentence()


def test_email_and_chat_share_one_gate_of_large_reads() -> None:
    from gateway.routes.email.transport import attachments

    assert attachments._LARGE_READS is tools.LARGE_READS
    assert tools.LARGE_READ_SLOTS == 1


def test_a_mail_refuses_a_chat_file_that_is_too_large_for_it(tmp_path) -> None:
    from gateway.routes.email.transport import send

    with open(tmp_path / "big.pdf", "wb") as fh:
        fh.truncate(30 * MB)
    with pytest.raises(HTTPException) as err:
        send._read_chat_file(
            SimpleNamespace(agent="a", path="outputs/t/big.pdf"), (tmp_path, "big.pdf"),
        )
    assert err.value.status_code == 422
    assert "larger than 20 MB" in err.value.detail


# ── 2. The route ────────────────────────────────────────────────────────────


def _route(monkeypatch, tmp_path) -> SimpleNamespace:
    async def _nothing(*_a: Any, **_k: Any) -> None:
        return None

    monkeypatch.setattr(workspace, "_refuse_unless_room", _nothing)
    monkeypatch.setattr(workspace, "_mirror_gateway_write", _nothing)
    monkeypatch.setattr(workspace, "_get_workspace_path", lambda *_a: tmp_path)
    monkeypatch.setattr(workspace, "_refuse_shared_clone_write", lambda _w: None)
    return SimpleNamespace(email="a@b.test", organization_id=None)


async def test_the_route_refuses_a_larger_file_with_no_byte_of_it_read(
    monkeypatch, tmp_path,
) -> None:
    member = _route(monkeypatch, tmp_path)
    upload = UploadFile(io.BytesIO(b"x"), filename="big.pdf", size=50 * MB + 1)

    async def _no_read(*_a: Any) -> bytes:
        pytest.fail("the route read a file that is too large")

    monkeypatch.setattr(upload, "read", _no_read)
    with pytest.raises(HTTPException) as err:
        await workspace.upload_files("thread-1", [upload], member)
    assert err.value.status_code == 413
    assert err.value.detail == (
        "File 'big.pdf' is larger than 50 MB. Attach a smaller file.")


async def test_the_route_takes_a_file_of_40_mb(monkeypatch, tmp_path) -> None:
    member = _route(monkeypatch, tmp_path)
    data = b"a" * (40 * MB)
    [entry] = await workspace.upload_files(
        "thread-1", [UploadFile(io.BytesIO(data), filename="big.txt", size=len(data))], member)
    assert entry.size == len(data)
    assert (tmp_path / entry.path).stat().st_size == len(data)


async def test_two_large_files_at_most_are_in_memory(monkeypatch, tmp_path) -> None:
    member = _route(monkeypatch, tmp_path)
    live: list[int] = [0]
    most: list[int] = [0]

    async def _store(*_a: Any, **_k: Any) -> Any:
        live[0] += 1
        most[0] = max(most[0], live[0])
        await asyncio.sleep(0.05)
        live[0] -= 1
        return workspace.FileEntry(
            path="inputs/x", name="x", size=1, modified_at="", mime_type="", is_dir=False)

    monkeypatch.setattr(workspace, "store_chat_upload", _store)
    monkeypatch.setattr(workspace, "_upload_folder", lambda *_a: "inputs")

    async def _one() -> None:
        upload = UploadFile(io.BytesIO(b"x"), filename="a.txt", size=20 * MB)
        await workspace.upload_files("thread-1", [upload], member)

    await asyncio.gather(*(_one() for _ in range(6)))
    assert most[0] == workspace._LARGE_UPLOAD_SLOTS == 2


# ── 3. The read ─────────────────────────────────────────────────────────────


@needs_reader
def test_a_file_above_25_mb_reads_on_the_large_path(ws, monkeypatch) -> None:  # noqa: F811
    data = _csv(26 * MB)
    path = _attach(ws, SID_A, "hours.csv", data)
    temps, specs = _temps(monkeypatch), _specs(monkeypatch)
    out = _read(ws, SID_A, "hours.csv")
    assert out.startswith("Attachment: hours.csv (CSV")
    assert "Priya,12" in out
    [spec] = specs
    assert spec["max_file_bytes"] == ac.LARGE_MAX_FILE_BYTES
    assert spec["memory_bytes"] == ac.LARGE_MEMORY_BYTES
    # The child read a copy in a temp file, and the copy is gone.
    [temp] = temps
    assert temp.parent != path.parent and not temp.exists()


@needs_reader
def test_a_file_under_25_mb_reads_as_before(ws, monkeypatch) -> None:  # noqa: F811
    _attach(ws, SID_A, "small.csv", _csv(1000))
    temps, specs = _temps(monkeypatch), _specs(monkeypatch)
    assert "Priya,12" in _read(ws, SID_A, "small.csv")
    assert temps == []
    assert "max_file_bytes" not in specs[0]


def test_a_second_large_read_answers_busy(ws, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(tools, "_LARGE_WAIT_S", 0.2)
    monkeypatch.setattr(ac, "_argv", lambda _s: pytest.fail("a child started"))
    _attach(ws, SID_A, "hours.csv", _csv(26 * MB))
    temps = _temps(monkeypatch)
    assert tools.LARGE_READS.acquire(blocking=False)
    try:
        out = _read(ws, SID_A, "hours.csv")
    finally:
        tools.LARGE_READS.release()
    assert "Another large file is being read now" in out
    assert all(not t.exists() for t in temps)


def test_a_file_over_50_mb_is_refused_before_a_copy(ws, monkeypatch) -> None:  # noqa: F811
    monkeypatch.setattr(ac, "_argv", lambda _s: pytest.fail("a child started"))
    folder = ws / upload_dir_rel(KEY, SID_A)
    folder.mkdir(parents=True)
    with open(folder / "huge.txt", "wb") as fh:
        fh.truncate(at.CHAT_MAX_FILE_BYTES + 1)
    temps = _temps(monkeypatch)
    assert _read(ws, SID_A, "huge.txt") == at.chat_too_large_sentence()
    assert temps == []


def test_a_hand_on_of_a_large_file_is_refused(ws) -> None:  # noqa: F811
    _attach(ws, SID_A, "hours.csv", _csv(26 * MB))

    async def _go() -> Any:
        from acb_skills.write_artifact import bind_artifact_context

        bind_artifact_context(
            session_id=SID_A, agent_name="agent-h229", run_id="r",
            workspace_root=str(ws), instance=KEY,
        )
        return await tools.read_attachment_bytes("hours.csv")

    assert asyncio.run(_go()) == tools._HAND_ON_TOO_LARGE


def test_a_large_scan_says_that_it_has_no_text_layer(ws, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "attachment_ocr", True, raising=False)
    monkeypatch.setattr(
        tools, "extract_text_file",
        lambda *_a, **_k: at.Extracted(
            text="", kind="pdf", unit="page", read=3, total=3, stopped=False, limit=""),
    )
    _attach(ws, SID_A, "scan.pdf", b"%PDF-1.4\n" + b"0" * (26 * MB))
    out = _read(ws, SID_A, "scan.pdf")
    assert out == f"I could not read scan.pdf. {tools._LARGE_NO_TEXT}"


@needs_reader
async def test_the_viewer_of_a_chat_file_reads_a_grid_above_25_mb() -> None:
    data = _csv(26 * MB)
    got = await tools.table_bounded(data, ".csv", chat=True)
    assert isinstance(got, at.Table), got
    assert got.sheets[0]["rows"][1] == ["Priya", "12"]
    # Mail and task files keep their cap.
    refused = await tools.table_bounded(data, ".csv")
    assert isinstance(refused, str) and "25 MB" in refused
