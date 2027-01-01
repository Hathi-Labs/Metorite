"""Task 7315 point 1: a repeated Outlook draft save keeps each file one time.

``update_draft`` adds the files one at a time. A save can stop after some of
them, and the composer then sends all of them again. The draft must end with
each file one time. The save reads the files of the draft first, and it adds
only the ones that are not there. It deletes nothing.

The fake below is a small Graph draft. No real account is used.

Run::

    uv run pytest tests/unit/test_outlook_draft_files_once.py -v
"""
from __future__ import annotations

import base64
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from email_ingestion.providers.base import ProviderAttachmentFailed
from email_ingestion.providers.outlook import OutlookProvider

FILE_TYPE = "#microsoft.graph.fileAttachment"


def _file(name: str, content: bytes) -> dict[str, Any]:
    return {"filename": name, "content": content, "mime_type": "text/plain"}


def _resp(status: int, body: Any = None, content: bytes = b"") -> SimpleNamespace:
    return SimpleNamespace(
        status_code=status, headers={}, content=content,
        json=lambda: body if body is not None else {},
        raise_for_status=lambda: None)


class _Draft:
    """The files of one Graph draft, behind a client double.

    ``stop_at`` names a file whose POST raises. ``lands`` says that Graph
    took that file first, as after a time limit."""

    def __init__(self, held: list[tuple[str, bytes]] | None = None,
                 page: int = 100) -> None:
        self.files: list[dict[str, Any]] = []
        for name, content in held or []:
            self._add(name, content)
        self.page = page
        self.stop_at: str | None = None
        self.lands = False
        self.list_status = 200
        self.read_status = 200
        self.reads: list[str] = []
        self.client = AsyncMock()
        self.client.post.side_effect = self._post
        self.client.get.side_effect = self._get
        self.client.patch.return_value = _resp(200)

    def _add(self, name: str, content: bytes, inline: bool = False) -> None:
        self.files.append({
            "@odata.type": FILE_TYPE, "id": f"att-{len(self.files)}",
            "name": name, "content": content, "isInline": inline,
            # Graph can count more than the bytes.
            "size": len(content) + 300})

    async def _post(self, url: str, **kw: Any) -> Any:
        body = kw["json"]
        content = base64.b64decode(body["contentBytes"])
        if body["name"] == self.stop_at:
            if self.lands:
                self._add(body["name"], content)
            raise httpx.ReadTimeout("slow")
        self._add(body["name"], content)
        return _resp(201, {"id": self.files[-1]["id"]})

    async def _get(self, url: str, **_kw: Any) -> Any:
        if url.endswith("/$value"):
            att_id = url.split("/")[-2]
            found = next(f for f in self.files if f["id"] == att_id)
            self.reads.append(att_id)
            return _resp(self.read_status, content=found["content"])
        start = int(url.rsplit("skip=", 1)[1]) if "skip=" in url else 0
        rows = [{k: v for k, v in f.items() if k != "content"}
                for f in self.files[start:start + self.page]]
        body: dict[str, Any] = {"value": rows}
        if start + self.page < len(self.files):
            body["@odata.nextLink"] = f"https://graph.test/next?skip={start + self.page}"
        return _resp(self.list_status, body)

    def held(self) -> list[tuple[str, bytes]]:
        return sorted((f["name"], f["content"]) for f in self.files)

    async def save(self, files: list[dict[str, Any]] | None) -> None:
        p = OutlookProvider({"access_token": "t", "refresh_token": "r"})
        p._http = self.client
        await p.update_draft("draft-1", body_text="b", attachments=files)


THREE = [_file("a.txt", b"one"), _file("b.txt", b"two"), _file("c.txt", b"six")]
EACH_ONCE = sorted((f["filename"], f["content"]) for f in THREE)


async def _stop_then_save(draft: _Draft, files: list[dict[str, Any]],
                          stop_at: str, *, lands: bool = False) -> None:
    draft.stop_at, draft.lands = stop_at, lands
    with pytest.raises(ProviderAttachmentFailed):
        await draft.save(files)
    draft.stop_at = None
    await draft.save(files)


@pytest.mark.parametrize("lands", [False, True], ids=["lost", "landed_late"])
async def test_a_save_after_a_stop_keeps_each_file_one_time(lands: bool) -> None:
    draft = _Draft()
    await _stop_then_save(draft, THREE, "c.txt", lands=lands)
    assert draft.held() == EACH_ONCE
    draft.client.delete.assert_not_called()


async def test_two_equal_files_of_one_save_stay_two() -> None:
    draft = _Draft()
    files = [_file("a.txt", b"one"), _file("a.txt", b"one"), _file("c.txt", b"six")]
    await _stop_then_save(draft, files, "c.txt")
    assert draft.held() == sorted((f["filename"], f["content"]) for f in files)


async def test_the_second_of_two_equal_files_goes_up_after_a_stop() -> None:
    draft = _Draft(held=[("a.txt", b"one")])
    await draft.save([_file("a.txt", b"one"), _file("a.txt", b"one")])
    assert draft.held() == [("a.txt", b"one"), ("a.txt", b"one")]


async def test_a_file_of_one_name_and_size_with_other_bytes_goes_up() -> None:
    draft = _Draft(held=[("a.txt", b"old")])
    await draft.save([_file("a.txt", b"new")])
    assert draft.held() == [("a.txt", b"new"), ("a.txt", b"old")]
    draft.client.delete.assert_not_called()


async def test_an_inline_picture_is_not_taken_for_the_file() -> None:
    draft = _Draft()
    draft._add("a.png", b"one", inline=True)
    await draft.save([_file("a.png", b"one")])
    assert len(draft.files) == 2


async def test_each_page_of_the_list_is_read() -> None:
    draft = _Draft(held=[("x.txt", b"x"), ("a.txt", b"one")], page=1)
    await draft.save([_file("a.txt", b"one")])
    assert draft.held() == [("a.txt", b"one"), ("x.txt", b"x")]


async def test_a_list_that_fails_stops_the_save_and_adds_nothing() -> None:
    draft = _Draft()
    draft.list_status = 503
    with pytest.raises(ProviderAttachmentFailed):
        await draft.save(THREE)
    draft.client.post.assert_not_called()


async def test_a_read_of_a_file_that_fails_stops_the_save_and_adds_nothing() -> None:
    draft = _Draft(held=[("a.txt", b"one")])
    draft.read_status = 503
    with pytest.raises(ProviderAttachmentFailed):
        await draft.save(THREE)
    draft.client.post.assert_not_called()


async def test_only_a_file_of_the_same_name_and_a_near_size_is_read() -> None:
    draft = _Draft(held=[("a.txt", b"x" * 200_000), ("z.txt", b"one"),
                         ("a.txt", b"one")])
    await draft.save([_file("a.txt", b"one")])
    assert draft.reads == ["att-2"]
    draft.client.post.assert_not_called()


async def test_a_save_with_no_file_reads_no_list() -> None:
    draft = _Draft()
    await draft.save(None)
    draft.client.get.assert_not_called()
