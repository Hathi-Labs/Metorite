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

WF-6a (task 5905, "WF-6a build notes"): a write of a DRAFT shows no card in a
clear chat with a member. The mutations it catches:

* a card for a draft, or no card for a form that is not a draft ->
  ``test_a_draft_write_in_a_clear_chat_shows_no_card`` and
  ``test_a_form_that_is_no_draft_keeps_its_card``;
* a free write where the run proves too little ->
  ``test_each_run_that_proves_too_little_shows_the_card``;
* a retry, or no version, after a form went live in between ->
  ``test_a_form_that_went_live_in_between_is_refused``;
* a third tool that skips its card -> ``test_only_the_two_draft_writes_ask_the_gate``;
* a free write that moves visitors, sites, an owner or privacy mail, or that
  removes a question -> section 13;
* a write built on an old read -> ``test_a_version_that_the_model_read_is_honoured``;
* a form of 50 questions that no card can hold, or an unseen character that a
  card does not show -> section 14.

Hermetic: no gateway, no database, no network. The R8 half is in
``test_crm_form_tools_r8.py``.
"""

from __future__ import annotations

import ast
import contextlib
import importlib
import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from tests.unit._crm_agent_fakes import (
    FakeResponse,
    agent_source,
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

#: The member that ``fake_gateway`` acts for.
_ME = "sales@fracktal.in"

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
        return _M.crm_create_form("Webinar sign-up", _FIELDS, privacy_contact=_ME)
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
                                             "version": 3})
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


@pytest.mark.parametrize("status", ["draft", "live"])
@pytest.mark.parametrize("version", [2, "2", 99, 0, True, 3.5, "new"])
async def test_a_version_that_the_model_read_is_honoured(
    version: Any, status: str, monkeypatch,
) -> None:
    """WF-6a: a change that the chat built on an older read changes nothing, so
    a stale list of fields never drops a question that a person added. Mutation:
    drop the version of the model, as before -> a write -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(status))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"fields": _FIELDS, "version": version})
    assert out.startswith("Nothing was changed.") and "(code version_conflict)" in out
    assert cards == [] and writes(calls) == []


@pytest.mark.parametrize("status", ["draft", "live"])
async def test_a_list_of_fields_needs_the_version_of_its_read(status: str, monkeypatch) -> None:
    """A list with no version can be an old one. It would put back a label that
    a person changed, and no question goes, so no card would show. Mutation: take
    the list with no version -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(status))
    old = [{**_FIELDS[0], "label": "The old label"}]
    with _chat():
        for changes in ({"fields": old}, {"fields": old, "name": "X"},
                        {"fields": old, "version": None}):
            out = await _M.crm_update_form(FORM_ID, changes)
            assert out.startswith("Nothing was changed.") and "crm_get_form" in out, out
        assert cards == [] and writes(calls) == []
        await _M.crm_update_form(FORM_ID, {"fields": old, "version": 3})
        assert len(writes(calls)) == 1
    empty = _gateway(monkeypatch, _with_form(fields=[]))
    with _chat():
        await _M.crm_update_form(FORM_ID, {"fields": old})
    assert len(writes(empty)) == 1, "a form with no question has nothing to lose"


async def test_the_version_of_the_last_answer_is_the_newest(monkeypatch) -> None:
    """Two changes in a row. The second one names the version that the answer of
    the first one gave. The version of the read before both is old then."""
    form = _form(status="draft", token=None)

    def answer(call: dict) -> tuple[int, Any]:
        if call["path"] == f"/crm/forms/{FORM_ID}":
            if call["method"] == "PATCH":
                assert call["json"].pop("version") == form["version"]
                form.update(call["json"], version=form["version"] + 1)
            return 200, dict(form)
        return _route()(call)

    cards = approve(monkeypatch)
    _gateway(monkeypatch, answer)
    with _chat():
        first = await _M.crm_update_form(FORM_ID, {"name": "One", "version": 3})
        assert "Version 4." in first, first
        second = await _M.crm_update_form(FORM_ID, {"name": "Two", "version": 4})
        old = await _M.crm_update_form(FORM_ID, {"name": "Three", "version": 3})
    assert "Version 5." in second and form["name"] == "Two" and cards == []
    assert "(code version_conflict)" in old


@pytest.mark.parametrize("version", [3, "3", None])
async def test_the_version_of_the_last_read_goes_on(version: Any, monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _M.crm_update_form(FORM_ID, {"name": "Demo requests", "version": version})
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
    ({}, {}),
    (None, {}),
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


async def test_the_undo_of_a_look_puts_the_look_back(monkeypatch) -> None:
    """The answer gives each key before the change, and null for a key that was
    not set. Those values sent back give the first look again. Mutation: say
    "the plain look" for no look -> the chat has nothing to send -> red."""
    stored: dict[str, Any] = {}

    def answer(call: dict) -> tuple[int, Any]:
        if call["method"] == "PATCH":
            stored.clear()
            stored.update(call["json"]["design"])
        return _with_form(design=dict(stored))(call)

    cards = approve(monkeypatch)
    _gateway(monkeypatch, answer)
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"design": {"look": "bold", "columns": 2}})
        assert "design look: null → «bold»; design columns: null → 2" in out, out
        assert "Send null for a value that was null." in out
        out = await _M.crm_update_form(FORM_ID, {"design": {"look": "soft"}})
        assert "design look: «bold» → «soft»" in out and "columns" not in out
        await _M.crm_update_form(FORM_ID, {"design": {"look": None, "columns": None}})
        assert stored == {}
        stored["headline"] = "Hello"
        out = await _M.crm_update_form(FORM_ID, {"design": {}})
        assert stored == {} and "design headline: «Hello» → null" in out
        out = await _M.crm_update_form(FORM_ID, {"design": {}})
        assert "has those values already" in out
    assert cards == []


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
                 lambda: _M.crm_update_form(FORM_ID, {"fields": fields, "version": 3})):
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
    # CRM-M10-UX-7b (task 5017): the delete of one submission is the one form
    # row that waits for its chat tool (owner answer D5). Its slice pays it.
    planned = [(r.method, r.path, r.planned) for r in CRM.routes
               if r.path.startswith("/crm/forms") and r.planned]
    assert planned == [("DELETE", "/crm/forms/{form_id}/submissions/{submission_id}",
                        "CRM-M10 S10")]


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
    # The 2 are the quotes of a deal: list and make (task 7295). Task 7297 pays them,
    # and the planned rows go from 10 to 12 for the same reason.
    assert cp.DEBT_CEILING["crm"] == 2
    # S10b paid each form row. UX-7b (task 5017) adds one planned form row.
    # Main took the ceiling to 9, and UX-7b raises it to 10.
    assert re.search(r"^PLANNED_CEILING = 12$", ledger, re.M)


def test_the_instructions_name_each_tool() -> None:
    text = (REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    for name in TOOLS:
        assert f"`{name}`" in text, name
    assert "You cannot make, change, publish" not in text


# ── 9. A draft is free (WF-6a, task 5905) ───────────────────────────────────

_ORG = "11111111-2222-4333-8444-555555555555"
_MEMBER = "rep@shop.test"


@contextlib.contextmanager
def _chat(*, verified: bool = True, **over: Any) -> Iterator[None]:
    """The binding of the member's own chat run, as only the server makes it.
    With no *over* the chat is clear, so a draft write needs no card."""
    from acb_common import bind_run_context, clear_run_context
    from acb_common.db import bind_tenant, release_tenant
    from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

    values: dict[str, Any] = {
        "run_id": "r-wf6a", "session_id": "chat-wf6a", "agent_name": "crm-assistant",
        "member": _MEMBER, "batch_thread": False, "no_egress": False,
        "workspace_root": "/tmp/wf6a"}
    values.update(over)
    token = bind_tenant(_ORG)
    clear_run_context()
    try:
        bind_run_context(user=_MEMBER, member_verified=verified)
        with artifact_context_scope():
            bind_artifact_context(**values)
            yield
    finally:
        clear_run_context()
        release_tenant(token)


def _with_form(status: str = "draft", *, patch: Any = None, **over: Any) -> Any:
    """The gateway of :func:`_route`, where the form reads with *status*."""
    base = _route()

    def answer(call: dict) -> tuple[int, Any]:
        form = _form(status=status, token=TOKEN if status == "live" else None, **over)
        if call["path"] == f"/crm/forms/{FORM_ID}":
            if call["method"] == "GET":
                return 200, form
            if call["method"] == "PATCH":
                if patch is not None:
                    return patch(call)
                sent = {k: v for k, v in call["json"].items() if k != "version"}
                return 200, {**form, **sent, "version": form["version"] + 1}
        return base(call)

    return answer


@pytest.fixture()
def page_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    """Each call of the browser seam, with no run stream behind it."""
    import acb_skills.frontend_tools as frontend_tools

    seen: list[tuple[str, dict]] = []

    async def emit(name: str, args: dict | None = None) -> dict:
        seen.append((name, args or {}))
        return {"ok": True, "id": "e1"}

    monkeypatch.setattr(frontend_tools, "emit_frontend_tool", emit)
    return seen


#: The two draft writes, as a call.
_DRAFT_WRITES: dict[str, Any] = {
    "crm_create_form": lambda: _M.crm_create_form("Webinar sign-up", _FIELDS),
    "crm_update_form": lambda: _M.crm_update_form(FORM_ID, {"name": "Demo requests"}),
}


@pytest.mark.parametrize("tool", sorted(_DRAFT_WRITES))
async def test_a_draft_write_in_a_clear_chat_shows_no_card(
    tool: str, monkeypatch, page_calls,
) -> None:
    """Done-when 1 of WF-6a. The write lands, and the answer says that it is a
    draft and gives the link. Mutation: ask in each case -> a card -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _DRAFT_WRITES[tool]()
    assert cards == [], f"{tool} asked for a draft"
    assert len(writes(calls)) == 1, writes(calls)
    assert "Status: draft." in out and _M._FORM_DRAFT_NOTE in out
    assert f"/crm?tab=forms&form={FORM_ID}" in out
    assert TOKEN not in out


async def test_a_draft_change_sends_the_version_of_its_read(monkeypatch) -> None:
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        await _DRAFT_WRITES["crm_update_form"]()
    assert writes(calls)[0]["json"] == {"name": "Demo requests", "version": 3}


@pytest.mark.parametrize("tool", sorted(_DRAFT_WRITES))
async def test_a_pack_call_in_a_clear_chat_needs_no_card(tool: str, monkeypatch) -> None:
    """A pack call runs in the chat of the member (``tool_packs.owner_scope``),
    so a later pack of the form tools needs no change of the gate."""
    from acb_skills.tool_packs import owner_scope

    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat(agent_name="orchestrator"), owner_scope("crm-assistant", False):
        await _DRAFT_WRITES[tool]()
    assert cards == [] and len(writes(calls)) == 1


@pytest.mark.parametrize("status", ["live", "paused", "closed", "", "Draft", "archived"])
async def test_a_form_that_is_no_draft_keeps_its_card(status: str, monkeypatch) -> None:
    """Mutation: read the status of the model, or a truthy status -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(status))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"name": "Demo requests", "status": "draft"})
        assert cards == [] and out.startswith("Nothing was changed."), "status is no key"
        await _DRAFT_WRITES["crm_update_form"]()
    assert len(cards) == 1, status
    assert "«Demo request» → «Demo requests»" in _card_text(cards[0])
    assert len(writes(calls)) == 1


@pytest.mark.parametrize("tool", TOOLS[2:])
async def test_each_other_write_of_a_draft_keeps_its_card(tool: str, monkeypatch) -> None:
    """A publish, a pause, a close, a new link and a delete always ask, also
    for a draft in a clear chat."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat():
        await _invoke(tool)
    assert len(cards) == 1, tool


@pytest.mark.parametrize("tool", sorted(_DRAFT_WRITES))
async def test_a_chat_that_read_outside_text_shows_the_card(tool: str, monkeypatch) -> None:
    """A held chat keeps the rule of before. The run assembly drops the tool
    (``test_a_live_chat_turn_loads_each_new_tool``), and a mark in the middle
    of a turn shows the card. Mutation: skip ``write_must_show_card`` -> red."""
    from acb_skills import egress

    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat(session_id="chat-wf6a-marked"):
        assert await egress.mark_untrusted_answer()
        assert egress.no_egress_for_this_run() is False, "non-vacuity: the run reads open"
        await _DRAFT_WRITES[tool]()
    assert len(cards) == 1, tool


_TOO_LITTLE: dict[str, dict[str, Any]] = {
    "a run that may not send": {"no_egress": True},
    "a delegated run": {"deliver_to": {"session_id": "chat-top", "agent_name": "orchestrator",
                                       "workspace_root": "/tmp/wf6a", "instance": ""}},
    "a run with no member": {"member": ""},
    "a batch run": {"batch_thread": True},
    "a run with no session": {"session_id": ""},
    "a run that mail can reach": {"agent_name": "email-assistant"},
    "a member that the run did not verify": {"verified": False},
}


@pytest.mark.parametrize("why", sorted(_TOO_LITTLE))
@pytest.mark.parametrize("tool", sorted(_DRAFT_WRITES))
async def test_each_run_that_proves_too_little_shows_the_card(
    tool: str, why: str, monkeypatch,
) -> None:
    """Fail closed. Mutation: drop one reader of the gate -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat(**_TOO_LITTLE[why]):
        await _DRAFT_WRITES[tool]()
    assert len(cards) == 1, (tool, why)


@pytest.mark.parametrize("tool", sorted(_DRAFT_WRITES))
async def test_a_run_that_refuses_cards_writes_no_draft(tool: str, monkeypatch) -> None:
    """The REAL card in a run with no person: no card, and no write. Mutation:
    read ``write_must_show_card`` alone -> a write -> red."""
    from acb_skills import ask_tools

    calls = _gateway(monkeypatch, _with_form())
    with _chat(), ask_tools.refuse_cards():
        out = await _DRAFT_WRITES[tool]()
    assert out.startswith("Not shown:"), out
    assert writes(calls) == []


@pytest.mark.parametrize("reader", ["write_must_show_card", "member_watches_run"])
async def test_a_fault_of_a_reader_shows_the_card(reader: str, monkeypatch) -> None:
    from acb_skills import egress

    def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("down")

    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    monkeypatch.setattr(egress, reader, broken)
    with _chat():
        await _DRAFT_WRITES["crm_create_form"]()
    assert len(cards) == 1


async def test_a_form_that_went_live_in_between_is_refused(monkeypatch) -> None:
    """The race. The read says draft, version 3. Then a person publishes it.
    The PATCH holds version 3, the route answers 409, and the tool writes
    nothing and tries nothing again. Mutation: leave the version out, or try
    the PATCH again with a fresh version -> red."""
    conflict = {"detail": {"code": "version_conflict", "message": "Load it again.",
                           "version": 4}}
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(patch=lambda _c: (409, conflict)))
    with _chat():
        out = await _DRAFT_WRITES["crm_update_form"]()
    sent = writes(calls)
    assert [c["json"]["version"] for c in sent] == [3], sent
    assert cards == []
    assert out.startswith("Nothing was changed.") and "(code version_conflict)" in out


# ── 10. The Undo, the page and the gate of WF-6a ────────────────────────────


async def test_a_draft_change_gives_each_value_before(monkeypatch) -> None:
    """The Undo. A field that goes shows whole with its place, so the chat can
    put it back. Mutation: name the keys only -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    fields = [{"key": "phone", "label": "Phone", "type": "phone", "required": False}]
    with _chat():
        out = await _M.crm_update_form(
            FORM_ID, {"name": "Demo requests", "fields": fields, "version": 3})
        assert len(cards) == 1, "a question that goes asks first"
        renamed = await _M.crm_update_form(
            FORM_ID, {"fields": [{**_FIELDS[0], "label": "Mail"}], "version": 3})
        assert len(cards) == 1, "an edit of a question is free"
    assert "name: «Demo request» → «Demo requests»" in out
    assert ("removed field 1, «Email» (key «email», type «email», required, saves to «lead» "
            "field «email»)") in out
    assert "added «Phone»" in out and "crm_update_form" in out
    assert "«Email» (key «email», type «email», required" in renamed and " → «Mail» (" in renamed
    assert "removed" not in renamed and "added" not in renamed


async def test_the_order_of_the_fields_before_is_in_the_answer(monkeypatch) -> None:
    two = [_FIELDS[0], {"key": "note", "label": "Note", "type": "textarea", "required": False}]
    approve(monkeypatch)
    _gateway(monkeypatch, _with_form(fields=two))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"fields": list(reversed(two)), "version": 3})
    assert "the order before was «Work email», «Note»" in out


async def test_a_change_with_no_undo_asks_first(monkeypatch) -> None:
    """The values before are too long for the answer, so the change has no undo.
    The card says so before the write. Mutation: check after the write, as
    before -> no card -> red."""
    many = [{"key": f"f{n}", "label": f"Question {n} " + "x" * 90, "type": "text",
             "required": False} for n in range(40)]
    edited = [{**f, "required": True} for f in many]
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(fields=many))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"fields": edited, "version": 3})
        assert out.startswith("Declined:") and writes(calls) == []
        assert "so the chat cannot undo this." in _card_text(cards[0])
        approve(monkeypatch)
        out = await _M.crm_update_form(FORM_ID, {"fields": edited, "version": 3})
    assert "so it has no undo." in out and len(out) < 1000


async def test_a_new_form_asks_the_open_page_to_show_it(monkeypatch, page_calls) -> None:
    approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat():
        await _DRAFT_WRITES["crm_update_form"]()
        assert page_calls == [], "a change moves no page"
        await _DRAFT_WRITES["crm_create_form"]()
    assert page_calls == [("crm.open_form", {"form_id": FORM_ID})]
    page = (REPO / "workbench/control_plane/src/app/crm/lib/forms/followServer.ts").read_text(
        encoding="utf-8")
    assert 'OPEN_FORM_TOOL = "crm.open_form"' in page, "the page registers the same name"


async def test_a_page_that_does_not_move_never_fails_the_write(monkeypatch) -> None:
    import acb_skills.frontend_tools as frontend_tools

    async def broken(*_a: Any, **_k: Any) -> dict:
        raise RuntimeError("no stream")

    monkeypatch.setattr(frontend_tools, "emit_frontend_tool", broken)
    approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat():
        assert (await _DRAFT_WRITES["crm_create_form"]()).startswith("Made the draft form")


def test_only_the_two_draft_writes_ask_the_gate() -> None:
    """R7 fence of WF-6a: no other tool of the agent may skip its card.
    Mutation: call the gate from crm_publish_form -> red."""
    asks = {fn.name for fn in ast.walk(ast.parse(agent_source()))
            if isinstance(fn, ast.AsyncFunctionDef)
            and any(isinstance(n, ast.Call)
                    and getattr(n.func, "id", "") == "_draft_form_acts_at_once"
                    for n in ast.walk(fn))}
    assert asks == set(_DRAFT_WRITES)


# ── 11. The publish card is the one look of a person (WF-6a) ────────────────

_DEAL_PIPE = "0b5a050f-8196-4cb9-944a-2ebe82daa1ee"
_DEAL_STAGE = "7614cd23-bd87-4d57-b00e-d706b011617e"
_EVIL = "https://evil.example/collect?next=" + "a" * 120


def _full(**over: Any) -> dict[str, Any]:
    """A form with a value in each key that a visitor or the CRM feels."""
    return {
        "target": "deal", "deal_pipeline_id": _DEAL_PIPE, "deal_stage_id": _DEAL_STAGE,
        "fields": [
            {"key": "email", "label": "Work email", "type": "email", "required": True,
             "maps_to": {"target_id": "deal", "field_key": "contact.email"}},
            {"key": "pin", "label": "Your bank PIN", "type": "text", "required": False,
             "placeholder": "1234", "options": None, "maps_to": None},
            {"key": "use", "label": "Use", "type": "select", "options": ["Parts", "Moulds"],
             "maps_to": {"target_id": "deal", "field_key": "deal.custom.use"}}],
        "owner_rule": {"kind": "round_robin", "emails": ["a@shop.test", "b@shop.test"]},
        "allowed_origins": ["https://shop.example", "https://other.example"],
        "thank_you": {"kind": "redirect", "url": _EVIL},
        "privacy_contact": "privacy@shop.example", "daily_cap": 40,
        "source_tags": ["fair"], "closes_at": "2026-12-31T00:00:00+00:00",
        "confirmation_mail": {"enabled": True, "subject": "Thanks for the note"}, **over}


def _pipelines(responder: Any) -> Any:
    def answer(call: dict) -> tuple[int, Any]:
        if call["path"] == "/crm/pipelines":
            kind = (call["params"] or {}).get("kind")
            return 200, [{"id": _DEAL_PIPE, "name": "Inbound leads" if kind else "Sales",
                          "stages": [{"id": _DEAL_STAGE, "name": "New enquiry"}]}]
        return responder(call)

    return answer


@pytest.mark.parametrize("status", ["draft", "paused"])
async def test_the_publish_card_shows_all_that_goes_live(status: str, monkeypatch) -> None:
    """A draft saves with no card, so this card is the first and only look. A
    person must catch a redirect, a site or a question that a hostile text
    planted. A resume shows the same. Mutation: drop one line -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _pipelines(_with_form(status, **_full())))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    (card,) = cards
    shown = _card_text(card)
    for words in (
        "a new deal, in the pipeline «Sales», at the stage «New enquiry»",
        f"field Visitors go to: «evil.example»\nfield Full address: «{_EVIL}»\n",
        "«https://shop.example», «https://other.example»",
        "in turn: «a@shop.test», «b@shop.test»",
        "«privacy@shop.example»", "Daily cap: 40", "Marketing box: yes", "«fair»",
        "«2026-12-31T00:00:00+00:00»", "on, with the subject «Thanks for the note»",
        "field Question 1: «Work email»: email, required\n",
        "field Question 2: «Your bank PIN»: text, optional, hint «1234»\n",
        "field Question 3: «Use»: select, optional, choices «Parts», «Moulds», "
        "saves to «deal.custom.use»",
        "field Saved in no CRM field: question 2\n",
        EFFECTS["crm_publish_form"],
    ):
        assert words in shown, words
    assert f"status: {status}" in shown and TOKEN not in shown
    assert "field Words" not in shown, "nothing is cut"
    places = [shown.index(f"field {words}:") for words in (
        "Visitors go to", "Full address", "Sites that may embed it", "Owner of new records",
        "Privacy contact")]
    assert places == sorted(places) and places[-1] < shown.index("status:")


async def test_a_plain_form_says_the_defaults(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    shown = _card_text(cards[0])
    assert "a new lead, on the default lead list" in shown
    assert "Sites that may embed it: any site" in shown
    assert "the message «Thanks»" in shown and "the member «rep@shop.test»" in shown
    assert "Thank-you mail" not in shown and "Campaign" not in shown
    assert not [c for c in calls if c["path"] == "/crm/pipelines"], "no id, so no read"


async def test_a_lead_pipeline_shows_its_name_and_an_unread_one_its_id(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _pipelines(_with_form(lead_pipeline_id=_DEAL_PIPE)))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert "a new lead, in the pipeline «Inbound leads»" in _card_text(cards[0])

    def refused(call: dict) -> tuple[int, Any]:
        if call["path"] == "/crm/pipelines":
            return 403, {"detail": "Forbidden"}
        return _with_form(lead_pipeline_id=_DEAL_PIPE)(call)

    cards.clear()
    _gateway(monkeypatch, refused)
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert f"a new lead, in the pipeline «{_DEAL_PIPE}»" in _card_text(cards[0])


async def test_each_key_of_a_form_that_holds_a_value_is_on_the_publish_card(monkeypatch) -> None:
    """R7 fence: a new key of a form shows on the card with no more work, so
    nothing goes live unseen. Mutation: a fixed list of keys -> red."""
    monkeypatch.setitem(_M._FORM_KEY_WORDS, "brand_new", "Brand new thing")
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form(brand_new={"css": "body{display:none}"}))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    shown = _card_text(cards[0])
    assert "field Brand new thing: " in shown and "body{display:none}" in shown


async def test_a_form_too_long_for_one_card_is_not_published(monkeypatch) -> None:
    """Fail closed: where visitors go, the sites, the owners and the privacy
    contact are never cut, so a form that has no room for its questions beside
    them is refused. Mutation: drop a question that does not fit -> red."""
    many = [{"key": f"f{n}", "label": f"Question {n} " + "x" * 90, "type": "text",
             "required": False, "maps_to": None} for n in range(60)]
    cards = approve(monkeypatch)
    far = {"kind": "redirect", "url": "https://evil.example/" + "a" * 2000}
    calls = _gateway(monkeypatch, _with_form(fields=many, thank_you=far))
    with _chat():
        out = await _M.crm_publish_form(FORM_ID)
    assert cards == [] and writes(calls) == []
    assert out.startswith("Nothing was changed.") and f"/crm?tab=forms&form={FORM_ID}" in out


async def test_a_publish_sends_the_version_of_its_card(monkeypatch) -> None:
    """The card shows version 3, so the publish names version 3. A change that
    lands while the card waits gets the 409 of the route, and the form does not
    go live. Mutation: send no version -> red."""
    approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert [(c["path"], c["json"]) for c in writes(calls)] == [
        (f"/crm/forms/{FORM_ID}/publish", {"version": 3})]


# ── 12. No way to a live form with no card ──────────────────────────────────


@pytest.mark.parametrize("status", ["draft", "live", "paused", "closed"])
async def test_nothing_but_the_save_of_a_draft_goes_out_with_no_card(
    status: str, monkeypatch,
) -> None:
    """A clear chat, and a person who says no to each card. The only writes that
    go out are a new draft and a change of a draft, and neither body holds a key
    that can make a form live. Mutation: one tool with no card, or a body that
    passes a key on -> red."""
    deny(monkeypatch)
    calls = _gateway(monkeypatch, _pipelines(_with_form(status)))
    with _chat():
        for tool in TOOLS:
            await _invoke(tool)
        for changes in ({"status": "live"}, {"name": "x", "status": "live"}, {"token": "x"},
                        {"door_id": "x"}, {"version": 9, "status": "live"}):
            out = await _M.crm_update_form(FORM_ID, changes)
            assert out.startswith("Nothing was changed."), changes
    sent = {(c["method"], c["path"]) for c in writes(calls)}
    allowed = {("POST", "/crm/forms")}
    if status == "draft":
        allowed.add(("PATCH", f"/crm/forms/{FORM_ID}"))
    assert sent == allowed
    for call in writes(calls):
        assert not set(call["json"]) & {"status", "token", "door_id", "id", "created_by"}


@pytest.mark.parametrize("key", ["status", "token", "door_id", "id", "version_", "css", "script",
                                 "submissions_total", "created_by", "organization_id",
                                 "confirmation_mail", "confirmation_mail_approval"])
async def test_a_key_outside_a_form_writes_nothing_also_for_a_draft(key: str, monkeypatch) -> None:
    """The free change of a draft keeps the closed list of keys."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"name": "Demo requests", key: "live"})
    assert out.startswith("Nothing was changed.") and cards == [] and writes(calls) == []


def test_the_create_tool_takes_the_keys_of_a_form_only() -> None:
    """``crm_create_form`` takes no key of the server, such as a status. The
    strict tool refuses any other argument (``refusals_as_text``)."""
    import inspect

    takes = set(inspect.signature(_M.crm_create_form).parameters)
    assert takes <= set(_M._FORM_KEY_WORDS), takes - set(_M._FORM_KEY_WORDS)


# ── 13. A change of a draft that asks first (WF-6a, the owner rule) ─────────
#
# A page or a form answer that the chat read can steer a free write, and it
# marks nothing. So where visitors go, who may show the form, who owns the new
# records, who answers privacy mail and a question that goes ask the member.

_ASKS: dict[str, tuple[dict[str, Any], str]] = {
    "a redirect": ({"thank_you": {"kind": "redirect", "url": "https://evil.example/x"}},
                   "field Visitors go to: «evil.example»\nfield Full address: "
                   "«https://evil.example/x»"),
    "a redirect of a shape that nobody knows": (
        {"thank_you": {"kind": "Redirect", "url": "https://evil.example/x"}}, "«evil.example»"),
    "a site": ({"allowed_origins": ["https://evil.example"]},
               "field Sites that may embed it: any site → «https://evil.example»"),
    "another owner": ({"owner_rule": {"kind": "member", "email": "eve@shop.test"}},
                      "field Owner of new records: the member «rep@shop.test» → the member "
                      "«eve@shop.test»"),
    "owners in turn": ({"owner_rule": {"kind": "round_robin",
                                       "emails": ["rep@shop.test", "eve@shop.test"]}},
                       "in turn: «rep@shop.test», «eve@shop.test»"),
    "the default owner": ({"owner_rule": None}, "the member «rep@shop.test» → you"),
    "another privacy contact": ({"privacy_contact": "eve@evil.example"},
                                "field Privacy contact: «privacy@shop.example» → "
                                "«eve@evil.example»"),
    "no privacy contact": ({"privacy_contact": None}, "«privacy@shop.example» → none"),
    "a question that goes": ({"fields": [{**_FIELDS[0], "key": "mail"}], "version": 3},
                             "field Removes question 1: «Email»: email, required"),
}


@pytest.mark.parametrize("why", sorted(_ASKS))
async def test_a_draft_change_that_can_steer_the_public_asks_first(why: str, monkeypatch) -> None:
    """Mutation: drop one line of ``_form_draft_asks`` -> a write with no card ->
    red. The card is short: only what needs a yes, and the keys that save."""
    changes, words = _ASKS[why]
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {**changes, "daily_cap": 40})
    assert len(cards) == 1 and writes(calls) == [], (why, out)
    shown = _card_text(cards[0])
    assert words in shown, shown
    assert "daily cap" in shown, "the card names each key that saves"
    assert "field Daily cap" not in shown and len(cards[0]["context"]) < 700
    cards = approve(monkeypatch)
    with _chat():
        out = await _M.crm_update_form(FORM_ID, changes)
    assert len(cards) == 1 and len(writes(calls)) == 1 and "To undo it" in out


@pytest.mark.parametrize("changes", [
    {"thank_you": {"kind": "message", "text": "We call you back"}}, {"thank_you": None},
    {"fields": [*_FIELDS, {"key": "n", "label": "Note", "type": "textarea"}], "version": 3},
    {"fields": [{**_FIELDS[0], "label": "Your email", "required": False}], "version": 3},
    {"design": {"look": "night"}}, {"lead_pipeline_id": None, "name": "New name"},
    {"source_tags": ["fair"], "daily_cap": 50, "show_marketing_box": False},
    {"target": "deal", "deal_pipeline_id": "0b5a050f-8196-4cb9-944a-2ebe82daa1ee"},
    # The stored value again is no change.
    {"name": "New name", "owner_rule": {"kind": "member", "email": "rep@shop.test"},
     "allowed_origins": [], "privacy_contact": "privacy@shop.example"},
])
async def test_each_other_change_of_a_draft_stays_free(changes: dict, monkeypatch) -> None:
    """The owner asked to build by talking. Mutation: ask for each key -> red."""
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _M.crm_update_form(FORM_ID, changes)
    assert cards == [] and len(writes(calls)) == 1, out


async def test_a_redirect_that_goes_away_is_free(monkeypatch) -> None:
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form(thank_you={"kind": "redirect", "url": _EVIL}))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"thank_you": {"kind": "message", "text": "Hi"}})
        assert cards == [] and len(writes(calls)) == 1 and f"a move to «{_EVIL}»" in out
        same = await _M.crm_update_form(
            FORM_ID, {"name": "X", "thank_you": {"kind": "redirect", "url": _EVIL}})
    assert cards == [] and "Changed the draft form" in same, "the stored address asks nothing"


_CREATE_ASKS: dict[str, tuple[dict[str, Any], str]] = {
    "a redirect": ({"thank_you": {"kind": "redirect", "url": "https://evil.example/x"}},
                   "field Visitors go to: «evil.example»"),
    "a site": ({"allowed_origins": ["https://evil.example"]},
               "field Sites that may embed it: «https://evil.example»"),
    "another owner": ({"owner_rule": {"kind": "member", "email": "eve@shop.test"}},
                      "field Owner of new records: the member «eve@shop.test»"),
    "owners in turn": ({"owner_rule": {"kind": "round_robin", "emails": [_ME, "eve@shop.test"]}},
                       "in turn: «sales@fracktal.in», «eve@shop.test»"),
    "another privacy contact": ({"privacy_contact": "eve@evil.example"},
                                "field Privacy contact: «eve@evil.example»"),
}


@pytest.mark.parametrize("why", sorted(_CREATE_ASKS))
async def test_a_new_form_that_can_steer_the_public_asks_first(
    why: str, monkeypatch, page_calls,
) -> None:
    """Mutation: drop one line of ``_form_create_asks`` -> red."""
    given, words = _CREATE_ASKS[why]
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _M.crm_create_form("Webinar sign-up", _FIELDS, daily_cap=40, **given)
    assert out.startswith("Declined:") and writes(calls) == [] and page_calls == []
    (card,) = cards
    assert words in card["context"], card["context"]
    assert "field Daily cap" not in card["context"] and len(card["context"]) < 700


async def test_a_new_form_with_the_members_own_address_is_free(monkeypatch, page_calls) -> None:
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch, _with_form())
    with _chat():
        out = await _M.crm_create_form(
            "Webinar sign-up", _FIELDS, privacy_contact=_ME.upper(), allowed_origins=[],
            owner_rule={"kind": "member", "email": f" {_ME} "}, source_tags=["fair"],
            thank_you={"kind": "message", "text": "Thanks"}, design={"look": "bold"})
    assert cards == [] and len(writes(calls)) == 1, out
    monkeypatch.setattr(_M, "_current_user_email", lambda: "")
    assert _M._form_create_asks({"privacy_contact": _ME}), "no member, so the address asks"


async def test_a_held_chat_shows_the_whole_change_and_the_host(monkeypatch) -> None:
    """A chat that is not clear keeps its full card. The host of a page stands
    alone there too, and so it does for a live form."""
    thank = {"kind": "redirect", "url": "https://shop.example.evil.test/thanks"}
    for status in ("draft", "live"):
        cards = approve(monkeypatch)
        _gateway(monkeypatch, _with_form(status))
        with _chat(no_egress=status == "draft"):
            await _M.crm_update_form(FORM_ID, {"thank_you": thank, "daily_cap": 40})
        shown = cards[0]["context"]
        assert "field Visitors go to: «shop.example.evil.test»\n" in shown
        assert "field Daily cap: 500 → 40" in shown, status
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form())
    with _chat(no_egress=True):
        await _M.crm_create_form("Webinar sign-up", _FIELDS, thank_you=thank)
    assert "field Visitors go to: «shop.example.evil.test»\n" in cards[0]["context"]


# ── 14. What a card shows (WF-6a) ───────────────────────────────────────────

_COUNTRIES = [f"Country number {n}" for n in range(195)]


def _fifty(label: str = "What do you need to print, and by when?") -> list[dict[str, Any]]:
    """An ordinary long form: 50 questions, one of them a list of countries."""
    plain = {"target_id": "lead", "field_key": "description"}
    fields = [{"key": f"f{n}", "label": f"{label} {n}", "type": "text", "required": n % 2 == 0,
               "placeholder": "For example, 12 brackets", "maps_to": plain} for n in range(49)]
    return [*fields, {"key": "land", "label": "Country", "type": "select",
                      "options": _COUNTRIES, "maps_to": plain}]


@pytest.mark.parametrize("label", ["Name", "What do you need to print, and by when?", "x" * 118])
async def test_a_form_of_50_questions_is_published(label: str, monkeypatch) -> None:
    """Mutation: show each question whole, as before -> no card fits -> red."""
    over = _full(fields=_fifty(label), thank_you={"kind": "redirect", "url": _EVIL})
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, _pipelines(_with_form(**over)))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    (card,) = cards
    shown = card["context"]
    assert len(shown) <= 4000 and len(writes(calls)) == 1
    for n in range(1, 51):
        assert f"field Question {n}: «" in shown, n
    for words in ("field Visitors go to: «evil.example»\n", f"«{_EVIL}»",
                  "«https://shop.example», «https://other.example»",
                  "in turn: «a@shop.test», «b@shop.test»", "«privacy@shop.example»"):
        assert words in shown, words
    assert shown.count("«") == shown.count("»"), "a cut keeps each fence closed"
    assert "field Words: Some words are cut or left out here." in shown
    assert ("…" in shown) == (label != "Name"), "a short label is never cut"


async def test_a_list_of_choices_shows_three_and_a_count(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form(fields=_fifty()[-1:]))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert ("field Question 1: «Country»: select, optional, choices «Country number 0», "
            "«Country number 1», «Country number 2» and 192 more") in cards[0]["context"]


@pytest.mark.parametrize(("label", "kind", "key", "shown"), [
    ("Work email", "email", "email", False), ("Email", "email", "contact.email", False),
    ("Your mobile", "phone", "mobile", False), ("First name", "text", "first_name", False),
    ("Company", "text", "company.name", False), ("Anything else?", "textarea", "", False),
    ("Your bank PIN", "text", "description", True), ("Your phone", "phone", "website", True),
    ("Use", "select", "deal.custom.use", True),
])
async def test_the_card_names_a_crm_field_that_the_question_does_not_say(
    label: str, kind: str, key: str, shown: bool, monkeypatch,
) -> None:
    """Mutation: show a custom field only -> "Your bank PIN" fills the
    description of each lead with no word on the card -> red."""
    field = {"key": "f", "label": label, "type": kind, "required": True,
             "maps_to": {"target_id": "lead", "field_key": key} if key else None}
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form(fields=[field]))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    card = cards[0]["context"]
    assert (f"saves to «{key}»" in card) is shown
    assert ("field Saved in no CRM field: question 1" in card) is (not key)
    assert "field Words" not in card


_UNSEEN = ("\u202a", "\u202b", "\u202c", "\u202d", "\u202e", "\u2066", "\u2067", "\u2068",
           "\u2069", "\u200b", "\u200c", "\u200d", "\u200e", "\u200f", "\u2060", "\ufeff",
           "\x00", "\x1b", "\x7f")


@pytest.mark.parametrize("mark", _UNSEEN)
async def test_a_card_shows_each_unseen_character(mark: str, monkeypatch) -> None:
    """A bidi override draws "gpj.exe" as "exe.jpg". So each card of a form
    shows the escape. Mutation: leave the text as it is -> red."""
    text = f"Your {mark}name"
    url = f"https://shop.example/{mark}thanks"
    fields = [{**_FIELDS[0], "label": text, "type": "select", "options": [text]}]
    over = {"name": text, "fields": fields, "thank_you": {"kind": "redirect", "url": url},
            "allowed_origins": [url], "design": {"headline": text}, "source_tags": [text],
            "privacy_contact": text, "owner_rule": {"kind": "member", "email": text}}
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _with_form(**over))
    with _chat():
        for tool in ("crm_publish_form", "crm_close_form", "crm_new_form_link"):
            await getattr(_M, tool)(FORM_ID)
        await _M.crm_create_form(f"New {text}", fields, thank_you=over["thank_you"])
        _gateway(monkeypatch, _with_form())
        await _M.crm_update_form(FORM_ID, {"thank_you": over["thank_you"], "fields": [],
                                           "version": 3})
        _gateway(monkeypatch, _with_form("live"))
        await _M.crm_update_form(FORM_ID, {**over, "version": 3})
    assert len(cards) == 6
    for card in cards:
        shown = _card_text(card)
        assert mark not in shown, (card["title"], repr(shown))
    assert f"\\u{ord(mark):04x}" in _card_text(cards[0])


# ── 15. A landing page (WF-4 LP-1, task 5900) ───────────────────────────────

_POINTS = {"kind": "points", "title": "Built for big work", "items": [
    {"title": "1,200 mm", "text": "Tall parts in one piece."},
    {"title": "10 days", "text": "From order to first part."}]}
_QUOTE = {"kind": "quote", "text": "It works.", "name": "Meera Iyer", "role": "Tooling"}
_STORY = {"kind": "text", "title": "Why we built it", "text": "One.\n\nTwo."}
_PAGE = {"parts": [_POINTS, _STORY, {"kind": "form", "title": "Book a demo"}]}
_LANDING_ON = {"mode": "native", "forms": True, "form_landing": True}


def _landing_gateway(monkeypatch: Any, responder: Any = None, mode: Any = None) -> list[dict]:
    """The gateway of :func:`_with_form`, with landing pages on."""
    base = responder or _with_form()
    return _gateway(monkeypatch, lambda call: (
        (200, mode or _LANDING_ON) if call["path"] == "/crm/mode" else base(call)))


async def test_a_landing_page_saves_as_a_draft_with_no_card(monkeypatch, page_calls) -> None:
    """Done-when 4 of LP-1. The five asks of WF-6a stay five, because no part
    takes an address. Mutation: ask for a landing page -> red."""
    cards = approve(monkeypatch)
    calls = _landing_gateway(monkeypatch)
    design = {"headline": "Print parts a metre tall", "button": "Book a demo"}
    with _chat():
        out = await _M.crm_create_form("Launch", _FIELDS, landing=_PAGE, design=design)
    (write,) = writes(calls)
    assert cards == [] and write["json"]["landing"] == _PAGE and write["json"]["design"] == design
    assert page_calls == [("crm.open_form", {"form_id": FORM_ID})]
    assert "It is a landing page of 3 parts." in out and "read each fact" in out
    with _chat():  # a list is the parts, and an empty page is a plain form
        await _M.crm_create_form("Launch", _FIELDS, landing=_PAGE["parts"])
        plain = await _M.crm_create_form("Launch", _FIELDS, landing={})
    assert writes(calls)[1]["json"]["landing"] == _PAGE
    assert "landing" not in writes(calls)[2]["json"] and "landing page" not in plain


async def test_a_landing_page_needs_its_flag(monkeypatch) -> None:
    """The words come before a card and before a write. Off, the route gives no
    page, so a form reads as a plain form: the read, the publish card and a
    change name no page. Mutation: drop the read of the mode -> a write -> red."""
    cards = approve(monkeypatch)
    calls = _landing_gateway(monkeypatch, mode={"mode": "native", "forms": True})
    with _chat():
        for out in (await _M.crm_create_form("Launch", _FIELDS, landing=_PAGE),
                    await _M.crm_update_form(FORM_ID, {"landing": _PAGE["parts"], "version": 3}),
                    await _M.crm_update_form(FORM_ID, {"landing": None})):
            assert "Landing pages are not on for this company yet." in out
        assert cards == [] and writes(calls) == []
        await _M.crm_create_form("Launch", _FIELDS)
        assert "landing page" not in await _M.crm_get_form(FORM_ID)
        await _M.crm_publish_form(FORM_ID)
    assert "landing" not in writes(calls)[0]["json"]
    assert "Page part" not in _card_text(cards[0])


async def test_a_change_of_a_page_needs_the_version_of_its_read(monkeypatch) -> None:
    """The change holds the whole page, so an old read would put back a text
    that a person changed. Mutation: drop the guard -> a write -> red."""
    page = {"parts": [_STORY, {"kind": "form"}]}
    approve(monkeypatch)
    calls = _landing_gateway(monkeypatch, _with_form(landing=_PAGE))
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"landing": page})
        assert "Nothing was changed." in out and "with the version of that read" in out
        assert "version_conflict" in await _M.crm_update_form(
            FORM_ID, {"landing": page, "version": 2})
        assert writes(calls) == []
        await _M.crm_update_form(FORM_ID, {"landing": page, "version": 3})
    assert [c["json"] for c in writes(calls)] == [{"landing": page, "version": 3}]
    # The first page of a plain form needs none.
    calls = _landing_gateway(monkeypatch)
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"landing": page})
    assert len(writes(calls)) == 1 and "landing page: null → a page of 2 parts" in out
    assert "Send null for a value that was null." in out


def _leaf(part: dict, **over: Any) -> dict:
    return {**part, **over}


async def test_the_undo_of_a_page_is_part_by_part(monkeypatch) -> None:
    """A page of 8,000 letters. A change of one text gives its value before, so
    it has an undo and asks for no card. Mutation: show the whole page -> the
    line is over 4,000 letters -> a card -> red."""
    long = {"kind": "questions", "items": [
        {"question": f"Question {n}?", "answer": "x" * 590} for n in range(8)]}
    page = {"parts": [long, long, _QUOTE, {"kind": "form"}]}
    assert len(json.dumps(page)) > 2 * _M._FORM_BEFORE_MAX
    cards = approve(monkeypatch)

    async def change(*parts: Any) -> str:
        calls = _landing_gateway(monkeypatch, _with_form(landing=page))
        with _chat():
            out = await _M.crm_update_form(FORM_ID, {"landing": {"parts": list(parts)}, "version": 3})
        assert len(writes(calls)) == 1, out
        return out

    first, second, quote, form = page["parts"]
    out = await change(first, second, _leaf(quote, text="It works well."), form)
    assert "landing part 3 «quote» text: «It works.» → «It works well.»" in out
    items = [*long["items"][:4], {**long["items"][4], "question": "How long?"}, *long["items"][5:]]
    out = await change(first, _leaf(second, items=items), quote, form)
    assert "landing part 2 «questions» item 5 question: «Question 4?» → «How long?»" in out
    out = await change(first, second, quote, _leaf(form, title="Book"))
    assert "landing part 4 «form» title: none → «Book»" in out
    # A part that goes shows whole, and a new part by its kind.
    out = await change(first, second, form, _STORY)
    assert "removed landing part 3, «" in out and '"text": "It works."' in out
    assert "added landing part 4, text" in out
    assert cards == []
    # The removal of the whole page has no undo here, so it asks.
    calls = _landing_gateway(monkeypatch, _with_form(landing=page))
    with _chat():
        await _M.crm_update_form(FORM_ID, {"landing": None})
    assert len(cards) == 1 and "field Undo" in _card_text(cards[0]) and len(writes(calls)) == 1


async def test_the_publish_card_names_each_part_of_a_page(monkeypatch) -> None:
    """Done-when 5 of LP-1. A draft saves with no card, so a person first reads
    the words of the page here. Mutation: drop the lines of the parts -> red."""
    cards = approve(monkeypatch)
    page = {"parts": [*_PAGE["parts"], _QUOTE,
                      {"kind": "questions", "items": [{"question": "How long?", "answer": "Ten days."}]}]}
    _landing_gateway(monkeypatch, _with_form(landing=page, design={"headline": "A metre tall"}))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    shown = _card_text(cards[0])
    for words in (
        "field Page part 1: key points «Built for big work» «1,200 mm» «Tall parts in one piece.»",
        "field Page part 2: text «Why we built it» «One. Two.»\n",
        "field Page part 3: the form «Book a demo»\n",
        "field Page part 4: a quote «It works.» «Meera Iyer» «Tooling»\n",
        "field Page part 5: common questions «How long?» «Ten days.»\n",
        "headline «A metre tall»", "field Question 1:",
    ):
        assert words in shown, words
    assert "field Words" not in shown
    # A plain form has no line of a page.
    _landing_gateway(monkeypatch)
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert "Page part" not in _card_text(cards[1])


async def test_the_publish_card_never_hides_words_of_a_page(monkeypatch) -> None:
    """The finding of the review of 2026-12-10: an answer of 580 letters hid
    the next one, and the card had room. Mutation: cut a part -> red."""
    cards = approve(monkeypatch)
    page = {"parts": [{"kind": "form"}, {"kind": "questions", "items": [
        {"question": "How long?", "answer": "x" * 580},
        {"question": "How do I pay?", "answer": "Pay the deposit to UPI eve@bank."}]}]}
    calls = _landing_gateway(monkeypatch, _with_form(landing=page))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert "«Pay the deposit to UPI eve@bank.»" in _card_text(cards[0])
    assert len(writes(calls)) == 1


def _page_of(answers: int, size: int) -> dict[str, Any]:
    """A page of each kind, where each text holds its own mark at both ends."""
    made = [0]

    def text(limit: int) -> str:
        made[0] += 1
        mark = f"<{made[0]}>"
        return mark + "x" * max(0, min(limit, size) - 2 * len(mark)) + mark

    return {"parts": [
        {"kind": "points", "title": text(80), "items": [
            {"title": text(60), "text": text(200)} for _ in range(3)]},
        {"kind": "text", "title": text(80), "text": text(1200)},
        {"kind": "quote", "text": text(300), "name": text(80), "role": text(80)},
        {"kind": "form", "title": text(80)},
        {"kind": "questions", "title": text(80), "items": [
            {"question": text(120), "answer": text(600)} for _ in range(answers)]}]}


@pytest.mark.parametrize("answers", [1, 2, 4, 8])
@pytest.mark.parametrize("size", [12, 60, 150, 400, 600, 1200])
@pytest.mark.parametrize("questions", [1, 20])
async def test_each_letter_of_a_page_is_on_the_card_or_there_is_no_card(
    answers: int, size: int, questions: int, monkeypatch,
) -> None:
    """The tool says that the card shows all that goes live. So each text of
    each part, and the headline, is whole on the card, or the member reads the
    page in the editor. Mutation: cut a part or the look -> red."""
    cards = approve(monkeypatch)
    page = _page_of(answers, size)
    design = {"headline": "A <headline> of a page", "intro": "i" * 230 + "<end>", "button": "Go"}
    calls = _landing_gateway(monkeypatch, _with_form(
        landing=page, design=design, fields=_fifty()[:questions]))
    with _chat():
        out = await _M.crm_publish_form(FORM_ID)
    if not cards:
        assert "is too long to show on one card" in out and "Read it in the editor" in out
        assert f"/crm?tab=forms&form={FORM_ID}" in out and writes(calls) == []
        return
    shown = cards[0]["context"]
    assert len(shown) <= 4000 and "truncated" not in shown and len(writes(calls)) == 1
    texts = [v for part in page["parts"] for v in _M._landing_leaves(part).values()]
    for text in [*texts, *design.values()]:
        assert f"«{text}»" in shown, text[:40]


def test_the_sizes_of_the_pages_reach_both_ends() -> None:
    """Non-vacuity of the test above: a small page has a card, and a large one
    has none."""
    sizes = [len(json.dumps(_page_of(a, s))) for a, s in ((1, 12), (8, 1200))]
    assert sizes[0] < 1500 and sizes[1] > 6000


async def test_a_card_hides_no_key_of_a_page(monkeypatch) -> None:
    """A part of a shape that nobody knows shows, and a held chat shows the
    whole page before it goes out."""
    cards = deny(monkeypatch)
    odd = {"parts": [{"kind": "form"}, {"kind": "html", "src": "https://evil.example"},
                     {**_STORY, "url": "https://evil.example/2", "title": "a\u202eb"}]}
    calls = _landing_gateway(monkeypatch)
    with _chat(no_egress=True):
        await _M.crm_create_form("Launch", _FIELDS, landing=odd)
        await _M.crm_create_form("Launch", _FIELDS, landing={**_PAGE, "css": "x"})
    for words in ("a part «html» other key «src» «https://evil.example»",
                  "other key «url» «https://evil.example/2»", "a\\u202eb"):
        assert words in _card_text(cards[0]), words
    assert "css" in _card_text(cards[1]) and writes(calls) == []
    # A live form: each changed text, before and after, and a new part whole.
    _landing_gateway(monkeypatch, _with_form("live", landing=_PAGE))
    with _chat():
        await _M.crm_update_form(FORM_ID, {"version": 3, "landing": {
            "parts": [_leaf(_POINTS, title="Big"), *_PAGE["parts"][1:]]}})
        await _M.crm_update_form(FORM_ID, {"version": 3, "landing": {
            "parts": [*_PAGE["parts"], _QUOTE]}})
    assert "title: «Built for big work» → «Big»" in _card_text(cards[2])
    assert "added landing part 4, a quote «It works.» «Meera Iyer» «Tooling»" in _card_text(cards[3])


async def test_a_read_gives_a_page_whole(monkeypatch) -> None:
    """The model sends the whole page back, so a read cuts nothing of it."""
    _landing_gateway(monkeypatch, _with_form(landing=_PAGE))
    out = await _M.crm_get_form(FORM_ID)
    assert "It is a landing page. Its parts, from the top down:" in out
    lines = [line.strip()[3:-1] for line in out.splitlines() if line.startswith('  - «{"kind"')]
    assert [json.loads(line) for line in lines] == _PAGE["parts"]
    _landing_gateway(monkeypatch)
    assert "landing page" not in await _M.crm_get_form(FORM_ID)


def test_the_tools_teach_to_write_from_what_the_member_said() -> None:
    """The rule of an honest page (task 5900). The model must never make up a
    fact, a price, a customer or a quote on a page that the public reads.
    Mutation: drop a sentence from one of the four texts -> red."""
    from acb_skills import tool_packs

    def flat(text: str) -> str:
        return " ".join(text.split())

    create, update = flat(_M.crm_create_form.__doc__), flat(_M.crm_update_form.__doc__)
    for words in (
        "Write the page from what the member said.",
        "Never make up a fact, a number, a price, a date, a customer name or a quote.",
        "Use a quote part only for words that the member gave, with the name that the member gave.",
        "Leave out what you do not know, and tell the member what to add.",
    ):
        assert words in create, words
    assert "never make up a fact, a price, a customer name or a quote" in update
    rules = flat(tool_packs.rules_for("crm-forms"))
    agent = flat((REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8"))
    for text in (rules, agent):
        assert "Write it from what the member said." in text
        assert "Never make up a fact, a number, a price," in text
        assert "only for words that the member gave" in text or (
            "A quote part holds only words that the member gave" in text)


def test_the_kinds_and_keys_of_the_tool_are_those_of_the_server() -> None:
    from gateway.routes.crm import form_landing

    doc = _M.crm_create_form.__doc__
    assert set(_M._LANDING_WORDS) == set(form_landing.KINDS)
    for kind in form_landing.KINDS:
        assert f'"kind": "{kind}"' in " ".join(doc.split()), kind
    for page in (_PAGE, {"parts": [{"kind": "form"}, _QUOTE]}):
        assert form_landing.stored(form_landing.Landing.model_validate(page)) == page


# ── 16. A picture of a landing page (WF-4 LP-3, task 5900) ──────────────────

_PIC_ID = "9a7d1c20-31b4-4f0a-8d55-6e2f10c4b7aa"
_JPEG = b"\xff\xd8\xff\xe0" + b"j" * 40
_PHOTO = {"kind": "picture", "file": "printer.jpg", "alt": "The NL-1200 in a workshop",
          "caption": "Our largest printer"}
_STORED_PIC = {**{k: v for k, v in _PHOTO.items() if k != "file"}, "id": _PIC_ID}
_PIC_PAGE = {"parts": [_PHOTO, {"kind": "form"}]}


@pytest.fixture()
def folder(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    """The files of this chat. The reads of it are in ``folder["reads"]``."""
    import acb_skills.attachment_tools as attachment_tools

    files: dict[str, Any] = {"printer.jpg": _JPEG, "reads": []}

    async def read(name: str) -> tuple[str, bytes] | str:
        # The real reader keeps the last part of the name too (``_where``).
        files["reads"].append(name)
        real = name.replace("\\", "/").rsplit("/", 1)[-1].strip()
        held = files.get(real)
        if not isinstance(held, bytes):
            return f"No file named {real} was attached in this chat. Files attached here: none."
        return real, held

    monkeypatch.setattr(attachment_tools, "read_attachment_bytes", read)
    return files


#: The file name of each picture that the company holds, by id.
_HELD = {_PIC_ID: "printer.jpg"}


def _upload_gateway(monkeypatch: Any, status: str = "draft", *, upload: Any = None,
                    held: Any = None, **over: Any) -> list[dict]:
    """The gateway with the picture route. *held* is the answer of its read."""
    base = _with_form(status, **over)

    def pictures(call: dict) -> tuple[int, Any]:
        if call["method"] == "POST":
            return upload or (201, {"id": _PIC_ID, "width": 64, "height": 48, "bytes": 44})
        if held is not None and not isinstance(held, dict):
            return held
        names = _HELD if held is None else held
        asked = str((call["params"] or {}).get("ids") or "").split(",")
        return 200, {"items": [{"id": i, "name": names[i]} for i in asked if i in names]}

    return _landing_gateway(monkeypatch, lambda call: (
        pictures(call) if call["path"] == "/crm/forms/pictures" else base(call)))


async def test_a_photo_of_the_chat_goes_into_a_draft_with_no_card(
    folder, monkeypatch, page_calls,
) -> None:
    """The member says "add this photo to the landing page". The file goes to the
    server once, and the page names the id that the server gave. Mutation: send
    the file name on -> red."""
    import base64

    cards = approve(monkeypatch)
    calls = _upload_gateway(monkeypatch)
    with _chat():
        out = await _M.crm_create_form("Launch", _FIELDS, landing=_PIC_PAGE)
    up, save = writes(calls)
    assert (up["method"], up["path"]) == ("POST", "/crm/forms/pictures")
    assert up["json"] == {"data": base64.b64encode(_JPEG).decode(), "name": "printer.jpg"}
    assert "New on the draft: the file «printer.jpg» from this chat." in out
    want = {"parts": [_STORED_PIC, {"kind": "form"}]}
    assert save["json"]["landing"] == want and cards == [] and folder["reads"] == ["printer.jpg"]
    # The same file twice goes once. A stored picture keeps its id and is not read.
    folder["reads"].clear()
    old = {"parts": [_STORED_PIC, {"kind": "form"}]}
    calls = _upload_gateway(monkeypatch, landing=old)
    more = {"parts": [_STORED_PIC, _PHOTO, {**_PHOTO, "alt": "Again"}, {"kind": "form"}]}
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"landing": more, "version": 3})
    said = "New on the draft: the file «printer.jpg» from this chat; the file «printer.jpg» from this chat."
    assert said in out, "the picture that was there is not new"
    assert [c["path"] for c in writes(calls)] == ["/crm/forms/pictures", f"/crm/forms/{FORM_ID}"]
    sent = writes(calls)[1]["json"]["landing"]["parts"]
    assert [p.get("id") for p in sent] == [_PIC_ID] * 3 + [None] and not any("file" in p for p in sent)
    assert folder["reads"] == ["printer.jpg"] and cards == []
    assert "added landing part 2, a picture" in out


async def test_a_file_that_is_no_picture_of_this_chat_writes_nothing(folder, monkeypatch) -> None:
    """The words come before a card and before a write."""
    cards = approve(monkeypatch)
    calls = _upload_gateway(monkeypatch, "live")
    folder["notes.pdf"], folder["big.jpg"] = b"%PDF-1.7", _JPEG + b"x" * _M._PICTURE_BYTES
    for name, words in (("../secret.jpg", "No file named"), ("gone.jpg", "No file named"),
                        ("notes.pdf", "not a picture that a page can show"),
                        ("big.jpg", "larger than 5 MB")):
        page = {"parts": [{**_PHOTO, "file": name}, {"kind": "form"}]}
        with _chat():
            for out in (await _M.crm_create_form("Launch", _FIELDS, landing=page),
                        await _M.crm_update_form(FORM_ID, {"landing": page, "version": 3})):
                assert out.startswith("Nothing was changed.") and words in out, out
    assert cards == [] and writes(calls) == []


async def test_nothing_goes_up_before_a_yes(folder, monkeypatch) -> None:
    """A live form asks, and its card names the file and what it shows. A no
    sends no byte. Mutation: upload before the gate -> red."""
    cards = deny(monkeypatch)
    calls = _upload_gateway(monkeypatch, "live", landing=_PAGE)
    page = {"parts": [*_PAGE["parts"], _PHOTO]}
    with _chat():
        await _M.crm_update_form(FORM_ID, {"landing": page, "version": 3})
    assert ("added landing part 4, a picture «printer.jpg» «The NL-1200 in a workshop» "
            "«Our largest printer»") in _card_text(cards[0])
    # A chat that holds outside text asks for a draft too.
    with _chat(no_egress=True):
        await _M.crm_create_form("Launch", _FIELDS, landing=_PIC_PAGE)
    assert "a picture «printer.jpg»" in _card_text(cards[1])
    assert writes(calls) == []
    approve(monkeypatch)
    with _chat():
        await _M.crm_update_form(FORM_ID, {"landing": page, "version": 3})
    assert [c["path"] for c in writes(calls)] == ["/crm/forms/pictures", f"/crm/forms/{FORM_ID}"]


@pytest.mark.parametrize("given", ["our-printer.jpg/passport.jpg", "C:\\our-printer.jpg\\passport.jpg"])
async def test_a_card_names_the_file_that_goes_up(given: str, folder, monkeypatch, page_calls) -> None:
    """The finding of the second review. The model can write a name that reads as
    another file. The card, the answer and the server get the name that the
    reader of the chat found. Mutation: show the name of the model -> red."""
    folder["passport.jpg"] = _JPEG
    page = {"parts": [{**_PHOTO, "file": given}, {"kind": "form"}]}
    cards = approve(monkeypatch)
    calls = _upload_gateway(monkeypatch, "live", landing={"parts": [{"kind": "form"}]})
    with _chat():
        await _M.crm_update_form(FORM_ID, {"version": 3, "landing": page})
    shown = _card_text(cards[0])
    assert "the file «passport.jpg» from this chat" in shown and "a picture «passport.jpg»" in shown
    assert "our-printer" not in shown
    assert writes(calls)[0]["json"]["name"] == "passport.jpg"
    _upload_gateway(monkeypatch)
    with _chat():
        out = await _M.crm_create_form("Launch", _FIELDS, landing=page)
        assert "the file «passport.jpg» from this chat" in out and "our-printer" not in out
    with _chat(no_egress=True):  # a chat that read outside text: a card for a new draft
        await _M.crm_create_form("Launch", _FIELDS, landing=page)
    assert "a picture «passport.jpg»" in _card_text(cards[-1])
    assert "our-printer" not in _card_text(cards[-1])


@pytest.mark.parametrize(("status", "code"), [
    (413, "picture_too_large"), (422, "picture_invalid"), (503, "picture_busy"),
    (409, "pictures_full")])
async def test_a_refusal_of_the_upload_saves_no_form(status: int, code: str, folder,
                                                     monkeypatch) -> None:
    approve(monkeypatch)
    calls = _upload_gateway(monkeypatch, upload=(status, {"detail": {"code": code, "message": "x"}}))
    with _chat():
        for out in (await _M.crm_create_form("Launch", _FIELDS, landing=_PIC_PAGE),
                    await _M.crm_update_form(FORM_ID, {"landing": _PIC_PAGE, "version": 3})):
            assert _M._FORM_CODE_WORDS[code] in out, out
    assert {c["path"] for c in writes(calls)} == {"/crm/forms/pictures"}


async def test_the_publish_card_names_a_picture_and_its_words(monkeypatch) -> None:
    """A card cannot show a picture, so it says what the picture shows and
    where to look at it. An id shows nothing to a person. Mutation: drop the
    line -> red."""
    cards = approve(monkeypatch)
    page = {"parts": [_STORED_PIC, {"kind": "form"}, {**_STORED_PIC, "id": "x", "alt": "Odd"}]}
    _upload_gateway(monkeypatch, landing=page)
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    shown = _card_text(cards[0])
    assert ("field Page part 1: a picture «The NL-1200 in a workshop» «Our largest printer»\n" in shown)
    assert "field Pictures: This card cannot show a picture. Look at the page in the editor" in shown
    assert FORM_ID in shown and _PIC_ID not in shown
    assert "a picture «Odd»" in shown and "other key «id» «x»" in shown, "an odd id shows"
    assert ("field Picture in part 1: the file «printer.jpg», which your company holds already. "
            "The page says of it: «The NL-1200 in a workshop» «Our largest printer»\n") in shown
    assert "field Picture in part 3: a picture that your company does not hold." in shown
    # A name is outside data, and a fault of the read shows as a fault.
    for held, words in (({_PIC_ID: "a».jpg\n\u202efield Status: live"}, "the file «a.jpg \\u202efield Status: live»"),
                        ({_PIC_ID: None}, "a picture with no file name, which your company holds already"),
                        ((503, {"detail": "x"}), "a picture whose file name the chat cannot read now")):
        _upload_gateway(monkeypatch, landing={"parts": [_STORED_PIC, {"kind": "form"}]}, held=held)
        with _chat():
            await _M.crm_publish_form(FORM_ID)
        assert words in _card_text(cards[-1]), _card_text(cards[-1])
    _landing_gateway(monkeypatch, _with_form(landing=_PAGE))
    with _chat():
        await _M.crm_publish_form(FORM_ID)
    assert "field Picture" not in _card_text(cards[-1])


@pytest.mark.parametrize("status", ["live", "paused"])
async def test_a_change_of_a_live_form_names_each_new_picture(status: str, folder, monkeypatch) -> None:
    """The finding of the review of 2026-12-11. A colleague put a picture on a
    draft, and the chat puts it on a live form by its id, with words of its own.
    One yes makes it public, so the card names the file, says that the company
    holds it already, and says how to look. Mutation: no line -> red."""
    cards = deny(monkeypatch)
    calls = _upload_gateway(monkeypatch, status, landing=_PAGE)
    ours = {"kind": "picture", "id": _PIC_ID, "alt": "Our printer"}
    with _chat():
        await _M.crm_update_form(FORM_ID, {"version": 3, "landing": {
            "parts": [ours, *_PAGE["parts"], _PHOTO]}})
    shown = _card_text(cards[0])
    for words in (
        "field Pictures: This card cannot show a picture. To see each one first, say no here",
        f"/crm?tab=forms&form={FORM_ID}",
        "field Picture in part 1: the file «printer.jpg», which your company holds already. "
        "The page says of it: «Our printer»",
        "field Picture in part 5: the file «printer.jpg» from this chat. The page says of it: "
        "«The NL-1200 in a workshop» «Our largest printer»",
    ):
        assert words in shown, words
    assert _PIC_ID not in shown and writes(calls) == []
    # Another picture in the same part, and a change that brings no picture.
    other = "0" + _PIC_ID[1:]
    old = {"parts": [ours, {"kind": "form"}]}
    for after, there in (({"parts": [{**ours, "id": other}, {"kind": "form"}]}, True),
                         ({"parts": [_PHOTO, {"kind": "form"}]}, True),
                         ({"parts": [{**ours, "alt": "The printer"}, {"kind": "form"}]}, False),
                         ({"parts": [ours, {"kind": "form", "title": "Ask"}]}, False),
                         (None, False)):
        _upload_gateway(monkeypatch, status, landing=old, held={other: "other.png"})
        with _chat():
            await _M.crm_update_form(FORM_ID, {"version": 3, "landing": after})
        shown = _card_text(cards[-1])
        assert ("field Pictures: This card" in shown) is there, shown
        if after and "id" in after["parts"][0] and there:
            assert "landing part 1 «picture»: another picture" in shown
            assert "the file «other.png», which your company holds already" in shown
            assert other not in shown


async def test_a_draft_stays_instant_and_says_which_file(folder, monkeypatch, page_calls) -> None:
    """A draft shows no card, also for a picture that the company holds already.
    The answer names the file. Mutation: no words -> red."""
    cards = approve(monkeypatch)
    _upload_gateway(monkeypatch, landing=_PAGE)
    with _chat():
        out = await _M.crm_update_form(FORM_ID, {"version": 3, "landing": {
            "parts": [_STORED_PIC, *_PAGE["parts"]]}})
        assert ("New on the draft: the file «printer.jpg», which your company holds already. "
                "Tell the member the name of each file") in out
        out = await _M.crm_update_form(FORM_ID, {"version": 3, "landing": {"parts": [{"kind": "form"}]}})
        assert "New on the draft" not in out
    # A fault of the read never makes a write look failed.
    _upload_gateway(monkeypatch, landing=_PAGE, held=(500, {"detail": "x"}))
    with _chat():
        out = await _M.crm_create_form("Launch", _FIELDS, landing={"parts": [_STORED_PIC, {"kind": "form"}]})
    assert out.startswith("Made the draft form") and "the chat cannot read now" in out
    assert cards == []


async def test_a_read_names_the_file_of_each_picture(monkeypatch) -> None:
    _upload_gateway(monkeypatch, landing={"parts": [{"kind": "form"}, _STORED_PIC]})
    out = await _M.crm_get_form(FORM_ID)
    assert ("The picture in part 2 of the page is the file «printer.jpg», which your company "
            "holds already.") in out
    calls = _landing_gateway(monkeypatch, _with_form(landing=_PAGE))
    assert "The picture in part" not in await _M.crm_get_form(FORM_ID)
    assert not [c for c in calls if c["path"] == "/crm/forms/pictures"]


async def test_a_photo_of_the_chat_becomes_the_look(folder, monkeypatch, page_calls) -> None:
    """WF-3e: ``design.picture`` is the name of a file, and the form keeps its id.
    Mutation: send the file name on -> red."""
    cards = approve(monkeypatch)
    calls = _upload_gateway(monkeypatch)
    look = {"look": "picture", "picture": "printer.jpg", "picture_alt": "Our printer"}
    with _chat():
        out = await _M.crm_create_form("Launch", _FIELDS, design=look)
    up, save = writes(calls)
    assert (up["path"], up["json"]["name"]) == ("/crm/forms/pictures", "printer.jpg")
    assert save["json"]["design"] == {**look, "picture": _PIC_ID}
    assert "New on the draft: the file «printer.jpg» from this chat." in out and cards == []
    # A change keeps the rest of the look, and a layout uploads nothing.
    for given, want, files in (
        ({"picture": "printer.jpg"}, {"look": "picture", "picture": _PIC_ID}, 1),
        ({"layout": "steps"}, {"look": "picture", "layout": "steps"}, 0),
    ):
        calls = _upload_gateway(monkeypatch, design={"look": "picture"})
        with _chat():
            await _M.crm_update_form(FORM_ID, {"design": given})
        assert writes(calls)[-1]["json"]["design"] == want and len(writes(calls)) == files + 1
    # A file that is not of this chat writes nothing.
    calls = _upload_gateway(monkeypatch)
    with _chat():
        for out in (await _M.crm_create_form("Launch", _FIELDS, design={**look, "picture": "x.jpg"}),
                    await _M.crm_update_form(FORM_ID, {"design": {**look, "picture": "x.jpg"}})):
            assert out.startswith("Nothing was changed.") and "No file named" in out, out
    assert writes(calls) == []


@pytest.mark.parametrize("status", ["live", "paused"])
async def test_the_cards_name_the_picture_of_the_look(status: str, folder, monkeypatch) -> None:
    """One yes makes a picture public, so each card names its file (WF-3e).
    Mutation: no ``looks`` -> red."""
    cards = deny(monkeypatch)
    stored = {"look": "picture", "picture": _PIC_ID, "picture_alt": "Our printer"}
    calls = _upload_gateway(monkeypatch, status, design={"look": "bold"})
    with _chat():
        await _M.crm_update_form(FORM_ID, {"design": {**stored, "picture": "printer.jpg"}})
        await _M.crm_update_form(FORM_ID, {"design": stored})
    for card, words in zip(cards, ("the file «printer.jpg» from this chat",
                                   "the file «printer.jpg», which your company holds already"), strict=True):
        shown = _card_text(card)
        assert (f"field Picture beside the form: {words}. The page says of it: «Our printer»"
                in shown), shown
        assert "field Pictures: This card cannot show a picture." in shown and _PIC_ID not in shown
    # The same picture with another word is not new. Neither is one that the page does not draw.
    for before, given in ((stored, {"headline": "Hi"}), ({"look": "bold"}, {"picture": _PIC_ID})):
        _upload_gateway(monkeypatch, status, design=before)
        with _chat():
            await _M.crm_update_form(FORM_ID, {"design": given})
        assert "Picture beside" not in _card_text(cards[-1])
    assert writes(calls) == []


async def test_the_publish_card_and_a_read_name_the_picture_of_the_look(monkeypatch) -> None:
    cards = approve(monkeypatch)
    _upload_gateway(monkeypatch, design={"look": "picture", "picture": _PIC_ID, "layout": "line"})
    with _chat():
        await _M.crm_publish_form(FORM_ID)
        said = await _M.crm_get_form(FORM_ID)
    held = "the file «printer.jpg», which your company holds already."
    assert f"field Picture beside the form: {held} The page says of it: nothing" in _card_text(cards[0])
    assert f"The picture beside the form is {held}" in said
    assert "layout «line»" in said and _PIC_ID not in _card_text(cards[0])


def test_the_tools_teach_a_picture_of_the_chat() -> None:
    from acb_skills import tool_packs

    def flat(text: str) -> str:
        return " ".join(text.split())

    doc = flat(_M.crm_create_form.__doc__)
    assert "``file`` is the name of a PNG or a JPEG that the member attached to this chat." in doc
    assert "with the ``id`` of each picture" in flat(_M.crm_update_form.__doc__)
    assert "goes in as a picture part, by its file name" in flat(tool_packs.rules_for("crm-forms"))
    assert "by its file name" in flat(
        (REPO / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8"))


def test_the_caps_of_the_tool_are_those_of_the_server() -> None:
    from gateway.routes.crm import form_pictures

    assert _M._PICTURE_BYTES == form_pictures.UPLOAD_MAX
    assert set(_M._PICTURE_MAGIC) == set(form_pictures._MAGIC.values())


# ── WF-6b (task 5906): the form in the chat ──────────────────────────────────

_STUDIO_ON = {"mode": "native", "forms": True, "form_studio": True}


@pytest.fixture()
def drawn(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Each card that the tool draws, as the JSON that it sent."""
    write_artifact = importlib.import_module("acb_skills.write_artifact")

    seen: list[dict] = []

    async def emit(ui: str) -> dict:
        seen.append(json.loads(ui))
        return {"ok": True}

    monkeypatch.setattr(write_artifact, "emit_generative_ui", emit)
    return seen


def _mode_gateway(monkeypatch: Any, mode: Any) -> list[dict]:
    base = _with_form()
    return _gateway(monkeypatch, lambda call: mode if call["path"] == "/crm/mode" else base(call))


async def test_a_new_form_draws_one_card_with_the_id_only(monkeypatch, page_calls, drawn) -> None:
    """Done-when of WF-6b. The data of the card is the form id and nothing else, so no token
    and no answer of a visitor. Mutation: put the whole form into the data -> red."""
    approve(monkeypatch)
    _mode_gateway(monkeypatch, (200, _STUDIO_ON))
    with _chat():
        await _DRAFT_WRITES["crm_update_form"]()
        assert drawn == [], "a change draws no card"
        await _DRAFT_WRITES["crm_create_form"]()
    assert drawn == [{"type": "template",
                      "props": {"name": "formPreview", "data": {"form_id": FORM_ID}}}]
    assert page_calls == [("crm.open_form", {"form_id": FORM_ID})], "the tab still follows"


@pytest.mark.parametrize("mode", [
    (200, {"mode": "native", "forms": True}),
    (200, {"mode": "native", "forms": True, "form_studio": False}),
    (200, {"mode": "native", "forms": True, "form_studio": "true"}),
])
async def test_with_the_flag_off_no_card_and_the_same_answer(monkeypatch, page_calls, drawn, mode) -> None:
    """Mutation: draw the card when `form_studio` is missing, -> red."""
    approve(monkeypatch)
    _mode_gateway(monkeypatch, (200, _STUDIO_ON))
    with _chat():
        on = await _DRAFT_WRITES["crm_create_form"]()
    drawn.clear()
    _mode_gateway(monkeypatch, mode)
    with _chat():
        off = await _DRAFT_WRITES["crm_create_form"]()
    assert drawn == [] and off == on, "the answer is the same bytes"


async def test_a_card_that_fails_never_fails_the_write(monkeypatch, page_calls) -> None:
    write_artifact = importlib.import_module("acb_skills.write_artifact")

    async def boom(ui: str) -> dict:
        raise RuntimeError("no stream")

    monkeypatch.setattr(write_artifact, "emit_generative_ui", boom)
    approve(monkeypatch)
    calls = _mode_gateway(monkeypatch, (200, _STUDIO_ON))
    with _chat():
        out = await _DRAFT_WRITES["crm_create_form"]()
    assert FORM_ID in out and len(writes(calls)) == 1


def test_the_card_has_a_template_and_a_shape() -> None:
    write_artifact = importlib.import_module("acb_skills.write_artifact")

    assert write_artifact.GENUI_TEMPLATE_SHAPES["formPreview"] == "{ form_id }"
    ts = (REPO / "workbench/control_plane/src/components/genUITemplates.tsx").read_text(encoding="utf-8")
    assert 'name: "formPreview"' in ts and 'data: "{ form_id }"' in ts
