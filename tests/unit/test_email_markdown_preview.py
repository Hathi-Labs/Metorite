"""The preview route of the chat card's body (task 5536).

``POST /email/markdown/preview`` answers the two parts that a send of the body
makes, from the converter of the send. A held card gets no HTML, because a
held send goes as text alone.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from gateway.routes.email import markdown_mail as mm
from gateway.routes.email import markdown_preview as mp
from pydantic import ValidationError

USER = SimpleNamespace(email="jane@acme.test")
BODY = "Hi Kim,\n\n**Done today**\n\n- **Rates** for May\n- [Terms](https://e.test/t)"


def test_the_preview_is_the_send_converter() -> None:
    """Mutation: render the HTML in the route by other rules → red."""
    out = mp.preview_markdown(mp.MarkdownPreviewRequest(body=BODY), USER)
    parts = mm.mail_bodies(BODY)
    assert out == {"text": parts.text, "html": parts.html}
    assert out["html"] is not None and "<strong>Done today</strong>" in out["html"]
    assert "**" not in out["text"] and "- " not in out["text"]


def test_a_held_card_previews_the_text_part_only() -> None:
    """A held send goes as text alone. Mutation: drop ``held`` → red."""
    out = mp.preview_markdown(mp.MarkdownPreviewRequest(body=BODY, held=True), USER)
    assert out == {"text": mm.mail_text(BODY), "html": None}


def test_a_plain_body_previews_as_written_with_no_html() -> None:
    out = mp.preview_markdown(mp.MarkdownPreviewRequest(body="2*3*4 and __init__"), USER)
    assert out == {"text": "2*3*4 and __init__", "html": None}


def test_a_script_or_an_image_never_reaches_the_preview() -> None:
    body = "- <script>alert(1)</script>\n- ![x](https://e.test/t.gif)\n- [a](javascript:alert(1))"
    out = mp.preview_markdown(mp.MarkdownPreviewRequest(body=body), USER)
    assert out["html"] is not None
    for bad in ("<script", "<img", 'href="javascript', "e.test/t.gif"):
        assert bad not in out["html"]
    assert "&lt;script&gt;" in out["html"]  # the tag shows as text


def test_the_preview_refuses_a_bad_body() -> None:
    with pytest.raises(ValidationError):
        mp.MarkdownPreviewRequest(body="x" * (mp.MAX_PREVIEW_BODY + 1))
    with pytest.raises(ValidationError):
        mp.MarkdownPreviewRequest(body="x", account_id="acc-1")


def test_the_preview_is_a_gated_member_route_that_writes_nothing() -> None:
    from gateway.main import PUBLIC_ROUTES
    from gateway.routes.email.core import router

    [route] = [r for r in router.routes
               if getattr(r, "path", "") == "/email/markdown/preview"]
    assert route.methods == {"POST"}
    assert "/email/markdown/preview" not in PUBLIC_ROUTES
    source = Path(mp.__file__).read_text(encoding="utf-8")
    for word in ("execute(", "_tenant_session", "get_db", "INSERT", "UPDATE"):
        assert word not in source, word


def test_the_route_runs_in_the_thread_pool() -> None:
    """Review of task 5536, P2: a 40,000-character body takes about 0.7 s.
    Mutation: make the route ``async def`` again → red."""
    import inspect

    assert not inspect.iscoroutinefunction(mp.preview_markdown)
