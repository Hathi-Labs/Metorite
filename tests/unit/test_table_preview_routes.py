"""FV-1 (task 5763) — ``?format=table`` on the three file routes of the viewer.

R7 fences named here:

* ``table-route-auth`` (:class:`TestTheWorkspaceRoute`, :class:`TestTheArtifactsRoute`,
  :class:`TestTheEmailRoute`). The preview has the download's access: an
  anonymous caller is refused, a blocked path and another member's agent are
  a 404, and an attachment that the caller does not own is the 404 of the
  download.
* ``table-route-shape``. The cut is right, a refusal is a 422 with the
  sentence of the reader, and the bytes of the download are not changed.

Run::

    uv run pytest tests/unit/test_table_preview_routes.py -v
"""
from __future__ import annotations

import contextlib
import functools
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import get_current_user, require_authenticated
from acb_auth.roles import UserContext, UserRole
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes import workspace
from gateway.routes.email.transport import attachments as att

from tests.unit import _xlsx_build as xb
from tests.unit._xlsx_build import inline, num, row
from tests.unit.test_attachment_formats import _deck, _paras, _slide

ANON = UserContext(email=None, role=UserRole.EMPLOYEE)
MEMBER = UserContext(email="a@fracktal.in", role=UserRole.EMPLOYEE)


def _client(router, user: UserContext) -> TestClient:
    app = FastAPI(dependencies=[require_authenticated(public=frozenset())])
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app)


@functools.cache  # the zip holds the time in 2 s steps, so two builds can differ (task 6455)
def _book() -> bytes:
    one = xb.sheet(row(1, inline("A1", "Item") + inline("B1", "Qty")) + row(2, inline("A2", "Nozzle") + num("B2", 4)))
    return xb.workbook([("Parts", one), ("Blank", xb.sheet(""))])


@pytest.fixture
def ws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "ws"
    (root / "outputs").mkdir(parents=True)
    (root / "outputs" / "parts.xlsx").write_bytes(_book())
    (root / "outputs" / "big.csv").write_text(
        "\n".join(f"{n},x" for n in range(1, 1501)), encoding="utf-8")
    (root / "outputs" / "deck.pptx").write_bytes(_deck([_slide(_paras("Title", "Point"))]))
    (root / "outputs" / "fake.xlsx").write_bytes(b"not a zip at all")
    (root / "outputs" / "page.docx").write_bytes(b"PK\x03\x04")
    (root / ".env").write_text("A=1", encoding="utf-8")
    monkeypatch.setattr(workspace, "_get_workspace_path", lambda sid, email, organization_id: root)

    async def _no_store(*_a: object, **_k: object) -> bool:
        return False

    monkeypatch.setattr(workspace, "_faultin_from_store", _no_store)

    class _Room:
        can_read = can_send = True

    async def _in_room(*_a: object, **_k: object) -> _Room:
        return _Room()

    monkeypatch.setattr(workspace, "_room_for", _in_room)
    monkeypatch.setattr(workspace, "_discover_agent_workspaces", lambda email: {"mine": root})
    return root


def _get(client: TestClient, path: str, **extra: str):
    return client.get("/agent/workspace/s1/file", params={"path": path, "format": "table", **extra})


class TestTheWorkspaceRoute:
    def test_a_workbook_comes_as_sheets(self, ws: Path) -> None:
        res = _get(_client(workspace.router, MEMBER), "outputs/parts.xlsx")
        assert res.status_code == 200
        body = res.json()
        assert [s["name"] for s in body["sheets"]] == ["Parts", "Blank"]
        assert body["sheets"][0]["rows"] == [["Item", "Qty"], ["Nozzle", "4"]]
        assert body["sheets"][1]["rows"] == []
        assert body["stopped"] is False

    def test_the_cut_is_1000_rows_and_the_total_is_kept(self, ws: Path) -> None:
        sheet = _get(_client(workspace.router, MEMBER), "outputs/big.csv").json()["sheets"][0]
        assert len(sheet["rows"]) == 1000
        assert (sheet["total_rows"], sheet["cut"]) == (1500, True)

    def test_a_refusal_is_a_422_with_the_sentence(self, ws: Path) -> None:
        res = _get(_client(workspace.router, MEMBER), "outputs/fake.xlsx")
        assert res.status_code == 422
        assert "Excel workbook" in res.json()["detail"]

    def test_another_type_is_a_422(self, ws: Path) -> None:
        assert _get(_client(workspace.router, MEMBER), "outputs/page.docx").status_code == 422

    def test_a_blocked_path_is_a_404(self, ws: Path) -> None:
        assert _get(_client(workspace.router, MEMBER), ".env").status_code == 404

    def test_a_path_outside_the_workspace_is_refused(self, ws: Path) -> None:
        res = _get(_client(workspace.router, MEMBER), "../outside.xlsx")
        assert res.status_code in (400, 404)

    def test_a_missing_file_is_a_404(self, ws: Path) -> None:
        assert _get(_client(workspace.router, MEMBER), "outputs/none.xlsx").status_code == 404

    def test_an_anonymous_caller_is_refused(self, ws: Path) -> None:
        assert _get(_client(workspace.router, ANON), "outputs/parts.xlsx").status_code in (401, 403)

    def test_the_download_still_sends_the_raw_bytes(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/workspace/s1/file", params={"path": "outputs/parts.xlsx"})
        assert res.status_code == 200 and res.content == _book()

    def test_an_unknown_format_is_a_422(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/workspace/s1/file", params={"path": "outputs/parts.xlsx", "format": "zip"})
        assert res.status_code == 422


class TestTheArtifactsRoute:
    def test_a_workbook_comes_as_sheets(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/artifacts/file", params={"agent": "mine", "path": "outputs/parts.xlsx", "format": "table"})
        assert res.status_code == 200
        assert res.json()["sheets"][0]["name"] == "Parts"

    def test_another_agent_is_a_404(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/artifacts/file", params={"agent": "theirs", "path": "outputs/parts.xlsx", "format": "table"})
        assert res.status_code == 404

    def test_the_raw_download_is_unchanged(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/artifacts/file", params={"agent": "mine", "path": "outputs/parts.xlsx"})
        assert res.content == _book()


class TestTheEmailRoute:
    @pytest.fixture
    def owned(self, monkeypatch: pytest.MonkeyPatch):
        state: dict[str, object] = {"content": _book(), "name": "parts.xlsx", "error": None}

        @contextlib.asynccontextmanager
        async def _session():
            yield object()

        async def _fetch(db, attachment_id, user):
            if state["error"] is not None:
                raise state["error"]  # type: ignore[misc]
            row_ = SimpleNamespace(filename=state["name"], mime_type=state.get("mime"))
            return att._OwnedAttachment(row=row_, content=state["content"], cached=False)

        monkeypatch.setattr(att, "_tenant_session", _session)
        monkeypatch.setattr(att, "_fetch_owned_attachment", _fetch)
        return state

    async def _call(self, fmt: str | None = "table"):
        return await att.download_attachment("a1", MEMBER, fmt)

    async def test_a_workbook_comes_as_sheets(self, owned) -> None:
        res = await self._call()
        assert res.status_code == 200
        assert json.loads(res.body)["sheets"][0]["rows"][1] == ["Nozzle", "4"]

    async def test_a_file_the_caller_does_not_own_is_a_404(self, owned) -> None:
        owned["error"] = HTTPException(status_code=404, detail="Attachment not found")
        with pytest.raises(HTTPException) as err:
            await self._call()
        assert err.value.status_code == 404

    async def test_a_refusal_is_a_422_with_the_sentence(self, owned) -> None:
        owned["content"] = b"not a zip"
        res = await self._call()
        assert res.status_code == 422 and "Excel workbook" in json.loads(res.body)["detail"]

    async def test_a_name_with_no_suffix_reads_by_its_type(self, owned) -> None:
        owned["name"] = None
        owned["mime"] = "text/csv"
        owned["content"] = b"a,b\n1,2\n"
        res = await self._call()
        assert json.loads(res.body)["sheets"][0]["rows"] == [["a", "b"], ["1", "2"]]

    async def test_the_download_is_unchanged(self, owned) -> None:
        res = await self._call(None)
        body = b"".join([chunk async for chunk in res.body_iterator])
        assert body == _book() and res.headers["content-disposition"].startswith("attachment")

    def test_the_route_still_runs_in_the_tenant_session(self) -> None:
        assert "_tenant_session(" in inspect.getsource(att.download_attachment)


class TestARetryIsNotARefusal:
    async def test_a_busy_reader_is_a_503(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from gateway import table_preview

        async def _busy(*_a: object, **_k: object) -> str:
            return "Another file is being read now. Try again in a moment."

        monkeypatch.setattr(table_preview, "table_bounded", _busy)
        res = await table_preview.table_response(b"x", ".csv")
        assert res.status_code == 503


class TestTheSlidesFormat:
    """FV-2: ``format=slides`` on the same routes, with the same checks."""

    def test_a_deck_comes_as_slides_from_the_workspace(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/workspace/s1/file", params={"path": "outputs/deck.pptx", "format": "slides"})
        assert res.status_code == 200
        body = res.json()
        assert body["total"] == 1 and body["slides"][0]["title"] == "Title"
        assert body["slides"][0]["paragraphs"] == [{"text": "Point", "level": 0}]

    def test_a_deck_comes_as_slides_from_the_artifacts_route(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/artifacts/file",
            params={"agent": "mine", "path": "outputs/deck.pptx", "format": "slides"})
        assert res.status_code == 200 and res.json()["slides"][0]["number"] == 1

    def test_another_agent_is_a_404(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/artifacts/file",
            params={"agent": "theirs", "path": "outputs/deck.pptx", "format": "slides"})
        assert res.status_code == 404

    def test_a_blocked_path_is_a_404(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/workspace/s1/file", params={"path": ".env", "format": "slides"})
        assert res.status_code == 404

    def test_a_workbook_asked_as_slides_is_a_422(self, ws: Path) -> None:
        res = _client(workspace.router, MEMBER).get(
            "/agent/workspace/s1/file", params={"path": "outputs/parts.xlsx", "format": "slides"})
        assert res.status_code == 422

    def test_an_anonymous_caller_is_refused(self, ws: Path) -> None:
        res = _client(workspace.router, ANON).get(
            "/agent/workspace/s1/file", params={"path": "outputs/deck.pptx", "format": "slides"})
        assert res.status_code in (401, 403)

    async def test_the_email_route_serves_slides_after_its_ownership_check(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        @contextlib.asynccontextmanager
        async def _session():
            yield object()

        async def _fetch(db, attachment_id, user):
            row_ = SimpleNamespace(filename="deck.pptx", mime_type=None)
            return att._OwnedAttachment(
                row=row_, content=_deck([_slide(_paras("Hi"))]), cached=False)

        monkeypatch.setattr(att, "_tenant_session", _session)
        monkeypatch.setattr(att, "_fetch_owned_attachment", _fetch)
        res = await att.download_attachment("a1", MEMBER, "slides")
        assert json.loads(res.body)["slides"][0]["title"] == "Hi"

    async def test_the_email_route_keeps_the_404_of_an_unowned_file(
        self, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        @contextlib.asynccontextmanager
        async def _session():
            yield object()

        async def _fetch(db, attachment_id, user):
            raise HTTPException(status_code=404, detail="Attachment not found")

        monkeypatch.setattr(att, "_tenant_session", _session)
        monkeypatch.setattr(att, "_fetch_owned_attachment", _fetch)
        with pytest.raises(HTTPException) as err:
            await att.download_attachment("a1", MEMBER, "slides")
        assert err.value.status_code == 404
