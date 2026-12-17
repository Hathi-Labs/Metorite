"""The rows of a team chat in an answer of ``search_company`` (TC-7, task 6079).

Spec: ``project-docs/specs/team_chats.md`` §6.4, §7.9 and D-TCH-12. The tool
``company_search_tools.search_company`` asks its own route as before. In the
member's own chat, :func:`TeamChatLook` also asks
``POST /team-chats/search`` as the member, at the same time. At most
:data:`ROWS` messages join the answer, in an ``UntrustedFrame``.

Rules that must stay true:

* **The chat tool only** (D-TCH-12). The registry of sources, the route
  ``/search/company``, the MCP door, the command palette and Studio know
  nothing of this module.
* **No row, no word.** No match, no right, a fault, a slow answer and a mark
  that is not ``ok`` all give the answer of before, byte for byte. So nothing
  here tells the model that a group exists, or that a look failed.
* **The route holds the one read rule** (D271). This module reads no table.
* **Mark first.** The rows leave this module only after
  ``egress.mark_team_chat_read()`` answers ``ok``. Nothing here logs, caches
  or records a row before that.
* **Few marks.** A mark closes the chat for a share and for memory, for good.
  So :func:`special_words` refuses common words, and :func:`_matches` wants
  each word at the START of a word. A search with fewer words never runs.
* **Never slow.** The look has :data:`LOOK_S` from the start of the search,
  and the mark has :data:`MARK_S`. A search that fails cancels the look.
* A log line holds a count or the class of an error. It holds no word.

Fence: ``tests/unit/test_team_chats_search_company_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import TracebackType
from typing import Any
from zoneinfo import ZoneInfo

from acb_common import get_logger

from acb_skills import chat_pin_tools as _pin
from acb_skills import team_chat_tools as _tc
from acb_skills.hidden_text import strip_hidden

__all__ = ["LOOK_S", "MARK_S", "ROWS", "TeamChatLook", "special_words"]

_log = get_logger("acb_skills.team_chat_rows")

#: The most messages that one answer gains (§6.4).
ROWS = 5
#: The days that the look reads back, when the search gives no day.
DAYS = 90
#: The seconds that the look may take, from the start of the search.
LOOK_S = 2.5
#: The seconds that the mark may take. It holds the wait for the row lock and
#: ``team_chat_mark.BEFORE_COMMIT_S`` (2 s), so the seam decides first.
MARK_S = 5.0
#: The longest text of ONE message here.
BODY = 600
#: The fewest letters of a special word.
LETTERS = 4

#: The words that the look leaves out: they say how the member asks.
_ASKING_WORDS = """
a about all also an and any anybody anyone anything are as ask asked asking at be
been but by can check could did
do does for find from get give had has have he her him his how i if in into is it its know
last latest let look me my need new no not of on one or our please recent say said says search
see she show so some somebody someone something tell than that the their them then there these
they this those to told up us was we were what whats when where which who whom whose why will
with would you your
aur bhi hai hain hua ho ka kab kahan kaun ke ki kiya ko kya kyu kyun me mein mujhe ne nahi par
pe se tha the thi wala wali woh ye yeh
"""
_ASKING = frozenset(_ASKING_WORDS.split())

#: The words that too many messages hold. Each one must still be in a message,
#: but it is not special: a search of these words alone never looks.
_COMMON_WORDS = """
account address agenda amount approval approve april august available balance bank because before
after again bill box boss budget business buy call cancel chat client company complete confirm
contact contract customer data date deadline deal december delay deliver delivery detail dispatch
document done draft driver email employee every everyone factory february feedback file final
follow followup form friday good group hello help here history holiday hour important info
information invoice issue item january job july june just late lead leave like link list location
machine mail manager march material meet meeting member message minute monday money month morning
more much name never next night note november number october offer office okay open order
other over owner paid part party payment payroll pending people person phone photo place plan
please point price problem product project promise purchase quality quantity question quotation
quote rate ready receipt received record reminder reply report request review sale salary sample
saturday schedule send sent september service ship shipment should sign site staff start
status stock stop sunday supplier supply support sure system task team thank thanks thing
think thursday time today together tomorrow total transport truck tuesday update urgent
vendor version video visit wait want warehouse website wednesday week whatsapp when work worker
write year yesterday
absence absent account accountant accounting advance agreement allowance appointment appraisal
asset assign attendance audit benefit bonus booking campaign cash catalogue category certificate
change claim clean close colleague commission complaint compliance cost coupon credit currency
damage debit department deposit design desk discount dispute download duty employer engineer
equipment error estimate evening event exchange expense expire expiry export fail finance finish
fund goods hire hiring hotel import inspection install installation installment insurance interest
interview inventory invite joining labour launch leader legal license loan login loss maintenance
manufacture marketing margin maybe missing notice number offline online operation overdue
package packing paper parcel partner passport password paying penalty performance permission
picture policy process procurement production profit proof purchasing query ready recruit refund
reject remind renew renewal repair replace requirement resign resume return revenue risk room
safety saving screenshot security seller shift shop signature signing software solution spend
statement store subscription summary target tender testing ticket tool trade training transfer
travel treatment trip upload user vacation value vehicle visa visitor voucher wage warranty
workshop working
buying dated dating paying planned planning rated rating
aaj abhi accha acha baat baje bhai bhej bhejo bolo chahiye dekho denge gaya gayi hoga jaldi kaam
kal karna karo karta kitna kitne kuch liye milega nahin paisa pakka parso raha rahe rahi sirf
subah shaam theek thik
"""
_COMMON = frozenset(_COMMON_WORDS.split())


#: The fewest letters before an "ed" or an "ing": the name "Hering" is not "here".
_STEM = 4


def _forms(word: str) -> Iterator[str]:
    """*word*, and the plain words that it can come from: "deliveries" from
    "delivery", "approved" from "approve", "shipping" from "ship"."""
    yield word
    for end in ("s", "es"):
        yield word.removesuffix(end)
    for end, plain in (("ies", "y"), ("ied", "y"), ("ed", ""), ("ed", "e"), ("ing", ""),
                       ("ing", "e")):
        stem = word.removesuffix(end)
        if stem == word or len(stem) < _STEM - (plain == "y"):
            continue
        yield stem + plain
        if not plain and stem[-1] == stem[-2] and len(stem) > _STEM:
            yield stem[:-1]


def _common(word: str) -> bool:
    """*word*, or a word that it comes from, is in :data:`_COMMON`, or it is
    a form of a word that only asks, such as "looking"."""
    return any(f in _COMMON or (f in _ASKING and len(f) >= _STEM) for f in _forms(word))


#: "didn't" goes out as one word, and "Kaveri's" is "Kaveri".
_NOT = re.compile(r"\b\w+n['\u2018\u2019\u02bc]t\b", re.I)
_TAIL_OF_A_WORD = re.compile(r"['\u2018\u2019\u02bc](?:s|t|d|m|re|ve|ll)\b", re.I)


def special_words(query: Any) -> tuple[str, ...]:
    """The words that a message must hold, or ``()`` for no look.

    The words of :data:`_ASKING` go out, and each other word stays. One of
    them at least must be special: :data:`LETTERS` letters or more, and not in
    :data:`_COMMON`. "Kaveri delivery" looks for both words, and "delivery"
    alone looks for nothing.
    """
    text = _TAIL_OF_A_WORD.sub(" ", _NOT.sub(" ", str(query or "")))
    words = tuple(dict.fromkeys(
        w for w in _tc.plain_words(text).split() if len(w) > 1 and w not in _ASKING))
    if len(" ".join(words)) > _tc.MAX_QUERY:
        return ()
    special = any(
        sum(unicodedata.category(ch)[0] in "LM" for ch in w) >= LETTERS and not _common(w)
        for w in words)
    return words if special else ()


def _matches(row: dict[str, Any], words: tuple[str, ...]) -> bool:
    """True when the message holds each word at the start of a word. The route
    takes a part of a word, so "arun" would find "Varun", which is no reason
    to close a chat. It reads only the text that the row shows."""
    body = strip_hidden(str(row.get("body") or "")).strip()[:BODY]
    text = f" {_tc.plain_words(body)} {_tc.plain_words(_tc._name(row.get('media_name')))} "
    return all(f" {w}" in text for w in words)


def _asker() -> str:
    """The member of this run, for a run that may look, or ``""``. It sends no
    request and reads no database."""
    try:
        from acb_skills import egress

        member = _tc._own_chat()
        session = egress._session_of()
        return member if session is not None and egress._team_chats_on(session[0]) else ""
    except Exception:
        return ""


async def _find(member: str, words: tuple[str, ...], after: str | None,
                ) -> tuple[list[dict[str, Any]], ZoneInfo]:
    """The rows of the look, newest first, and the zone of the member."""
    zone = await _tc._zone()
    start = _tc._day(after, zone) or datetime.now(UTC) - timedelta(days=DAYS)
    status, body = await _pin._send(
        "POST", _tc.SEARCH_PATH, member, {"q": " ".join(words), "after": start.isoformat()})
    found = _tc._checked(status, body)
    rows = [r for r in found.get("messages") or ()
            if isinstance(r, dict) and r.get("kind") not in ("system", "deleted")
            and _matches(r, words) and _linked(r)]
    return rows[:ROWS], zone


def _linked(row: dict[str, Any]) -> bool:
    """True when the message gets its link."""
    return all(re.fullmatch(_tc._ID, str(row.get(k) or "")) for k in ("id", "chat_id"))


#: The words around the rows.
_HEAD = "The member's own team chats (group chats of the company) hold these messages, newest first."
_TAIL = ("If one of them answers the question, name the person and the day, and link it with the "
         "path of its row, such as [Arun, 9 Dec](/team-chats/...). One message alone can mislead.")


def _text(rows: list[dict[str, Any]], zone: ZoneInfo, room: int) -> str:
    """The rows as one text of *room* characters at most, or ``""``."""
    blocks = [_tc._block(r, str(r["chat_id"]).lower(),
                         _tc._whole_name(r.get("chat_title")) or "a group", zone, BODY)
              for r in rows]
    while blocks:
        text = _tc._answer(_HEAD, blocks, [_tc._times(zone), _TAIL])
        if len(text) <= room:
            return text
        blocks.pop()
    return ""


class TeamChatLook:
    """The look of one search. Enter it before the search, and give its answer
    to :meth:`add`. Out of it, no request of the look still runs."""

    def __init__(self, query: Any, *, after: str | None = None, narrowed: bool = False) -> None:
        """*after* is the day that the search gives. *narrowed* is a search
        that names its apps, its pages or its trace: it looks in no group."""
        self._words = () if narrowed else special_words(query)
        self._after = after
        self._task: asyncio.Task[tuple[list[dict[str, Any]], ZoneInfo]] | None = None
        self._until = 0.0

    async def __aenter__(self) -> TeamChatLook:
        member = _asker() if self._words else ""
        if member:
            self._until = asyncio.get_running_loop().time() + LOOK_S
            self._task = asyncio.create_task(_find(member, self._words, self._after))
        return self

    async def add(self, answer: str, *, room: int, zero: bool = False) -> str:
        """*answer* with the rows of the look, or *answer* itself. The sum
        holds *room* characters at most. The rows come last, and first for an
        answer with no record (*zero*): it says that nothing was found."""
        if self._task is None:
            return answer
        try:
            async with asyncio.timeout_at(self._until):
                rows, zone = await self._task
            text = _text(rows, zone, room - len(answer) - 1)
            if not text:
                return answer
            async with asyncio.timeout(MARK_S):
                await _tc._marked()
        except _tc._Stop:  # a refusal of the route or of the mark
            return answer
        except Exception as exc:  # the class only: a value never reaches a log
            _log.warning("team_chat_rows.failed", error=type(exc).__name__)
            return answer
        return f"{text}\n{answer}" if zero else f"{answer}\n{text}"

    async def __aexit__(self, kind: type[BaseException] | None, exc: BaseException | None,
                        trace: TracebackType | None) -> None:
        if self._task is not None:
            self._task.cancel()
            # It also takes the error of a look that nobody asked for.
            await asyncio.gather(self._task, return_exceptions=True)
