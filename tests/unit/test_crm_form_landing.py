"""CRM-FORMS WF-4, slice LP-1 (task 5900): the landing page of a web form, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-4 build notes".
Code: ``gateway/routes/crm/form_landing.py``, and its hooks in ``form_page.py``,
``form_preview.py``, ``public_form.py`` and ``forms.py``. The R8 half is
``test_crm_form_landing_r8.py``. The chat is in ``test_crm_form_write_tools.py``
(section 15) and ``test_crm_forms_pack.py``.

Mutations this file catches (R7):

* a change of the page of a plain form -> the golden, section 1;
* a landing page with the flag off, in an embed, or of a closed or paused form
  -> ``test_golden_where_a_landing_page_never_shows``;
* a text that reaches the page as HTML, a link, an image or a ``style=``
  -> section 4;
* a CSP that a landing page changes -> ``test_the_csp_is_the_one_of_the_plain_page``;
* a part that takes an address, or any other key -> ``test_the_model_refuses``;
* a value that Postgres refuses (500) -> ``test_a_page_stops_before_the_check``;
* a colour that a person cannot read -> ``test_each_look_is_readable``;
* a publish that asks for a password -> section 6;
* a flag with a second reader, or one that an agent may flip -> section 7.
"""

from __future__ import annotations

import ast
import hashlib
import html
import itertools
import json
import os
import re
import uuid
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import get_settings
from fastapi import HTTPException
from gateway.routes.crm import flags, form_design, form_landing, form_page, form_preview, forms
from pydantic import ValidationError

from tests.unit._crm_fakes import crm_switch_on
from tests.unit.test_crm_public_form import (  # noqa: F401 — the fixture `world`
    ORG,
    ORG_NAME,
    XSS,
    _form,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
NONCE = "n0nce"
FORM = {"kind": "form"}
POINTS = {"kind": "points", "title": "Built for big work", "items": [
    {"title": "1,200 mm", "text": "Tall parts in one piece."}, {"title": "10 days"}]}
TEXT = {"kind": "text", "title": "Why", "text": "One.\nTwo.\n\nThree."}
QUOTE = {"kind": "quote", "text": "It works.", "name": "Meera Iyer", "role": "Tooling"}
QUESTIONS = {"kind": "questions", "title": "Questions", "items": [
    {"question": "How long?", "answer": "Ten days."}]}
PAGE = {"parts": [POINTS, TEXT, QUOTE, {"kind": "form", "title": "Book a demo"}, QUESTIONS]}


@pytest.fixture
def on(monkeypatch) -> None:
    """Forms and landing pages on for each org."""
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", "*", raising=False)
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "*", raising=False)


def _draw(landing: Any = None, *, config: Any = None, design: Any = None, name: str = "Contact us",
          org: str = ORG_NAME, fields: Any = (), **over: Any) -> str:
    page = form_landing.Page(form_landing.landing_of(PAGE if landing is None else landing), org)
    return form_page.render_form(name, list(fields), NONCE, config, landing=page,
                                 design=form_design.design_of(design), **over).decode()


def _body(page: str) -> str:
    return page.split("<body", 1)[1]


# ── 1. The golden of the plain page ─────────────────────────────────────────
#
# A landing page is a form with parts around it. So the page of each OTHER form
# must stay byte for byte as it was before landing pages existed. The golden
# holds the SHA-256, the length and the CSP of each case. It came from commit
# 3233edb444, before the first change of a renderer. The nonce and the fill time
# differ on each read, so :func:`_row_of` writes one letter in their place.
#
# A change of the plain page changes the public form of each customer. When it
# is a decision, write the golden again in the same commit:
#
#     CRM_FORM_PLAIN_WRITE=1 uv run pytest tests/unit/test_crm_form_landing.py -k no_landing

GOLDEN = Path(__file__).parent / "golden" / "crm_form_plain_pages.json"

#: The design of the cases that have one. The look is a key of the case.
DESIGN = {"headline": "Get a <quote>", "intro": "We answer in a day.", "button": "Ask us",
          "corners": "round", "color": "#1a7f5a"}
PNG = "data:image/png;base64,iVBORw0KGgo="

#: name -> (the keys of the form, the query). Each is read through the door.
DOOR_CASES: dict[str, tuple[dict[str, Any], str]] = {
    "plain": ({}, ""),
    **{f"look-{look}": ({"design": {**DESIGN, "look": look}}, "") for look in form_design.LOOKS},
    "two-columns": ({"design": {**DESIGN, "columns": 2}}, ""),
    "clear": ({"design": {"background": "clear"}}, ""),
    "logo": ({"design": {"logo": True, "look": "soft"}}, ""),
    "tag": ({}, "?tag=stall&utm_source=x&page_url=https://shop.test/p"),
    "embed": ({"design": DESIGN}, "?embed=1&origin=https://shop.test"),
    "embed-listed": ({"allowed_origins": ["https://shop.test"]},
                     "?embed=1&origin=https://shop.test"),
    "closed": ({"status": "closed", "design": DESIGN}, ""),
    "past": ({"closes_at": datetime(2020, 1, 1, tzinfo=UTC)}, ""),
    "paused": ({"status": "paused"}, ""),
    "no-contact": ({"privacy_contact": None}, ""),
    "closed-embed": ({"status": "closed"}, "?embed=1"),
}
#: The cases where a landing page never shows, with the flag on too.
NEVER = ("embed", "embed-listed", "closed", "past", "paused", "no-contact", "closed-embed")


def _row_of(page: str, csp: str) -> dict[str, Any]:
    """The row of the golden of one page, with no nonce and no fill time."""
    page = re.sub(r'nonce="[^"]+"', 'nonce="N"', page)
    page = re.sub(r"nonce-[^&']+(&#x27;|')", r"nonce-N\1", page)
    page = re.sub(r'"ft":"[^"]*"', '"ft":"F"', page)
    data = page.encode("utf-8", "replace")
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
            "csp": re.sub(r"nonce-[^']+'", "nonce-N'", csp)}


def _door_case(door: Any, monkeypatch: Any, name: str, **over: Any) -> dict[str, Any]:
    """The row of one case, read through the door. *over* adds keys to the form."""
    async def logo(_db: Any, _org: Any, alt: str, design: Any) -> Any:
        return form_design.Logo(PNG, alt) if design.get("logo") else None

    monkeypatch.setattr(form_design, "read_logo", logo)
    keys, query = DOOR_CASES[name]
    res = door.client.get(f"/f/{door.add(_form(**keys, **over))}{query}")
    assert res.status_code == 200, res.text
    return _row_of(res.text, res.headers["content-security-policy"])


def _draft_case(**over: Any) -> dict[str, Any]:
    """The row of the preview of edits that are not saved."""
    raw = {"name": "Inside", "design": {**DESIGN, "look": "bold"}, "privacy_contact": "a@b.test",
           "fields": [{"key": "f1", "label": "Your email", "type": "email", "required": True}],
           **over}
    page = form_preview.draft_page(raw, ORG_NAME, "n0nce")
    return _row_of(page.decode(), form_page.page_csp("n0nce", (), script=False, preview=True))


def _golden() -> dict[str, Any]:
    return json.loads(GOLDEN.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", DOOR_CASES)
def test_golden_a_form_with_no_landing(world, monkeypatch, on, case: str) -> None:  # noqa: F811
    """The flag is on. A form with no landing page is the page of before."""
    got = _door_case(world, monkeypatch, case, landing=None)
    if os.environ.get("CRM_FORM_PLAIN_WRITE"):
        stored = _golden() if GOLDEN.exists() else {}
        stored[case], stored["draft"] = got, _draft_case()
        GOLDEN.write_text(json.dumps(stored, indent=1, sort_keys=True) + "\n",
                                encoding="utf-8", newline="\n")
    assert got == _golden()[case]


@pytest.mark.parametrize("case", DOOR_CASES)
def test_golden_with_the_flag_off(world, monkeypatch, on, case: str) -> None:  # noqa: F811
    """Mutation: draw the landing with no read of the flag -> red."""
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    assert _door_case(world, monkeypatch, case, landing=PAGE) == _golden()[case]


@pytest.mark.parametrize("case", NEVER)
def test_golden_where_a_landing_page_never_shows(world, monkeypatch, on, case) -> None:  # noqa: F811
    """The flag is on and the form holds a landing page. An embed, and a form
    that is not open, are the page of before."""
    assert _door_case(world, monkeypatch, case, landing=PAGE) == _golden()[case]


def test_golden_the_preview_of_unsaved_edits(on, monkeypatch) -> None:
    want = _golden()["draft"]
    assert _draft_case() == want and _draft_case(landing=None) == want
    # No bound org, and an org off the flag, see no landing page.
    assert _draft_case(landing=PAGE) == want


def test_golden_is_not_vacuous(world, monkeypatch, on) -> None:  # noqa: F811
    for case in set(DOOR_CASES) - set(NEVER):
        assert _door_case(world, monkeypatch, case, landing=PAGE) != _golden()[case], case


# ── 2. The migration ────────────────────────────────────────────────────────


def test_the_migration_expands_only() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS landing JSONB" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    assert "SET lock_timeout" in sql and "CONSTRAINT crm_forms_landing CHECK" in sql
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert "landing JSONB;" in code, "nullable, with no default"
    assert not re.search(r"\b(DROP|RENAME|DELETE|UPDATE|NOT NULL)\b", code, re.I)


# ── 3. The value ────────────────────────────────────────────────────────────


def _parts(*parts: Any) -> dict[str, Any]:
    return {"parts": [FORM, *parts]}


BAD: list[Any] = [
    {"parts": []}, {"parts": [POINTS]}, {"parts": [FORM, FORM]}, {"parts": [FORM, *[QUOTE] * 8]},
    {}, {"parts": [FORM], "css": "x"}, {"parts": "form"}, {"parts": [None]},
    # A kind that LP-1 does not have, and no kind.
    _parts({"kind": "picture", "id": "x", "alt": "y"}), _parts({"kind": "html", "html": "<b>"}),
    _parts({"text": "x"}),
    # No part takes an address or a style.
    *(_parts({**TEXT, key: "https://evil.test"}) for key in ("url", "href", "src", "link", "image")),
    {"parts": [{"kind": "form", "action": "https://evil.test"}]},
    _parts({**POINTS, "items": [{"title": "a", "url": "x"}, {"title": "b"}]}),
    _parts({**TEXT, "style": "color:red"}), _parts({**TEXT, "class": "x"}),
    # The limits.
    _parts({**POINTS, "items": [{"title": "a"}]}),
    _parts({**POINTS, "items": [{"title": "a"}] * 7}),
    _parts({**POINTS, "items": [{"title": "x" * 61}, {"title": "b"}]}),
    _parts({**POINTS, "items": [{"title": "a", "text": "x" * 201}, {"title": "b"}]}),
    _parts({**POINTS, "title": "x" * 81}), _parts({**TEXT, "text": "x" * 1201}),
    _parts({**QUOTE, "text": "x" * 301}), _parts({**QUOTE, "name": "x" * 81}),
    _parts({**QUOTE, "role": "x" * 81}), _parts({**QUESTIONS, "items": []}),
    _parts({**QUESTIONS, "items": QUESTIONS["items"] * 9}),
    _parts({**QUESTIONS, "items": [{"question": "x" * 121, "answer": "a"}]}),
    _parts({**QUESTIONS, "items": [{"question": "q", "answer": "x" * 601}]}),
    {"parts": [{"kind": "form", "title": "x" * 81}]},
    # A text that is needed, and a letter that a page cannot show.
    _parts({**TEXT, "text": "  \n "}), _parts({**QUOTE, "name": ""}), _parts({"kind": "text"}),
    _parts({**POINTS, "items": [{"title": " "}, {"title": "b"}]}),
    _parts({**TEXT, "text": "a\x00b"}), _parts({**TEXT, "text": "a\ud800"}),
    _parts({**TEXT, "text": 3}), _parts({**TEXT, "title": ["x"]}),
]


@pytest.mark.parametrize("bad", BAD)
def test_the_model_refuses(bad: Any) -> None:
    with pytest.raises(ValidationError):
        form_landing.Landing.model_validate(bad)
    with pytest.raises(ValidationError):
        forms.FormIn.model_validate({"name": "A", "landing": bad})


def test_a_page_keeps_its_parts_in_their_order() -> None:
    landing = form_landing.Landing.model_validate({"parts": [
        FORM, {**TEXT, "title": None, "text": " One \r\n two\n\n\n\n three "},
        {**QUOTE, "role": "", "name": "  Meera\n Iyer "}]})
    want = {"parts": [{"kind": "form"}, {"kind": "text", "text": "One\ntwo\n\nthree"},
                      {"kind": "quote", "text": "It works.", "name": "Meera Iyer"}]}
    assert form_landing.stored(landing) == want
    assert json.loads(form_landing.stored_json(landing)) == want
    assert form_landing.landing_of(want) == form_landing.landing_of(json.dumps(want)) == want
    assert form_landing.stored(None) is form_landing.stored_json(None) is None
    # A save of what a read gives changes nothing, so a PATCH keeps the page.
    again = forms.FormIn.model_validate({"name": "A", "landing": form_landing.landing_of(want)})
    assert form_landing.stored(again.landing) == want


BIDI = [*range(0x202a, 0x202f), *range(0x2066, 0x206a)]


@pytest.mark.parametrize("mark", [chr(c) for c in BIDI], ids=[f"U+{c:04X}" for c in BIDI])
def test_no_text_of_a_part_holds_a_mark_that_turns_letters(mark: str) -> None:
    """"gro.live" with U+202E reads as "evil.org". The marks go out on a save,
    and out of a row that no save of ours wrote. Mutation: keep them -> red."""
    def turn(value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            return {k: v if k == "kind" else turn(v, k) for k, v in value.items()}
        if isinstance(value, list):
            return [turn(v) for v in value]
        return f"{mark}{value[:2]}{mark}{value[2:]}{mark}"

    dirty = turn(PAGE)
    assert mark in json.dumps(dirty, ensure_ascii=False)
    assert form_landing.stored(form_landing.Landing.model_validate(dirty)) == PAGE
    assert form_landing.landing_of(dirty) == PAGE
    assert mark not in _draw(dirty)
    with pytest.raises(ValidationError, match="empty"):
        form_landing.Landing.model_validate(_parts({**TEXT, "text": f" {mark} {mark}"}))


def test_a_page_stops_before_the_check() -> None:
    """The longest page that the model takes fits in the CHECK of the column.
    Without the limit, eight long parts are over 40,000 letters, and the save
    would be a 500. Mutation: drop the limit -> red."""
    long = {"kind": "questions", "items": [{"question": "q\"" * 60, "answer": "ü\n" * 300}] * 8}
    with pytest.raises(ValidationError, match="too long"):
        form_landing.Landing.model_validate(_parts(*[long] * 7))
    assert form_landing.LANDING_MAX < 16384


@pytest.mark.parametrize("raw", [None, "", "no json", "[" * 5000, [], 3, True, b"\xff", {},
                                 {"parts": []}, {"parts": "x"}, {"parts": {"a": 1}}])
def test_a_value_that_is_no_page_is_a_plain_form(raw: Any) -> None:
    assert form_landing.landing_of(raw) is None


@pytest.mark.parametrize("raw", [*BAD[1:], {"parts": [3, "x", [], {}, None]},
                                 {"parts": [FORM] * 400}, {"parts": [QUOTE] * 400}])
def test_a_stored_page_never_raises_and_has_one_form(raw: Any) -> None:
    got = form_landing.landing_of(raw)
    if got is None:
        return
    assert [p["kind"] for p in got["parts"]].count("form") == 1
    assert 1 <= len(got["parts"]) <= form_landing.PARTS_MAX
    form_landing.Landing.model_validate(got)
    assert '<form id="form"' in _draw(raw)


def test_the_form_answers_with_the_page_and_never_loses_it(on, monkeypatch) -> None:
    monkeypatch.setattr(forms, "current_tenant", lambda: ORG)
    assert "landing" in forms.FORM_KEYS
    row = SimpleNamespace(
        id=uuid.uuid4(), name="A", target="lead", lead_pipeline_id=None, deal_pipeline_id=None,
        deal_stage_id=None, fields=[], owner_rule={"kind": "member", "email": "a@b.test"},
        allowed_origins=[], thank_you={"kind": "message", "text": "T"}, show_marketing_box=True,
        source_tags=[], daily_cap=500, privacy_contact=None, campaign_id=None, closes_at=None,
        status="draft", version=1, token=None, submissions_total=0, created_by="a@b.test",
        created_at=None, updated_at=None, confirmation_mail=None, design={},
        landing=json.dumps(PAGE))
    assert forms.form_out(row)["landing"] == PAGE
    assert forms.history_values(row)["landing"] == PAGE
    body = forms.FormIn.model_validate(forms._form_in_of(row))
    assert form_landing.stored(body.landing) == PAGE, "the merge of a PATCH"
    # With the flag off, the form reads as a plain form: no key, and not null.
    # Null would make an editor send null, and the save would remove the page.
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    assert "landing" not in forms.form_out(row)
    assert forms.FormIn.model_validate(forms._form_in_of(row)).landing is None
    assert forms.history_values(row)["landing"] == PAGE, "a record holds what the row holds"
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "*", raising=False)
    del row.landing
    assert forms.form_out(row)["landing"] is None


# ── 4. The page ─────────────────────────────────────────────────────────────


def _hostile() -> dict[str, Any]:
    """A page whose each text is hostile, as a row that no save of ours wrote."""
    bad = XSS
    return {"parts": [
        {"kind": "points", "title": bad, "items": [
            {"title": "<img src=x onerror=alert(1)>", "text": bad},
            {"title": "</style><script>x</script>", "text": "javascript:alert(1)"}]},
        {"kind": "text", "title": bad, "text": f"{bad}\n\n<a href='https://evil.test'>x</a>"},
        {"kind": "quote", "text": bad, "name": bad[:80], "role": "\" style=\"x"},
        {"kind": "form", "title": bad},
        {"kind": "questions", "title": bad, "items": [{"question": bad, "answer": bad}]}]}


def _calm(value: Any, key: str = "") -> Any:
    """The same page with harmless words."""
    if isinstance(value, dict):
        return {k: v if k == "kind" else _calm(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_calm(v) for v in value]
    return "a\n\nb" if value.count("\n\n") else "Calm"


class _Tags(HTMLParser):
    """What a browser builds: each tag, and the name and value of each attribute."""

    def __init__(self, page: str) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str, str]] = []
        self.feed(page)

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        self.tags.append(tag)
        self.attrs += [(tag, name, value or "") for name, value in attrs]


@pytest.mark.parametrize("look", form_design.LOOKS)
def test_hostile_text_is_escaped_in_each_part(world, on, look: str) -> None:  # noqa: F811
    """Mutation: one text with no ``esc`` -> a tag that is not ours -> red."""
    def get(landing: Any, **words: str) -> str:
        form = _form(landing=landing, design={"look": look, **words})
        res = world.client.get(f"/f/{world.add(form)}")
        assert res.status_code == 200, res.text
        return res.text

    page = get(_hostile(), headline=XSS[:80], intro=XSS, button="</a><b onclick=x>x")
    seen, calm = _Tags(page), _Tags(get(_calm(_hostile()), headline="a", intro="b", button="c"))
    assert seen.tags == calm.tags, "each hostile text is words, and never a tag"
    assert [(t, n) for t, n, _ in seen.attrs] == [(t, n) for t, n, _ in calm.attrs]
    assert not [n for _, n, _ in seen.attrs if n.startswith("on") or n == "style"]
    assert not {"img", "iframe", "object", "base", "link"} & set(seen.tags)
    assert page.count("<script") == page.count("</script>") == 1
    assert page.count("<style") == page.count("</style>") == 1
    words = html.escape(XSS.strip("\u2028"), quote=True)
    assert page.count(words) >= 8, "the words show, as words"


def test_the_only_new_link_is_the_form(world, on) -> None:  # noqa: F811
    address = {"parts": [FORM, {**TEXT, "text": "See https://evil.test and www.evil.test"},
                         {**QUOTE, "role": "mailto:a@evil.test"}]}
    for landing in (PAGE, address, _hostile()):
        page = world.client.get(f"/f/{world.add(_form(landing=landing))}").text
        found = re.findall(r'\b(?:href|src|action|formaction|srcset|poster|data)="([^"]*)"', page)
        # "#" is the link after a post, which the plain page has too.
        assert set(found) == {"#form", "#"}, found
        assert not re.search(r"url\(|@import|image-set|expression\(", page.split("</style>")[0])


def test_the_csp_is_the_one_of_the_plain_page(world, on) -> None:  # noqa: F811
    def csp(**over: Any) -> str:
        res = world.client.get(f"/f/{world.add(_form(**over))}")
        nonce = re.search(r'<script nonce="([^"]+)"', res.text).group(1)
        return res.headers["content-security-policy"].replace(nonce, "N")

    for keys in ({}, {"allowed_origins": ["https://shop.test"]}):
        assert csp(landing=PAGE, **keys) == csp(**keys)
    assert "img-src" not in csp(landing=PAGE)


def test_the_page_holds_each_part_and_the_whole_form(world, on) -> None:  # noqa: F811
    design = {"headline": "Print a metre tall", "intro": "Overnight.", "button": "Book a demo"}
    page = world.client.get(f"/f/{world.add(_form(name='Inside', landing=PAGE, design=design))}").text
    body = _body(page)
    for words in ("Built for big work", "1,200 mm", "Tall parts in one piece.", "Why", "Three.",
                  "It works.", "Meera Iyer", "Tooling", "How long?", "Ten days.",
                  "Print a metre tall", "Overnight.", ORG_NAME, form_landing.FOOT_NOTE):
        assert words in body, words
    assert "Inside" not in page, "a visitor never reads the name of a form with a headline"
    assert "<title>Print a metre tall</title>" in page
    assert '<meta name="description" content="Overnight.">' in page
    assert '<meta name="robots" content="noindex">' in page
    # An iPhone must not turn a number in a text into a link. The golden holds
    # each other page without this tag.
    assert ('<meta name="format-detection" content="telephone=no, date=no, address=no, '
            'email=no">') in page
    # One h1, then h2, then h3. The order of the parts is the order of the page.
    assert re.findall(r"<h(\d)", body) == ["1", "2", "3", "3", "2", "2", "2"]
    at = [body.index(w) for w in ("Built for", ">Why<", "It works", "Book a demo</h2>", "How long")]
    assert at == sorted(at)
    assert "<p dir=\"auto\">One.<br>Two.</p><p dir=\"auto\">Three.</p>" in body
    # The form is the form of the plain page, with its consent texts and script.
    block = re.search(r'<form id="form".*?</form>', page, re.S).group(0)
    other = world.client.get(f"/f/{world.add(_form(design=design))}").text
    assert block == re.search(r'<form id="form".*?</form>', other, re.S).group(0)
    for part in ('id="status"', 'id="go"', 'id="notice"', 'name="x-hp-n"', "var C="):
        assert page.count(part) == 1 == other.count(part), part
    assert re.search(r"\}\(\);|\(function\(\)\{.*\}\)\(\);", page, re.S)


def test_the_top_of_the_page(on) -> None:
    logo = form_design.Logo(PNG, ORG_NAME)
    live = {"t": {}}
    page = _draw(design={"button": "Ask us"}, config=live)
    assert page.count('href="#form"') == 2 and page.count(">Ask us</a>") == 2
    assert f'<p class="l-org" dir="auto">{ORG_NAME}</p>' in page and "<img" not in page
    assert f">{form_landing.GO_WORD}</a>" in _draw(config=live), "never 'Send' at the top"
    with_logo = _draw(design={"logo": True}, logo=logo, config=live)
    assert f'<img class="logo" src="{PNG}" alt="{ORG_NAME}">' in with_logo
    assert 'class="l-org"' not in with_logo
    # A page that starts with the form shows it beside the headline.
    beside = _draw({"parts": [FORM, TEXT]}, config=live)
    assert 'class="l-hero l-with l-ask"' in beside and 'class="l-form"' not in beside
    assert beside.count('<form id="form"') == 1 and beside.count('href="#form"') == 1
    # A name of nobody leaves no empty line.
    assert 'class="l-org"' not in _draw(org="", config=live)


def test_the_preview_has_no_script_and_no_link(on, monkeypatch) -> None:
    """A frame of the app follows a link to a page of the app."""
    raw = {"name": "A", "landing": PAGE, "design": {"headline": "Hi", "background": "clear"}}
    page = form_preview.draft_page(raw, ORG_NAME, NONCE, None, ORG).decode()
    assert "Built for big work" in page and "<script" not in page
    assert "href=\"#form\"" not in page and '<a class="l-cta" dir="auto">' in page
    assert "disabled>" in page and "http-equiv" in page
    assert "--bg:#ffffff" in page, "a landing page always has a ground of its own"
    # A draft that is not whole draws what it can.
    for landing in ({"parts": [{"kind": "text", "text": ""}, POINTS]}, {"parts": [3]}):
        assert '<form id="form"' in form_preview.draft_page(
            {"landing": landing}, ORG_NAME, NONCE, None, ORG).decode()


def test_after_a_post_only_the_thank_you_stays() -> None:
    """The form is in the middle of a long page. When it hides, the CSS hides
    each other part, or the thank-you is off the screen."""
    css = form_landing.page_css({})
    hide = re.search(r"([^{}]*)\{display:none\}\.l:has\(form\[hidden\]\) \.l-hero", css).group(1)
    for cls in (".l-p", ".l-act", ".l-top a", ".l-card h2"):
        assert f".l:has(form[hidden]) {cls}" in hide
    page = _draw()
    for cls in re.findall(r'<section class="([^"]+)"', page):
        assert cls.split()[0] in ("l-hero", "l-form", "l-p"), cls


def test_the_style_never_reaches_a_plain_page() -> None:
    style = _draw().split("</style>")[0]
    assert ".l-hero" in style
    assert ".l-" not in form_page._STYLE and ".l{" not in form_page._STYLE
    names = set(re.findall(r"var\(--(\w+)\)", style))
    root = set(re.findall(r"--(\w+):", style))
    assert names <= root, names - root


# ── 5. The colours ──────────────────────────────────────────────────────────

_GRID = [f"#{r}{g}{b}" for r, g, b in itertools.product(("00", "33", "77", "aa", "ff"), repeat=3)]


@pytest.mark.parametrize("look", form_design.LOOKS)
def test_each_look_is_readable(look: str) -> None:
    """WCAG AA, 4.5:1, for each text of a landing page and each main colour of
    a grid. ``test_crm_form_design.py`` holds the inks of the form itself."""
    ratio = form_design.contrast
    for color in [None, *_GRID]:
        design = {"look": look, **({"color": color} if color else {})}
        base, v = form_design.page_vars(design), form_landing.page_vars(design)
        at = (look, color)
        grounds = {v["lh"], base["bg"]} if look in ("clean", "night") else {v["lh"]}
        for ground in grounds:  # a ground that fades into the page
            assert ratio(v["lhf"], ground) >= 4.5 and ratio(v["lhm"], ground) >= 4.5, at
        cta = v["lh"] if v["lcb"] == "transparent" else v["lcb"]
        assert ratio(v["lcf"], cta) >= 4.5, at
        for ground in (base["bg"], v["ld"]):
            for ink in (base["fg"], base["mut"], v["lac"]):
                assert ratio(ink, ground) >= 4.5, (*at, ink, ground)
        assert ratio(v["lq"], "#111111") >= 4.5, at


def test_a_colour_that_skips_the_reader_stays_out_of_the_css() -> None:
    bad = "x;}</style><script>"
    raw = {"look": bad, "corners": bad, "color": bad, "background": bad, "columns": bad}
    assert form_landing.page_css(raw) == form_landing.page_css({})


# ── 6. The save and the publish ─────────────────────────────────────────────


def _in(**over: Any) -> forms.FormIn:
    return forms.FormIn.model_validate({"name": "A", **over})


def _code(exc: pytest.ExceptionInfo) -> tuple[int, str]:
    return exc.value.status_code, exc.value.detail["code"]


async def test_the_flag_stops_a_new_page_and_never_loses_a_stored_one(on, monkeypatch) -> None:
    """Mutation: store the body of a save with the flag off -> the page that
    the member cannot see is gone -> red."""
    monkeypatch.setattr(forms, "current_tenant", lambda: ORG)
    odd = {**PAGE, "later": [1]}  # a key that this release does not know
    row = SimpleNamespace(landing=json.dumps(odd))
    other = {"parts": [FORM]}

    async def saved(*args: Any, **keys: Any) -> Any:
        value = await forms.landing_value(None, *args, **keys)
        return value if value is None else json.loads(value)

    assert await saved(_in(landing=PAGE)) == PAGE and await saved(_in()) is None
    assert await saved(_in(landing=other), row) == other and await saved(_in(), row) is None
    assert await saved(_in(), row, sent=False) == odd, "with the flag on too"
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    for args in ((_in(landing=PAGE),), (_in(landing=other), row)):
        with pytest.raises(HTTPException) as exc:
            await forms.landing_value(None, *args)
        assert _code(exc) == (409, "landing_off")
    assert await saved(_in()) is None and await saved(_in(), SimpleNamespace(landing=None)) is None
    assert await saved(_in(), row, sent=False) == odd, "a save that names no page keeps it"
    assert await saved(_in(landing=PAGE), row) == odd, "a save of the same page keeps it"
    assert await saved(_in(), row, sent=True) is None, "null removes it"


ASKS = ("Password", "Your pass-word", "PASSCODE", "OTP", "Enter the OTPs", "O.T.P.",
        "One-time password", "one time code", "CVV", "cvc2", "C V V", "Card number",
        "Credit card no.", "Debit card no 16 digits", "card-number", "Your card number",
        "UPI PIN", "Your U.P.I. pin", "ATM PIN", "ATM PIN code", "MPIN", "M-PIN", "TPIN",
        "Debit card PIN", "Bank PIN", "Passw0rd", "P@$$w0rd", "Net banking login pin",
        "PAN, Aadhaar and credit card number",
        "\uff30\uff41\uff53\uff53word", "Pas\u200bsword", "p\u00e1ssword")
FINE = ("PIN code", "Pin", "Pincode", "Area PIN code", "Passport number", "Compass",
        "Business card", "Business card? No problem", "Cardiology", "Member number",
        "Scorecard", "Phone number", "Options", "Laptop model", "Bypass valve", "Passenger name",
        "PAN card number", "PAN Card No.", "Aadhaar card number", "Aadhar card no", "Voter ID card number",
        "ID card number", "Identity card number", "Loyalty card number", "Job card number",
        "PWD category", "7 pin socket", "Pass percentage", "UPI ID", "Card type", "No. of cards")


@pytest.mark.parametrize("label", ASKS)
def test_a_label_that_asks_for_a_secret(label: str) -> None:
    assert form_landing.secret_label([{"label": "Name"}, {"label": label}]) == label
    assert form_landing.secret_label([{"label": "Name", "placeholder": label}]) == label


@pytest.mark.parametrize("label", FINE)
def test_a_label_that_does_not(label: str) -> None:
    """Honest questions of a vendor form in India. Mutation: refuse each card,
    or each "pwd" -> red."""
    assert form_landing.secret_label([{"label": label, "placeholder": None}]) is None


async def test_a_publish_of_a_landing_page_asks_for_no_secret(on, monkeypatch) -> None:
    """Mutation: check a plain form too, or a form with the flag off -> red."""
    async def check_form(_db: Any, body: Any, _member: str) -> dict[str, Any]:
        return {"fields": json.dumps([forms.stored_field(f) for f in body.fields]),
                "privacy_contact": None}

    monkeypatch.setattr(forms, "check_form", check_form)
    monkeypatch.setattr(forms, "current_tenant", lambda: ORG)
    field = {"key": "a", "label": "Card number", "type": "text"}
    page = _in(fields=[field], landing=PAGE)

    async def code(body: Any) -> tuple[int, str, str]:
        with pytest.raises(HTTPException) as exc:
            await forms.check_publish(None, body, "a@b.test")
        return (*_code(exc), exc.value.detail["message"])

    status, name, words = await code(page)
    assert (status, name) == (422, "asks_for_secret")
    for way_out in ("Card number", "Change its words or remove it", "a plain form"):
        assert way_out in words, words
    after = (422, "privacy_contact_required")  # the next check of a publish
    assert (await code(_in(fields=[field])))[:2] == after
    assert (await code(_in(fields=[{**field, "label": "PIN code"}], landing=PAGE)))[:2] == after
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "", raising=False)
    assert (await code(page))[:2] == after


# ── 7. The flag ─────────────────────────────────────────────────────────────


def test_the_flag_needs_the_forms_flag(monkeypatch) -> None:
    crm_switch_on(monkeypatch, "acme,globex")
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_forms_orgs", "", raising=False)
    monkeypatch.setattr(settings, "crm_form_landing_orgs", "*", raising=False)
    assert not flags.form_landing_allowed("acme")
    monkeypatch.setattr(settings, "crm_forms_orgs", "*", raising=False)
    assert flags.form_landing_allowed("acme") and not flags.form_landing_allowed(None)
    monkeypatch.setattr(settings, "crm_form_landing_orgs", "ACME", raising=False)
    assert flags.form_landing_allowed("acme") and not flags.form_landing_allowed("globex")
    monkeypatch.setattr(settings, "crm_form_landing_orgs", "", raising=False)
    assert not flags.form_landing_allowed("acme")


def test_the_flag_is_owner_only_and_has_one_reader() -> None:
    from acb_common.flag_registry import OWNER_ONLY_FLAGS, FlagRegistry
    from gateway import flag_reload
    from gateway.routes.crm import settings as crm_settings

    assert FlagRegistry.model_fields["crm_form_landing_orgs"].default == ""
    assert "crm_form_landing_orgs" in OWNER_ONLY_FLAGS
    assert flag_reload.reloadable("CRM_FORM_LANDING_ORGS")
    assert "form_landing" in crm_settings.CrmModeModel.model_fields
    readers = {p.relative_to(_GATEWAY).as_posix() for p in _GATEWAY.rglob("*.py")
               if "crm_form_landing_orgs" in p.read_text(encoding="utf-8")}
    assert readers == {"routes/crm/flags.py"}


def test_an_org_off_the_list_sees_the_plain_form(world, monkeypatch, on) -> None:  # noqa: F811
    token = world.add(_form(landing=PAGE))
    assert 'class="l"' in world.client.get(f"/f/{token}").text
    monkeypatch.setattr(get_settings(), "crm_form_landing_orgs", "another", raising=False)
    assert 'class="l"' not in world.client.get(f"/f/{token}").text


def test_the_renderer_reads_no_database_and_takes_no_org_key() -> None:
    tree = ast.parse((_GATEWAY / "routes/crm/form_landing.py").read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom | ast.Import)
             for a in n.names}
    assert not names & {"text", "get_db", "tenant_session", "_tenant_session"}
