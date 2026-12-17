"""The rich editor of the chat email card against the real converter (task 5909, PR 2).

``workbench/control_plane/src/lib/mailRichCases.json`` lists texts and the HTML
that the gateway's converter makes from each one. The browser fence
(``mailRich.test.ts``) draws the same texts with the rules of the rich editor
and compares them with this HTML. This test checks the HTML in the file
against the REAL converter, so the file cannot go stale and the editor cannot
agree with a converter that no longer exists. A text with ``literal`` is a text
that the editor refuses, because the converter shows its marks as typed.
"""
from __future__ import annotations

import json
import pathlib
import re

import pytest
from gateway.routes.email.markdown_mail import mail_bodies

_CASES = json.loads(
    (pathlib.Path(__file__).resolve().parents[2]
     / "workbench" / "control_plane" / "src" / "lib" / "mailRichCases.json").read_text(encoding="utf-8"))


def _bare(html: str | None) -> str:
    return re.sub(r' style="[^"]*"', "", html or "")


@pytest.mark.parametrize("case", [c for c in _CASES if "html" in c], ids=lambda c: c["md"][:30])
def test_the_html_of_the_case_is_what_the_converter_makes(case):
    assert _bare(mail_bodies(case["md"]).html) == case["html"]


@pytest.mark.parametrize("case", [c for c in _CASES if c.get("literal")], ids=lambda c: c["md"][:30])
def test_a_refused_text_keeps_its_marks_as_typed(case):
    # `__init__`, `2*3*4`, `a**b**c` and `2 * 3` show as typed in the mail.
    # A browser parser would draw bold or italic there, so the editor refuses.
    html = _bare(mail_bodies(case["md"]).html)
    for typed in ("__init__", "2*3*4", "a**b**c", "2 * 3"):
        if typed in case["md"]:
            assert typed in html


@pytest.mark.parametrize("case", [c for c in _CASES if c.get("marker")], ids=lambda c: repr(c["md"])[:30])
def test_a_text_with_a_list_marker_line_is_a_list_for_the_converter(case):
    # The editor shows such a line as words, and the converter draws a list
    # (or a nested list). The editor refuses the text, so the two cannot differ.
    html = mail_bodies(case["md"]).html or ""
    assert "<ul" in html or "<ol" in html
