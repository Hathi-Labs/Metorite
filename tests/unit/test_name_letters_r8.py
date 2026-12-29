"""R8: a record whose name holds a letter that no SQL folds (task 5427).

``name_match.words`` folds "Ø" to "o", and ``ILIKE``, the full text and the
chat pattern do not. So a caller that gives only the folded word to SQL loses
«Øyvind». Against a REAL Postgres, as the non-privileged role, through the
real routes and the real SQL:

* the words alone and the near ask of ``GET /search/company`` still find the
  CRM record, the mail and the past chat, typed with the letter or without;
* ``?near=true`` of a CRM list finds both spellings;
* ``GET /search/names`` gives the other spelling as near.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit.test_chat_source_r8 import _chat, _Redis, _typed
from tests.unit.test_crm_find_and_page_r8 import _make, _native, ns  # noqa: F401
from tests.unit.test_crm_near_search_r8 import _list
from tests.unit.test_email_keep_separate import _account, _as_member, _assert_non_priv
from tests.unit.test_find_near_visibility_r8 import (  # noqa: F401
    ALL,
    _ask,
    _mail,
    _member,
    flags,
    roomy,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
A = f"letters-{TAG}@letters-r8.test"
#: The Turkish "isik" with two dotless letters.
ISIK = "\u0131\u015f\u0131k"
#: A capital I with a dot, and a dotless one: Python lowers the first to two characters.
ISMAYILOVA = "\u0130smay\u0131lova"


@pytest.fixture
async def world(ns, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    p = ns
    await _native(p, p.org_a)
    ids: dict[str, Any] = {"p": p}
    for key, first, last in (("oyvind", "Øyvind", "Hansen"), ("plain", "Oyvind", "Berg"),
                             ("lukasz", "Łukasz", "Nowak"), ("isik", ISIK, "Kaya"),
                             ("ostergaarden", "Østergaarden", "Holm")):
        ids[key] = await _make(p, p.org_a, "/crm/contacts",
                               {"first_name": first, "last_name": last})
    box = _account(p.admin_engine, org=p.org_a, owner=A)
    ids["mail"] = _mail(p.admin_engine, org=p.org_a, account=box, name="Accounts",
                        address=f"ap@acme-{TAG}.test", subject="Order for Øyvind",
                        body="Please send it.")
    yield ids
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_accounts WHERE user_id = :a"), {"a": A})


def _ids(answer: dict[str, Any]) -> set[str]:
    return {h["id"] for h in answer["hits"]}


async def test_the_words_alone_find_the_letter(world, flags, roomy) -> None:  # noqa: F811
    """No record holds "zeppelin", so each word is asked alone. The old word
    "yvind" was inside «Øyvind» by luck, and "oyvind" is not."""
    p = world["p"]
    flags("*")
    answer = await _ask(p, _member(A, p.org_a, *ALL), "Øyvind zeppelin")
    assert answer["skipped"] == []
    assert {world["oyvind"], world["plain"], world["mail"]} <= _ids(answer)
    hit = next(h for h in answer["hits"] if h["id"] == world["oyvind"])
    assert (hit["matched_by"], hit["covers"]) == ("word", 1)


@pytest.mark.parametrize("q, key, spelling", [
    ("Lukasz Nowak", "lukasz", "Łukasz"),
    ("Ostergaarden Holm", "ostergaarden", "Østergaarden"),
    ("Isik Kaya", "isik", ISIK),
])
async def test_a_plain_word_finds_the_letter_as_near(
        world, flags, roomy, q, key, spelling) -> None:  # noqa: F811
    p = world["p"]
    flags("*")
    answer = await _ask(p, _member(A, p.org_a, *ALL), q)
    hit = next(h for h in answer["hits"] if h["id"] == world[key])
    assert hit["covers"] == 2
    # The near ask itself found it, not only the family name alone.
    assert {(n["as"], n["hits"]) for n in answer["near"]} == {(spelling, 1)}


#: The typed name, the first name and the family name of a contact, and the
#: words before the "@" of the mail address of the same person.
PEOPLE = (
    ("Lukasz Nowicki", "Łukasz", "Nowicki", "lukasz.nowicki"),
    ("Soren Dahl", "Søren", "Dahl", "soren.dahl"),
    ("Pawel Zielony", "Paweł", "Zielony", "pawel.zielony"),
    ("Michal Lis", "Michał", "Lis", "michal.lis"),
    ("Bjorn Aas", "Bjørn", "Aas", "bjorn.aas"),
    ("Ostergaarden Lund", "Østergaarden", "Lund", "ostergaarden.lund"),
    ("Kjaer Toft", "Kjær", "Toft", "kjaer.toft"),
    ("Inanli Acar", "\u0130nanl\u0131", "Acar", "inanli.acar"),
    ("Lukaszewski", "Jan", "Łukaszewski", "jan.lukaszewski"),
)


async def test_a_mail_that_matches_never_hides_the_contact(
        world, flags, roomy) -> None:  # noqa: F811
    """The mail matches the plain spelling and shows the name with its letter.
    So its text holds every word after the fold, and that must not stop the
    near step and the words alone, which find the contact (review round 2)."""
    p = world["p"]
    flags("*")
    box = _account(p.admin_engine, org=p.org_a, owner=A)
    lost = []
    for typed, first, last, local in PEOPLE:
        contact = await _make(p, p.org_a, "/crm/contacts", {"first_name": first, "last_name": last})
        mail = _mail(p.admin_engine, org=p.org_a, account=box, name=f"{first} {last}",
                     address=f"{local}@acme-{TAG}.test", subject="Offer",
                     body="Please see the offer.")
        answer = await _ask(p, _member(A, p.org_a, *ALL), typed)
        assert answer["skipped"] == [], typed
        assert mail in _ids(answer), typed
        if contact not in _ids(answer):
            lost.append(typed)
    assert lost == []


async def test_a_name_with_no_such_letter_runs_no_more_pass(
        world, flags, roomy) -> None:  # noqa: F811
    p = world["p"]
    flags("*")
    for first, last in (("Dieter", "M\u00fcller"), ("Oyvind", "Berg")):
        contact = await _make(p, p.org_a, "/crm/contacts", {"first_name": first, "last_name": last})
        answer = await _ask(p, _member(A, p.org_a, *ALL), f"{first} {last}")
        assert contact in _ids(answer)
        assert "near" not in answer and "broadened" not in answer, last


async def test_the_crm_list_finds_both_spellings(world) -> None:
    p = world["p"]
    for q, key in (("Lukasz", "lukasz"), ("Ostergaarden", "ostergaarden")):
        got = await _list(p, p.org_a, f"/crm/contacts?q={q}&near=true")
        assert world[key] in {r["id"] for r in got["rows"]}, q


async def test_the_name_search_gives_the_other_spelling_as_near(
        world, flags, roomy) -> None:  # noqa: F811
    from gateway.retrieval import names

    p = world["p"]
    flags("*")
    user = _member(A, p.org_a, *ALL)

    async def ask(typed: str) -> tuple[set[str], set[str]]:
        import asyncio

        async with _as_member(p, p.org_a):
            got = await names.ask_source(
                user, "crm", typed, asyncio.get_running_loop().time() + 60)
        assert got.skipped is None and got.near_skipped is None
        return {r.id for r in got.exact}, {r.id for r, _s in got.near}

    exact, near = await ask("Lukasz Nowak")
    assert exact == set() and near == {world["lukasz"]}
    exact, near = await ask("Øyvind")
    assert exact == {world["oyvind"]} and near == {world["plain"]}


async def test_a_past_chat_with_the_letter_is_found(world, monkeypatch) -> None:
    """The old words of "isik" with the dotless letter were all dropped, so
    the chat that says it matched on "printer" alone."""
    from acb_skills import egress
    from gateway import chat_search

    p = world["p"]
    monkeypatch.setattr(get_settings(), "chat_search_orgs", "*", raising=False)
    monkeypatch.setattr(egress, "get_tenant_redis", lambda: _Redis(set()))
    monkeypatch.setattr(chat_search, "STATEMENT_MS", 30_000)
    chats = {}
    for name, said in (("letter", f"Ask {ISIK} for the printer"),
                       ("plain", "Isik has the printer"), ("other", "The printer is late"),
                       ("oyvind", "Mail Øyvind today"), ("longer", "The Øyvinder is out"),
                       ("dotted", f"Call {ISMAYILOVA} now"),
                       ("undotted", "Call Ismayilova now"),
                       ("torre", "." * (chat_search.MATCH_CHARS - 5) + " tørrere")):
        chats[name] = _chat(p.admin_engine, org=p.org_a, user_id=A, title="Talk")
        _typed(p.admin_engine, p.org_a, chats[name], A, said)
    try:
        async def ask(q: str) -> dict[str, str]:
            async with _as_member(p, p.org_a):
                got = await chat_search.search_own_chats(
                    _member(A, p.org_a, "feature:chat"), q, 10, current="none")
            return {h.session_id: h.snippet for h in got}

        assert set(await ask(f"{ISIK} printer")) == {chats["letter"], chats["plain"]}
        assert await ask("Øyvind") == {chats["oyvind"]: "Mail Øyvind today"}
        # Python and Postgres lower U+0130 in two ways, and no word may raise.
        with p.admin_engine.begin() as c:
            assert c.execute(text("SELECT lower(:w)"), {"w": ISMAYILOVA}).scalar_one() == (
                "ismay\u0131lova")
        assert set(await ask(ISMAYILOVA)) == {chats["dotted"], chats["undotted"]}
        for q in ("\u0130lk\u0131\u015f\u0131k", "\u0130p\u015f\u0131ro\u011flu", "\u0130Ø"):
            assert await ask(q) == {}, q
        # The text is cut after «tørr», and the cut mark is no "é".
        assert await ask("Tørré") == {}
        assert set(await ask("Oyvind Øyvind")) == {chats["oyvind"]}
        assert set(await ask("printer")) == {chats[k] for k in ("letter", "plain", "other")}
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM chat_session WHERE id = ANY(:ids)"),
                      {"ids": list(chats.values())})
