"""WS-STU J7-CHAT (task 5031): ``studio_code_writers``, with no database.

Spec: ``project-docs/specs/ai_studio_rows/J7.md``, section J7-CHAT. The fake gateway checks each
verb and path against the REAL routers. The twin on a real database is
``test_studio_code_writers_tool_r8.py``.

**The mutations (R7).** Each one is in ``studio_writer_tools.py``, and makes the named test red.

* ``_by_name``: take the first of two fits, or a part of a word. ``test_a_name_never_picks_a_person``.
* ``_by_name``: drop the check of a full answer. ``test_a_full_answer_is_never_unique``.
* ``_one``: take an address that the directory does not hold. ``test_an_unknown_entry_shows_no_card``.
* ``_act``: no ``_chat_is_held``. ``test_a_held_chat_gives_no_right``.
* ``_act``: send for each decision. ``test_only_approved_sends``.
* ``_still``: no second read of the setting, or of a person. ``test_a_change_behind_the_card_sends_nothing``.
* ``_write``: no ``if_match``. ``test_an_add_shows_one_card_and_sends_one_put``.
* ``_write``: try again after a 5xx. ``test_a_lost_answer_says_maybe``.
* ``_act``: no ``_unsafe``. ``test_a_hidden_character``.
* ``_rows``: drop ``_STILL`` or ``_GOES_ON``. ``test_the_cards``.
* ``_settled``: let an open org change its list. ``test_an_open_org``.
* ``tool_packs.FOLLOWS`` with ``studio-writers``. ``test_the_tool_is_the_one_tool_of_a_dark_pack``.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from acb_common.card_body import is_cut
from acb_common.name_match import bare_text
from acb_skills import ask_tools, egress
from acb_skills import skill_families as sf
from acb_skills import studio_tools as st
from acb_skills import studio_writer_tools as wt
from acb_skills import tool_packs as tp
from gateway.routes import rooms
from gateway.routes.studio import router as studio_router
from gateway.studio import code_right

from tests.unit.test_studio_skill_tools import Card, Mark

ADMIN = "admin@acme.test"
AT = "2027-01-01T10:00:00+00:00"
PAUSED_AT = "2026-12-31T08:30:00+00:00"
CODE = "/studio/settings/code"
#: ``ConfirmationCard.tsx`` draws a body as rows only when each line is ``key: value``.
FIELD = re.compile(r"^([^:«»]{1,48}):\s(.*)$")


def _person(name: str | None, email: str) -> dict[str, Any]:
    return {"subject": email, "displayName": name or email, "avatarUrl": None, "kind": "person"}


def _group(name: str, slug: str, count: int) -> dict[str, Any]:
    return {"subject": f"group:{slug}", "displayName": name, "memberCount": count, "kind": "group"}


class Gateway:
    """The four routes of the setting, and the directory."""

    def __init__(self) -> None:
        self.state: dict[str, Any] = {
            "writers": ["cat@acme.test"], "paused": False, "paused_at": None, "paused_by": None,
            "updated_by": ADMIN, "updated_at": AT}
        self.people = [_person("Ana Diaz", "ana@acme.test"), _person("Joana Silva", "joana@acme.test"),
                       _person("Ben Moss", "ben@acme.test"), _person("Cat Lee", "cat@acme.test")]
        self.groups = [_group("Design", "design", 7)]
        self.read: Any = None
        self.write: Any = None
        self.seen: list[tuple[str, str, Any, str | None]] = []

    @property
    def writes(self) -> list[tuple[str, str, Any, str | None]]:
        return [s for s in self.seen if s[0] != "GET"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        body = json.loads(request.content) if request.content else None
        routes = [*studio_router.routes, *rooms.router.routes]
        assert any(method in getattr(r, "methods", ()) and r.path_regex.match(path)
                   for r in routes), f"no route serves {method} {path}"
        self.seen.append((method, path, body, request.headers.get("If-Match")))
        if path == "/chat/directory":
            q = bare_text(parse_qs(request.url.query.decode())["q"][0])
            hit = [r for r in self.people if q in r["subject"] or q in bare_text(r["displayName"])]
            return httpx.Response(200, json={
                "people": hit[:100],
                "groups": [g for g in self.groups if q in g["subject"][6:] or q in bare_text(g["displayName"])][:50]})
        if method == "GET":
            return httpx.Response(*self.read[:1], json=self.read[1]) if self.read else httpx.Response(200, json=self.state)
        if isinstance(self.write, Exception):
            raise self.write
        if self.write is not None:
            return httpx.Response(self.write[0], json=self.write[1])
        if path.endswith("/pause"):
            self.state |= {"paused": True, "paused_at": PAUSED_AT, "paused_by": ADMIN}
        elif path.endswith("/resume"):
            self.state |= {"paused": False, "paused_at": None, "paused_by": None}
        else:
            self.state |= body
        return httpx.Response(200, json=self.state | {"changed": True})


@pytest.fixture
def mark() -> Mark:
    return Mark()


@pytest.fixture
def gw(monkeypatch, mark) -> Gateway:
    fake, real = Gateway(), httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(fake), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: ADMIN)
    monkeypatch.setattr(egress, "write_must_show_card", mark)
    monkeypatch.setattr(egress, "chat_is_held", mark.chat_is_held)
    return fake


@pytest.fixture
def card(monkeypatch) -> Card:
    fake = Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", fake)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    return fake


def _said(out: dict[str, Any]) -> str:
    return " ".join(e["message"] for e in out["errors"])


# ── The pack ───────────────────────────────────────────────────────────────


def test_the_tool_is_the_one_tool_of_a_dark_pack() -> None:
    owners = [s for s, fam in sf.SKILL_FAMILIES.items() if "studio_code_writers" in fam["tools"]]
    assert owners == ["studio-writers"] and sf.SKILL_FAMILIES["studio-writers"]["core"] is False
    assert [fn.__name__ for fn in wt.STUDIO_WRITER_TOOLS] == ["studio_code_writers"]
    assert "studio-writers" not in tp.FOLLOWS and "studio-writers" not in tp.CODE_FIRST_FOLLOWS
    assert "studio-writers" not in tp.with_followers(frozenset(tp.PACKS) - {"studio-writers"}, "org-1")
    assert tp.PACKS["studio-writers"].surface_slugs == ()
    assert tp.PACKS["studio-writers"].delegation_refusal
    order = list(tp.PACKS)
    at = order.index("studio-writers")
    assert order[at - 1:at + 2] == ["studio-people", "studio-writers", "studio-share"]


def test_the_tool_takes_no_org_and_no_member_of_its_own() -> None:
    assert list(inspect.signature(wt.studio_code_writers).parameters) == ["act", "who"]
    hints = wt.studio_code_writers.__tool_risk__
    assert hints["read_only"] is False and hints["open_world"] is False


def test_the_copies_equal_the_server() -> None:
    assert wt.MAX_WRITERS == code_right.MAX_WRITERS
    source = inspect.getsource(rooms._directory)
    assert [int(n) for n in re.findall(r"LIMIT (\d+)", source)] == [wt.DIRECTORY_PEOPLE, wt.DIRECTORY_GROUPS]


@pytest.mark.parametrize("words", [
    "who can write code?", "Who is allowed to write code in Studio", "let Ana write code",
    "allow the design team to write code", "stop Ben from writing code", "pause all code",
    "pause code", "resume code please", "turn off custom code", "restrict code to Ana and Ben",
    "give Ana the right to write code", "who writes code here?", "Can Ana write code?",
    "add Ben to the people who write code", "open code to everyone", "Stop all the code now",
    "let ana@acme.test and the design team write code in Studio", "add Ana to the code list",
])
def test_the_words_load_the_pack(words: str) -> None:
    assert tp.matched_layer("studio-writers", words), words


@pytest.mark.parametrize("words", [
    "write me some code", "make a custom screen", "can you write code for a claims form?",
    "let me see the code of the screen", "pause the workflow", "stop the code review meeting",
    "who can use my claims app?", "scan the QR code", "turn on the code screen of my app",
    "let us write code for this", "what is the discount code?", "let me write code for this",
    "let Mira write code that sorts my sales", "Let me check the plan before you write code",
    "allow my customers to write code in the form", "the code list of our HSN products",
    "can you write code?", "pause the code review", "Let Ana know. Then write code",
])
def test_other_words_do_not_load_the_pack(words: str) -> None:
    assert tp.matched_layer("studio-writers", words) is None, words


def test_a_run_of_spaces_costs_no_time() -> None:
    """The reference runs for each message, also while the pack is off. A filler that also matches
    a space took 13 seconds at 3,000 spaces. Mutation: ``_CODE_WHO`` as ``[^.?!]{1,80}?\\s+`` ->
    the process runs past its limit -> red."""
    code = ("from acb_skills import tool_packs as tp\n"
            "for w in ('let', 'can', 'stop', 'pause', 'add', 'who', 'open', 'turn', 'let Ana', 'the code list'):\n"
            "    for text in (w + ' ' * 30000 + 'x', (w + ' a') * 3000, w + ' ' + 'a.' * 15000):\n"
            "        tp.PACKS['studio-writers'].references[0].search(text)\n")
    subprocess.run([sys.executable, "-c", code], check=True, timeout=60)


# ── The arguments and the read ─────────────────────────────────────────────


@pytest.mark.parametrize(("args", "text"), [
    (("give", ["Ana"]), wt._BAD_ACT), (("add",), wt._NO_WHO), (("remove", []), wt._NO_WHO),
    (("add", ["Ana", " "]), wt._NO_WHO), (("add", ["Ana", 7]), wt._NO_WHO), (("add", {"a": 1}), wt._NO_WHO),
    (("add", ["Ana"] * 11), wt._NO_WHO), (("add", ["a" * 321]), wt._NO_WHO),
    (("pause", ["Ana"]), wt._WHO_NOT_USED), (("open", ["Ana"]), wt._WHO_NOT_USED),
    (("add", ["Everyone"]), wt._EVERYONE), (("add", ["Ana", "org"]), wt._EVERYONE),
])
async def test_a_bad_call_sends_nothing(gw, card, args: tuple[Any, ...], text: str) -> None:
    out = await wt.studio_code_writers(*args)
    assert out["ok"] is False and _said(out) == text and gw.seen == [] and card.shown == []


@pytest.mark.parametrize("act", wt.WRITER_ACTS)
@pytest.mark.parametrize(("status", "detail", "text"), [
    (403, {"code": "forbidden", "message": "Only a holder of the right changes it."}, "Only a holder of the right"),
    (404, "Not Found", wt._NO_SETTING), (503, {"code": "setting_unreadable", "message": "x"}, wt._UNREAD),
])
async def test_a_refused_read_shows_no_card(gw, card, act: str, status: int, detail: Any, text: str) -> None:
    gw.read = (status, {"detail": detail})
    out = await wt.studio_code_writers(act, ["Ana"] if act in ("add", "remove") else None)
    assert out["ok"] is False and text in _said(out) and card.shown == [] and len(gw.seen) == 1


@pytest.mark.parametrize("over", [
    {"writers": None}, {"writers": [1]}, {"paused": "no"}, {"restricted": None}, {"updated_at": 5}])
async def test_a_wrong_shape_shows_no_card(gw, card, over: dict[str, Any]) -> None:
    gw.state |= over
    out = await wt.studio_code_writers("pause")
    assert _said(out) == wt._SHAPE and card.shown == [] and gw.writes == []


async def test_the_list_reads_and_shows_no_card(gw, card) -> None:
    gw.state |= {"restricted": True, "paused": True, "paused_at": PAUSED_AT, "paused_by": "x\u202ey@acme.test"}
    out = await wt.studio_code_writers()
    assert out["ok"] is True and card.shown == [] and gw.seen == [("GET", CODE, None, None)]
    assert out["everyone"] is False and out["paused"] is True and out["paused_at"] == "2026-12-31 08:30 UTC"
    assert "cat@acme.test" in out["setting"] and "\u202e" not in out["setting"]
    assert "cat@acme.test" not in out["says"] and "Code is paused now" in out["says"]


# ── Who is who ─────────────────────────────────────────────────────────────


async def test_a_name_never_picks_a_person(gw, card) -> None:
    gw.people = [_person("Joana Silva", "joana@acme.test")]
    out = await wt.studio_code_writers("add", ["Ana"])
    assert _said(out) == f"Entry 1: {wt._NONE_NAME}" and "joana" not in json.dumps(out)
    # A person who is named "Ana" alone never wins over "Ana Silva".
    gw.people = [_person("Ana", "ana@acme.test"), _person("Ana Silva", "silva@acme.test")]
    gw.groups = [_group("Team Ana", "ana", 2)]
    out = await wt.studio_code_writers("add", ["Ana"])
    assert _said(out) == f"Entry 1: {wt._MANY}" and out["choices"].count('"address"') == 3
    assert card.shown == [] and gw.writes == []
    assert (await wt.studio_code_writers("add", ["silva ana"]))["ok"] is True
    assert gw.writes[0][2]["writers"] == ["cat@acme.test", "silva@acme.test"]


async def test_a_full_answer_is_never_unique(gw, card) -> None:
    gw.people = [_person(f"Ana{n} X", f"ana{n}@acme.test") for n in range(99)] + [_person("Ana Diaz", "ana@acme.test")]
    out = await wt.studio_code_writers("add", ["Ana Diaz"])
    assert out["ok"] is True  # "Diaz" goes to the directory, and one person fits
    gw.people = [_person(f"Diaz{n}", f"d{n}@acme.test") for n in range(99)] + [_person("Ana Diaz", "ana2@acme.test")]
    out = await wt.studio_code_writers("add", ["Ana Diaz"])
    assert _said(out) == f"Entry 1: {wt._TOO_MANY}" and len(gw.writes) == 1


@pytest.mark.parametrize(("entry", "text"), [
    ("zed@evil.test", wt._NONE_ADDRESS), ("group:nobody", wt._NONE_GROUP), ("Zed", wt._NONE_NAME), ("!!", wt._NONE_NAME), ("\u0345", wt._NONE_NAME),
    ("ana@acme", wt._NONE_ADDRESS), ("group:desig", wt._NONE_GROUP), ("a_a@acme.test", wt._NONE_ADDRESS),
])
async def test_an_unknown_entry_shows_no_card(gw, card, entry: str, text: str) -> None:
    out = await wt.studio_code_writers("add", ["Ana", entry])
    assert _said(out) == f"Entry 2: {text}" and card.shown == [] and gw.writes == []


async def test_a_hidden_character(gw, card) -> None:
    gw.people = [_person("Ana\u202e Diaz", "ana@acme.test")]
    out = await wt.studio_code_writers("add", ["ana@acme.test"])
    assert _said(out) == wt._HIDDEN.format(n=1) and card.shown == []
    # A name must not block the end of a right.
    gw.state["writers"] = ["ana@acme.test"]
    assert (await wt.studio_code_writers("remove", ["ana@acme.test"]))["ok"] is True
    assert f"Person 1: {wt._UNSAFE}, «ana@acme.test»." in card.shown[0]["context"]


# ── The card and the write ─────────────────────────────────────────────────


async def test_the_refusal_names_the_place_of_the_entry(gw, card) -> None:
    """Mutation: count after the drop of the listed names -> "entry 2" -> red."""
    gw.people[0] = _person("Ana\u202e Diaz", "ana@acme.test")
    out = await wt.studio_code_writers("add", ["Cat", "Ben", "ana@acme.test"])
    assert _said(out) == wt._HIDDEN.format(n=3) and card.shown == []


async def test_a_full_page_never_claims_that_a_group_is_gone(gw, card) -> None:
    gw.groups = [_group(f"A design{n}", f"design{n}", 1) for n in range(50)] + [_group("Z", "design", 4)]
    assert _said(await wt.studio_code_writers("add", ["group:design"])) == f"Entry 1: {wt._CROWDED}"
    gw.state["writers"] = ["group:design"]
    assert (await wt.studio_code_writers("remove", ["group:design"]))["ok"] is True
    assert f"Group 1: {wt._UNREAD_NAME}, «group:design»." in card.shown[0]["context"]


async def test_a_mail_read_while_the_card_waits(gw, card, mark) -> None:
    card.between = lambda: setattr(mark, "held", True)
    out = await wt.studio_code_writers("add", ["Ana"])
    assert "gets the right" in _said(out) and gw.writes == [] and len(card.shown) == 1


async def test_a_title_says_that_it_is_a_group(gw, card) -> None:
    await wt.studio_code_writers("add", ["Design"])
    assert card.shown[0]["title"] == "Let the group «Design» write code?"


async def test_an_add_shows_one_card_and_sends_one_put(gw, card) -> None:
    out = await wt.studio_code_writers("add", ["Ana", "GROUP:Design", "ana@acme.test"])
    assert out["ok"] is True and out["decision"] == "approved" and out["names_on_the_list"] == 3
    assert gw.writes == [("PUT", CODE, {"writers": ["cat@acme.test", "ana@acme.test", "group:design"]}, AT)]
    [shown] = card.shown
    assert shown["responder"] == ADMIN and shown["non_interactive_default"] == "deny"
    assert "Person 1: «Ana Diaz», «ana@acme.test»." in shown["context"]
    assert "Group 1: «Design», «group:design», 7 members." in shown["context"]


@pytest.mark.parametrize(("answer", "channel", "decision"), [
    (False, True, "stopped"), (ask_tools.REVISED, True, "revised"), (False, False, "no_card")])
@pytest.mark.parametrize("act", ["add", "remove", "pause"])
async def test_only_approved_sends(gw, card, monkeypatch, act: str, answer: Any, channel: bool, decision: str) -> None:
    card.answer = answer
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: channel)
    out = await wt.studio_code_writers(act, {"add": ["Ana"], "remove": ["Cat"]}.get(act))
    assert out["ok"] is False and out["decision"] == decision and gw.writes == []
    assert "STUDIO CODE WRITERS CARD" in out["card"]


@pytest.mark.parametrize("change", [
    lambda g: g.state.update(writers=["cat@acme.test", "eve@acme.test"]),
    lambda g: g.state.update(paused=True, paused_at=PAUSED_AT, paused_by=ADMIN),
    lambda g: g.people.__setitem__(0, _person("Ana Dias", "ana@acme.test")),
    lambda g: g.people.pop(0),
    lambda g: g.groups.__setitem__(0, _group("Design", "design", 8)),
], ids=["the list", "a pause", "a name", "a person leaves", "a group grows"])
async def test_a_change_behind_the_card_sends_nothing(gw, card, change: Any) -> None:
    card.between = lambda: change(gw)
    out = await wt.studio_code_writers("add", ["Ana", "design"])
    assert _said(out) == wt._MOVED and gw.writes == [] and len(card.shown) == 1


async def test_the_title_never_cuts_a_name(gw, card) -> None:
    gw.people = [_person("Ana " + "n" * 90, "ana@acme.test")]
    assert (await wt.studio_code_writers("add", ["Ana"]))["ok"] is True
    assert card.shown[0]["title"] == "Let this person write code?" and "n" * 90 in card.shown[0]["context"]


async def test_an_accent_and_a_format_character_do_not_hide_a_name(gw, card) -> None:
    gw.people = [_person("Ana Díaz", "ana@acme.test"), _person("अनीता राव", "anita@acme.test")]
    assert (await wt.studio_code_writers("add", ["diaz", "अनीता"]))["ok"] is True
    assert gw.writes[0][2]["writers"][1:] == ["ana@acme.test", "anita@acme.test"]


async def test_a_full_page_of_a_short_word_never_says_nobody(gw, card) -> None:
    """Mutation: drop ``cut`` -> "nobody and no group has this name" -> red."""
    gw.people = [_person(f"De{n}", f"d{n}@acme.test") for n in range(100)] + [_person("De Søva", "s@acme.test")]
    out = await wt.studio_code_writers("add", ["de sova"])
    assert _said(out) == f"Entry 1: {wt._TOO_MANY}" and card.shown == [] and gw.writes == []


@pytest.mark.parametrize(("one", "two", "words"), [
    ("Kim O'Brien", "Pat O\u2019Brien", "O'Brien"), ("Kim O'Brien", "Pat O\u2019Brien", "o\u2019brien"),
    ("Jan Strauss", "Jan Strauß", "strauss"), ("Jan Strauss", "Jan Strauß", "Strauß"),
    ("Jo Garcia-Lopez", "Jo García López", "jo garcia-lopez"), ("Ana Diaz", "Ana Di\u200baz", "diaz"),
    ("Νίκος Λ", "ΝΙΚΟΣ Δ", "Νίκος"), ("Ana Diaz", "Ana Díaz", "Diaz, Ana")])
async def test_each_near_twin_gives_choices(gw, card, one: str, two: str, words: str) -> None:
    """Mutation: send ``entry.split()`` -> one card for "O'Brien" -> red."""
    gw.people = [_person(one, "p1@acme.test"), _person(two, "p2@acme.test")]
    out = await wt.studio_code_writers("add", [words])
    assert _said(out) == f"Entry 1: {wt._MANY}" and card.shown == [] and gw.writes == []


@pytest.mark.parametrize("twin", ["Ana Díaz", "Ána Díaz", "Ana Di\u0301az"])
@pytest.mark.parametrize("words", ["ana diaz", "diaz", "DÍAZ"])
async def test_a_twin_with_an_accent_gives_choices(gw, card, twin: str, words: str) -> None:
    gw.people = [_person(twin, "ana1@acme.test"), _person("Ana Diaz", "ana2@acme.test")]
    out = await wt.studio_code_writers("add", [words])
    assert _said(out) == f"Entry 1: {wt._MANY}" and card.shown == [] and gw.writes == []
    assert "ana1@acme.test" in out["choices"] and "ana2@acme.test" in out["choices"]


async def test_a_412_is_not_tried_again(gw, card) -> None:
    gw.write = (412, {"detail": {"code": "precondition_failed", "message": "x"}})
    out = await wt.studio_code_writers("add", ["Ana"])
    assert _said(out) == wt._MOVED and len(gw.writes) == 1 and out["status"] == 412


@pytest.mark.parametrize("broken", [
    (500, {}), httpx.ReadTimeout("slow"), (200, {"nothing": 1}),
    (200, {"writers": [], "paused": False, "paused_at": None, "paused_by": None, "updated_by": None, "updated_at": None})])
async def test_a_lost_answer_says_maybe(gw, card, broken: Any) -> None:
    gw.write = broken
    out = await wt.studio_code_writers("add", ["Ana"])
    assert out["ok"] is False and _said(out) == wt._MAYBE and len(gw.writes) == 1


@pytest.mark.parametrize("fault", [False, True])
async def test_a_held_chat_gives_no_right(gw, card, mark, fault: bool) -> None:
    mark.held, mark.fault = True, fault
    assert (await wt.studio_code_writers("add", ["Ana"]))["ok"] is False
    gw.state["restricted"] = False
    assert (await wt.studio_code_writers("restrict"))["ok"] is False
    gw.state |= {"restricted": True, "paused": True, "paused_at": PAUSED_AT}
    for act in ("open", "resume"):
        assert "gets the right" in _said(await wt.studio_code_writers(act))
    assert card.shown == [] and gw.writes == []
    # An act that only takes away still works, with its card.
    gw.state |= {"paused": False, "paused_at": None}
    assert (await wt.studio_code_writers("remove", ["Cat"]))["ok"] is True
    assert (await wt.studio_code_writers("pause"))["ok"] is True and len(card.shown) == 2


async def test_nothing_to_do_shows_no_card(gw, card) -> None:
    for act, who in (("add", ["Cat"]), ("resume", None)):
        out = await wt.studio_code_writers(act, who)
        assert out["ok"] is True and out["changed"] is False
    gw.state |= {"paused": True, "paused_at": PAUSED_AT}
    assert (await wt.studio_code_writers("pause"))["changed"] is False
    assert _said(await wt.studio_code_writers("remove", ["Ana"])) == f"Entry 1: {wt._NONE_LISTED}"
    assert _said(await wt.studio_code_writers("remove", ["ana@acme.test"])) == f"Entry 1: {wt._NONE_LISTED}"
    assert card.shown == [] and gw.writes == []


async def test_an_open_org(gw, card) -> None:
    # An org that cannot open code.
    for act in ("open", "restrict"):
        assert _said(await wt.studio_code_writers(act)) == wt._NO_OPEN
    gw.state["restricted"] = False
    out = await wt.studio_code_writers("add", ["Ana"])
    assert out["changed"] is False and out["note"] == wt._OPEN_ALREADY
    assert _said(await wt.studio_code_writers("remove", ["Cat"])) == wt._OPEN_REMOVE
    assert gw.writes == [] and card.shown == []
    assert (await wt.studio_code_writers("restrict", ["Ana", "Cat"]))["ok"] is True
    assert gw.writes[-1][2] == {"writers": ["cat@acme.test", "ana@acme.test"], "restricted": True}
    assert _said(await wt.studio_code_writers("restrict")) == wt._RESTRICTED_ALREADY
    # Each PUT of such an org sends the key, so no save opens it by a rule of the store.
    assert (await wt.studio_code_writers("remove", ["Cat", "Ana"]))["ok"] is True
    assert gw.writes[-1][2] == {"writers": [], "restricted": True}
    assert (await wt.studio_code_writers("open"))["ok"] is True
    assert gw.writes[-1][2] == {"writers": [], "restricted": False}


async def test_a_person_who_left_goes_off_the_list(gw, card) -> None:
    gw.state["writers"] = ["old@acme.test", "group:gone"]
    assert (await wt.studio_code_writers("remove", ["OLD@acme.test", "group:gone"]))["ok"] is True
    assert "Person 1: «old@acme.test». No active member has this address." in card.shown[0]["context"]
    assert "Group 1: no group has this slug now, «group:gone»." in card.shown[0]["context"]
    assert "List after: 0 names. Nobody can write code then." in card.shown[0]["context"]


async def test_a_full_list(gw, card) -> None:
    gw.state["writers"] = [f"w{n}@acme.test" for n in range(200)]
    assert _said(await wt.studio_code_writers("add", ["Ana"])) == wt._FULL and card.shown == []


@pytest.mark.parametrize("size", [60, 400])
async def test_a_long_card_is_whole_or_refused(gw, card, size: int) -> None:
    """10 long names and a long kept list. Mutation: give the kept row the key ``notes`` -> red."""
    gw.state |= {"restricted": False, "writers": [f"{'k' * size}{n}@acme.test" for n in range(30)]}
    gw.people = [_person(f"P{n} {'n' * size}", f"p{n}@acme.test") for n in range(10)]
    out = await wt.studio_code_writers("restrict", [f"p{n}@acme.test" for n in range(10)])
    if size == 60:
        assert out["ok"] is True and not is_cut(card.shown[0]["context"])
        assert " and 10 more." in card.shown[0]["context"] and "P9 " in card.shown[0]["context"]
    else:
        assert _said(out) == wt._WONT_FIT and card.shown == [] and gw.writes == []


CARDS = Path(__file__).resolve().parents[1] / "fixtures" / "studio_code_cards.json"


async def test_the_cards(gw, card) -> None:
    """The text of each card. ``cardFields.test.ts`` reads the same file. Write it again with
    ``UPDATE_CARDS=1``."""
    out: dict[str, dict[str, str]] = {}

    async def show(key: str, act: str, who: list[str] | None = None, **state: Any) -> None:
        gw.state.pop("restricted", None)
        gw.state |= {"writers": ["cat@acme.test", "group:design"], "paused": False, "paused_at": None,
                     "paused_by": None, **state}
        before = len(card.shown)
        assert (await wt.studio_code_writers(act, who))["ok"] is True, key
        [shown] = card.shown[before:]
        out[key] = {k: str(shown[k]) for k in ("title", "detail", "context")}

    paused = {"paused": True, "paused_at": PAUSED_AT, "paused_by": ADMIN}
    await show("add", "add", ["Ana", "Ben", "design"], writers=[], **paused)
    await show("remove", "remove", ["Cat"])
    await show("restrict", "restrict", ["Ana"], restricted=False)
    await show("nobody", "restrict", restricted=False, writers=[])
    await show("open", "open", restricted=True)
    await show("pause", "pause")
    await show("resume", "resume", **paused)
    for key, one in out.items():
        for line in one["context"].split("\n")[1:]:
            assert FIELD.match(line), (key, line)
    assert "keeps the right" in out["remove"]["context"]
    assert "Server tools and the code steps of workflows still run" in out["pause"]["context"]
    assert "counts only after an admin resumes code" in out["add"]["context"]
    assert "Nobody can write code then" in out["nobody"]["context"]
    if os.environ.get("UPDATE_CARDS"):
        CARDS.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert out == json.loads(CARDS.read_text(encoding="utf-8"))
