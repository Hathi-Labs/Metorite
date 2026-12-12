"""CRM-FORMS WF-1a and UX-6 (tasks 5891 and 5016): the look of a web form, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-1a and UX-6
build notes". Code: ``gateway/routes/crm/form_design.py``, ``form_page.py``,
``form_preview.py`` (``POST /crm/forms/preview``), ``public_form.py`` and
``form_embed.py``. The R8 half is ``TestTheDesign`` of ``test_crm_forms_r8.py``.

Mutations this file catches (R7):

* a colour, a look or a text that reaches the page unchecked
  -> ``test_a_hostile_design_never_reaches_the_page`` and
  ``test_the_model_refuses``;
* an ink that a person cannot read -> ``test_each_look_is_readable``;
* a change of the plain page of an old form
  -> ``test_a_form_with_no_design_is_the_plain_page``;
* the name of the form on a page that has a headline
  -> ``test_a_visitor_reads_the_headline_and_never_the_name``;
* ``img-src`` on a page with no logo, or an SVG logo
  -> ``test_the_csp_lets_an_image_in_only_for_a_logo`` and
  ``test_a_logo_is_a_raster_whose_bytes_agree``;
* a preview that answers 500, stores, or runs a script -> section 6.
"""

from __future__ import annotations

import base64
import itertools
import json
import re
import struct
import uuid
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.crm import (
    form_consent,
    form_design,
    form_embed,
    form_page,
    form_preview,
    forms,
)
from pydantic import ValidationError

from tests.unit.test_crm_public_form import (  # noqa: F401 — the fixture `world`
    ORG,
    ORG_NAME,
    XSS,
    _form,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
NONCE = "n0nce"
FIELDS = [{"key": "email", "label": "Email", "type": "email", "required": True,
           "placeholder": None, "options": None, "maps_to": None}]


def _page(design: dict[str, Any] | None = None, *, name: str = "Contact us",
          fields: list[dict[str, Any]] | None = None, config: Any = None, **over: Any) -> str:
    return form_page.render_form(name, FIELDS if fields is None else fields, NONCE, config,
                                 design=design, **over).decode()


def _style(page: str) -> str:
    return re.search(r"<style[^>]*>(.*?)</style>", page, re.S).group(1)


def _vars(css: str) -> dict[str, str]:
    root = re.search(r":root\{(.*?)\}", css).group(1)
    return dict(v[2:].split(":", 1) for v in root.split(";"))


def _png(width: int = 64, height: int = 32) -> bytes:
    head = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + head
            + struct.pack(">I", zlib.crc32(b"IHDR" + head)) + b"\x00" * 32)


def _uri(data: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


# ── 1. The migration ────────────────────────────────────────────────────────


def test_the_migration_expands_only() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS design JSONB" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    assert "SET lock_timeout" in sql and "NOT NULL DEFAULT '{}'::jsonb" in sql
    code = "\n".join(line.split("--")[0] for line in sql.splitlines())
    assert not re.search(r"\b(DROP|RENAME|DELETE|UPDATE)\b", code, re.I)


# ── 2. The model ────────────────────────────────────────────────────────────


HOSTILE_COLORS = ("red", "#fff", "#12345", "#1234567", "#12345g", "#1a7f5a;", "#1a7f5a\n",
                  " #1a7f5a", "url(https://x.test)", "#000000}</style><script>alert(1)</script>",
                  "var(--x)", "#\uff11\uff12\uff13\uff14\uff15\uff16")


@pytest.mark.parametrize("bad", [
    *({"color": c} for c in HOSTILE_COLORS),
    {"look": "neon"}, {"look": ""}, {"look": XSS}, {"corners": "999px"}, {"columns": 3},
    {"columns": "2"}, {"background": "url(x)"}, {"logo": "yes"}, {"logo": 1},
    {"headline": "x" * 81}, {"intro": "x" * 241}, {"button": "x" * 31},
    {"layout": "popup"}, {"layout": XSS}, {"picture": "https://evil.test/x.png"},
    {"picture": "data:image/png;base64,aaaa"}, {"picture": XSS}, {"picture": 3},
    {"picture": "11111111-1111-4111-8111-111111111111\n"}, {"picture_alt": "x" * 161},
    {"picture_alt": "a\x00"},
    {"headline": "a\x00b"}, {"button": "a\ud800"}, {"headline": 3}, {"css": "body{}"},
])
def test_the_model_refuses(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        form_design.FormDesign.model_validate(bad)
    with pytest.raises(ValidationError):
        forms.FormIn.model_validate({"name": "A", "design": bad})
    assert form_design.design_of(bad) == {}, "a stored row is checked again"


def test_the_design_keeps_only_what_changes_the_page() -> None:
    given = {"headline": "  Get\n a quote ", "intro": "", "button": None, "look": "clean",
             "columns": 1, "corners": "round", "color": "#1A7F5A", "background": "auto",
             "logo": False}
    want = {"headline": "Get a quote", "corners": "round", "color": "#1a7f5a"}
    assert form_design.stored_design(form_design.FormDesign.model_validate(given)) == want
    assert form_design.design_of(given) == want
    assert form_design.design_of(json.dumps(given)) == want
    assert form_design.stored_design(None) == {}
    # One bad key leaves the good ones.
    assert form_design.design_of({**given, "color": "red"}) == {
        "headline": "Get a quote", "corners": "round"}


@pytest.mark.parametrize("raw", [None, "", "not json", "[" * 5000, [], 3, True, {"look": {}},
                                 {"headline": []}, b"\xff"])
def test_a_stored_design_never_raises(raw: Any) -> None:
    assert form_design.design_of(raw) == {}


def test_a_form_answer_carries_the_design_and_a_patch_keeps_it() -> None:
    assert "design" in forms.FORM_KEYS
    row = SimpleNamespace(
        id=uuid.uuid4(), name="A", target="lead", lead_pipeline_id=None, deal_pipeline_id=None,
        deal_stage_id=None, fields=[], owner_rule={"kind": "member", "email": "a@b.test"},
        allowed_origins=[], thank_you={"kind": "message", "text": "T"}, show_marketing_box=True,
        source_tags=[], daily_cap=500, privacy_contact=None, campaign_id=None, closes_at=None,
        status="draft", version=1, token=None, submissions_total=0, created_by="a@b.test",
        created_at=None, updated_at=None, confirmation_mail=None,
        design='{"look": "bold", "color": "red"}')
    assert forms.form_out(row)["design"] == {"look": "bold"}
    again = forms.FormIn.model_validate(forms._form_in_of(row))
    assert form_design.stored_design(again.design) == {"look": "bold"}
    del row.design
    assert forms.form_out(row)["design"] == {}


# ── 3. The page ─────────────────────────────────────────────────────────────


#: The plain page: a form with no design. A change here changes each public
#: form that has no look, so it is a decision and not a side effect.
_PLAIN = {
    "body": "margin:0;padding:16px;font:16px/1.5 system-ui,-apple-system,'Segoe UI',sans-serif;"
            "color:#1f2328;background:#fff",
    "main": "max-width:560px;margin:0 auto;overflow-wrap:anywhere",
    "h1": "font-size:28px;margin:0 0 24px;font-weight:700;line-height:1.2;font-family:inherit;"
          "letter-spacing:-.015em",
    "label": "display:block;font-weight:600;margin:0 0 6px",
    ".req": "font-weight:400;font-size:14px;color:#57606a",
    "textarea": "min-height:120px;resize:vertical;border-radius:10px",
    "button": "min-height:50px;width:auto;padding:8px 28px;font:inherit;font-weight:600;border:0;"
              "border-radius:10px;background:#1f2328;color:#fff;cursor:pointer",
    ":focus-visible": "outline:3px solid #0969da;outline-offset:2px",
    "[aria-invalid=true]": "border-color:#cf222e",
    ".err": "display:block;padding:6px 0 0;color:#cf222e;font-size:14px;line-height:20px",
    ".notice": "font-size:13px;color:#57606a;margin:4px 0 20px",
    "input[type=text],input[type=email],input[type=tel],input[type=number],input[type=date],"
    "select,textarea": "width:100%;min-height:48px;padding:10px 14px;font:inherit;"
                       "border:solid #8c959f;border-width:1px;border-radius:10px;background:#fff;"
                       "color:inherit",
}


def test_a_form_with_no_design_is_the_plain_page() -> None:
    page = _page()
    css = _style(page)
    values = _vars(css)
    flat = re.sub(r"var\(--(\w+)\)", lambda m: values[m.group(1)], css).replace("#ffffff", "#fff")
    rules = dict(re.findall(r"([^{}]+)\{([^{}]*)\}", flat))
    for selector, want in _PLAIN.items():
        assert set(rules[selector].split(";")) == set(want.split(";")), selector
    assert "accent-color" not in css and "grid" not in css and "a{color" not in css
    assert page.split('<body class="h">', 1)[1] == (
        '<main><h1>Contact us</h1><form id="form" method="post" novalidate>'
        '<div class="f"><label for="f_email">Email <span class="req">(Required)</span></label>'
        '<input type="email" id="f_email" name="f_email" aria-describedby="e_email" '
        'required aria-required="true" maxlength="254" dir="auto">'
        '<span class="err" id="e_email" role="alert"></span></div>'
        '<div class="hp" aria-hidden="true"><label for="hp">Leave this empty</label>'
        '<input type="text" id="hp" name="x-hp-n" tabindex="-1" autocomplete="off"></div>'
        '<button type="submit" id="send" disabled>Send</button></form>'
        '<p id="status" role="status" aria-live="polite"></p>'
        '<p><a id="go" href="#" target="_top" rel="noopener" hidden>Continue</a></p></main>'
        "</body></html>")
    assert _page({}) == page and _page(form_design.design_of({"look": "clean"})) == page
    # The CSP is byte for byte the CSP of before.
    assert form_page.page_csp("N", (), script=True) == (
        "default-src 'none'; style-src 'nonce-N'; base-uri 'none'; form-action 'none'; "
        "script-src 'nonce-N'; connect-src 'self'; frame-ancestors *")
    assert form_page.page_csp("N", (), script=False, preview=True) == (
        "default-src 'none'; style-src 'nonce-N'; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'self'; sandbox")


def test_the_words_of_the_design_are_on_the_page() -> None:
    page = _page({"headline": "Get a quote", "intro": "We answer in a day.", "button": "Ask us"},
                 name="Q4 internal test")
    assert "<title>Get a quote</title>" in page and '<h1 dir="auto">Get a quote</h1>' in page
    assert '<p class="intro" dir="auto">We answer in a day.</p>' in page
    assert ">Ask us</button>" in page and ">Send<" not in page
    assert "Q4 internal test" not in page


@pytest.mark.parametrize("look", form_design.LOOKS)
def test_each_look_keeps_the_form_whole(look: str) -> None:
    """Each look draws the same inputs, the honeypot, the consent texts, one
    style and one script. A look changes the style only."""
    config = {"fields": [], "t": form_page.TEXTS}
    plain = _page(config=config, notice="Notice", box="Box")
    page = _page({"look": look, "corners": "round", "color": "#1a7f5a"}, config=config,
                 notice="Notice", box="Box")
    assert page.split("<main>", 1)[1] == plain.split("<main>", 1)[1]
    assert page.count("<style") == page.count("<script") == 1
    css = _style(page)
    assert "min-height:48px" in css and ":focus-visible{outline:3px solid var(--ring)" in css
    assert not re.search(r"url\(|@import|expression|//", css)
    assert set(re.findall(r"var\(--(\w+)\)", css)) <= set(_vars(css))


def test_the_looks_are_six() -> None:
    """``picture`` has the colours of ``clean``: the photo is its difference
    (``test_crm_form_layout.py``)."""
    seen = {json.dumps(form_design.page_vars({"look": k}), sort_keys=True)
            for k in form_design.LOOKS}
    assert len(seen) == 5 == len(form_design.LOOKS) - 1
    assert form_design.page_vars({"look": "picture"}) == form_design.page_vars({})
    v = {k: form_design.page_vars({"look": k}) for k in form_design.LOOKS}
    assert (v["clean"]["bg"], v["clean"]["fbw"], v["clean"]["fr"]) == ("#ffffff", "1px", "10px")
    assert (v["soft"]["bw"], v["soft"]["br"], v["soft"]["fbg"]) == ("100%", "999px", "#ffffff")
    assert (v["bold"]["fbw"], v["bold"]["fr"]) == ("3px", "0")
    assert (v["quiet"]["bg"], v["quiet"]["fbw"], v["quiet"]["mbg"]) == (
        "#ffffff", "0 0 2px", "transparent")
    assert "serif" in v["quiet"]["hf"]
    assert form_design.contrast("#ffffff", v["night"]["bg"]) > 15


def test_two_columns_never_bring_a_sent_form_back() -> None:
    """The script sets ``hidden`` on the form after a post. ``display:grid``
    on the form alone beats the browser's rule for ``hidden``."""
    fields = [*FIELDS, {"key": "m", "label": "M", "type": "longText"},
              {"key": "t", "label": "T", "type": "checkbox"}]
    page = _page({"columns": 2}, fields=fields, box="Box")
    css = _style(page)
    assert "form:not([hidden]){display:grid" in css and "form{display" not in css
    assert "@media (min-width:520px)" in css
    wide = 3 + len(FIELDS) % 2
    assert page.count('<div class="f w">') == wide, "the long text, both tick boxes, a lone field"
    assert '<div class="f w">' not in _page(fields=fields, box="Box")


# ── 4. Hostile values ───────────────────────────────────────────────────────


HOSTILE = ["</style><script>alert(1)</script>", "red;}body{display:none", XSS,
           "#1a7f5a;background:url(https://evil.test/x)"]


@pytest.mark.parametrize("bad", HOSTILE)
def test_a_hostile_design_never_reaches_the_page(world, bad: str) -> None:  # noqa: F811
    """A row that no save of ours wrote: each value of it is hostile."""
    raw = {k: bad for k in form_design.DESIGN_KEYS} | {
        "headline": bad[:80], "intro": bad, "button": bad[:30], "css": bad, "style": bad}
    token = world.add(_form(design=raw, name="Contact us"))
    res = world.client.get(f"/f/{token}")
    assert res.status_code == 200
    page = res.text
    assert page.count("<script") == page.count("</script>") == 1
    assert page.count("<style") == page.count("</style>") == 1
    assert "<img" not in page and "evil.test" not in _style(page)
    plain = world.client.get(f"/f/{world.add(_form(name='Contact us'))}").text
    assert _style(page) == _style(plain), "no hostile value changes the CSS"
    assert "img-src" not in res.headers["content-security-policy"]


def test_a_value_that_skips_the_reader_still_stays_out_of_the_css() -> None:
    """Defence in depth: ``page_vars`` checks the look, the corners and the
    colour itself, so a caller with a raw row draws the plain page."""
    bad = "x;}</style><script>"
    raw = {"look": bad, "corners": bad, "color": bad, "background": bad, "columns": bad}
    assert form_design.page_css(raw) == form_design.page_css({})
    assert bad not in form_design.look_css(raw)


def test_the_button_word_is_safe_in_the_script(world) -> None:  # noqa: F811
    """The script puts the button word back after a refused post."""
    word = "</script>\u2028&\"'"
    token = world.add(_form(design={"button": word}))
    page = world.client.get(f"/f/{token}").text
    assert page.count("</script>") == 1
    config = json.loads(re.search(r"var C=(\{.*?\});\(function", page).group(1))
    assert config["t"]["send"] == " ".join(word.split())
    assert config["t"]["sending"] == form_page.TEXTS["sending"]
    plain = world.client.get(f"/f/{world.add(_form())}").text
    assert json.loads(re.search(r"var C=(\{.*?\});\(function", plain).group(1))["t"] == form_page.TEXTS


# ── 5. The name, the contrast and the logo ──────────────────────────────────


def test_a_visitor_reads_the_headline_and_never_the_name(world) -> None:  # noqa: F811
    name, words = "Q4 internal test", "Get a quote"
    for over in ({}, {"status": "closed"}, {"status": "paused"}):
        token = world.add(_form(name=name, design={"headline": words}, **over))
        page = world.client.get(f"/f/{token}").text
        assert name not in page, over
        assert f"<title>{words}</title>" in page and f">{words}</h1>" in page, over
        old = world.client.get(f"/f/{world.add(_form(name=name, **over))}").text
        assert f"<title>{name}</title>" in old and f"<h1>{name}</h1>" in old, over
    row = SimpleNamespace(id=uuid.uuid4(), token="T" * 43, name=name, source_tags=[],
                          design={"headline": words})
    assert f'title="{words}"' in form_embed.embed_out(row, "https://f.test")["iframe_snippet"]
    row.design = {}
    assert f'title="{name}"' in form_embed.embed_out(row, "https://f.test")["iframe_snippet"]


_GRID = [f"#{r}{g}{b}" for r, g, b in itertools.product(("00", "33", "77", "aa", "ff"), repeat=3)]


@pytest.mark.parametrize("look", form_design.LOOKS)
@pytest.mark.parametrize("background", ["auto", "clear"])
def test_each_look_is_readable(look: str, background: str) -> None:
    """WCAG AA for each main colour of a grid: 4.5:1 for text, 3:1 for the
    focus ring and for the border of a field. A see-through page is white."""
    ratio = form_design.contrast
    for color in [None, *_GRID]:
        v = form_design.page_vars({"look": look, "background": background,
                                   **({"color": color} if color else {})})
        ground = "#ffffff" if v["bg"] == "transparent" else v["bg"]
        field = ground if v["fbg"] == "transparent" else v["fbg"]
        button = ground if v["mbg"] == "transparent" else v["mbg"]
        at = (look, background, color)
        for ink in ("fg", "mut", "err"):
            assert ratio(v[ink], ground) >= 4.5, (*at, ink)
        assert ratio(v["fg"], field) >= 4.5 and ratio(v["mut"], field) >= 4.5, at
        assert ratio(v["mfg"], button) >= 4.5, at
        for line in ("ring", "acc", "fbd"):
            assert ratio(v[line], ground) >= 3, (*at, line)
        # A button that the page hides has a border, or it is words.
        assert ratio(button, ground) >= 3 or v["bb"] != "0" or look == "quiet", at


def test_night_keeps_its_dark_page_and_the_preview_is_never_see_through() -> None:
    assert form_design.page_vars({"look": "night", "background": "clear"})["bg"] == "#10161d"
    # A look alone never makes the page see-through: dark words on a dark
    # website are words that nobody can read.
    for look in form_design.LOOKS:
        assert form_design.page_vars({"look": look})["bg"] != "transparent", look
    for design in ({"background": "clear"}, {"look": "quiet", "background": "clear"},
                   {"look": "soft", "background": "clear"}):
        assert form_design.page_vars(design)["bg"] == "transparent"
        assert form_design.page_vars(design, opaque=True)["bg"] == "#ffffff"


def test_a_logo_is_a_raster_whose_bytes_agree() -> None:
    good = _uri(_png())
    assert form_design.safe_image(good) == good
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>' + b" " * 64
    for bad in (None, "", 3, "https://x.test/a.png", "javascript:alert(1)", _uri(svg, "image/svg+xml"),
                _uri(svg), _uri(_png(), "image/jpeg"), _uri(_png(), "text/html"),
                good + '"><script>', good + "\n", "data:image/png;base64,!!!!",
                _uri(_png() + b"\x00" * (form_design.LOGO_MAX_BYTES + 1))):
        assert form_design.safe_image(bad) is None, str(bad)[:60]


def test_the_logo_of_a_look() -> None:
    light, dark = _uri(_png()), _uri(_png(80, 32))
    blob = {"logo": {"dataUri": light}, "logoDark": {"dataUri": dark}, "darkStyle": "own"}
    pick = form_design.pick_logo
    assert pick(blob, "Shop", dark=False) == form_design.Logo(light, "Shop")
    assert pick(blob, "Shop", dark=True) == form_design.Logo(dark, "Shop")
    assert pick(json.dumps({**blob, "darkStyle": "plate"}), "Shop", dark=True) == form_design.Logo(
        light, "Shop", plate=True)
    for none in (None, {}, {"logo": None}, {"logo": {"dataUri": "https://x.test"}}, "nope", []):
        assert pick(none, "Shop", dark=False) is None


def test_the_csp_lets_an_image_in_only_for_a_logo(world, monkeypatch) -> None:  # noqa: F811
    blob = {"logo": {"dataUri": _uri(_png())}}
    asked: list[dict[str, Any]] = []

    class _Db:
        @asynccontextmanager
        async def begin_nested(self):
            yield None

        async def execute(self, _sql: Any, params: dict[str, Any]) -> Any:
            asked.append(params)
            return SimpleNamespace(scalar_one_or_none=lambda: blob)

    real = form_design.read_logo

    async def read(db: Any, org: str, alt: str, design: Any) -> Any:
        return await real(_Db(), org, alt, design)

    monkeypatch.setattr(form_design, "read_logo", read)
    res = world.client.get(f"/f/{world.add(_form(design={'logo': True}))}")
    assert f'<img class="logo" src="{_uri(_png())}" alt="{ORG_NAME}">' in res.text
    assert "img-src data:" in res.headers["content-security-policy"]
    assert asked == [{"org": ORG, "dark": False}], "the organization of the door, and no other"
    blob["logo"] = {"dataUri": "https://evil.test/x.png"}
    for design in ({"logo": True}, {}):
        res = world.client.get(f"/f/{world.add(_form(design=design))}")
        assert "<img" not in res.text
        assert "img-src" not in res.headers["content-security-policy"]


async def test_a_logo_that_does_not_load_never_breaks_the_page() -> None:
    class _Db:
        def begin_nested(self):
            raise RuntimeError("no savepoint")

    assert await form_design.read_logo(_Db(), ORG, "Shop", {"logo": True}) is None
    assert await form_design.read_logo(_Db(), ORG, "Shop", {}) is None
    assert await form_design.read_logo(_Db(), None, "Shop", {"logo": True}) is None


# ── 6. The preview of unsaved edits ─────────────────────────────────────────


@pytest.fixture
def member(monkeypatch):
    """A client of the real CRM router, as a member with CRM access. The
    session is a fake that refuses each statement, so a store fails."""
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from acb_common.db import bind_tenant
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import crm as crm_package

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", "*", raising=False)

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            raise AssertionError("a preview runs no SQL here")

    @asynccontextmanager
    async def session():
        yield _Db()

    async def org_name(_db: Any, _org: Any) -> str:
        return ORG_NAME

    monkeypatch.setattr(form_preview, "_tenant_session", session)
    monkeypatch.setattr(form_consent, "org_name", org_name)
    user = UserContext(email="rep@shop.test", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:crm", "admin:access:manage"]))

    async def caller() -> Any:
        bind_tenant(ORG)
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = caller
    return TestClient(app, raise_server_exceptions=False)


def _draft(**over: Any) -> dict[str, Any]:
    return {"name": "Q4 internal test", "target": "lead", "show_marketing_box": True,
            "privacy_contact": "hello@shop.test", "version": 3,
            "fields": [{"key": "f1", "label": "Your email", "type": "email", "required": True,
                        "maps_to": None}], **over}


def test_the_preview_of_a_draft_is_the_page(member) -> None:
    res = member.post("/crm/forms/preview", json=_draft(design={
        "headline": "Get a quote", "button": "Ask us", "look": "bold", "color": "#1a7f5a"}))
    assert res.status_code == 200, res.text
    assert res.headers["content-type"].startswith("text/html")
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    csp = res.headers["content-security-policy"]
    assert "sandbox" in csp and "script-src" not in csp and "frame-ancestors 'self'" in csp
    page = res.text
    nonce = re.search(r'<style nonce="([^"]+)"', page).group(1)
    assert f"style-src 'nonce-{nonce}'" in csp
    # The frame of the app has no response header, so the page says it too.
    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
    assert "default-src &#x27;none&#x27;" in meta and nonce in meta and "img-src" not in meta
    assert page.index("http-equiv") < page.index("<style")
    assert "<script" not in page and "disabled" in page and "Q4 internal test" not in page
    assert ">Get a quote</h1>" in page and ">Ask us</button>" in page and "#1a7f5a" in page
    assert "Your email" in page and "write to hello@shop.test" in page
    assert "Send me news" in page, "the marketing box, because the form has an email field"


def test_the_public_page_says_its_csp_in_the_header_only(world) -> None:  # noqa: F811
    assert "http-equiv" not in world.client.get(f"/f/{world.add(_form())}").text


@pytest.mark.parametrize("body", [
    {}, {"name": ""}, {"name": None, "fields": None, "design": None}, {"name": 3, "fields": 3},
    {"fields": [None, 3, "x", [], {}, {"key": "a"}, {"key": "a", "label": "A", "type": "nope"}]},
    {"fields": [{"key": "a", "label": "", "type": "select"}] * 200},
    {"design": {"look": "neon", "color": XSS, "headline": ["x"], "more": 1}},
    {"name": XSS, "design": {"headline": XSS[:80], "intro": XSS, "button": XSS[:30]},
     "fields": [{"key": XSS[:60], "label": XSS[:100], "type": "text", "placeholder": XSS}]},
    {"name": "\ud800", "privacy_contact": "\udfff@x", "show_marketing_box": "yes"},
    {"name": "a\x00b", "privacy_contact": {"a": 1}, "owner_rule": 3, "thank_you": "x"},
])
def test_a_draft_that_is_not_whole_is_still_a_page(member, body: dict[str, Any]) -> None:
    res = member.post("/crm/forms/preview", content=json.dumps(body).encode(),
                      headers={"content-type": "application/json"})
    assert res.status_code == 200, (body, res.text)
    page = res.text
    assert page.count("<style") == 1 and "<script" not in page and "<img" not in page
    assert page.count("<h1") == 1 and page.count('class="f"') <= forms.FIELDS_MAX + 1


def test_a_draft_names_what_it_has_not(member) -> None:
    page = member.post("/crm/forms/preview", json={
        "fields": [{"key": "f1", "label": " ", "type": "text"}]}).text
    assert ">Untitled form</h1>" in page and ">Untitled field</label>" in page
    assert form_preview.PREVIEW_NO_CONTACT in page


@pytest.mark.parametrize(("content", "status"), [
    (b"", 422), (b"nope", 422), (b"[]", 422), (b"null", 422), (b"[" * 60000, 422),
    (b'{"daily_cap":' + b"9" * 5000 + b"}", 422),
    (b'{"name":"' + b"x" * (forms.MAX_BODY_BYTES + 1) + b'"}', 413),
], ids=["empty", "words", "list", "null", "deep", "long-number", "too-large"])
def test_a_body_that_is_no_form_is_refused_and_never_500(member, content, status) -> None:
    res = member.post("/crm/forms/preview", content=content,
                      headers={"content-type": "application/json"})
    assert res.status_code == status, res.text


def test_a_dark_org_gets_404_for_a_preview(member, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "crm_forms_orgs", "", raising=False)
    assert member.post("/crm/forms/preview", content=b"nope").status_code == 404


def test_an_embed_has_no_card_and_a_hosted_page_has_one() -> None:
    """A card inside the page of a customer looks like a box in a box."""
    hosted = form_page.render_form("Form", [], "n", {"t": {}}).decode()
    framed = form_page.render_form("Form", [], "n", {"t": {}}, embedded=True).decode()
    assert '<body class="h">' in hosted
    assert "<body>" in framed and 'class="h"' not in framed
    closed = form_page.render_message("Form", form_page.CLOSED_TEXT, "n", embedded=True).decode()
    assert "<body>" in closed


@pytest.mark.parametrize("look", form_design.LOOKS)
def test_a_see_through_page_has_no_ground_of_its_own(look: str) -> None:
    """The ground behind the card is the page that shows the form. Night has
    light words, so it keeps its dark ground."""
    values = form_design.page_vars({"look": look, "background": "clear"})
    if look == "night":
        assert values["pg"] == "#070b0f"
    else:
        assert values["pg"] == values["bg"] == "transparent"
        assert values["cs"] == "none" and values["cb"] == "0"


def test_a_contact_that_utf8_has_not_never_answers_500(member) -> None:
    body = json.dumps({"name": "Form", "privacy_contact": "\udfff@x.co"}).encode()
    res = member.post("/crm/forms/preview", content=body,
                      headers={"content-type": "application/json"})
    assert res.status_code == 200, res.text


@pytest.mark.parametrize(("kinds", "want"), [
    ("tt", "ff"), ("t", "w"), ("ttt", "ffw"), ("tLt", "www"), ("ttLtt", "ffwff"), ("tcL", "www"), ("", "")])
def test_no_field_stands_alone_in_a_row_of_two_columns(kinds: str, want: str) -> None:
    names = {"t": "text", "L": "textarea", "c": "checkbox"}
    wide = form_page._wide([{"type": names[k]} for k in kinds])
    assert "".join("w" if w else "f" for w in wide) == want
