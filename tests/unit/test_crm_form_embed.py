"""CRM-FORMS S6 (task 4939): the script embed, resize, the context, the codes
and the QR image of a web form, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"S6 build notes" (B1 to B6) and done-when 7 and 11, and the Forms UX rows
FX-20, FX-30 and FX-40. Code: ``gateway/routes/public_door.py`` (the script
route), ``gateway/routes/crm/public_form.py`` (the context and the resize
target), ``gateway/routes/crm/form_page.py`` (the page script) and
``gateway/routes/crm/form_embed.py`` (the member routes).

What it pins:

* ``GET`` and ``HEAD /f/embed.js`` serve ``public/embed/form.js`` as it is,
  with no flag, no cookie and no database. The route is declared before
  ``/f/{token}``. A missing file is a plain 404.
* B1: the page posts its height only inside a frame, only with ``embed=1``,
  and only to the target that ``resize_target`` picks. A node run of the
  real page script proves a listed, an unlisted and an empty list.
* B2: ``frame-ancestors`` holds exactly the list, and ``*`` for none.
* B3 and B5: the context keeps the origin and the path, the utm keys, and
  drops a bad value. A bad context value never blocks a submit.
* The codes: each attribute value is escaped, the iframe has a fixed height,
  and an empty forms base is 503, never a relative link.

The R8 half (the states, company B and the QR answer on a real database) is
``TestTheEmbed`` in ``tests/unit/test_crm_forms_r8.py``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway import public_door
from gateway.routes import public_door as door_routes
from gateway.routes.crm import form_embed, form_page, public_form

from tests.unit.test_crm_public_form import (  # noqa: F401 — the fixture `world`
    _form,
    _good,
    _post,
    world,
)

_ROOT = Path(__file__).resolve().parents[2]
_FORM_JS = _ROOT / "workbench" / "control_plane" / "public" / "embed" / "form.js"
_TOKEN = "A" * 43
_LISTED = "https://www.shop.example"


# ── The script route ────────────────────────────────────────────────────────


@pytest.fixture
def door_app(monkeypatch):
    monkeypatch.setattr(door_routes, "_embed_bytes", None)
    monkeypatch.setattr(get_settings(), "public_door_orgs", "", raising=False)
    app = FastAPI()
    app.include_router(door_routes.router)
    return TestClient(app)


def test_the_script_route_serves_form_js_as_it_is(door_app) -> None:
    res = door_app.get("/f/embed.js")
    assert res.status_code == 200
    assert res.content == _FORM_JS.read_bytes()
    assert res.headers["content-type"].startswith("application/javascript")
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["cache-control"] == "public, max-age=300"
    assert "set-cookie" not in res.headers


def test_head_of_the_script_has_no_body(door_app) -> None:
    res = door_app.head("/f/embed.js")
    assert res.status_code == 200 and res.content == b""
    assert res.headers["content-type"].startswith("application/javascript")


def test_a_missing_script_is_a_plain_404_and_the_next_call_tries_again(door_app, monkeypatch) -> None:
    monkeypatch.setattr(door_routes, "embed_source_path", lambda: None)
    res = door_app.get("/f/embed.js")
    assert res.status_code == 404 and res.content == b""
    assert res.headers["cache-control"] == "no-store"
    monkeypatch.setattr(door_routes, "embed_source_path", lambda: _FORM_JS)
    assert door_app.get("/f/embed.js").content == _FORM_JS.read_bytes()


def test_the_script_route_comes_before_the_token_route() -> None:
    paths = [getattr(r, "path", "") for r in door_routes.router.routes]
    assert paths.index(door_routes.EMBED_ROUTE) < paths.index(door_routes.VIEW_ROUTE)
    [route] = [r for r in door_routes.router.routes if getattr(r, "path", "") == "/f/embed.js"]
    assert route.methods == {"GET", "HEAD"}


def test_the_script_route_is_public_and_touches_no_database() -> None:
    import gateway.main as main

    assert "/f/embed.js" in door_routes.PUBLIC_ROUTES <= main.PUBLIC_ROUTES
    src = (_ROOT / "apps/services/gateway/gateway/routes/public_door.py").read_text(encoding="utf-8")
    body = src.split("def embed_bytes", 1)[1].split("@router.get(VIEW_ROUTE", 1)[0]
    for word in ("get_db", "tenant_session", "door_allowed", "set_cookie", ".cookies", "text("):
        assert word not in body, word


def test_form_js_is_small_and_checks_origin_and_source() -> None:
    assert len(_FORM_JS.read_bytes()) < 3072
    # The served file is this source made small (``embedScript.test.ts`` proves it).
    src = _FORM_JS.parents[2].joinpath("embed", "form.js").read_text(encoding="utf-8")
    assert "e.origin !== origin" in src and "e.source !== f.contentWindow" in src


# ── B2. frame-ancestors ─────────────────────────────────────────────────────


def test_frame_ancestors_holds_exactly_the_list() -> None:
    listed = ["https://a.example", "https://b.example:8443"]
    assert form_page.frame_ancestors(listed) == "https://a.example https://b.example:8443"
    assert form_page.frame_ancestors([]) == "*"
    csp = form_page.page_csp("n0nce", listed, script=True)
    assert csp.split("; ")[-1] == "frame-ancestors https://a.example https://b.example:8443"


def test_the_page_sets_frame_ancestors_from_the_list(world) -> None:  # noqa: F811
    token = world.add(_form(allowed_origins=[_LISTED]), origins=(_LISTED,))
    csp = world.client.get(f"/f/{token}").headers["content-security-policy"]
    assert csp.split("; ")[-1] == f"frame-ancestors {_LISTED}"


# ── B1. The resize target ───────────────────────────────────────────────────


@pytest.mark.parametrize(("query", "allowed", "want"), [
    ({"embed": "1", "origin": _LISTED}, [_LISTED], _LISTED),
    ({"embed": "1", "origin": "https://WWW.Shop.Example"}, [_LISTED], _LISTED),
    ({"embed": "1", "origin": "https://evil.example"}, [_LISTED], None),
    ({"embed": "1"}, [_LISTED], None),
    ({"embed": "1", "origin": "*"}, [_LISTED], None),
    ({"embed": "1", "origin": "https://site.example"}, [], "https://site.example"),
    ({"embed": "1", "origin": "http://localhost:4001"}, [], "http://localhost:4001"),
    ({"embed": "1", "origin": "https://site.example/path"}, [], "*"),
    ({"embed": "1", "origin": "javascript:alert(1)"}, [], "*"),
    ({"embed": "1", "origin": "https://u@site.example"}, [], "*"),
    ({"embed": "1", "origin": "https://site.example\x00"}, [], "*"),
    ({"embed": "1"}, [], "*"),
    ({"origin": "https://site.example"}, [], None),
    ({"embed": "0", "origin": _LISTED}, [_LISTED], None),
])
def test_the_resize_target(query: dict[str, str], allowed: list[str], want: str | None) -> None:
    assert public_form.resize_target(query, allowed) == want


def test_the_page_carries_the_target_and_a_closed_page_has_no_script(world) -> None:  # noqa: F811
    token = world.add(_form(allowed_origins=[_LISTED]), origins=(_LISTED,))
    body = world.client.get(f"/f/{token}?embed=1&origin={_LISTED}").text
    config = json.loads(re.search(r"var C=(\{.*?\});\(function", body).group(1))
    assert config["pm"] == _LISTED
    body = world.client.get(f"/f/{token}?embed=1&origin=https://evil.example").text
    assert json.loads(re.search(r"var C=(\{.*?\});\(function", body).group(1))["pm"] is None
    for status in ("closed", "paused"):
        other = world.add(_form(status=status))
        page = world.client.get(f"/f/{other}?embed=1&origin=https://x.example").text
        assert "<script" not in page and "postMessage" not in page


def test_the_404_page_keeps_its_bytes() -> None:
    digest = hashlib.sha256(public_door.NOT_FOUND_PAGE).hexdigest()
    assert digest == "8999c6d879c7dd327e7604dfe602259cefd84cf1c4c0c415f1e0c167a8def695"
    assert b"<script" not in public_door.NOT_FOUND_PAGE


# ── B1. The page script, run in node ────────────────────────────────────────

_HARNESS = r"""
const src = require('fs').readFileSync(0, 'utf8');
const sent = [];
let observer = null, submit = null;
const el = () => ({ hidden: false, disabled: false, textContent: '', value: '', checked: false,
  setAttribute() {}, removeAttribute() {}, focus() {},
  addEventListener(t, fn) { if (t === 'submit') submit = fn; } });
const els = { form: el(), status: el(), send: el(), go: el() };
const main = { offsetTop: 16, offsetHeight: 400 };
const document = { getElementById: (id) => els[id] || null, querySelector: (q) => (q === 'main' ? main : null) };
const parent = { postMessage: (m, o) => sent.push({ m, o }) };
const top = process.argv[1] === 'top';
const window = { ResizeObserver: class { constructor(cb) { observer = cb; } observe() {} } };
window.parent = top ? window : parent;
const location = { pathname: '/f/TOKEN_A/' };
const fetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve({ ok: true, message: 'Thanks' }) });
new Function('document', 'window', 'location', 'fetch', src)(document, window, location, fetch);
if (observer) { main.offsetHeight = 500; observer(); }
if (submit) submit({ preventDefault() {} });
setTimeout(() => process.stdout.write(JSON.stringify(sent)), 20);
"""


def _run_page(config_pm: str | None, *, top: bool = False) -> list[dict[str, Any]]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    config = {"fields": [], "ft": "1.x", "tag": None, "context": {}, "pm": config_pm,
              "t": form_page.TEXTS, "nv": "v1:x", "codes": {}}
    page = form_page.render_form("Contact", [], "n0nce", config).decode("utf-8")
    script = page.split('<script nonce="n0nce">', 1)[1].rsplit("</script>", 1)[0]
    out = subprocess.run([node, "-e", _HARNESS, "top" if top else "frame"], input=script,
                         capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def _target(query: dict[str, str], allowed: list[str]) -> str | None:
    return public_form.resize_target(query, allowed)


def test_a_listed_parent_gets_the_height_and_done() -> None:
    sent = _run_page(_target({"embed": "1", "origin": _LISTED}, [_LISTED]))
    assert [s["o"] for s in sent] == [_LISTED] * 3
    assert [s["m"]["type"] for s in sent] == ["form:resize", "form:resize", "form:done"]
    assert sent[0]["m"] == {"type": "form:resize", "token": "TOKEN_A", "height": 432}
    assert sent[1]["m"]["height"] == 532
    assert all(set(s["m"]) == {"type", "token", "height"} for s in sent)


def test_an_unlisted_parent_gets_nothing() -> None:
    assert _run_page(_target({"embed": "1", "origin": "https://evil.example"}, [_LISTED])) == []
    assert _run_page(_target({"embed": "1"}, [_LISTED])) == []


def test_an_empty_list_posts_to_the_origin_or_to_any() -> None:
    sent = _run_page(_target({"embed": "1", "origin": "https://site.example"}, []))
    assert {s["o"] for s in sent} == {"https://site.example"}
    sent = _run_page(_target({"embed": "1"}, []))
    assert sent and {s["o"] for s in sent} == {"*"}


def test_no_message_outside_a_frame_or_without_embed() -> None:
    assert _run_page("*", top=True) == []
    assert _run_page(_target({"origin": "https://site.example"}, [])) == []


# ── B3 and B5. The context ──────────────────────────────────────────────────


def test_the_page_url_keeps_its_origin_path_and_utm_keys_only() -> None:
    url = "https://user:pw@Shop.Example:8443/a/b?token=s3&utm_source=x&utm_source=y&utm_term=t#frag"
    page_url, referrer, utm = public_form._context({
        "page_url": url, "referrer": "http://ref.example/p?q=secret#h",
        "utm": {"utm_source": "x", "utm_medium": "  ", "other": "z"}})
    assert page_url == "https://shop.example:8443/a/b?utm_source=x&utm_term=t"
    assert referrer == "http://ref.example/p"
    assert utm == {"utm_source": "x"}


@pytest.mark.parametrize("value", [
    "ftp://x.example/a", "javascript:alert(1)", "data:text/html,x", "/relative", "x", "",
    "https://", "https://x.example:99999/", 5, None,
])
def test_a_url_that_is_not_http_or_https_is_dropped(value: Any) -> None:
    assert public_form.clean_url(value) is None


def test_the_caps() -> None:
    long = "https://shop.example/" + "a" * 5000
    assert len(public_form.clean_url(long)) == public_form.URL_MAX
    _, _, utm = public_form._context({"utm": {"utm_source": "u" * 900}})
    assert utm == {"utm_source": "u" * public_form.UTM_MAX}


@pytest.mark.parametrize("bad", ["\x00", "\x01", "\x1f", "\n", "\ud800", "\udfff"])
def test_a_value_with_a_bad_character_is_dropped(bad: str) -> None:
    page_url, referrer, utm = public_form._context({
        "page_url": f"https://shop.example/a{bad}", "referrer": f"https://r.example/{bad}",
        "utm": {"utm_source": f"x{bad}", "utm_medium": "m"}})
    assert (page_url, referrer, utm) == (None, None, {"utm_medium": "m"})
    assert public_form.clean_url(f"https://shop.example/?utm_source=a{bad}", keep_utm=True) is None
    assert public_form.clean_url("https://shop.example/?utm_source=%00&utm_term=t",
                                 keep_utm=True) == "https://shop.example/?utm_term=t"


def test_the_encoded_context_has_a_bound() -> None:
    wide = "https://shop.example/" + "é" * 3000
    page_url, referrer, utm = public_form._context({
        "page_url": wide, "referrer": wide, "utm": {k: "u" * 200 for k in public_form.UTM_KEYS}})
    assert referrer is None and page_url is None
    assert utm is not None
    assert public_form._context_size(page_url, referrer, utm) <= public_form.CONTEXT_MAX_BYTES
    ok = public_form._context({"page_url": "https://shop.example/a", "referrer": "https://r.example/"})
    assert ok[:2] == ("https://shop.example/a", "https://r.example/")


def test_a_bad_utm_value_in_the_link_does_not_block_the_submit(world) -> None:  # noqa: F811
    token = world.add(_form())
    page = world.client.get(f"/f/{token}?embed=1&utm_source=%00&utm_medium=m"
                            "&page_url=https://shop.test/a%00").text
    config = json.loads(re.search(r"var C=(\{.*?\});\(function", page).group(1))
    assert config["context"] == {"page_url": None, "referrer": None, "utm": {"utm_medium": "m"}}
    res = _post(world, token, _good(world, token, context={
        "page_url": "https://shop.test/a\x00", "utm": {"utm_source": "\x00", "utm_term": "\udc00"}}))
    assert res.status_code == 200, res.text
    assert len(world.stored) == 1


def test_an_answer_with_a_bad_character_keeps_its_400(world) -> None:  # noqa: F811
    token = world.add(_form())
    res = _post(world, token, _good(world, token, fields={"first_name": "a\x00"}))
    assert (res.status_code, res.json()) == (400, {"error": "invalid", "fields": {}})
    assert world.stored == []


# ── The codes and the QR image ──────────────────────────────────────────────


def _row(**over: Any) -> Any:
    from types import SimpleNamespace

    row = {"id": "11111111-1111-1111-1111-111111111111", "name": 'Contact "us" <b>',
           "token": _TOKEN, "status": "live", "source_tags": ["website", "stall"]}
    row.update(over)
    return SimpleNamespace(**row)


def test_the_embed_answer() -> None:
    out = form_embed.embed_out(_row(), "https://forms.shop.test")
    url = f"https://forms.shop.test/f/{_TOKEN}"
    assert out["hosted_url"] == url
    assert out["script_snippet"] == (
        f'<script src="https://forms.shop.test/f/embed.js" data-form="{_TOKEN}" async></script>')
    assert out["iframe_snippet"] == (
        f'<iframe src="{url}?embed=1" title="Contact &quot;us&quot; &lt;b&gt;" width="100%" '
        f'height="{form_embed.IFRAME_HEIGHT}" style="border:0" loading="lazy"></iframe>')
    # A longer form gets a higher frame, so the button always shows.
    fields = [{"type": "text"}, {"type": "email"}, {"type": "longText"}, {"type": "checkbox"}]
    longer = form_embed.embed_out(_row(fields=fields), "https://forms.shop.test")
    assert f'height="{form_embed.IFRAME_HEIGHT + 104 + 104 + 184 + 72}"' in longer["iframe_snippet"]
    as_text = form_embed.embed_out(_row(fields=json.dumps(fields)), "https://forms.shop.test")
    assert as_text["iframe_snippet"] == longer["iframe_snippet"]
    assert out["links"] == [{"tag": None, "url": url}, {"tag": "website", "url": f"{url}?tag=website"},
                            {"tag": "stall", "url": f"{url}?tag=stall"}]
    assert [q["tag"] for q in out["qr"]] == [None, "website", "stall"]
    assert out["qr"][2]["svg_url"] == f"/crm/forms/{_row().id}/qr.svg?tag=stall"


def test_the_codes_of_a_popup_and_a_side_tab() -> None:
    base = "https://forms.shop.test"
    plain = form_embed.embed_out(_row(), base)
    assert not {"popup_snippet", "tab_snippet"} & set(plain)
    out = form_embed.embed_out(_row(design={"headline": 'Book "now"', "color": "#8a3b1f"}), base,
                               popups=True)
    assert out["popup_snippet"] == (
        f'<script src="{base}/f/embed.js" data-form="{_TOKEN}" data-show="popup" '
        'data-title="Book &quot;now&quot;" data-color="#8a3b1f" data-ink="#ffffff" async></script>')
    assert out["tab_snippet"] == out["popup_snippet"].replace('"popup"', '"tab"')
    assert {k: v for k, v in out.items() if k not in ("popup_snippet", "tab_snippet")} == \
        form_embed.embed_out(_row(design={"headline": 'Book "now"', "color": "#8a3b1f"}), base)


def test_the_words_and_the_colours_of_the_button() -> None:
    def code(name: str, **design: Any) -> str:
        return form_embed.popup_snippet("https://f.test", _TOKEN, "tab", design, name)

    assert 'data-title="Contact us"' in code("Contact us") and "data-color" not in code("Contact us")
    assert 'data-title="Open the form"' in code("x" * 33) and 'data-title="Open the form"' in code(" ")
    assert 'data-title="Send it"' in code("x" * 33, button="Send it")
    assert 'data-ink="#000000"' in code("F", color="#ffee00")


@pytest.mark.parametrize("on", [True, False])
def test_the_flag_gates_the_codes_of_a_popup(monkeypatch, on: bool) -> None:
    import contextlib

    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield None

    async def load(_db: Any, _id: str) -> Any:
        return _row()

    monkeypatch.setattr(form_embed, "_tenant_session", session)
    monkeypatch.setattr(form_embed, "_load", load)
    monkeypatch.setattr(form_embed, "_base", lambda: "https://f.test")
    monkeypatch.setattr(form_embed.flags, "form_kit_allowed", lambda org: on and org == "org-1")
    from types import SimpleNamespace

    out = asyncio.run(form_embed.form_embed(_row().id, SimpleNamespace(organization_id="org-1")))
    assert ("popup_snippet" in out, "tab_snippet" in out) == (on, on)


def test_each_attribute_value_of_a_code_is_escaped() -> None:
    snippet = form_embed.script_snippet('https://f.example/"><script>', 'tok"en')
    assert snippet.count("<script") == 1 and "&quot;&gt;&lt;script&gt;" in snippet
    assert 'data-form="tok&quot;en"' in snippet


@pytest.mark.parametrize("base", ["", "forms.example", "/f", "  "])
def test_an_empty_or_relative_base_is_503(monkeypatch, base: str) -> None:
    monkeypatch.setattr(form_embed.brand, "forms_base_url", lambda b=None: base)
    with pytest.raises(HTTPException) as err:
        form_embed._base()
    assert err.value.status_code == 503
    assert err.value.detail["code"] == "forms_host_missing"


def test_the_states_of_a_code() -> None:
    assert form_embed._open_row(_row(status="paused")).token == _TOKEN
    for status, code in (("draft", "form_not_live"), ("closed", "form_closed")):
        with pytest.raises(HTTPException) as err:
            form_embed._open_row(_row(status=status, token=None))
        assert (err.value.status_code, err.value.detail["code"]) == (409, code)


def test_the_qr_image_is_an_svg_with_no_script_or_link() -> None:
    svg = form_embed.qr_svg(f"https://forms.shop.test/f/{_TOKEN}?tag=stall").decode("utf-8")
    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    for word in ("<script", "href", "<a ", "<?xml", "<foreignObject"):
        assert word not in svg, word
    assert re.search(r"\son[a-z]+=", svg) is None
    assert form_embed.QR_HEADERS["Content-Security-Policy"] == "default-src 'none'"
    assert form_embed.QR_HEADERS["X-Content-Type-Options"] == "nosniff"


def test_this_suite_is_in_the_fence_lists() -> None:
    fences = json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))
    assert "tests/unit/test_crm_form_embed.py" in fences["python"]["safety"]
