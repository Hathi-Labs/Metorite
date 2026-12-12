"""CRM-FORMS WF-3e part 1 (task 6094): the look of a picture, one line, and one
question at a time.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-3e build notes".
Code: ``gateway/routes/crm/form_layout.py``, ``form_design.py``, ``form_page.py``,
``form_pictures.py``, ``public_form.py`` and ``forms.py``. Hermetic. The real rows
are in ``test_crm_form_kit_r8.py``, and a real browser runs the pages in
``e2e/crm-form-layouts.spec.ts``.

The pages that the browser runs are ``tests/fixtures/crm_form_layout_*.html``.
Write them again with ``uv run python -m tests.unit.test_crm_form_layout --write``.

Mutations this file catches (R7):

* a byte of a layout on a form that has none -> ``test_a_plain_form_gets_no_byte``;
* a question that the HTML hides, so it is gone with no script
  -> ``test_with_no_script_the_page_is_the_whole_form``;
* a remote address or an unknown id as the picture -> ``test_crm_form_design.py``
  and ``test_the_csp_opens_for_a_drawn_picture_only``;
* the picture on a landing page, or of another look
  -> ``test_the_csp_opens_for_a_drawn_picture_only``;
* the consent texts before the button of one line
  -> ``test_in_one_line_the_consent_comes_after_the_button``;
* a save past the flag -> ``test_off_the_flag_a_save_adds_no_layout``.
"""

from __future__ import annotations

import asyncio
import re
import struct
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.crm import (
    form_design,
    form_embed,
    form_landing,
    form_layout,
    form_page,
    form_pictures,
    form_preview,
    form_versions,
    forms,
    public_form,
)

from tests.unit._crm_fakes import crm_switch_on
from tests.unit.test_crm_form_kit import FIELDS, ORG, _config, _f, _stored
from tests.unit.test_crm_form_kit import org as _org_fixture

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PIC = "11111111-1111-4111-8111-111111111111"
org = _org_fixture

LINE_FIELDS = _stored([_f("name", "text", "Name", required=True),
                       _f("email", "email", "Email", required=True)])


def _photo() -> form_pictures.Picture:
    """A small photo: a ground of two colours, 64 by 48."""
    rows = b"".join(b"\x00" + bytes(v for x in range(64) for v in (
        (214 - y, 138, 60 + x) if y > 24 + x // 8 else (70, 120 + y * 2, 150)))
        for y in range(48))

    def chunk(name: bytes, body: bytes) -> bytes:
        return (struct.pack(">I", len(body)) + name + body
                + struct.pack(">I", zlib.crc32(name + body)))

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 48, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
    return form_pictures.Picture(form_pictures._src(png), 64, 48)


#: One photo for each run, because the compressor of another Python can differ.
_SRC = "data:image/png;base64,"


def _page(design: dict[str, Any], fields: list[dict[str, Any]] | None = None, *,
          live: bool = True, box: str | None = None, **over: Any) -> str:
    fields = FIELDS if fields is None else fields
    config = _config(fields)
    if not form_page.form_kit.uses_kit(fields):
        config = {k: v for k, v in config.items() if k not in ("kit", "rules")}
    if form_layout.steps(design, fields):
        config["s"] = form_layout.steps_config(fields, public_form.FIELD_TEXT["required"])
    return form_page.render_form("Tell us", fields, "n0nce", config if live else None,
                                 notice="Your privacy notice.", box=box, design=design,
                                 **over).decode()


def _body(page: str) -> str:
    return page.split("<body", 1)[1].split("<script", 1)[0]


STEPS, LINE = {"layout": "steps"}, {"layout": "line"}
LOOK = {"look": "picture", "picture": PIC, "picture_alt": "Our printer"}

PAGES: dict[str, Any] = {
    "steps": lambda: _page(STEPS, box="Send me news."),
    "steps_embed": lambda: _page(STEPS, embedded=True).replace('"pm":null', '"pm":"https://shop.test"'),
    # The same page in the dialog of a popup: one line more in its script.
    "popup": lambda: form_page.render_form(
        "Tell us", LINE_FIELDS, "n0nce", {**_config(LINE_FIELDS), "kit": False, "popup": True},
        embedded=True).decode().replace('"pm":null', '"pm":"https://shop.test"'),
    "steps_plain": lambda: _page(STEPS, LINE_FIELDS),
    "line": lambda: _page(LINE, LINE_FIELDS, box="Send me news."),
    "picture": lambda: _page({**LOOK, "headline": "Get a quote", "intro": "We answer in a day."},
                             LINE_FIELDS, picture=_photo()),
}


# ── The page ────────────────────────────────────────────────────────────────


def test_a_plain_form_gets_no_byte() -> None:
    for fields in (FIELDS, LINE_FIELDS):
        plain = _page({}, fields)
        for word in ("createElement", "form:not([hidden]){display:flex", "#step", ".pic", "shot"):
            assert word not in plain, word
        assert _page({"layout": "whole"}, fields) == plain
        # A picture that is gone, and the picture of another look, draw the plain form.
        assert _body(_page(LOOK, fields)) == _body(plain)


def test_with_no_script_the_page_is_the_whole_form() -> None:
    """The script alone hides a question, so the HTML holds no class of it."""
    body = _body(_page(STEPS, box="Send me news."))
    assert body == _body(_page({}, box="Send me news."))
    assert 'class="off"' not in body and 'id="step"' not in body and "hidden>" not in body.split(
        'id="send"')[0]


@pytest.mark.parametrize("script", ["_SCRIPT", "_SCRIPT_AGAIN", "_KIT_SCRIPT", "_KIT_SCRIPT_AGAIN"])
def test_each_script_of_the_page_has_steps(script: str) -> None:
    plain = getattr(form_page, script)
    made = form_page._STEPS_OF[plain]
    assert made.index("stopImmediatePropagation") < made.index("var fields={}"), (
        "the steps hear a submit before the post does")
    assert "if(first)to(first.id.slice(2));" in made and "innerHTML" not in made
    assert form_layout.swap(form_layout.swap(made, form_layout._STEPS, ""),
                            "if(first)to(first.id.slice(2));",
                            form_layout._FOCUS_KIT if "KIT" in script else form_layout._FOCUS) == plain


def test_the_steps_script_refuses_a_script_it_does_not_know() -> None:
    with pytest.raises(RuntimeError):
        form_layout.steps_script("var f;")


def test_the_steps_get_the_words_of_the_server_and_the_required_questions() -> None:
    page = _page(STEPS)
    assert '"need":"Fill in this field."' in page
    assert '"req":["email","need","which","size"]' in page
    assert '"s":' not in _page(STEPS, FIELDS[:1]), "one question has no steps"


def test_in_one_line_a_visitor_still_meets_the_consent_before_send() -> None:
    """On a phone, for Tab and for a screen reader. A wide screen draws the two
    under the row."""
    body = _body(_page(LINE, LINE_FIELDS, box="Send me news."))
    assert (body.index('id="f_email"') < body.index('id="mk"') < body.index('id="notice"')
            < body.index('id="send"') < body.index("</form>"))
    assert '<div class="f w last"><div class="cb"><input type="checkbox" id="mk"' in body
    narrow, wide = form_layout.LINE_STYLE.split("@media (min-width:560px)")
    assert "order:" not in narrow and "form .last,form .notice{order:1}" in wide
    plain = _body(_page({}, LINE_FIELDS, box="Send me news."))
    assert plain.index('id="mk"') < plain.index('id="notice"') < plain.index('id="send"')


def test_a_long_question_takes_a_row_of_its_own_in_one_line() -> None:
    kinds = ["text", "textarea", "checkbox", "multiselect", "rating", "select", "email"]
    fields = [_f(f"k{n}", k, options=["a"]) for n, k in enumerate(kinds)]
    rows = re.findall(r'<div class="(f(?: w)?)">', _body(_page(LINE, fields)))
    assert rows == ["f", "f w", "f w", "f w", "f w", "f", "f"]


@pytest.mark.parametrize("design", [STEPS, LINE])
def test_a_layout_takes_the_place_of_two_columns(design: dict[str, Any]) -> None:
    both = _page({**design, "columns": 2}, LINE_FIELDS)
    assert "grid-template-columns" not in both
    fields = [_f(f"k{n}", k) for n, k in enumerate(["text", "select", "textarea", "text"])]
    assert form_page.form_block(fields, {**design, "columns": 2}, live=True, notice="n", box="b") \
        == form_page.form_block(fields, design, live=True, notice="n", box="b")
    assert not form_layout.two_columns({**design, "columns": 2})
    assert _body(both) == _body(_page(design, LINE_FIELDS))


def test_a_sent_form_stays_hidden_in_one_line() -> None:
    """The script sets ``hidden`` on the form. ``display`` alone beats it."""
    assert "form:not([hidden]){display:flex" in form_layout.LINE_STYLE
    assert "form{display" not in form_layout.LINE_STYLE


def test_the_picture_is_beside_the_form() -> None:
    photo = _photo()
    page = _page(LOOK, picture=photo)
    assert '<body class="h pic"><main><div class="shot"><img src="data:image/png;base64,' in page
    assert 'alt="Our printer"></div><div class="side"><h1>' in page
    assert '<body class="pic">' in _page(LOOK, picture=photo, embedded=True)
    # No words: a screen reader passes over it.
    assert 'alt=""></div>' in _page({**LOOK, "picture_alt": ""}, picture=photo)
    bad = _page({**LOOK, "picture_alt": '"><script>alert(1)</script>'}, picture=photo)
    assert "<script>alert" not in bad
    # A frame that follows the height of its page must not read a height of the screen.
    for rule in re.findall(r"[^{}]+\{[^{}]*vh[^{}]*\}", form_layout.PICTURE_STYLE):
        assert ".h.pic" in rule, rule


def test_each_rule_is_a_constant() -> None:
    for css in (form_layout.LINE_STYLE, form_layout.STEPS_STYLE, form_layout.PICTURE_STYLE):
        assert not re.search(r"url\(|@import|expression|//|</", css)


def test_the_preview_says_each_step_and_runs_no_script() -> None:
    page = _page(STEPS, live=False)
    assert "Question 1. Visitors see one question at a time." in page
    assert "Question 5<" in page and "<script" not in page
    assert page.count('class="nth"') == 5
    # The click of the editor finds each question (``pagePick.ts``).
    assert len(re.findall(r'<div class="f"><p class="nth">[^<]*</p>', page)) == 5
    assert 'class="nth"' not in _page(STEPS)
    assert "Question 2 of 2" in _page(STEPS, LINE_FIELDS, live=False)


def test_a_form_with_a_rule_shows_no_count_of_questions() -> None:
    """An answer changes the count, so "1 of 4" would become "of 5"."""
    ruled = [*FIELDS[:2], {**FIELDS[2], "show_if": {"key": FIELDS[1]["key"], "is": "A demo"}}]
    lines = form_layout.preview_lines(ruled)
    assert lines[0] == "Question 1. Visitors see one question at a time."
    assert lines[1:] == ["Question 2", "Question 3"]
    script = form_page._STEPS_OF[form_page._KIT_SCRIPT]
    assert "many=C.rules&&C.rules.length" in script and "say.hidden=!!many;" in script


def test_only_the_page_of_a_popup_listens_for_escape(world) -> None:  # noqa: F811
    token = world.add(_form(design=LINE))
    quiet = [world.client.get(f"/f/{token}{q}").text for q in ("", "?embed=1", "?popup=1",
                                                               "?embed=1&popup=2")]
    assert not any("form:close" in page or '"popup"' in page for page in quiet)
    page = world.client.get(f"/f/{token}?embed=1&popup=1").text
    assert page.count("form:close") == 1 and "e.key==='Escape'" in page
    for script in (form_page._SCRIPT, form_page._SCRIPT_AGAIN, form_page._KIT_SCRIPT,
                   *form_page._STEPS_OF.values()):
        assert form_layout.popup_script(script).count("form:close") == 1


def test_a_picture_that_no_page_draws_is_not_checked(monkeypatch) -> None:
    asked: list[Any] = []

    async def look(_db: Any, picture: Any, stored: Any) -> None:
        asked.append((picture, stored))

    monkeypatch.setattr(form_pictures, "check_look", look)
    hidden = {"look": "bold", "picture": PIC}
    for design, held in ((hidden, None), (LOOK, hidden), (hidden, LOOK), (LOOK, LOOK)):
        asyncio.run(forms.check_picture(None, forms.FormIn(name="F", design=design),
                                        SimpleNamespace(design=held)))
    assert asked == [(None, None), (PIC, None), (None, PIC), (PIC, PIC)]


def test_a_landing_page_takes_a_layout_and_no_picture() -> None:
    parts = form_landing.Page({"parts": [{"kind": "form"}]}, "Acme")
    page = _page({**LOOK, **STEPS}, landing=parts)
    assert form_layout.STEPS_STYLE in page and '"s":{' in page
    assert 'class="shot"' not in page and "pic" not in page.split("<body", 1)[1][:12]
    assert form_layout.LINE_STYLE in _page(LINE, landing=parts)


def test_a_frame_with_no_script_leaves_room_for_the_layout() -> None:
    def height(design: dict[str, Any], fields: Any = FIELDS) -> int:
        return form_embed.iframe_height(SimpleNamespace(fields=fields, show_marketing_box=False), design)

    plain = height({})
    assert form_embed.IFRAME_HEIGHT < height(STEPS) < plain
    assert height(LINE) == plain, "a phone shows the questions one under the other"
    assert height(LOOK) == plain + form_embed._PICTURE_HEIGHT
    assert height({"picture": PIC}) == plain, "another look draws no picture"
    assert height({}, []) == form_embed.IFRAME_HEIGHT == height(STEPS, [])


# ── The public page ─────────────────────────────────────────────────────────


from tests.unit.test_crm_public_form import _form, world  # noqa: E402, F401 — a fixture


def test_the_csp_opens_for_a_drawn_picture_only(world, monkeypatch) -> None:  # noqa: F811
    """``img-src data:`` and no more, for the picture of the org of the door."""
    asked: list[Any] = []

    async def read(_db: Any, org_id: str, ids: list[str]) -> dict[str, Any]:
        asked.append((org_id, ids))
        return {i: _photo() for i in ids if i == PIC}

    monkeypatch.setattr(form_pictures, "_read", read)
    res = world.client.get(f"/f/{world.add(_form(design=LOOK))}")
    csp = res.headers["content-security-policy"]
    assert "img-src data:;" in csp and 'class="shot"' in res.text
    assert set(re.findall(r"img-src [^;]*", csp)) == {"img-src data:"}
    assert len(asked) == 1 and asked[0][1] == [PIC]
    res = world.client.get(f"/f/{world.add(_form(design=LOOK))}?embed=1")
    assert '<body class="pic">' in res.text
    gone = "22222222-2222-4222-8222-222222222222"
    for design in ({**LOOK, "picture": gone}, {**LOOK, "look": "bold"}, {"look": "picture"}, {}):
        res = world.client.get(f"/f/{world.add(_form(design=design))}")
        assert 'class="shot"' not in res.text, design
        assert "img-src" not in res.headers["content-security-policy"], design
    for status in ("closed", "paused"):
        res = world.client.get(f"/f/{world.add(_form(design=LOOK, status=status))}")
        assert "<img" not in res.text and "img-src" not in res.headers["content-security-policy"]


async def test_a_landing_page_shows_the_picture_in_a_frame_only(world, monkeypatch) -> None:  # noqa: F811
    async def read(_db: Any, _org: str, ids: list[str]) -> dict[str, Any]:
        return {i: _photo() for i in ids}

    monkeypatch.setattr(form_pictures, "_read", read)
    crm_switch_on(monkeypatch, "*")
    for flag in ("crm_forms_orgs", "crm_form_landing_orgs"):
        monkeypatch.setattr(get_settings(), flag, "*", raising=False)
    token = world.add(_form(design=LOOK, landing={"parts": [{"kind": "form"}]}))
    res = world.client.get(f"/f/{token}")
    assert 'class="shot"' not in res.text
    assert "img-src" not in res.headers["content-security-policy"]
    assert 'class="shot"' in world.client.get(f"/f/{token}?embed=1").text


def test_the_page_of_a_form_of_steps_runs_them(world) -> None:  # noqa: F811
    two = [{"key": k, "label": k, "type": "text", "required": k == "a"} for k in ("a", "b")]
    page = world.client.get(f"/f/{world.add(_form(design=STEPS, fields=two))}").text
    assert '"s":{"next":"Next","back":"Back"' in page and '"req":["a"]' in page
    assert form_page._STEPS_OF[form_page._SCRIPT] in page


# ── A save ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("design", [
    {"look": "picture"}, STEPS, LINE, {"picture": PIC}, {"picture": PIC, "picture_alt": "A"}])
def test_off_the_flag_a_save_adds_no_layout(org, monkeypatch, design: dict[str, Any]) -> None:
    body = forms.FormIn(name="F", design=design)
    for row in (None, SimpleNamespace(fields=[], design={"look": "bold"})):
        with pytest.raises(HTTPException) as exc:
            forms.check_kit(body, row)
        assert (exc.value.status_code, exc.value.detail["code"]) == (409, "kit_off")
    # A form that has it already can still be saved, also with other words.
    row = SimpleNamespace(fields=[], design=design)
    forms.check_kit(forms.FormIn(name="F", design={**design, "headline": "New"}), row)
    forms.check_kit(forms.FormIn(name="F", design={"look": "bold", "columns": 2}), row)
    monkeypatch.setattr(org, "crm_form_kit_orgs", ORG, raising=False)
    forms.check_kit(body)


def test_the_whole_layout_is_no_key() -> None:
    assert form_design.design_of({"layout": "whole", "picture": "", "picture_alt": " "}) == {}
    assert form_design.design_of({"picture": PIC.upper()}) == {"picture": PIC}


def test_the_pictures_of_a_version_are_those_of_its_page_and_its_look() -> None:
    other = "2" * 8 + PIC[8:]
    part = {"kind": "picture", "id": other, "alt": "A"}
    content = {"design": LOOK, "landing": {"parts": [part, {"kind": "form"}]}}
    assert form_versions.pictures_of(content) == [other, PIC]
    assert form_versions.pictures_of({"design": {"picture": PIC}}) == [], "no page draws it"
    assert form_versions.pictures_of({}) == []


def test_the_preview_of_a_draft_draws_the_layout() -> None:
    raw = {"name": "F", "design": {**LOOK, **STEPS}, "fields": FIELDS}
    page = form_preview.draft_page(raw, "Acme", "n", picture=_photo()).decode()
    assert 'class="shot"' in page and 'class="nth"' in page and "img-src data:" in page


# ── The pages of the browser test ───────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(PAGES))
def test_the_pages_of_the_browser_test_are_the_pages(name: str) -> None:
    def flat(page: str) -> str:  # the bytes of a PNG belong to the compressor
        return re.sub(re.escape(_SRC) + r"[A-Za-z0-9+/=]+", _SRC, page)

    want = (FIXTURES / f"crm_form_layout_{name}.html").read_text(encoding="utf-8")
    assert flat(want) == flat(PAGES[name]()), "run this file with --write"


if __name__ == "__main__" and "--write" in sys.argv:
    for name, page in PAGES.items():
        (FIXTURES / f"crm_form_layout_{name}.html").write_text(page(), encoding="utf-8")
