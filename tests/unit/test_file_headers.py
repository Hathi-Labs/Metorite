"""Task 7262: a file that a route sends as it is runs no script on our origin.

A member, a sender or a model wrote the file. HTML, SVG and XML run as a page
when a member opens the address in a tab, so each answer carries ``nosniff``,
and those types carry the ``sandbox`` policy. The web proxy has the same rule
(``workbench/control_plane/src/lib/fileHeaders.test.ts``).

Mutations this suite catches (R7):

* ``may_run`` returns False: the type tests and both file routes fail;
* the picture proxy keeps ``content_type.startswith`` on the raw header: the
  list of types passes, and a test fails;
* the policy of the picture proxy removed: the SVG test fails;
* a route writes its own ``inline; filename=`` again: the last test fails.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException
from gateway.file_headers import FILE_SANDBOX, file_headers, may_run
from gateway.routes import workspace as ws
from gateway.routes.email.transport import attachments as mail

_ROUTES = Path(ws.__file__).resolve().parent
_USER = SimpleNamespace(email="alice@example.com", organization_id="org-a")
_SCRIPT = b"<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>"


@pytest.mark.parametrize("value", [
    "text/html", "TEXT/HTML; charset=utf-8", "application/xhtml+xml", "image/svg+xml",
    "text/xml", "application/xml", "application/atom+xml", "text/xsl",
    "multipart/x-mixed-replace; boundary=a", "image/png, text/html",
    "image/png;a=b, text/html", "", "nonsense", None,
])
def test_a_type_that_runs_gets_the_sandbox(value: str | None) -> None:
    assert may_run(value)
    headers = file_headers(value, "a.html")
    assert headers["Content-Security-Policy"] == FILE_SANDBOX
    assert headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("value", [
    "application/pdf", "image/png", "text/plain; charset=utf-8", "text/csv", "application/zip",
    "application/octet-stream", "video/mp4",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
])
def test_every_other_type_opens_as_before(value: str) -> None:
    headers = file_headers(value, "a")
    assert "Content-Security-Policy" not in headers
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_the_sandbox_never_gives_our_origin() -> None:
    assert "allow-same-origin" not in FILE_SANDBOX


async def _body(response: object) -> bytes:
    return b"".join([part async for part in response.body_iterator])  # type: ignore[attr-defined]


@pytest.mark.parametrize("route", ["chat", "agent"])
def test_both_file_routes_send_the_guard(
    route: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = tmp_path / "agent-data"
    folder.mkdir()
    files = {"page.html": True, "drawing.SVG": True, "feed.xml": True, "report.pdf": False,
             "photo.png": False, 'रिपोर्ट ".txt': False}
    for name in files:
        (folder / name).write_bytes(_SCRIPT)

    async def _open(*_a: object, **_k: object) -> None:
        return None

    monkeypatch.setattr(ws, "_refuse_unless_room", _open)
    monkeypatch.setattr(ws, "_get_workspace_path", lambda *_a: tmp_path)
    monkeypatch.setattr(ws, "_discover_agent_workspaces", lambda _e: {"agent-x": tmp_path})

    async def _run() -> None:
        for name, runs in files.items():
            path = f"agent-data/{name}"
            if route == "chat":
                got = await ws.get_workspace_file("s1", path=path, format_=None, _user=_USER)
            else:
                got = await ws.get_artifact_file("agent-x", path=path, format_=None, _user=_USER)
            assert got.headers.get("content-security-policy") == (FILE_SANDBOX if runs else None), name
            assert got.headers["x-content-type-options"] == "nosniff"
            assert got.headers["content-disposition"].startswith("inline; filename=")
            assert got.headers["content-length"] == str(len(_SCRIPT))
            assert await _body(got) == _SCRIPT

    asyncio.run(_run())


def _proxy(monkeypatch: pytest.MonkeyPatch, kind: str) -> object:
    real = httpx.AsyncClient
    answer = httpx.MockTransport(
        lambda _r: httpx.Response(200, content=_SCRIPT, headers={"Content-Type": kind}))
    monkeypatch.setattr(mail, "_resolve_is_public", lambda _h: True)
    monkeypatch.setattr(mail.httpx, "AsyncClient", lambda **kw: real(transport=answer, **kw))
    return asyncio.run(mail.image_proxy(url="https://pictures.example/x", user=_USER))


@pytest.mark.parametrize("kind", ["image/svg+xml", "image/png", "IMAGE/PNG; charset=utf-8", "image/png, image/png"])
def test_a_foreign_picture_runs_nothing(monkeypatch: pytest.MonkeyPatch, kind: str) -> None:
    got = _proxy(monkeypatch, kind)
    assert got.headers["content-type"] == re.split("[;,]", kind)[0].lower()  # type: ignore[attr-defined]
    policy = got.headers["content-security-policy"]  # type: ignore[attr-defined]
    assert "default-src 'none'" in policy and policy.endswith("sandbox")
    assert "allow-" not in policy
    assert got.headers["x-content-type-options"] == "nosniff"  # type: ignore[attr-defined]


@pytest.mark.parametrize("kind", ["image/png, text/html", "image/png;a=b, text/html", "text/html", "image/"])
def test_the_picture_proxy_refuses_what_is_no_clean_image(
    monkeypatch: pytest.MonkeyPatch, kind: str,
) -> None:
    with pytest.raises(HTTPException) as refused:
        _proxy(monkeypatch, kind)
    assert refused.value.status_code == 415


def test_no_route_writes_its_own_inline_file_header() -> None:
    """A file answer takes ``file_headers``. The project attachments keep their
    own safelist of inline types, with ``nosniff``."""
    own = {
        str(path.relative_to(_ROUTES))
        for path in _ROUTES.rglob("*.py")
        if re.search(r"""inline; filename=""", path.read_text(encoding="utf-8"))
    }
    assert own <= {"projects/attachments.py"}, own
