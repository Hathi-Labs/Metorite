"""CRM-M10 S10b (task 5352): the seven chat writes of the web forms.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms", the
"S10b build notes" and their "Done when (S10b)". The tools are in
``apps/agents/agent-crm/agents.py``: ``crm_create_form``,
``crm_update_form``, ``crm_pause_form``, ``crm_publish_form``,
``crm_close_form``, ``crm_new_form_link`` and ``crm_delete_form``. The routes
are ``routes/crm/forms.py``.

Mutations this file catches (R7):

* a write before the card, a write after a decline, or a write with no card
  -> ``test_a_decline_writes_nothing`` and ``test_a_run_with_no_card_writes_nothing``;
* a tool that a held chat keeps -> ``test_a_held_chat_holds_none_of_the_seven``;
* a role check of the tool's own -> ``test_a_member_who_is_no_admin_gets_the_words``;
* a code of ``forms.py`` with no words -> ``test_each_code_of_the_route_has_words``
  and ``test_each_code_reaches_the_member_in_words``;
* a token in an answer -> ``test_no_answer_shows_a_token``;
* a delete that reads JSON of the 204, or an entry that matches a second
  route -> ``test_the_delete_answers_in_words_after_the_204`` and
  ``test_the_listed_entry_matches_the_form_delete_only``;
* a new tool that a live chat turn does not load ->
  ``test_a_live_chat_turn_loads_each_new_tool``.

Hermetic: no gateway, no database, no network. The R8 half is in
``test_crm_form_tools_r8.py``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from tests.unit._crm_agent_fakes import (
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)

_M = load_agent_module("crm_assistant_form_write_tools")

REPO = Path(__file__).resolve().parents[2]
FORMS_PY = REPO / "apps/services/gateway/gateway/routes/crm/forms.py"

FORM_ID = "3f2b8c1e-5d4a-4b7e-9c11-0a1b2c3d4e5f"
TOKEN = "tok_LIVE_SECRET_5352_9f8e7d6c"
NEW_TOKEN = "tok_NEW_SECRET_5352_1a2b3c4d"

#: The seven new tools.
TOOLS = ("crm_create_form", "crm_update_form", "crm_pause_form", "crm_publish_form",
         "crm_close_form", "crm_new_form_link", "crm_delete_form")

#: The four that need a CRM admin on every form (``_require_admin`` first).
ADMIN_ONLY = ("crm_publish_form", "crm_pause_form", "crm_close_form", "crm_new_form_link")

#: The four that always ask (D164), with the words of each effect.
EFFECTS = {
    "crm_publish_form": "The public link takes posts from now on.",
    "crm_close_form": "Visitors see 'This form is closed'. It cannot open again.",
    "crm_new_form_link": "Each pasted code and each printed QR stops at once.",
    "crm_delete_form": "The submissions stay. Old links show 'This form is not available'.",
}

_FIELDS = [{"key": "email", "label": "Work email", "type": "email", "required": True,
            "maps_to": {"target_id": "lead", "field_key": "email"}}]


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


class _StatusClient:
    """A fake transport whose responder gives ``(status, payload)``. A
    payload of ``None`` is a body with no bytes, as a 204 is."""

    def __init__(self, calls: list[dict], responder: Any) -> None:
        self._calls = calls
        self._responder = responder

    async def __aenter__(self) -> _StatusClient:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    async def request(self, method: str, url: str, **kwargs: Any) -> Any:
        path = "/" + url.split("/", 3)[-1]
        call = {"method": method, "path": path, "params": kwargs.get("params") or {},
                "headers": kwargs.get("headers") or {}, "json": kwargs.get("json")}
        self._calls.append(call)
        status, payload = self._responder(call)
        if payload is None:
            return _Empty(status)
        resp = FakeResponse(payload, status)
        resp.text = json.dumps(payload)
        resp.content = resp.text.encode("utf-8")
        return resp


class _Empty:
    """A response with no body: ``.json()`` raises, as httpx does."""

    def __init__(self, status: int) -> None:
        self.status_code = status
        self.text = ""
        self.content = b""

    def json(self) -> Any:
        raise ValueError("no body")


def _form(**over: Any) -> dict[str, Any]:
    form: dict[str, Any] = {
        "id": FORM_ID, "name": "Demo request", "target": "lead",
        "lead_pipeline_id": None, "deal_pipeline_id": None, "deal_stage_id": None,
        "fields": [{"key": "email", "label": "Email", "type": "email", "required": True,
                    "placeholder": None, "options": None,
                    "maps_to": {"target_id": "lead", "field_key": "email"}}],
        "owner_rule": {"kind": "member", "email": "rep@shop.test"},
        "allowed_origins": [], "thank_you": {"kind": "message", "text": "Thanks"},
        "show_marketing_box": True, "source_tags": ["website"], "daily_cap": 500,
        "privacy_contact": "privacy@shop.example", "campaign_id": None, "closes_at": None,
        "status": "live", "version": 3, "token": TOKEN, "submissions_total": 7,
        "created_by": "rep@shop.test", "created_at": "2026-12-01T10:00:00+00:00",
        "updated_at": "2026-12-02T10:00:00+00:00",
    }
    form.update(over)
    return form


def _route(*, mode: Any = None, write: Any = None) -> Any:
    """The gateway: the mode, the list, one form, and each write. *write*
    gives the ``(status, payload)`` of the write, or the default of the route."""
    mode = {"mode": "native", "forms": True} if mode is None else mode

    def answer(call: dict) -> tuple[int, Any]:
        path, method = call["path"], call["method"]
        if path == "/crm/mode":
            return 200, mode
        if method == "GET" and path == "/crm/forms":
            return 200, {"items": [{"id": FORM_ID, "name": "Demo request"}], "next_cursor": None}
        if method == "GET" and path == f"/crm/forms/{FORM_ID}":
            return 200, _form()
        if write is not None:
            return write(call)
        if method == "POST" and path == "/crm/forms":
            return 201, _form(**call["json"], status="draft", version=1, token=None)
        if method == "PATCH":
            return 200, _form(**{k: v for k, v in call["json"].items() if k != "version"},
                              version=4)
        if method == "DELETE":
            return 204, None
        if path.endswith("/rotate-token"):
            return 200, {"token": NEW_TOKEN}
        status = {"publish": "live", "pause": "paused", "close": "closed"}[path.rsplit("/", 1)[-1]]
        return 200, _form(status=status)

    return answer


def _gateway(monkeypatch: Any, responder: Any = None) -> list[dict]:
    return fake_gateway(_M, monkeypatch, responder or _route(), client_class=_StatusClient)


def _invoke(name: str) -> Any:
    if name == "crm_create_form":
        return _M.crm_create_form("Webinar sign-up", _FIELDS, privacy_contact="p@shop.test")
    if name == "crm_update_form":
        return _M.crm_update_form(FORM_ID, {"name": "Demo requests", "daily_cap": 500})
    return getattr(_M, name)(FORM_ID)


def _card_text(card: dict) -> str:
    return " · ".join(str(card.get(k) or "") for k in ("title", "detail", "context"))


# ── 1. One card before any write ────────────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_one_card_shows_before_the_one_write(tool: str, monkeypatch) -> None:
    """Done-when 1. Each read comes before the card, and one write after it."""
    cards = approve(monkeypatch)
    seen_at_card: list[int] = []
    calls = _gateway(monkeypatch)
    import acb_skills.ask_tools as ask_tools

    stub = ask_tools.request_confirmation

    async def counting(**kwargs: Any) -> Any:
        seen_at_card.append(len(writes(calls)))
        return await stub(**kwargs)

    monkeypatch.setattr(ask_tools, "request_confirmation", counting)
    await _invoke(tool)
    assert len(cards) == 1, tool
    assert seen_at_card == [0], f"{tool} wrote before its card"
    assert len(writes(calls)) == 1, writes(calls)


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_decline_writes_nothing(tool: str, monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _invoke(tool)
    assert out.startswith("Declined:"), out
    assert writes(calls) == []


@pytest.mark.parametrize("tool", TOOLS)
async def test_a_run_with_no_card_writes_nothing(tool: str, monkeypatch) -> None:
    """The REAL ``request_confirmation``: no channel, so no card and no write.
    Mutation: pass ``non_interactive_default="approve"`` -> red."""
    calls = _gateway(monkeypatch)
    out = await _invoke(tool)
    assert out.startswith("Not shown:"), out
    assert writes(calls) == []


@pytest.mark.parametrize("tool", sorted(EFFECTS))
async def test_an_always_ask_card_names_its_effect(tool: str, monkeypatch) -> None:
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    await _invoke(tool)
    assert EFFECTS[tool] in _card_text(cards[0])
    assert "«Demo request»" in _card_text(cards[0])


async def test_the_create_card_shows_each_field_whole(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_create_form("Webinar sign-up", _FIELDS, source_tags=["fair"],
                             allowed_origins=["https://shop.example"])
    shown = _card_text(cards[0])
    assert ("«Work email» (key «email», type «email», required, saves to «lead» field "
            "«email»)") in shown
    assert "«fair»" in shown and "«https://shop.example»" in shown
    sent = writes(calls)[0]
    assert (sent["method"], sent["path"]) == ("POST", "/crm/forms")
    assert sent["json"]["fields"] == _FIELDS and sent["json"]["source_tags"] == ["fair"]


async def test_the_update_sends_only_the_change_and_the_version_of_its_read(
    monkeypatch,
) -> None:
    """The model passes a key with the same value. The tool drops it, and the
    version is the one of the read. Mutation: send the whole form -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_form(FORM_ID, {"name": "Demo requests", "daily_cap": 500,
                                             "version": 99})
    sent = writes(calls)[0]
    assert (sent["method"], sent["path"]) == ("PATCH", f"/crm/forms/{FORM_ID}")
    assert sent["json"] == {"name": "Demo requests", "version": 3}
    assert "«Demo request» → «Demo requests»" in _card_text(cards[0])
    assert "Changed the form" in out


async def test_an_update_with_no_change_shows_no_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_form(FORM_ID, {"daily_cap": 500})
    assert cards == [] and writes(calls) == []
    assert "has those values already" in out


@pytest.mark.parametrize("changes", [{"token": "x"}, {"token": None}, {"version": 99}])
async def test_a_key_that_is_no_key_of_a_form_never_shows_the_token(
    changes: dict, monkeypatch,
) -> None:
    """The read row of a live form holds the live token. A key that is no
    key of a form is dropped before the card, so no stored value of it is
    shown. Mutation: keep each key that differs from the read -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_form(FORM_ID, changes)
    assert TOKEN not in out
    assert all(TOKEN not in _card_text(c) for c in cards)
    assert cards == [] and writes(calls) == []
    assert out.startswith("Nothing was changed.")


@pytest.mark.parametrize("extra", [{"token": "x"}, {"closes_on": "2027-01-01"}])
async def test_an_unknown_key_beside_a_form_key_refuses_the_change(
    extra: dict[str, Any], monkeypatch,
) -> None:
    """A key that is no key of a form (a typo such as closes_on, or the
    token) refuses the whole change in words. Nothing is dropped in silence.
    Mutation: filter the unknown key and send the rest -> a card -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_form(FORM_ID, {"name": "Demo requests", **extra})
    assert cards == [] and writes(calls) == []
    assert TOKEN not in out and out.startswith("Nothing was changed. Give only keys")


async def test_a_model_version_is_dropped_and_the_read_version_is_sent(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_form(FORM_ID, {"name": "Demo requests", "version": 99})
    assert writes(calls)[0]["json"] == {"name": "Demo requests", "version": 3}


# ── The look (WF-1a, task 5891) ─────────────────────────────────────────────


async def test_the_create_card_says_the_look_in_words(monkeypatch) -> None:
    """Each key of the look shows, and a key that is no key of a look shows
    too: the route refuses it. Mutation: drop the unknown key -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    look = {"headline": "Get a quote", "look": "bold", "columns": 2, "logo": True, "css": "x"}
    await _M.crm_create_form("Webinar sign-up", _FIELDS, design=look)
    shown = _card_text(cards[0])
    assert ("headline «Get a quote», look «bold», columns 2, logo yes, "
            "other key «css» «x»") in shown
    assert writes(calls)[0]["json"]["design"] == look
    for empty in (None, {}):
        calls.clear()
        await _M.crm_create_form("Webinar sign-up", _FIELDS, design=empty)
        assert "design" not in writes(calls)[0]["json"]


@pytest.mark.parametrize(("change", "want"), [
    ({"look": "bold"}, {"headline": "Get a quote", "look": "bold", "color": "#1a7f5a"}),
    ({"color": None}, {"headline": "Get a quote", "look": "soft"}),
    ({"headline": None, "look": None, "color": None}, {}),
])
async def test_a_change_of_the_look_keeps_the_rest_of_it(change, want, monkeypatch) -> None:
    """The route replaces the whole look, so the tool sends the kept keys too.
    Mutation: send only the given keys -> "make it bold" loses the headline."""
    kept = {"headline": "Get a quote", "look": "soft", "color": "#1a7f5a"}
    cards = approve(monkeypatch)

    def answer(call: dict) -> tuple[int, Any]:
        if call["method"] == "GET" and call["path"] == f"/crm/forms/{FORM_ID}":
            return 200, _form(design=kept)
        return _route()(call)

    calls = _gateway(monkeypatch, answer)
    await _M.crm_update_form(FORM_ID, {"design": change})
    assert writes(calls)[0]["json"] == {"design": want, "version": 3}
    shown = _card_text(cards[0])
    assert "headline «Get a quote», look «soft», colour «#1a7f5a» → " in shown
    assert (f"→ {_M._look_words(want)}") in shown
    cards.clear(), calls.clear()
    out = await _M.crm_update_form(FORM_ID, {"design": {"look": "soft"}})
    assert "has those values already" in out and cards == [] and writes(calls) == []


def test_the_look_words_are_the_keys_of_the_look() -> None:
    from gateway.routes.crm import form_design

    assert tuple(_M._FORM_LOOK_WORDS) == form_design.DESIGN_KEYS
    doc = _M.crm_create_form.__doc__
    for word in (*form_design.DESIGN_KEYS, *form_design.LOOKS, *form_design.CORNERS):
        assert word in doc, word


async def test_a_read_says_the_look(monkeypatch) -> None:
    for design, words in (({"look": "night"}, "Look: look «night»."),
                          ({}, "Look: the plain look."), (None, "Look: the plain look.")):
        _gateway(monkeypatch, lambda call, d=design: (
            (200, _form(design=d)) if call["path"] == f"/crm/forms/{FORM_ID}"
            else _route()(call)))
        assert words in await _M.crm_get_form(FORM_ID)


def test_the_form_keys_of_the_tool_are_the_keys_of_the_route() -> None:
    """R7 fence: the tool keeps only the keys of _FORM_KEY_WORDS. A new key
    of FormIn with no words here would be refused, so the two lists must be
    one. Mutation: add a key to FormIn only -> red."""
    from gateway.routes.crm import forms

    assert set(_M._FORM_KEY_WORDS) | set(_M._FORM_KEYS_OUTSIDE_CHAT) == set(forms.FORM_KEYS)
    assert not set(_M._FORM_KEY_WORDS) & set(_M._FORM_KEYS_OUTSIDE_CHAT)


async def test_the_chat_never_writes_the_thank_you_mail(monkeypatch) -> None:
    """CRM-FORMS S13b, B1 and B2: the mail text is set and approved in the
    form editor. A change with ``confirmation_mail`` is refused whole: no card,
    no write. Mutation: add the key to _FORM_KEY_WORDS -> red."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_update_form(
        FORM_ID, {"name": "Demo requests", "confirmation_mail": {"enabled": True}})
    assert out == _M._FORM_MAIL_OUTSIDE_CHAT
    assert writes(calls) == []


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None])
async def test_a_required_value_that_is_no_bool_is_refused_in_words(
    value: Any, monkeypatch,
) -> None:
    """The route reads ``required`` as a lax bool, so "false" saves as
    optional. The tool refuses it before the card, so a card never says
    required for a field the route keeps optional. Mutation: drop the
    refusal -> a card -> red."""
    fields = [{**_FIELDS[0], "required": value}]
    for call in (lambda: _M.crm_create_form("Webinar sign-up", fields),
                 lambda: _M.crm_update_form(FORM_ID, {"fields": fields})):
        cards = approve(monkeypatch)
        calls = _gateway(monkeypatch)
        out = await call()
        assert cards == [] and writes(calls) == [], value
        assert out.startswith("Nothing was changed. The required value"), out


async def test_the_card_says_required_only_for_true(monkeypatch) -> None:
    """A field with no ``required`` saves as optional (the route's default),
    and the card says so. Mutation: the card reads a truthy value -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    optional = {k: v for k, v in _FIELDS[0].items() if k != "required"}
    await _M.crm_create_form("Webinar sign-up", [optional, {**_FIELDS[0], "key": "e2",
                                                            "required": False}])
    shown = _card_text(cards[0])
    assert ", required," not in shown and shown.count(", optional,") == 2


# ── 2. A held chat ──────────────────────────────────────────────────────────


def test_a_held_chat_holds_none_of_the_seven() -> None:
    """Done-when 2. No ``card_write``, so ``is_held_off_write`` drops each.
    Mutation: add one to ``egress.HELD_CARD_WRITE_TOOLS`` or annotate it with
    ``card_write`` -> red."""
    from acb_skills import egress
    from acb_skills.tool_annotations import TOOL_ANNOTATIONS

    for name in TOOLS:
        hints = TOOL_ANNOTATIONS[name]
        assert hints["destructive"] is True and hints["open_world"] is True, name
        assert not hints.get("card_write"), name
        assert name not in egress.HELD_CARD_WRITE_TOOLS, name
        tool = getattr(_M, name)
        assert egress.is_held_card_write(tool) is False, name
        assert egress.is_held_chat_off(tool, owner="crm-assistant") is True, name


# ── 3. The route is the one gate ────────────────────────────────────────────


@pytest.mark.parametrize("tool", ADMIN_ONLY)
async def test_a_member_who_is_no_admin_gets_the_words(tool: str, monkeypatch) -> None:
    """Done-when 3. The tool makes no role check of its own: the write goes
    out, and the 403 of the route comes back in words. Mutation: a role
    check in the tool -> no write -> red."""
    approve(monkeypatch)
    denied = {"detail": {"code": "not_crm_admin", "message": "Ask a CRM admin."}}
    calls = _gateway(monkeypatch, _route(write=lambda _c: (403, denied)))
    out = await _invoke(tool)
    assert len(writes(calls)) == 1, "the tool must leave the role check to the route"
    assert out.startswith("Nothing was changed.")
    assert "Ask a CRM admin." in out and "(code not_crm_admin)" in out


def _route_codes() -> set[str]:
    source = FORMS_PY.read_text(encoding="utf-8")
    codes = set(re.findall(r'_refused\(\s*"([a-z_]+)"', source))
    codes |= set(re.findall(r'"code": "([a-z_]+)"', source))
    return codes


def test_each_code_of_the_route_has_words() -> None:
    """Done-when 4. Mutation: a new code in ``forms.py`` with no words -> red."""
    codes = _route_codes()
    assert {"not_crm_admin", "version_conflict", "form_live", "form_closed",
            "form_not_live", "door_missing", "required_unmapped"} <= codes, "non-vacuity"
    assert codes - set(_M._FORM_CODE_WORDS) == set()
    for words in _M._FORM_CODE_WORDS.values():
        assert "_" not in words, words


@pytest.mark.parametrize("code", sorted(_route_codes()))
async def test_each_code_reaches_the_member_in_words(code: str, monkeypatch) -> None:
    approve(monkeypatch)
    status = 403 if code == "not_crm_admin" else (
        409 if code in ("version_conflict", "form_live", "form_closed", "form_not_live",
                        "door_missing") else 422)
    body = {"detail": {"code": code, "message": "The CRM words.", "fields": ["x"]}}
    _gateway(monkeypatch, _route(write=lambda _c: (status, body)))
    out = await _M.crm_update_form(FORM_ID, {"name": "Demo requests"})
    assert out.startswith("Nothing was changed. " + _M._FORM_CODE_WORDS[code]), out
    assert f"(code {code})" in out
    assert "«The CRM words.»" in out


async def test_a_mirror_refusal_goes_through_the_mirror_words(monkeypatch) -> None:
    approve(monkeypatch)
    body = {"detail": {"code": "mirror_mode_create",
                       "message": "Forms are not available while your CRM is synced from Zoho."}}
    _gateway(monkeypatch, _route(write=lambda _c: (409, body)))
    out = await _M.crm_create_form("Webinar sign-up", _FIELDS)
    assert out.startswith("Nothing was changed. Forms are not available"), out


async def test_a_body_refusal_names_its_fields(monkeypatch) -> None:
    """FastAPI's own 422 has no code. The tool names the fields."""
    approve(monkeypatch)
    body = {"detail": [{"loc": ["body", "daily_cap"], "msg": "too big", "type": "x"}]}
    _gateway(monkeypatch, _route(write=lambda _c: (422, body)))
    out = await _M.crm_update_form(FORM_ID, {"daily_cap": 99999})
    assert out.startswith("Nothing was changed. The CRM refused a value of the form (422)")
    assert "daily_cap" in out


@pytest.mark.parametrize("tool", TOOLS)
async def test_mirror_mode_and_the_flag_off_refuse_before_the_card(
    tool: str, monkeypatch,
) -> None:
    """Done-when 7, hermetic half. Mutation: drop the gate -> a card -> red."""
    for mode, words in (({"mode": "mirror"}, _M._FORMS_MIRROR),
                        ({"mode": "native"}, _M._FORMS_OFF_WRITE)):
        cards = approve(monkeypatch)
        calls = _gateway(monkeypatch, _route(mode=mode))
        assert await _invoke(tool) == words
        assert cards == [] and writes(calls) == []


@pytest.mark.parametrize("tool", TOOLS[1:])
async def test_a_form_that_is_gone_shows_no_card(tool: str, monkeypatch) -> None:
    def gone(call: dict) -> tuple[int, Any]:
        if call["path"] == "/crm/mode":
            return 200, {"mode": "native", "forms": True}
        return 404, {"detail": "Form not found"}

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, gone)
    assert await _invoke(tool) == _M._FORM_GONE
    assert cards == [] and writes(calls) == []


# ── 5. No token ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("tool", TOOLS)
async def test_no_answer_shows_a_token(tool: str, monkeypatch) -> None:
    """Done-when 5. The read, the publish, the PATCH and the rotate each send
    a token. Mutation: print the answer of the route -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch)
    out = await _invoke(tool)
    for token in (TOKEN, NEW_TOKEN):
        assert token not in out, tool
        assert token not in _card_text(cards[0]), tool
    assert "token" not in out.lower()


# ── 6. The delete ───────────────────────────────────────────────────────────


async def test_the_delete_answers_in_words_after_the_204(monkeypatch) -> None:
    """The 204 has no body. Mutation: read it with ``_delete`` -> raise -> red."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_delete_form("Demo request")
    assert writes(calls)[0]["method"] == "DELETE"
    assert writes(calls)[0]["path"] == f"/crm/forms/{FORM_ID}"
    assert writes(calls)[0]["json"] is None
    assert out == f"Deleted the form «Demo request» (id={FORM_ID}). Its submissions stay."


def _routes() -> set[tuple[str, str]]:
    pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
    from gateway.routes.crm import router

    out: set[tuple[str, str]] = set()
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            if method not in ("HEAD", "OPTIONS"):
                out.add((method, getattr(route, "path", "")))
    assert len(out) > 150, "non-vacuity: the CRM router serves its routes"
    return out


def test_the_listed_entry_matches_the_form_delete_only() -> None:
    """Done-when 6. On the real CRM router, the form entry matches the path of
    ``DELETE /crm/forms/{form_id}`` and of no other route. Mutation: an open
    segment in place of the UUID -> ``/crm/forms/targets`` matches -> red."""
    entry = [p for verb, p, _ in _M._LISTED_WRITES
             if verb == "DELETE" and p.pattern.startswith("/crm/forms/")]
    assert len(entry) == 1
    pattern = entry[0]
    uuid = "0df54822-5998-4f94-92b5-89be5a76859a"
    hits = set()
    for method, template in _routes():
        for fill in (uuid, "targets", "deals", "leads", "x"):
            path = re.sub(r"\{[^}]+\}", fill, template)
            if pattern.fullmatch(path):
                hits.add((method, template))
    assert hits == {("DELETE", "/crm/forms/{form_id}"), ("GET", "/crm/forms/{form_id}"),
                    ("PATCH", "/crm/forms/{form_id}")}
    # Only the DELETE verb is listed: the GET and the PATCH need no entry.
    assert not _M._is_listed_write("PUT", f"/crm/forms/{uuid}", {"json": {}})


# ── 8. The live path, the manifest and the words ────────────────────────────


async def test_a_live_chat_turn_loads_each_new_tool(monkeypatch) -> None:
    """Done-when 8 (CRM-M2 done-when 6). The run assembly of ``executor.py``:
    the agent from its file, the own scope of ``config.json``, then the
    Mirror filter. A held chat drops each one. Mutation: leave a tool out of
    ``own_tool_scope`` or ``_TOOLS`` -> red."""
    pytest.importorskip("agent_framework")
    import orchestrator._tool_injection as ti

    config = json.loads((REPO / "apps/agents/agent-crm/config.json").read_text(encoding="utf-8"))
    for mode in ("native", "mirror"):
        _gateway(monkeypatch, lambda _c, m=mode: (200, {"mode": m}))
        import acb_skills.crm_tools as crm_tools
        fake_gateway(crm_tools, monkeypatch, lambda _c, m=mode: (200, {"mode": m}),
                     client_class=_StatusClient)
        agents = _M.build_agents()
        ti._apply_own_tool_scope(agents, config["own_tool_scope"])
        await ti._drop_mirror_record_writes(agents)
        held = {ti._tool_name(t): t for agent in agents
                for _attr, pool in ti._own_tool_pools(agent) for t in pool}
        assert set(TOOLS) <= set(held), mode
        from acb_skills import egress

        for name in TOOLS:
            assert egress.is_held_chat_off(held[name], owner="crm-assistant"), name


def test_each_manifest_row_names_its_tool() -> None:
    from acb_common.app_manifests.crm import CRM

    rows = {(r.method, r.path): r for r in CRM.routes}
    want = {
        ("POST", "/crm/forms"): ("crm_create_form", "B"),
        ("PATCH", "/crm/forms/{form_id}"): ("crm_update_form", "B"),
        ("POST", "/crm/forms/{form_id}/pause"): ("crm_pause_form", "B"),
        ("POST", "/crm/forms/{form_id}/publish"): ("crm_publish_form", "C"),
        ("POST", "/crm/forms/{form_id}/close"): ("crm_close_form", "C"),
        ("POST", "/crm/forms/{form_id}/rotate-token"): ("crm_new_form_link", "C"),
        ("DELETE", "/crm/forms/{form_id}"): ("crm_delete_form", "C"),
    }
    for pair, (tool, cls) in want.items():
        assert (rows[pair].tool, rows[pair].cls, rows[pair].planned) == (tool, cls, ""), pair
    for pair in (("GET", "/crm/forms/{form_id}/preview"), ("GET", "/crm/forms/{form_id}/qr.svg")):
        row = rows[pair]
        assert row.cls == "X" and not row.tool and not row.planned, pair
        assert "crm_get_form and crm_form_embed give its link" in row.reason
    assert not [r for r in CRM.routes if r.path.startswith("/crm/forms") and r.planned]


def test_the_test_row_names_its_read_tool() -> None:
    """CRM-M10-UX-4 (task 5014). The test submit keeps nothing, so its row is
    class A and names ``crm_test_form``. The ledger stays paid."""
    from acb_common.app_manifests.crm import CRM

    rows = {(r.method, r.path): r for r in CRM.routes}
    row = rows[("POST", "/crm/forms/{form_id}/test")]
    assert (row.tool, row.cls, row.planned) == ("crm_test_form", "A", "")
    assert "crm_test_form" not in TOOLS


def test_the_ledger_is_paid() -> None:
    """Done-when 9."""
    from acb_skills import chat_parity as cp

    ledger = (REPO / "tests/unit/test_crm_ui_actions.py").read_text(encoding="utf-8")
    assert cp.DEBT_CEILING["crm"] == 0
    assert re.search(r"^PLANNED_CEILING = 13$", ledger, re.M)


def test_the_instructions_name_each_tool() -> None:
    text = (REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    for name in TOOLS:
        assert f"`{name}`" in text, name
    assert "You cannot make, change, publish" not in text
