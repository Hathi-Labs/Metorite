"""WS-STU SHARE-3a-3b (task 6701): ``studio_app_people``, with no database.

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-3.md``. The fake gateway checks each verb and
path against the REAL router. The twin on a real database is ``test_studio_people_tool_r8.py``, and
it holds the 16 cases of the audit. This file holds the answers that a real route does not give on
demand: a broken shape, a lost answer, a half unshare and a page loop.

**The mutations (R7).** Each one is in ``studio_tools.py``, and makes the named test red.

* ``_ppl_read``: take each shape. ``test_a_shape_that_the_tool_does_not_know_shows_no_card``.
* ``_ppl_share``: try again after a 5xx. ``test_a_lost_answer_says_maybe_and_sends_nothing_more``.
* ``_ppl_take_back``: go on after a problem. ``test_a_half_unshare_says_how_many_came_back``.
* ``_ppl_pages``: no end of the loop. ``test_the_page_loop_ends``.
* ``_card`` with a long key for a person. ``test_people_that_do_not_fit_get_no_card``.
* ``_ppl_rights``: say "only you" for ``core``. ``test_a_card_speaks_of_its_own_person_only``.
* ``_ppl_share_rows``: drop ``_PPL_DATA_MOVE``. ``test_the_card_names_the_publish_that_moves_the_copy_in_front``.
* ``tool_packs.FOLLOWS`` with ``studio-people``. ``test_the_tool_is_the_one_tool_of_a_dark_pack``.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from acb_common.studio_access import EDITOR
from acb_skills import ask_tools, egress
from acb_skills import skill_families as sf
from acb_skills import studio_tools as st
from acb_skills import tool_packs as tp
from gateway.package_host import audience, share_check
from gateway.routes.studio import router as studio_router

from tests.unit.test_studio_skill_tools import Card, Mark

OWEN = "owen@acme.test"
PID = str(uuid.uuid4())
BASE = f"/studio/packages/{PID}/"
#: ``ConfirmationCard.tsx`` draws a body as rows only when each line is ``key: value``.
FIELD = re.compile(r"^([^:«»]{1,48}):\s(.*)$")


def _person(name: str, act: str = "share", **over: Any) -> dict[str, Any]:
    out = {"email": f"{name.lower()}@acme.test", "name": name, "has_studio": True, "guest": False,
           "roles": [], "can_save": False, "can_delete": False}
    if act == "share":
        out |= {"shared": False, "opens": None,
                "gets": {"through": "share", "team": None, "version": 3}}
    else:
        out |= {"user_id": str(uuid.uuid5(uuid.NAMESPACE_DNS, name)), "active": True, "named_role": False,
                "keeps": None,
                "roles_lost": [], "roles_back": []}
    return out | over


class Gateway:
    """The check, the share, the unshare and the audience."""

    def __init__(self) -> None:
        self.people = [_person("Ana"), _person("Ben")]
        self.act = "share"
        self.over: dict[str, Any] = {}
        self.write: Any = None
        self.deletes: list[Any] = []
        self.pages: Any = None
        self.checks = 0
        self.seen: list[tuple[str, str, Any]] = []

    def card(self, act: str, count: int) -> dict[str, Any]:
        asked = [{"position": n, "result": "one", "people": [p], "people_more": 0, "message": None}
                 for n, p in enumerate(self.people[:count], start=1)]
        return {"package_id": PID, "act": act, "app_name": "Site visits", "version": 3,
                "installed_version": 3, "kept": True, "ends_at": None, "paused": False,
                "people": self.people[:count], "share_hash": "a" * 64, "asked": asked, **self.over}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        method, path = request.method, request.url.path
        self.seen.append((method, path.removeprefix(BASE), body))
        assert any(method in getattr(r, "methods", ()) and r.path_regex.match(path)
                   for r in studio_router.routes), f"no route serves {method} {path}"
        if path.endswith("/share/check"):
            self.checks += 1
            return httpx.Response(200, json=self.card(body["act"], len(body["people"])))
        if method == "GET":
            return httpx.Response(200, json=self.pages(request) if self.pages else {
                "installs": [], "people": [], "next_after": None})
        answer = self.deletes.pop(0) if method == "DELETE" and self.deletes else self.write
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return httpx.Response(*answer[:1], json=answer[1])
        return httpx.Response(200, json={"removed": True} if method == "DELETE"
                              else {"people": body["people"]})


@pytest.fixture
def gw(monkeypatch) -> Gateway:
    fake, real, mark = Gateway(), httpx.AsyncClient, Mark()
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(fake), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: OWEN)
    monkeypatch.setattr(egress, "write_must_show_card", mark)
    monkeypatch.setattr(egress, "chat_is_held", mark.chat_is_held)
    return fake


@pytest.fixture
def card(monkeypatch) -> Card:
    fake = Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", fake)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    return fake


# ── The pack ───────────────────────────────────────────────────────────────


def test_the_tool_is_the_one_tool_of_a_dark_pack() -> None:
    owners = [s for s, fam in sf.SKILL_FAMILIES.items() if "studio_app_people" in fam["tools"]]
    assert owners == ["studio-people"] and sf.SKILL_FAMILIES["studio-people"]["core"] is False
    assert [fn.__name__ for fn in st.STUDIO_PEOPLE_TOOLS] == ["studio_app_people"]
    assert "studio-people" not in tp.FOLLOWS and "studio-people" not in tp.CODE_FIRST_FOLLOWS
    every = frozenset(tp.PACKS) - {"studio-people"}
    assert "studio-people" not in tp.with_followers(every, "org-1")
    assert tp.PACKS["studio-people"].surface_slugs == ()
    order = list(tp.PACKS)
    at = order.index("studio-people")
    assert order[at - 1:at + 2] == ["studio-history", "studio-people", "studio-writers"]


def test_the_tool_takes_no_org_and_no_member_of_its_own() -> None:
    assert list(inspect.signature(st.studio_app_people).parameters) == ["package_id", "act", "people"]
    hints = st.studio_app_people.__tool_risk__
    assert hints["read_only"] is False and hints["open_world"] is False


def test_the_copies_equal_the_server() -> None:
    assert st.PEOPLE_ACTS[1:] == share_check.ACTS
    assert st.MAX_PEOPLE_ASKED == share_check.MAX_ASKED
    assert set(st._PPL_WAYS) == {"org", "group", audience.SHARED, audience.OTHER}
    assert set(st._PPL_WHY) == {
        audience.APP_PAUSED, audience.INSTALL_PAUSED, audience.ENDED, audience.TEAM_GONE,
        audience.IN_FRONT, audience.NOT_PUBLISHED, audience.NOT_LIVE, audience.NO_STUDIO}


@pytest.mark.parametrize("words", [
    "who can use my claims app?", "who has access to the leave app", "share my claims app with Ana",
    "unshare the leave app with Ben", "stop sharing my app with Ben", "take my claims app back from Ben",
    "give Ana access to my claims app", "remove Ben's access to the leave app",
    "who did I share the claims app with", "end the share of my claims app",
])
def test_the_words_load_the_pack(words: str) -> None:
    assert tp.matched_layer("studio-people", words), words


@pytest.mark.parametrize("words", [
    "share my chat with Ana", "share my skill with the org", "who can see my calendar?",
    "share the custom app with Ben", "give Ana access to the CRM", "share the view of the board",
    "who can use the Tasks app?", "share the app store link", "take the task back from Ben",
])
def test_other_words_do_not_load_the_pack(words: str) -> None:
    assert tp.matched_layer("studio-people", words) is None, words


# ── The arguments ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(("args", "text"), [
    ((PID, "keep", ["Ana"]), st._PPL_BAD_ACT), (("x", "list"), st._NO_PACKAGE_ID),
    ((PID, "share"), st._PPL_NO_PEOPLE), ((PID, "unshare", []), st._PPL_NO_PEOPLE),
    ((PID, "share", ["Ana", " "]), st._PPL_NO_PEOPLE), ((PID, "share", ["Ana", 7]), st._PPL_NO_PEOPLE),
    ((PID, "share", ["Ana"] * 11), st._PPL_NO_PEOPLE), ((PID, "share", {"a": 1}), st._PPL_NO_PEOPLE),
])
async def test_a_bad_call_sends_nothing(gw, card, args: tuple[Any, ...], text: str) -> None:
    out = await st.studio_app_people(*args)
    assert out["errors"][0]["message"] == text and gw.seen == [] and card.shown == []


# ── The card ───────────────────────────────────────────────────────────────


TEAM = {"through": "group", "team": "Sales", "version": 2}


async def test_each_line_of_a_card_is_a_row(gw, card) -> None:
    """Mutation: a line with no key -> the client draws the whole card as one text -> red."""
    gw.people = [_person("Ana", roles=["clerk", EDITOR], can_save=True, can_delete=True),
                 _person("Ben", opens=TEAM, gets=TEAM, guest=True, has_studio=False),
                 _person("Cat", shared=True, opens={**TEAM, "through": "share", "version": 3}),
                 _person("Dee", opens={"through": "other", "team": None, "version": None})]
    await st.studio_app_people(PID, "share", ["a", "b", "c", "d"])
    lines = card.shown[0]["context"].splitlines()
    assert all(FIELD.match(x) for x in lines[1:]), lines
    people = [x for x in lines if x.startswith("Person ")]
    assert people == [
        "Person 1: «Ana», «ana@acme.test». Does not have the app now. Gets the roles «clerk» and app "
        "editor, and may add, edit and delete some records.",
        "Person 2: «Ben», «ben@acme.test». Has no AI Studio, so cannot open the app now. The rest "
        "counts only with AI Studio. Is a guest. Has the app now through the team «Sales», at version 2. "
        "This share changes nothing now, because that way stays in front. Gets no role, and cannot add, "
        "edit or delete records.",
        "Person 3: «Cat», «cat@acme.test». Has the app now by your share. Has a share from you already, "
        "so nothing changes. Gets no role, and cannot add, edit or delete records.",
        "Person 4: «Dee», «dee@acme.test». Has the app now in another way, which you did not give. After "
        "the share, gets it by your share. Gets no role, and cannot add, edit or delete records."]


async def test_a_card_of_an_app_that_no_role_changes_says_so(gw, card) -> None:
    """SHARE-3a-2b. Mutation: ``_ppl_rights`` without ``core`` -> the card speaks of the role -> red."""
    gw.people = [_person("Ana", roles=[EDITOR], core=True), _person("Ben", core=False)]
    await st.studio_app_people(PID, "share", ["a", "b"])
    ana, ben = (x for x in card.shown[0]["context"].splitlines() if x.startswith("Person "))
    assert ("Gets the role app editor, but cannot add, edit or delete records in this app, because it reads "
            "CRM records, tasks or the records of another app.") in ana
    assert "in this app, because" not in ben


async def test_a_card_speaks_of_its_own_person_only(gw, card) -> None:
    """SHARE-3a-2e. ``core`` is a fact about one person: with an older version of another app, Ana is
    closed and Ben can write. Mutation: "only you can change records" for Ana -> false of Ben -> red."""
    gw.people = [_person("Ana", roles=[EDITOR], core=True), _person("Cat", core=True),
                 _person("Ben", roles=[EDITOR], core=False, can_save=True)]
    await st.studio_app_people(PID, "share", ["a", "c", "b"])
    gw.people = [_person("Ana", "unshare", core=True, keeps=TEAM)]
    await st.studio_app_people(PID, "unshare", ["a"])
    ana, cat, ben = (x for x in card.shown[0]["context"].splitlines() if x.startswith("Person "))
    kept = card.shown[1]["context"]
    assert "Gets the role app editor, and may add or edit some records, but cannot delete any." in ben
    for said in (ana, cat, kept):
        assert not re.search(r"only you|nobody", said, re.IGNORECASE), said
    why = "cannot add, edit or delete records in this app, because it reads CRM records, tasks or the records of another app."
    assert f"but {why}" in ana and f"Gets no role, and {why}" in cat
    assert f"Has no role then, and {why}" in kept


def _later(shown: dict[str, Any]) -> str:
    return next(x for x in shown["context"].splitlines() if x.startswith("Later versions:"))


@pytest.mark.parametrize(("through", "moves"), [("group", True), ("org", True), ("other", False), ("share", False)])
async def test_the_card_names_the_publish_that_moves_the_copy_in_front(gw, card, through: str, moves: bool) -> None:
    """SHARE-3a-2e. A publish that moves the data moves the install of a team and of the company, and
    no other copy. Mutation: drop :data:`st._PPL_DATA_MOVE` -> the card says "stays" alone -> red."""
    way = {"through": through, "team": "Sales" if through == "group" else None, "version": 2}
    gw.people = [_person("Ana", opens=way, gets=way)]
    await st.studio_app_people(PID, "share", ["Ana"])
    later = _later(card.shown[0])
    assert ("stays on the version of that copy." in later) is (through != "share")
    assert ("But a publish that also moves the data of the app gives the copy of a team or of the company the "
            "new version at once. A restore of a backup from an older version does this too." in later) is moves


def test_the_window_and_the_chat_say_the_same() -> None:
    """SHARE-3a-2e. The two cards take one meaning. A change of the words goes in both files."""
    src = Path(__file__).resolve().parents[2] / "workbench/control_plane/src/lib/studio"
    window = (src / "appShareModel.ts").read_text(encoding="utf-8")
    place = (src / "appPlaceModel.ts").read_text(encoding="utf-8")
    line = next((x for x in window.splitlines() if x.startswith("export const CORE_PERSON_LINE")), "")
    why = "records in this app, because it reads CRM records, tasks or the records of another app"
    assert why in line and why in st._ppl_rights({"core": True, "roles": []})
    lead, back = "But a publish that also moves the data of the app gives ", "A restore of a backup from an older version does this too."
    for text in (place, st._PPL_DATA_MOVE):
        assert lead in text and "the new version at once." in text and back in text


async def test_people_that_do_not_fit_get_no_card(gw, card) -> None:
    gw.people = [_person("N" * 80, email=f"{'e' * 240}{n}@acme.test",
                         roles=[f"role_{r}" for r in range(8)]) for n in range(10)]
    out = await st.studio_app_people(PID, "share", [str(n) for n in range(10)])
    assert out["errors"][0]["message"] == st._PPL_WONT_FIT and card.shown == []
    assert [m for m, *_ in gw.seen] == ["POST"]


async def test_ten_plain_people_fit(gw, card) -> None:
    gw.people = [_person(f"Person{n}") for n in range(10)]
    out = await st.studio_app_people(PID, "share", [str(n) for n in range(10)])
    assert out["ok"] is True and out["shared"] == 10, out


@pytest.mark.parametrize("over", [
    {"share_hash": "x"}, {"act": "unshare"}, {"package_id": str(uuid.uuid4())}, {"paused": None},
    {"people": []}, {"asked": []}, {"version": True}, {"app_name": None},
    {"people": [_person("Eve"), _person("Ben")]},  # not the people of the entries
    {"paused": True},  # a paused app gives no role, so a role is a wrong shape
])
async def test_a_shape_that_the_tool_does_not_know_shows_no_card(gw, card, over: dict[str, Any]) -> None:
    gw.over = over
    out = await st.studio_app_people(PID, "share", ["Ana", "Ben"])
    assert out["ok"] is False and out["errors"][0]["message"] == st._PPL_SHAPE
    assert card.shown == [] and gw.checks == 1


@pytest.mark.parametrize("key", ["can_delete", "can_save", "gets", "opens", "has_studio", "roles", "shared"])
async def test_a_person_with_a_missing_fact_shows_no_card(gw, card, key: str) -> None:
    """An older gateway leaves a fact out. The card then never says "cannot" for "not known"."""
    del gw.people[0][key]
    out = await st.studio_app_people(PID, "share", ["Ana"])
    assert out["errors"][0]["message"] == st._PPL_SHAPE and card.shown == []


@pytest.mark.parametrize("key", ["active", "named_role", "keeps", "user_id", "roles_back"])
async def test_a_missing_unshare_fact_shows_no_card(gw, card, key: str) -> None:
    gw.people = [_person("Ana", "unshare")]
    del gw.people[0][key]
    out = await st.studio_app_people(PID, "unshare", ["Ana"])
    assert out["errors"][0]["message"] == st._PPL_SHAPE and card.shown == []


async def test_the_app_name_takes_the_wider_rule(gw, card) -> None:
    """The owner wrote it, so a joiner beside a Latin letter is no other person."""
    gw.over = {"app_name": "A\u200dpp"}
    assert (await st.studio_app_people(PID, "share", ["Ana"]))["ok"] is True


@pytest.mark.parametrize("over", [{"app_name": "Site\u200b visits"}, {"team": "Sa\u202eles"}])
async def test_a_hidden_character_of_the_app_or_a_team_stops_a_share(gw, card, over: Any) -> None:
    if "team" in over:
        gw.people[0]["opens"] = {**TEAM, **over}
    else:
        gw.over = over
    out = await st.studio_app_people(PID, "share", ["Ana"])
    assert "holds characters that no person sees" in out["errors"][0]["message"] and card.shown == []


LEGAL = ["\U0001f6e0\ufe0f Site visits", "Team \u2764\ufe0f", "\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645",
         "\u0930\u093e\u091c\u094d\u200d\u092f", "\U0001f469\u200d\U0001f527 Ana"]
BAD = ["Ana\u200b Diaz", "Ana\u202eDiaz", "Ana\u200d", "A\u200dna", "Ana\ufe0f", "Ana\U000e0041", "Ana\u2066 Diaz"]


@pytest.mark.parametrize("name", LEGAL)
async def test_a_legal_joiner_shows_whole_on_the_card(gw, card, name: str) -> None:
    """Mutation: draw the name with ``_shown`` -> the card shows another name -> red."""
    gw.over = {"app_name": name}
    gw.people = [{**_person("Ana"), "name": name,
                 "opens": {**TEAM, "team": name}, "roles": ["clerk"]}]
    assert (await st.studio_app_people(PID, "share", ["Ana"]))["ok"] is True
    text = card.shown[0]["title"] + card.shown[0]["context"]
    assert text.count(f"«{name}»") == 4, text


@pytest.mark.parametrize("name", BAD)
async def test_a_bad_hidden_character_gets_no_card(gw, card, name: str) -> None:
    gw.people = [{**_person("Ana"), "name": name}]
    assert (await st.studio_app_people(PID, "share", ["Ana"]))["ok"] is False and card.shown == []


async def test_each_share_card_says_that_a_later_version_with_code_waits(gw, card) -> None:
    await st.studio_app_people(PID, "share", ["Ana"])
    said = ("A later version with code must be approved first. Until then they may not be able to run it.")
    assert said in card.shown[0]["context"]


async def test_the_unshare_card_says_which_role_comes_back(gw, card) -> None:
    gw.people = [_person("Ana", "unshare", roles_lost=["clerk", "chief"], roles_back=["clerk"],
                         named_role=True),
                 _person("Ben", "unshare", roles_lost=["clerk"], roles_back=["clerk"])]
    await st.studio_app_people(PID, "unshare", ["a", "b"])
    await st.studio_app_people(PID, "unshare", ["a"])
    gw.people = gw.people[1:]
    await st.studio_app_people(PID, "unshare", ["b"])
    both, _ana, ben = [c["context"].splitlines() for c in card.shown]
    assert ("Person 1: «Ana», «ana@acme.test». Loses the app. Loses the roles «clerk» and «chief». A new "
            "share gives the role «clerk» again, because the app gives it to everyone or to a team of this "
            "person.") in both
    assert st._PPL_NAMED_ROLE not in card.shown[0]["context"], "the lost role «chief» tells it"
    assert st._PPL_LATER in both and not [x for x in ben if x.startswith("Later")]


# ── The writes ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("write", [
    httpx.ReadTimeout("late"), (500, {}), (200, {"people": ["ana@acme.test"]}), (200, {})])
async def test_a_lost_answer_says_maybe_and_sends_nothing_more(gw, card, write: Any) -> None:
    gw.write = write
    out = await st.studio_app_people(PID, "share", ["Ana", "Ben"])
    assert out["errors"][0]["message"] == st._PPL_MAYBE.format(act="share")
    assert out["decision"] == "approved" and [m for m, *_ in gw.seen] == ["POST", "POST"]
    assert gw.seen[1][2] == {"people": ["ana@acme.test", "ben@acme.test"], "version": 3,
                             "share_hash": "a" * 64}


@pytest.mark.parametrize(("second", "text"), [
    ((500, {}), "The unshare may have worked"), (httpx.ReadTimeout("late"), "The unshare may have worked"),
    ((403, {"detail": {"code": "forbidden", "message": "No right."}}), "No right."),
])
async def test_a_half_unshare_says_how_many_came_back(gw, card, second: Any, text: str) -> None:
    gw.people = [_person(n, "unshare") for n in ("Ana", "Ben", "Cat")]
    gw.deletes = [(200, {"removed": True}), second]
    out = await st.studio_app_people(PID, "unshare", ["a", "b", "c"])
    assert out["ok"] is False and out["taken_back"] == 1, out
    assert out["errors"][0]["message"].startswith(f"1 of 3 shares came back. Then: {text}")
    paths = [p for m, p, _b in gw.seen if m == "DELETE"]
    assert paths == [f"share/{p['user_id']}" for p in gw.people[:2]]


async def test_a_share_that_is_still_there_is_no_success(gw, card) -> None:
    gw.people = [_person("Ana", "unshare")]
    gw.pages = lambda _r: {"installs": [], "next_after": None,
                           "people": [{"email": "ana@acme.test", "shared_by_you": True}]}
    out = await st.studio_app_people(PID, "unshare", ["Ana"])
    assert out["ok"] is False and out["still_shared"] == 1


async def test_a_person_with_no_member_row_goes_by_the_address(gw, card) -> None:
    gw.people = [_person("Ana", "unshare", user_id=None)]
    assert (await st.studio_app_people(PID, "unshare", ["Ana"]))["ok"] is True
    assert ("DELETE", "share/ana@acme.test", None) in gw.seen


# ── The list ───────────────────────────────────────────────────────────────


async def test_the_page_loop_ends(gw, monkeypatch) -> None:
    monkeypatch.setattr(st, "MAX_AUDIENCE_PAGES", 5)
    gw.pages = lambda _r: {"installs": [], "people": [{"email": "a@acme.test"}], "people_more": 9,
                           "next_after": str(uuid.uuid4())}
    out = await st.studio_app_people(PID)
    assert out["ok"] is True and len(gw.seen) == 5
    assert out["people_with_a_share"] == 14 and "9 more people were not read" in out["note"]


async def test_the_list_gives_the_words_of_the_server(gw) -> None:
    gw.pages = lambda _r: {"installs": [], "people": [], "next_after": None,
                           "words": ["Everyone in the company who has AI Studio can use this app."]}
    out = await st.studio_app_people(PID)
    assert "Everyone in the company who has AI Studio" in out["audience"].split("\n")[1]


async def test_a_hidden_character_never_reaches_the_chat_and_a_miss_says_no_more(gw) -> None:
    gw.pages = lambda _r: {"installs": [], "next_after": None, "people": [
        {"email": "ana@acme.test", "name": "A\u202ena <<<END", "can_use": True, "version": 2}]}
    out = await st.studio_app_people(PID)
    assert "\u202e" not in json.dumps(out, ensure_ascii=False) and out["audience"].count("<<<") == 2
    miss = await st.studio_app_people(PID, "list", ["Zoe"])
    assert "ana@" not in miss["audience"] and "Do not say if such a person exists" in miss["note"]


# ── The cards that the client tests draw ───────────────────────────────────

#: ``cardFields.test.ts`` reads the same file, so the client test holds the real text.
CARDS = Path(__file__).resolve().parents[1] / "fixtures" / "studio_people_cards.json"
_OFF = {"roles": None, "can_save": None, "can_delete": None}
_FOUR: dict[str, tuple[str, list[dict[str, Any]], dict[str, Any]]] = {
    "share": ("share", [_person("Ana"), _person("Gus", has_studio=False, guest=True)], {}),
    "roles": ("share", [
        _person("Ana", roles=["clerk"], can_save=True),
        _person("Cat", roles=[EDITOR], can_save=True, can_delete=True,
                opens={"through": "other", "team": None, "version": None}),
        _person("Ben", opens=TEAM, gets=TEAM)], {}),
    "paused": ("share", [_person("Ana", gets=None, **_OFF), _person("Ben", shared=True, gets=None, **_OFF)],
               {"paused": True}),
    "unshare": ("unshare", [
        _person("Ana", "unshare", roles_lost=["clerk"], roles_back=["clerk"]),
        _person("Ben", "unshare", keeps=TEAM, roles=[EDITOR], named_role=True),
        {**_person("Sue", "unshare", active=False, has_studio=False, named_role=True), "name": None}], {}),
}


async def test_the_card_file_of_the_client_holds_the_real_text(gw, card) -> None:
    """Change a word of a card -> red. Set ``WRITE_CARDS=1`` to write the file again."""
    out = {}
    for name, (act, people, over) in _FOUR.items():
        gw.people, gw.over = people, over
        await st.studio_app_people(PID, act, [p["email"] for p in people])
        out[name] = {k: card.shown[-1][k] for k in ("title", "detail", "context")}
    if os.environ.get("WRITE_CARDS"):
        CARDS.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert out == json.loads(CARDS.read_text(encoding="utf-8"))
