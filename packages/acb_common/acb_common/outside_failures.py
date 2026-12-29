"""The ONE text of a failure of an outside system (task 6024).

Spec: ``project-docs/specs/api_connections.md`` §2.4a and
``chat_failure_modes.md`` §7 rule 8.

The owner (2026-12-10): when an outside system fails, the chat says what
happened, what the platform tried, and what the member can do next. Before
this module each tool had its own sentence, such as "The API answered with an
error (status 429). Say so, and do not guess its data.", so the model gave up.

* :data:`KINDS` is the closed set of the failures. :class:`OutsideFailure`
  names one of them, with numbers only.
* :func:`failure_text` is the text that the model reads: what happened, what
  was tried, and the ``Next:`` line. It starts with
  ``tool_refusals.REFUSED``, so the stream draws the call as failed.
* :func:`next_step` gives the ``Next:`` line alone, for a text that holds the
  words of the outside system in its own untrusted frame
  (``orchestrator._maf_mcp``).
* :func:`waiting_text` is the line that the member sees while the platform
  waits and tries again.
* :func:`retry_after_seconds` reads a ``Retry-After`` header.

⚠️ No free text of the outside system reaches a text of this module. The
caller gives a kind, numbers and a *name*. The name is Metorite's own label of
the system, or an id that Metorite checked. A name of any other shape reads as
:data:`NO_NAME`. A caller may read the words of an outside system to CHOOSE a
kind (:func:`kind_of_words`), and never to write a text.

Callers: ``orchestrator.api_tools`` (the API connections), ``orchestrator
.data_tools`` and ``orchestrator._maf_mcp`` (the MCP servers). Fence:
``tests/unit/test_outside_failures.py``.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

from acb_common.brand import product_name
from acb_common.tool_refusals import REFUSED

__all__ = [
    "KINDS",
    "NO_NAME",
    "OutsideFailure",
    "failure_text",
    "kind_of_words",
    "next_step",
    "retry_after_seconds",
    "waiting_text",
    "what_happened",
]

#: The closed set of the failures of an outside system.
#:
#: * ``busy``: it took too many requests for now. A short wait helps.
#: * ``daily_limit``: its calls of the day are used up. No short wait helps.
#: * ``timed_out``: it did not answer.
#: * ``refused``: it answered with an error.
#: * ``needs_sign_in``: an admin must connect it again.
#: * ``not_allowed``: its sign-in may not do this.
#: * ``too_large``: its answer is too large.
#: * ``our_fault``: Metorite failed, and not the outside system.
KINDS: tuple[str, ...] = ("busy", "daily_limit", "timed_out", "refused", "needs_sign_in",
                          "not_allowed", "too_large", "our_fault")

#: The name of a system that the caller does not name.
NO_NAME = "the connected system"
#: The shape of a name: a short label or an id, and never a sentence.
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.&()/-]{0,59}")


@dataclass(frozen=True)
class OutsideFailure:
    """One failure of an outside system. Numbers and closed words only."""

    kind: str
    #: The requests that the platform sent. 0 when it sent none.
    tries: int = 1
    #: The seconds that the tries took, when there was more than one.
    seconds: int = 0
    #: The wait that the outside system asked for, or None.
    wait_s: int | None = None
    #: The HTTP status of the outside system, or None.
    status: int | None = None
    #: True when the limit is Metorite's own limit of calls to the system.
    ours: bool = False
    #: True for a WRITE with no answer (``timed_out`` only). It may have been
    #: done, so the text never asks for it again.
    may_have_run: bool = False

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError("the kind is not in the closed set")


# ── The Retry-After header ──────────────────────────────────────────────────


def retry_after_seconds(header: object, *, now: datetime | None = None) -> float | None:
    """The seconds that a ``Retry-After`` header asks for, or None.

    The header holds a number of seconds or an HTTP date (RFC 9110). A value
    that is not finite, is below zero or does not parse gives None, because
    ``asyncio.sleep(nan)`` never returns."""
    text = str(header or "").strip()
    if not text:
        return None
    try:
        wait = float(text)
    except ValueError:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        wait = max(0.0, (when - (now or datetime.now(UTC))).total_seconds())
    return wait if math.isfinite(wait) and wait >= 0 else None


# ── The kind of an error that an outside system wrote ───────────────────────

#: Words of an outside system that say "too many requests" (an MCP server).
#: Each line says that a limit of CALLS is reached. A bare ``rate_limit`` is
#: the name of an argument, "Corporate Limit" is the name of a field, and a
#: "row limit" is no limit of calls. So none of them counts.
_BUSY_WORDS = re.compile(
    r"""\btoo[ _-]?many[ _-]?requests\b
    | \b(?:http|status|code|error)[^a-z0-9]{0,4}429\b
    | \brate[ _-]?limit(?:ed|ing|error|[ _-]?(?:exceeded|reached))\b
    | \brate[ -]limits?(?::|\ (?:is|was|has\ been)\ (?:exceeded|reached|hit)\b)
    | \b(?:exceed(?:s|ed)?|over|hit|reached)\b[^.\n]{0,30}\brate[ -]limits?\b
    | \bapi\b[^.\n]{0,20}\blimit\ (?:is\ |was\ |has\ been\ )?(?:exceeded|reached)\b
    | \b(?:exceeded|reached)\ the\ maximum\b[^.\n]{0,30}\b(?:requests|calls)\b
    | \b\d[\d,]*\ (?:api\ )?(?:requests|calls)\ (?:per|each|a)\ (?:second|minute|hour|day)\b
    """, re.IGNORECASE | re.VERBOSE)
#: Words of a limit that ends soon, also when a limit of the day is beside it.
_SHORT_WORDS = re.compile(r"\bper[ _-]?(?:second|minute|hour)\b", re.IGNORECASE)
#: Words that say that the limit is the limit of the day.
_DAILY_WORDS = re.compile(
    r"\b(?:daily|per day|for the day)\b.{0,40}\b(?:limit|quota)\b"
    r"|\b(?:limit|quota)\b.{0,40}\b(?:daily|per day|for the day)\b"
    r"|\b\d[\d,]* (?:api )?(?:requests|calls) (?:per|each|a) day\b"
    # Zoho Books names its limit of the day with the code 45, and with no word
    # of it. The words of a limit of calls come first, so no other 45 counts.
    r"""|["']code\\?["']\s*:\s*["'\\]{0,2}45\b""", re.IGNORECASE)
#: The most characters that :func:`kind_of_words` reads.
_WORDS_MAX = 2_000


def kind_of_words(words: object, code: object = None) -> str | None:
    """``busy``, ``daily_limit`` or None, for the error *words* of an outside
    system and its numeric *code*. The words only CHOOSE the kind: no text of
    this module holds them.

    The words must say "too many requests" first. A "daily report" with a "row
    limit" is no limit of calls. A limit of a minute wins over one of a day,
    because the short wait is the one that helps now."""
    text = str(words or "")[:_WORDS_MAX]
    if code != 429 and not _BUSY_WORDS.search(text):
        return None
    day = _DAILY_WORDS.search(text) and not _SHORT_WORDS.search(text)
    return "daily_limit" if day else "busy"


# ── The three parts of the text ─────────────────────────────────────────────


def _named(name: object) -> str:
    """*name* when it has the shape of a name, else :data:`NO_NAME`."""
    text = " ".join(str(name or "").split())
    return text if _NAME.fullmatch(text) else NO_NAME


def _start(text: str) -> str:
    """*text* with its first letter in upper case. An id such as
    ``zoho_books`` stays as it is."""
    return text[:1].upper() + text[1:] if text == NO_NAME else text


def _duration(seconds: int | None) -> str:
    """The words of a wait: ``about 1 minute``, ``about 5 minutes``, ``about 3
    hours``, or ``a few minutes`` when the system names no wait."""
    if seconds is None:
        return "a few minutes"
    if seconds <= 90:
        return "about 1 minute"
    if seconds < 90 * 60:
        return f"about {math.ceil(seconds / 60)} minutes"
    return f"about {math.ceil(seconds / 3600)} hours"


def what_happened(name: object, failure: OutsideFailure) -> str:
    """The first part: one sentence that says what happened."""
    who = _named(name)
    starts = _start(who)
    us = product_name()
    status = f" (status {failure.status})" if isinstance(failure.status, int) else ""
    if failure.kind == "busy":
        return (f"{us} limits its own calls to {who}, and that limit is reached for now."
                if failure.ours else
                f"{starts} is busy, and it takes no more requests now{status}.")
    if failure.kind == "daily_limit":
        return (f"The calls to {who} that {us} allows for today are used up."
                if failure.ours else
                f"{starts} has a limit of calls for each day, and today's calls are used up.")
    return {
        "timed_out": f"{starts} did not answer.",
        "refused": f"{starts} answered with an error{status}.",
        "needs_sign_in": f"{starts} needs an admin to connect it again{status}.",
        "not_allowed": f"{starts} does not let this connection do that{status}.",
        "too_large": f"The answer of {who} is too large for one call.",
        "our_fault": f"{us} had a fault of its own, so it has no data of {who}.",
    }[failure.kind]


def _what_was_tried(failure: OutsideFailure) -> str:
    """The second part: one sentence that says what the platform tried."""
    us = product_name()
    if failure.may_have_run:
        return "It may have been done. Check before you do it again."
    if failure.tries > 1:
        return f"{us} tried {failure.tries} times over {max(1, failure.seconds)} seconds."
    if failure.tries < 1:
        return f"{us} sent no request."
    if failure.kind == "busy" and failure.wait_s is not None:
        return (f"It asked for a wait of {_duration(failure.wait_s)}, so {us} did not try "
                "again now.")
    return f"{us} tried one time."


#: What each ``Next:`` line says first, when a part of the data is missing.
_PARTS = ("Answer with each part that you have, and name the part that is missing. "
          "Do not guess the data.")


def _write_again(when: str) -> str:
    """The words of "later". Nothing of the chat runs later by itself, so no
    text may lead the model to promise it."""
    return f"Ask the member to write again {when}. You cannot start by yourself."


def next_step(name: object, failure: OutsideFailure, *, fix: str = "",
              member_can_fix: bool = False) -> str:
    """The third part: the ``Next:`` line. *fix* is one more sentence of the
    caller's own, and it comes first. *member_can_fix* is True when *fix*
    gives this member the way to sign in, so no line sends them to an admin."""
    who = _named(name)
    if failure.may_have_run:
        body = ("Read the item with a read tool, and tell the member what you find. If you "
                "cannot read it, tell the member that you do not know. Do not call this tool "
                "again before you know.")
    elif failure.kind == "busy":
        body = (f"Do not call it again in this answer. {_PARTS} Tell the member that {who} is "
                f"busy. {_write_again(f'in {_duration(failure.wait_s)}')}")
    elif failure.kind == "daily_limit":
        # Only our own limit names the time when it opens (00:00 UTC). The
        # ``Retry-After`` of an outside daily limit is not the end of its day.
        known = failure.ours and failure.wait_s is not None
        when = f"in {_duration(failure.wait_s)}" if known else "tomorrow"
        body = (f"Do not call it again in this answer. {_PARTS} Tell the member that the limit "
                f"is for today, and that it opens again {when}. Ask if a smaller part from "
                f"the data that you have is enough now. For the rest: {_write_again(when)}")
    elif failure.kind == "timed_out":
        body = (f"{_PARTS} Tell the member that {who} did not answer. "
                f"{_write_again('in a few minutes')}")
    elif failure.kind == "refused":
        body = f"{_PARTS} Tell the member that {who} gave an error."
    elif failure.kind == "needs_sign_in":
        body = f"Do not try again. {_PARTS}"
        if not member_can_fix:
            body += f" Tell the member that an admin must connect {who} again."
    elif failure.kind == "not_allowed":
        body = (f"Do not try again. {_PARTS} Tell the member that an admin of {who} can give "
                "this connection the right to do it.")
    elif failure.kind == "too_large":
        body = "" if fix else "Ask for a smaller part, or use a narrower filter."
    else:
        body = (f"{_PARTS} Tell the member that the fault is on our side. "
                f"{_write_again('in a few minutes')}")
    return " ".join(part for part in ("Next:", fix, body) if part)


def failure_text(name: object, failure: OutsideFailure, *, fix: str = "",
                 member_can_fix: bool = False) -> str:
    """The text that the model reads for *failure* of the system *name*."""
    return (f"{REFUSED} {what_happened(name, failure)} {_what_was_tried(failure)}\n"
            f"{next_step(name, failure, fix=fix, member_can_fix=member_can_fix)}")


def waiting_text(name: object, seconds: float) -> str:
    """The line that the member sees while the platform waits (the owner's
    words, 2026-12-10)."""
    return (f"{_start(_named(name))} is busy. I wait {max(1, math.ceil(seconds))} seconds and "
            "try again.")
