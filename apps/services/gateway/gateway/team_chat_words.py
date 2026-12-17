"""Do the member's words name a team chat that the member reads? (TC-3b, task 6037)

Spec: ``project-docs/specs/team_chats.md`` §6 and §7.4, done-when 1. The title
of a group loads the tool pack ``team-chats``, so "What happened in Dispatch?"
works with no word such as "WhatsApp group".

**Only a group that THIS member reads counts** (D271). :func:`names_a_group`
asks ``chat_read.readable_channels``, the one read rule. So the title of any
other group gives the answer of a word with no meaning, also to an owner and
to an admin. It never says which group matched, and no log line holds a title
or a word.

The executor asks it beside the load of the run
(``orchestrator.executor._named_packs``), for an org of ``TEAM_CHATS_ORGS``
only. It waits :data:`WAIT_S` at most. A slow database or a fault says no,
and the member still loads the pack with the words "team chat".

The module stands beside ``team_chat_mark.py`` and not in ``team_channels``,
because no module of that package opens a session.

Fences: ``tests/unit/test_team_chats_pack.py`` and
``tests/unit/test_team_chats_pack_r8.py``.
"""

from __future__ import annotations

import asyncio

from acb_common import get_logger
from acb_skills.team_chat_tools import plain_words

from gateway.db import tenant_session
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.flags import team_chats_allowed

_log = get_logger("gateway.team_chat_words")

#: The most seconds that a turn waits for the titles.
WAIT_S = 1.0
#: The most characters of the member's words that count. A pasted text can be long.
WORDS_MAX = 8_000
#: The shortest title that counts. "HR" in a sentence is no group.
TITLE_MIN = 3


async def names_a_group(organization_id: str, member: str, words: str) -> bool:
    """True when *words* hold the whole title of a group that *member* reads.

    The org and the member come from the run boundary, never from a request
    field (R5). It never raises, except for a cancel of the run."""
    if not team_chats_allowed(organization_id):
        return False
    said = plain_words(str(words or "")[:WORDS_MAX])
    if not said:
        return False
    try:
        async with asyncio.timeout(WAIT_S), tenant_session(organization_id) as db:
            titles = [c.title for c in await readable_channels(db, member)]
    except Exception as exc:  # the class only: a database error holds the values
        _log.warning("team_chat.titles_unread", error_type=type(exc).__name__)
        return False
    named = (plain_words(title) for title in titles)
    return any(len(t) >= TITLE_MIN and f" {t} " in f" {said} " for t in named)
