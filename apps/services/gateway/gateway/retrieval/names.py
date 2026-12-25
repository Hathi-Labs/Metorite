"""GET /search/names — one name in every app (WS-FIND FIND-5, ``find_engine.md`` §5.2).

The route of the core tool ``resolve_name``. It asks each source of
:data:`gateway.retrieval.sources.REGISTRY` that has the ``named`` ability for
the records that hold one name: a person or a member of the People
directory, a contact, lead or company of the CRM, and a sender of the
member's mail. With the assistant profile on, it also reads the member's own
saved names. No chat model runs, and no module here writes SQL.

* **Members, saved names and addresses (FIND-6b).** People gives each active
  member of ``app_user`` too, through the read of ``resolve_person``, behind
  ``feature:people``. A saved name is tier 1 of ``resolve_person``: the whole
  name equals it, with no near match, and it needs no feature. Its row has the
  kind and the match ``alias``, and it counts as an exact record. When it
  matched, no person or member row stays (:func:`rows_of`). One address is one
  colleague, and a colleague is no mail sender. A row prints the address only
  where ``resolve_person`` prints it (:func:`shows_email`). A colleague hides
  the sender row of its address only when a row prints that address. Tier 1
  has no word rule, so a saved name that :func:`typed_name` refuses still
  gives its row (:func:`saved_name_only`).

* **Behind ``FIND_ORGS``.** An org that the flag does not name gets 404,
  before any check of the input, and no source is asked.
* **The member comes from the session** (R5, R11). The route takes ``name``
  and ``kinds`` and nothing else. Each source passes this request's member to
  its app, and asks nothing of an app that the member does not reach.
* **The lookups of rung 3** (HRD-18b). Each source runs two reads at once:
  ``Source.named_records`` with the name, which calls the app's own search,
  and ``Source.near_names``, the near lookup of rung 3. Then it asks
  ``named_records`` once more, with each word that has a near spelling
  replaced by the source's best spelling (``name_match.best_spelling``). So a
  near name is the same in the ladder and here.
* **The name test is code** (:func:`holds`). A record is ``exact`` when its
  stored name holds each word of the name, one stored word for each, and
  ``near`` when it holds each word of the near spelling. A record that the
  search matched by another field, such as an address or a linked contact,
  gives no row. People and Email match one phrase (``Source.names_word``), so
  they get one word, the longest, and the name test checks the rest.
* **One deadline, four slots.** Every read of every source stops at
  :data:`NAMES_BUDGET_S` from the start, and each read takes a slot of
  ``company.FIND_SESSIONS``. A source whose name read fails, refuses or runs
  late gives no row, and ``skipped`` names it with a reason of
  :data:`REASONS`, never with the text of the error. A source whose near read
  fails keeps its exact rows, and ``near_skipped`` names it.
* **The verdict** is one of :data:`VERDICTS` (:func:`verdict_of`). ``one``:
  one exact record (a saved name too) that is no mail sender, no near row,
  and every app answered in full. ``partial``: the same, but an app did not
  answer in full. ``several``: two exact records or more, or one beside near
  rows. ``near``: near rows only, or a mail sender alone. ``none``: no row.
  ``full`` names each app whose page was full.
* **Different records stay different rows.** The lead, the contact and the
  sender of one person are three rows. Only a person and a member of one
  address are one row (FIND-6b). At most :data:`ROWS_PER_KIND` rows of
  each kind and :data:`ROWS_MAX` in all, the exact rows first. ``cut`` is
  true when a cap left a row out.
* **Logs hold counts and a time only**: no name, no address and no id.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_logger, name_match
from acb_skills.hidden_text import strip_hidden
from fastapi import APIRouter, Depends, HTTPException

from gateway.retrieval import company, find, sources
from gateway.retrieval.sources import Named

logger = logging.getLogger(__name__)
#: The house logger, so the line reaches the journal. It holds no word.
_events = get_logger("gateway.retrieval.names")

router = APIRouter(prefix="/search", tags=["search"])

#: Seconds for every read of every source, together (``find_engine.md`` §7).
NAMES_BUDGET_S = 1.0
#: The records that one read asks an app for. A full page may hide a record.
NAMES_POOL = 20
#: The most rows of one kind, and of one answer.
ROWS_PER_KIND = 5
ROWS_MAX = 15
#: The length of the name, after the spaces are folded.
NAME_MIN = 2
NAME_MAX = 60
#: The most characters of a stored name in a row.
NAME_CHARS = 80
#: The most characters of ``kinds``.
KINDS_MAX_CHARS = 100

#: The kinds of record that hold a name, in the order of the rows. The
#: member's saved names give alias (FIND-6b), People gives person and member,
#: the CRM gives contact, lead and company, and Email gives sender.
KINDS: tuple[str, ...] = ("alias", "person", "member", "contact", "lead", "company",
                          "sender")
#: How a row matched. ``alias``: the name equals a saved name of the member,
#: tier 1 of ``resolve_person`` (FIND-6b). Only a row of kind alias has it.
MATCHES: tuple[str, ...] = ("exact", "near", "alias")
#: The matches that hold the name exactly. A saved name is exact for the
#: member who saved it, so it counts as an exact record in the verdict.
EXACT_MATCHES: tuple[str, ...] = ("exact", "alias")
#: The kinds of a colleague of the directory tier of ``resolve_person``. A
#: saved name wins over them (tier 1), and one address is one colleague.
COLLEAGUE_KINDS: tuple[str, ...] = ("person", "member")
#: The status of a person whose row prints the address: ``resolve_person``
#: reads the active people only (``PEOPLE_SQL``). One value, in ``sources``.
ADDRESS_STATUS = sources.ADDRESS_STATUS
#: The status of a person who left the org. ``email_in_org`` refuses only it
#: (``COALESCE(status, 'active') <> 'alumni'``), so the mail of such a person
#: keeps its sender row (:func:`in_org`).
LEFT_STATUS = "alumni"
#: The verdicts of an answer.
VERDICTS: tuple[str, ...] = ("one", "partial", "several", "near", "none")
#: Why a source gave no row: it ran out of time, it failed, or the app refused
#: the member (a 401 or a 403, such as the CRM access rule).
REASONS: tuple[str, ...] = ("timed_out", "failed", "refused")
#: The statuses of an app's refusal of the member. Any other status of an
#: ``HTTPException`` (a query that the app does not take) is ``failed``.
REFUSED_STATUSES = frozenset({401, 403})
#: The statuses of a person that a row may say: the closed list of the People
#: directory (``tasks.core.PEOPLE_STATUSES``). The fence holds the two equal.
#: A copy, because this package imports no app module at load.
PERSON_STATUSES: tuple[str, ...] = ("active", "contractor", "alumni", "invited")

#: The 422 of a name out of bounds. Fixed text: it never holds the input.
NAME_RULE = (f"Give one name of {NAME_MIN} to {NAME_MAX} characters and at most "
             f"{name_match.NEAR_MAX_WORDS} words.")
#: The 422 of a name with no word of 2 letters or more that the matcher reads:
#: initials only, or a name in another script (round 3, P3-b and P3-c).
NAME_LETTERS = ("Give a name with a word of 2 letters or more in the letters a to z "
                "or the digits 0 to 9.")
#: The 422 of an unknown kind. Fixed text: it never holds the input.
KINDS_RULE = f"The kinds are {', '.join(KINDS[:-1])} and {KINDS[-1]}."

#: One token of a name: letters and digits.
_TOKEN = re.compile(r"[^\W_]+")
#: An apostrophe between two letters: it joins them into one word (round 3,
#: P3-e). So "O'Brien" is ``obrien``, never the initial ``o`` and ``brien``.
_JOINER = re.compile(r"(?<=[^\W\d_])['\u2019\u02bc](?=[^\W\d_])")
#: The SQLSTATE of a statement that Postgres cancelled, such as one past its
#: ``statement_timeout`` (``search.named_mail``).
_CANCELLED = "57014"


def find_allowed(user: UserContext) -> bool:
    """True when ``FIND_ORGS`` names the member's org: ``find.find_allowed``,
    the one reader. The org comes from the session (R5)."""
    return find.find_allowed(user.organization_id)


def bounded_name(raw: Any) -> str:
    """The name with its spaces folded, or ``""`` when it is out of bounds:
    :data:`NAME_MIN` to :data:`NAME_MAX` characters, and no control
    character. Pure."""
    words = " ".join(str(raw or "").split())
    if (not NAME_MIN <= len(words) <= NAME_MAX
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in words)):
        return ""
    return words


def typed_name(raw: Any) -> str:
    """The name with its spaces folded, or a 422 of :data:`NAME_RULE`.

    One name: :data:`NAME_MIN` to :data:`NAME_MAX` characters, no control
    character, and 1 to ``name_match.NEAR_MAX_WORDS`` words of at most
    ``name_match.NEAR_MAX_CHARS`` characters each. One word of 2 letters or
    more in a to z or 0 to 9 at least, or the 422 of :data:`NAME_LETTERS`,
    before any read of an app: initials alone never hold a name, and the
    matcher reads no other script. Only the member's saved names may still
    answer such a name (:func:`saved_name_only`). Pure."""
    words = bounded_name(raw)
    if not words:
        raise HTTPException(status_code=422, detail=NAME_RULE)
    asked = name_words(words)
    if not any(len(w) > 1 for w in asked):
        raise HTTPException(status_code=422, detail=NAME_LETTERS)
    if (len(asked) > name_match.NEAR_MAX_WORDS
            or any(len(w) > name_match.NEAR_MAX_CHARS for w in asked)):
        raise HTTPException(status_code=422, detail=NAME_RULE)
    return words


def wanted_kinds(raw: str | None) -> tuple[str, ...]:
    """The kinds of a comma list, in the order of :data:`KINDS`, or every
    kind. An unknown kind is a 422 of :data:`KINDS_RULE`. Pure."""
    text = str(raw or "")
    named = [k.strip().lower() for k in text.split(",") if k.strip()]
    if len(text) > KINDS_MAX_CHARS or any(k not in KINDS for k in named):
        raise HTTPException(status_code=422, detail=KINDS_RULE)
    return tuple(k for k in KINDS if k in named) if named else KINDS


def name_words(text: Any) -> list[str]:
    """The words of a name for the name test: ``name_match.words``, after an
    apostrophe between two letters joins them (round 3, P3-e). So "O'Brien"
    is ``obrien``, and «Oscar Brien» never holds it by the initial ``o``.
    Pure."""
    return name_match.words(_JOINER.sub("", str(text or "")))


def name_forms(record: Named) -> list[list[str]]:
    """The words of each form of a record's name (:attr:`Named.forms`, or the
    name alone), each form on its own (round 3, P1). Pure."""
    texts = record.forms or (record.name,)
    return [words for words in (name_words(text) for text in texts) if words]


def holds_name(record: Named, asked: list[str]) -> bool:
    """True when ONE form of the record's name holds each asked word, one to
    one (:func:`holds`). Never the union of two forms: then «Gita» and
    «Gitanjali Rao» would hold "Gitanjali G", the ``g`` taking «Gita»
    (round 3, P1). Pure.

    ⚠️ An ask that holds an initial (a word of one letter) reads the FIRST
    form only: a person's full name, or a sender's display name (round 4,
    P1). A later form can hold two spellings of one given name: «K Sharath
    Kumar», preferred «Sharath», gives "Sharath Sharath Kumar". So no initial
    is ever met by the second spelling of a given name. The cost: "Gita R"
    does not hold «Gitanjali Rao», preferred «Gita»."""
    forms = name_forms(record)
    if any(len(word) == 1 for word in asked):
        forms = forms[:1]
    return any(holds(words, asked) for words in forms)


def holds(words: list[str], asked: list[str]) -> bool:
    """True when *words* hold each word of *asked*, ONE stored word for each
    asked word (§5.2, fix round P1). A full word takes a stored word that is
    the same word or its plural (``name_match.same_word``). Then each word of
    one letter takes a stored word that starts with it, of those left. A
    stored word serves one asked word only, so "Sharath S" is no exact match
    for «Sharath», and "Sharath Sharath" is none for one «Sharath». A score
    never decides it: «Sharat» and "Sharath" fold to one word. An ask of
    initials only ("S K") holds nothing: an initial is no name. Pure."""
    if not any(len(word) > 1 for word in asked):
        return False
    left = list(words)
    # The full words first, so an initial never takes the word of a full one.
    for word in sorted(asked, key=lambda w: len(w) == 1):
        if len(word) == 1:
            place = next((i for i, w in enumerate(left) if w.startswith(word)), None)
        else:
            place = next((i for i, w in enumerate(left) if name_match.same_word(word, w)), None)
        if place is None:
            return False
        left.pop(place)
    return True


def best_spellings(asked: list[str], names: Any, typed: str = "") -> dict[str, str]:
    """For each word of *asked* with a near spelling among *names* (one
    source's near lookup), that spelling as the record spells it: one token.
    ``name_match.best_spelling`` picks it, so a spelling that is the word
    itself never counts. *typed* is the name as the member typed it, so
    «Łukasz» is a spelling of "Lukasz" and not of "Łukasz". Pure."""
    found = names if isinstance(names, dict) else {}
    out: dict[str, str] = {}
    for word in asked:
        best = name_match.best_spelling(find.asked_form(typed, word), list(found.get(word) or []))
        if best is not None and len(name_match.words(best.spelling)) == 1:
            out[word] = str(best.spelling)
    return out


def respelled(typed: str, spellings: dict[str, str]) -> str:
    """*typed* with each token of a word of *spellings* replaced by its
    spelling. "Sharath S" with «Sharat» gives "Sharat S". Pure."""
    def swap(token: re.Match[str]) -> str:
        word = name_match.words(token.group(0))
        return spellings.get(word[0], token.group(0)) if len(word) == 1 else token.group(0)

    return _TOKEN.sub(swap, typed)


def stored_name(value: Any) -> str:
    """A stored name for a row: no hidden character (``hidden_text``, the one
    rule), one space between words, and at most :data:`NAME_CHARS`."""
    return " ".join(strip_hidden(str(value or "")).split())[:NAME_CHARS].rstrip()


def spelled_as(record: Named, spellings: dict[str, str]) -> str:
    """The near spellings that *record* holds, each as the record spells it:
    tokens of letters and digits, with one space between them."""
    text = " ".join((record.name, *record.forms))
    out: list[str] = []
    for spelling in spellings.values():
        word = name_match.words(spelling)
        token = find.asked_form(text, word[0]) if len(word) == 1 else ""
        if token and _TOKEN.fullmatch(token) and token not in out:
            out.append(token)
    return " ".join(out)


def longest_token(texts: list[str]) -> str:
    """The longest token of letters and digits in *texts*, the first on a tie.
    An app that matches one phrase (``Source.names_word``) is asked with it.
    Pure."""
    tokens = [t for text in texts for t in _TOKEN.findall(text)]
    return max(tokens, key=len) if tokens else ""


def _cancelled(exc: BaseException) -> bool:
    """True when *exc*, its driver error (``orig``) or its cause is a
    statement that Postgres cancelled: SQLSTATE 57014, or the class
    ``QueryCanceled`` (psycopg) or ``QueryCanceledError`` (asyncpg). This
    package imports no database module, so it reads the attributes only."""
    seen: list[BaseException] = []
    todo: list[Any] = [exc]
    while todo:
        item = todo.pop()
        # An `orig` can be any value. Only an exception has a cause to read.
        if not isinstance(item, BaseException) or any(item is s for s in seen) or len(seen) > 8:
            continue
        seen.append(item)
        if (type(item).__name__ in ("QueryCanceled", "QueryCanceledError")
                or str(getattr(item, "sqlstate", "") or getattr(item, "pgcode", "") or "")
                == _CANCELLED):
            return True
        todo += [getattr(item, "orig", None), item.__cause__, item.__context__]
    return False


def reason_of(exc: BaseException) -> str:
    """The closed reason of a failed read: the app's refusal of the member,
    the deadline or any other fault. A statement past its own
    ``statement_timeout`` ran out of time too (round 3, P3-d)."""
    if isinstance(exc, HTTPException) and exc.status_code in REFUSED_STATUSES:
        return "refused"
    if isinstance(exc, TimeoutError) or _cancelled(exc):
        return "timed_out"
    return "failed"


async def _timed[T](make: Callable[[], Awaitable[T]], deadline: float) -> T:
    """One read, inside a slot of ``company.FIND_SESSIONS`` and before
    *deadline*. No time left in the slot: ``TimeoutError``, and no call."""
    loop = asyncio.get_running_loop()
    async with company._slots():
        left = deadline - loop.time()
        if left <= 0.05:
            raise TimeoutError
        return await asyncio.wait_for(make(), left)


@dataclass
class SourceAnswer:
    """What one source gave: its exact records, its near records with the
    spellings that they hold, and why a read failed."""

    key: str
    exact: list[Named] = field(default_factory=list)
    near: list[tuple[Named, str]] = field(default_factory=list)
    #: True when the name read or the near read gave a full page, so more
    #: records may match.
    more: bool = False
    #: A reason of :data:`REASONS` when the name read failed. The source gives
    #: no row then.
    skipped: str | None = None
    #: A reason when the near lookup or the near read failed.
    near_skipped: str | None = None


def _note(key: str, part: str, exc: BaseException) -> None:
    """The log line of a failed read: the source, the part and the error
    TYPE. A database error's text can hold the name."""
    logger.info("search.names read skipped",
                extra={"source": key, "part": part, "error": type(exc).__name__})


async def ask_source(user: UserContext, key: str, typed: str, deadline: float) -> SourceAnswer:
    """The name read and the near lookup of one source at once, then the near
    read with its best spellings. Each read stops at *deadline*.

    An app that matches its text as ONE phrase (``Source.names_word``: People
    and Email) gets one word: the longest word of the name, and for the near
    read the longest word of the respelled name (round 3, P3-a). When that is
    the word of the name read, the near test reads the same page again, and
    the app gets no second read. :func:`holds_name` then checks every word.
    So "Kumar Sharath" finds «Sharath Kumar» there too (fix round, P2-a). The
    CRM matches word by word, so it gets the whole name."""
    source = sources.REGISTRY[key]
    asked = name_words(typed)
    eligible = [w for w in asked if name_match.near_eligible(w)]
    exact_query = longest_token([typed]) if source.names_word else typed

    async def lookup() -> Any:
        if not eligible or source.near is None:
            return {}
        return await _timed(
            lambda: source.near_names(user, eligible, company.NEAR_NAMES_K), deadline)

    got = await asyncio.gather(
        _timed(lambda: source.named_records(user, exact_query, NAMES_POOL), deadline),
        lookup(), return_exceptions=True,
    )
    first, names = got
    for item in got:
        if isinstance(item, BaseException) and not isinstance(item, Exception):
            raise item  # a cancel ends the request
    if isinstance(first, BaseException):
        _note(key, "name", first)
        return SourceAnswer(key, skipped=reason_of(first))
    records, more = first
    answer = SourceAnswer(key, exact=[r for r in records if holds_name(r, asked)],
                          more=bool(more))
    if isinstance(names, BaseException):
        _note(key, "near", names)
        answer.near_skipped = reason_of(names)
        return answer
    spellings = best_spellings(eligible, names, typed)
    query = respelled(typed, spellings)
    if not spellings or query == typed:
        return answer
    if source.names_word:
        query = longest_token([query])
    spelled = [name_match.words(spellings[w])[0] if w in spellings else w for w in asked]
    if query == exact_query:
        # The same read: its page holds each record of the near read too.
        again, near_more = records, more
    else:
        try:
            again, near_more = await _timed(
                lambda: source.named_records(user, query, NAMES_POOL), deadline)
        except Exception as exc:
            _note(key, "near", exc)
            answer.near_skipped = reason_of(exc)
            return answer
    # A full page of the near read may hide a near record too, so the app
    # reads as "full", and one exact record is no sure `one`.
    answer.more = answer.more or bool(near_more)
    # "Lukasz" holds «Łukasz» once both fold, but the raw name read never gave
    # that record (task 5427). It is near then, unless it is an exact row.
    letters = name_match.holds_letter(typed) or name_match.holds_letter(query)
    exact = {(record.kind, record.id) for record in answer.exact}
    for record in again:
        if (holds_name(record, spelled) and (record.kind, record.id) not in exact
                and (letters or not holds_name(record, asked))):
            answer.near.append((record, spelled_as(record, spellings)))
    return answer


async def ask_aliases(user: UserContext, typed: str, deadline: float) -> SourceAnswer:
    """The member's own saved names that equal *typed* (FIND-6b), before
    *deadline*: tier 1 of ``resolve_person`` (``sources.saved_names``). A
    saved name never matches nearly, as in ``resolve_person``, so it has no
    near read. A failed read gives no row and a reason of :data:`REASONS`."""
    key = sources.ALIAS_KEY
    try:
        found = await _timed(lambda: sources.saved_names(user, typed), deadline)
    except Exception as exc:
        _note(key, "name", exc)
        return SourceAnswer(key, skipped=reason_of(exc))
    return SourceAnswer(key, exact=[r for r in found if r.kind == "alias"])


def shows_email(record: Named) -> bool:
    """True when a row of *record* prints its address: only where
    ``resolve_person`` prints it (FIND-6b). A saved name and a member always.
    A person only when active, because ``resolve_person`` reads the active
    people only. Never a record of another kind. Pure."""
    if not record.email:
        return False
    if record.kind in ("alias", "member"):
        return True
    return record.kind == "person" and record.state == ADDRESS_STATUS


def in_org(record: Named) -> bool:
    """True when *record* is a colleague who has not left the org, by the rule
    of ``email_in_org`` (``assistant_profile_people.EMAIL_IN_ORG_SQL``): a
    person whose status is not :data:`LEFT_STATUS` (an empty status reads as
    active), an active member, or a saved name, which passed that check in
    its read. It needs an address. resolve_person drops a mail hit only for
    such a colleague, so only such a record hides a sender row. Pure."""
    if not record.email:
        return False
    if record.kind in ("alias", "member"):
        return True
    return record.kind == "person" and record.state != LEFT_STATUS


def _row(key: str, record: Named, match: str, spelt: str = "") -> dict[str, Any]:
    row: dict[str, Any] = {
        "app": key, "kind": record.kind, "id": record.id,
        "name": stored_name(record.name) or "(no name)", "href": record.href, "match": match,
    }
    if spelt:
        row["as"] = spelt
    if record.kind == sources.MODULE_KIND and record.module:
        # FIND-11: the label of the module, from the profile. It is org text.
        row["module"] = stored_name(record.module)
    if record.kind == "person" and record.state in PERSON_STATUSES:
        # Fix round, P3-c: the directory shows each status, and FIND-3's
        # `open` shows active people only. The row says which.
        row["status"] = record.state
    if shows_email(record):
        row["email"] = record.email
    return row


def rows_of(answers: list[SourceAnswer], kinds: tuple[str, ...]) -> tuple[list[dict[str, Any]], int]:
    """Every row of *answers* of the kinds of *kinds*, the exact rows first,
    then by kind, then in the order of the sources. One row for each record.
    It also gives the count of exact records (:data:`EXACT_MATCHES`). Pure.

    Three rules of ``resolve_person`` (FIND-6b):

    * **Tier 1 wins.** When a saved name matched, no person or member row
      stays. The member saved the name for one colleague on purpose. A CRM
      record stays, because ``resolve_person`` does not read the CRM.
    * **One address is one colleague.** A person or a member row whose
      address an earlier row holds gives no row of its own. The exact rows
      come first, and a person comes before a member. The row that stays
      prints the address when a row of that address may print it.
    * **A colleague is no mail sender.** A sender row whose address a saved
      name, a person or a member of the answer holds gives no row, as the
      mail tier of ``resolve_person`` drops each address of the org. A person
      who left (:data:`LEFT_STATUS`) is not of the org there, so the sender
      row of an alumnus stays (:func:`in_org`). The colleague must also be
      one whose row prints the address (:func:`shows_email`). A contractor,
      an invited person or a person with no status prints none, so the sender
      row stays and shows the address, as before FIND-6b (review round)."""
    exact: list[tuple[str, Named, str, str]] = []
    near: list[tuple[str, Named, str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for answer in answers:
        for record in answer.exact:
            key = (answer.key, record.kind, record.id)
            if record.kind in kinds and key not in seen:
                seen.add(key)
                exact.append((answer.key, record,
                              "alias" if record.kind == "alias" else "exact", ""))
    for answer in answers:
        for record, spelt in answer.near:
            key = (answer.key, record.kind, record.id)
            if record.kind in kinds and key not in seen:
                seen.add(key)
                near.append((answer.key, record, "near", spelt))

    def place(item: tuple[str, Named, str, str]) -> int:
        kind = item[1].kind
        return KINDS.index(kind) if kind in KINDS else len(KINDS)

    # `sorted` is stable, so a tie keeps the order of the sources.
    ordered = sorted(exact, key=place) + sorted(near, key=place)
    # The addresses of the colleagues of the answer, before tier 1 drops a row.
    # Only a colleague who is still in the org (:func:`in_org`), so the mail of
    # an alumnus keeps its sender row, as in resolve_person. And only one whose
    # row prints the address (:func:`shows_email`): else the sender row is the
    # one row that shows the address, so it stays (review round).
    colleagues = {item[1].email for item in ordered
                  if in_org(item[1]) and shows_email(item[1])}
    if any(item[1].kind == "alias" for item in ordered):
        ordered = [item for item in ordered if item[1].kind not in COLLEAGUE_KINDS]
    rows: list[dict[str, Any]] = []
    held: dict[str, dict[str, Any]] = {}
    for key, record, match, spelt in ordered:
        if record.kind == "sender" and record.id in colleagues:
            continue
        address = record.email if record.kind in COLLEAGUE_KINDS else ""
        if address and address in held:
            if "email" not in held[address] and shows_email(record):
                held[address]["email"] = address
            continue
        row = _row(key, record, match, spelt)
        if address:
            held[address] = row
        rows.append(row)
    return rows, sum(1 for row in rows if row["match"] in EXACT_MATCHES)


def capped(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """At most :data:`ROWS_PER_KIND` rows of each kind and :data:`ROWS_MAX` in
    all, in order. Pure."""
    out: list[dict[str, Any]] = []
    per: dict[str, int] = {}
    for row in rows:
        if len(out) >= ROWS_MAX:
            break
        if per.get(row["kind"], 0) >= ROWS_PER_KIND:
            continue
        per[row["kind"]] = per.get(row["kind"], 0) + 1
        out.append(row)
    return out


def verdict_of(exact: int, near: int, *, complete: bool, sure: bool) -> str:
    """The verdict of :data:`VERDICTS` (fix round, P2-c). Pure.

    *exact* counts the exact records and *near* the near rows. *complete* is
    False when an app was skipped, gave a full page, did not try its near
    spellings, or a cap cut a row. *sure* is False when the one exact record
    is a mail sender: a sender writes its own name, so it is no known person.

    ``one`` only for ONE exact record, no near row, *sure* and *complete*.
    One exact record beside near rows is ``several``: the near «Sharat» may
    be the man the member means (``find_engine.md`` §1.1). A sender alone is
    ``near``: no sure match."""
    if exact == 0:
        return "near" if near else "none"
    if exact > 1 or near:
        return "several"
    if not sure:
        return "near"
    return "one" if complete else "partial"


@router.get("/names")
async def resolve_names(
    # Plain defaults: FastAPI checks nothing on them, so an org off FIND_ORGS
    # gets 404 before any check of the input.
    name: str = "",
    kinds: str | None = None,
    # A plain string, so FastAPI checks nothing before the 404 of an org off
    # FIND_ORGS (review P2). Only "true" asks for the card.
    card: str = "",
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """The records that hold one name, in every app this member reaches.

    *card* (KG-7, D-FIND-3): with ``GRAPH_SEARCH_ORGS`` naming the org, the
    answer also gets ``card``, the related records of the one sure record
    (:func:`card_of`). Off, *card* changes nothing, byte for byte."""
    if not user.email:
        raise HTTPException(status_code=401, detail="Authentication required")
    if not find_allowed(user):
        raise HTTPException(status_code=404, detail="Not Found")
    try:
        typed = typed_name(name)
    except HTTPException:
        # FIND-6b, review round: tier 1 of resolve_person has no word rule.
        # A saved name that the matcher cannot read still wins. Else the 422.
        only = await saved_name_only(user, name, kinds)
        if only is None:
            raise
        return only
    wanted = wanted_kinds(kinds)
    # An app the member does not reach is not asked, and it is not "skipped":
    # the member has no such app, or its switch is closed.
    asked = [
        key for key, source in sources.REGISTRY.items()
        if source.named is not None and set(source.names) & set(wanted) and source.reaches(user)
    ]
    # FIND-6b: the saved names are read only where `resolve_person` reads
    # them, with the assistant profile on for the org. They need no feature.
    aliases = "alias" in wanted and sources.aliases_reach(user)
    loop = asyncio.get_running_loop()
    began = loop.time()
    deadline = began + NAMES_BUDGET_S
    reads = [ask_source(user, key, typed, deadline) for key in asked]
    if aliases:
        reads.append(ask_aliases(user, typed, deadline))
    answers = list(await asyncio.gather(*reads))
    # FIND-11: a record of a mirrored module is no kind of the closed list, so
    # the tool text and the 422 stay as they were. With no `kinds` it joins the
    # rows. Only a CRM that the two flags open gives one.
    answer = answer_of(typed, wanted, answers,
                       (*wanted, sources.MODULE_KIND) if not kinds else wanted, began)
    if str(card).strip().lower() == "true" and card_allowed(user):
        answer["card"] = await card_of(user, answer, typed)
    return answer


def card_allowed(user: UserContext) -> bool:
    """True when ``GRAPH_SEARCH_ORGS`` names the member's org. Fails closed."""
    try:
        from gateway.kb_entities import graph

        return bool(graph.search_allowed(user.organization_id))
    except Exception:
        return False


#: The verdicts of a card: one sure record, or one record that an app did not
#: answer in full. Any other verdict gives no card, so the model asks first.
CARD_VERDICTS = ("one", "partial")
#: Why a card has no record (closed list): the verdict is not one sure record,
#: or the one record is a kind with no card (a saved name, a member).
CARD_REASONS = ("verdict", "kind")
#: The most records of one kind on a card. The rest of that kind is a count in
#: ``more``, so a big customer does not flood the turn (metorite-78 review).
CARD_PER_KIND = 4


def card_order(hits: list[Any]) -> tuple[list[Any], dict[str, int]]:
    """The records of a card, newest first, at most :data:`CARD_PER_KIND` of
    each kind, and the count of the rest of each kind. Only records that the
    member opened are counted, so a count tells nothing of a hidden record.
    A record with no stamp comes last. Pure."""
    ordered = sorted(hits, key=lambda h: str(getattr(h, "stamp", None) or ""), reverse=True)
    kept: list[Any] = []
    seen: dict[str, int] = {}
    more: dict[str, int] = {}
    for hit in ordered:
        n = seen.get(hit.kind, 0)
        seen[hit.kind] = n + 1
        if n < CARD_PER_KIND:
            kept.append(hit)
        else:
            more[hit.kind] = more.get(hit.kind, 0) + 1
    return kept, more


async def card_of(user: UserContext, answer: dict[str, Any], typed: str) -> dict[str, Any]:
    """The card of the one sure record of *answer* (KG-7).

    With no card, ``{"of": None, "reason": ...}``, a reason of
    :data:`CARD_REASONS`: the verdict is not in :data:`CARD_VERDICTS`, or the
    one record is no kind that rung 4 follows (``find.RELATED_KINDS``). Else
    the ref of the record, its related records, each opened as the member
    (``company.card_related``), and ``loaded``: False when a source failed or
    the time ran out, so the tool never says that nothing links (review P1).
    It adds no alias and no name: the record's own row is in ``rows``
    already. Its counts (``more``) count opened records only, and ``cut`` is
    True when the cap or the token budget cut the records, so more may exist. The log line holds the error type only.
    """
    if answer.get("verdict") not in CARD_VERDICTS:
        return {"of": None, "reason": "verdict"}
    sure = [r for r in answer.get("rows") or []
            if r.get("match") in EXACT_MATCHES and r.get("kind") in find.RELATED_KINDS]
    if len(sure) != 1:
        return {"of": None, "reason": "kind"}
    row = sure[0]
    anchor = sources.Hit(app=str(row["app"]), kind=str(row["kind"]), id=str(row["id"]),
                         title=str(row.get("name") or ""), hint="", href=str(row.get("href") or ""))
    try:
        related, loaded, cut = await company.card_related(
            user, anchor, find.content_words(typed))
    except Exception as exc:
        logger.info("search.names card failed", extra={"error": type(exc).__name__})
        related, loaded, cut = [], False, False
    shown, more = card_order(related)
    card: dict[str, Any] = {"of": find.ref_of(anchor),
                            "related": [h.as_dict(stamp=True, find=True) for h in shown],
                            "loaded": loaded}
    if more:
        card["more"] = more
    if cut:
        card["cut"] = True
    return card


async def saved_name_only(user: UserContext, name: Any, kinds: str | None) -> dict[str, Any] | None:
    """The answer for a name that :func:`typed_name` refuses, from the
    member's own saved names alone, or None (FIND-6b, review round).

    Tier 1 of ``resolve_person`` folds the whole name (``fold``) and has no
    word rule. So a saved name in another script, or of more words than the
    matcher reads, still wins there, and here too. The name must still pass
    :func:`bounded_name`. No app is asked, because the name test of an app
    cannot read such a name. None, so the caller raises the 422 of the name
    as before, when the name is out of bounds, ``kinds`` is bad or leaves out
    ``alias``, the profile is off, the read fails, or no saved name equals
    the name."""
    words = bounded_name(name)
    if not words:
        return None
    try:
        wanted = wanted_kinds(kinds)
    except HTTPException:
        return None
    if "alias" not in wanted or not sources.aliases_reach(user):
        return None
    began = asyncio.get_running_loop().time()
    answer = await ask_aliases(user, words, began + NAMES_BUDGET_S)
    if answer.skipped or not answer.exact:
        return None
    return answer_of(words, wanted, [answer], wanted, began)


def answer_of(typed: str, wanted: tuple[str, ...], answers: list[SourceAnswer],
              kinds: tuple[str, ...], began: float) -> dict[str, Any]:
    """The answer of the route for *answers*, with the rows of *kinds*, and
    its log line of counts and a time. *began* is the loop time of the
    start."""
    every, exact = rows_of(answers, kinds)
    rows = capped(every)
    skipped = [{"app": a.key, "reason": a.skipped} for a in answers if a.skipped]
    near_skipped = [{"app": a.key, "reason": a.near_skipped} for a in answers
                    if a.near_skipped and not a.skipped]
    full = [a.key for a in answers if a.more and not a.skipped]
    complete = not (skipped or near_skipped or full or len(rows) < len(every))
    sure = any(r["match"] in EXACT_MATCHES and r["kind"] != "sender" for r in every)
    verdict = verdict_of(exact, len(every) - exact, complete=complete, sure=sure)
    _events.info(
        "search.names", sources=len(answers), rows=len(rows), exact=exact,
        near=len(every) - exact, skipped=len(skipped), near_skipped=len(near_skipped),
        ms=round((asyncio.get_running_loop().time() - began) * 1000),
    )
    return {
        "name": typed,
        "kinds": list(wanted),
        "verdict": verdict,
        "rows": rows,
        "searched": [a.key for a in answers if not a.skipped],
        "skipped": skipped,
        "near_skipped": near_skipped,
        # Fix round, P3-b: each app whose name read or near read gave a full
        # page. A record past the page may hold the name, so a zero there
        # proves nothing.
        "full": full,
        "cut": len(rows) < len(every),
    }
