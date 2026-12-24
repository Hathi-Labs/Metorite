"""FV-2 (task 5764) — the shared reader gives a deck as slides.

``extract_slides`` reads the same parse as ``extract_text``. R7 fences:

* ``slides-shape`` (:class:`TestTheSlides`). Title, bullets with their level, notes,
  and an empty slide match the deck.
* ``slides-text-same`` (:class:`TestTheChatTextIsTheSame`). The chat text of a deck
  does not change.
* ``slides-refusals``. The caps and the refusal sentences are those of the chat read.

Run::

    uv run pytest tests/unit/test_attachment_slides.py -v
"""
from __future__ import annotations

import pytest
from acb_skills import attachment_text as at

from tests.unit.test_attachment_formats import _deck, _slide


def _p(text: str, lvl: int | None = None) -> str:
    props = "" if lvl is None else f'<a:pPr lvl="{lvl}"/>'
    return f"<a:p>{props}<a:r><a:t>{text}</a:t></a:r></a:p>"


def _deck3() -> bytes:
    first = _slide(_p("Quarterly review") + _p("Revenue is up", 0) + _p("Asia leads", 1))
    second = _slide("")  # a slide with no text
    third = _slide(_p("Next steps") + _p("Hire two engineers", 0))
    notes = {0: _slide(_p("Say hello first")), 2: _slide("")}
    return _deck([first, second, third], notes=notes)


class TestTheSlides:
    def test_each_slide_has_title_bullets_levels_and_notes(self) -> None:
        got = at.extract_slides(_deck3())
        assert got.total == 3 and got.stopped is False
        one, two, three = got.slides
        assert one["number"] == 1 and one["title"] == "Quarterly review"
        assert one["paragraphs"] == [
            {"text": "Revenue is up", "level": 0}, {"text": "Asia leads", "level": 1},
        ]
        assert one["notes"] == ["Say hello first"]
        assert (two["title"], two["paragraphs"], two["notes"]) == ("", [], [])
        assert three["title"] == "Next steps" and three["notes"] == []

    def test_the_slide_cut_keeps_the_total(self) -> None:
        got = at.extract_slides(_deck3(), max_slides=2)
        assert [s["number"] for s in got.slides] == [1, 2] and got.total == 3

    def test_a_level_past_eight_is_eight(self) -> None:
        deck = _deck([_slide(_p("T") + _p("deep", 99))])
        assert at.extract_slides(deck).slides[0]["paragraphs"] == [{"text": "deep", "level": 8}]


class TestTheChatTextIsTheSame:
    def test_the_text_is_unchanged(self) -> None:
        assert at.extract_text(_deck3(), ".pptx").text.splitlines() == [
            "## Slide 1", "Quarterly review", "Revenue is up", "Asia leads",
            "### Notes", "Say hello first",
            "## Slide 2",
            "## Slide 3", "Next steps", "Hire two engineers",
        ]


class TestTheRefusals:
    def test_a_renamed_file_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_slides(b"not a zip")

    def test_another_type_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused):
            at.extract_slides(b"x", ".docx")

    def test_a_file_over_the_size_cap_is_refused(self) -> None:
        with pytest.raises(at.AttachmentRefused, match="at most 25 MB"):
            at.extract_slides(b"a" * (at.MAX_FILE_BYTES + 1))

    def test_the_slide_cap_stops_the_read(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(at, "MAX_PPTX_SLIDES", 2)
        got = at.extract_slides(_deck3())
        assert got.stopped is True and len(got.slides) == 2
