"""Who is in a chat, from the chat (PAR-11 part b, Metorite task 4013).

Spec: ``project-docs/specs/chat_parity.md`` §6.4, "PAR-11 part b", and §7
item 15 (the five owner decisions of 2026-11-28, answer 66e7b392). The share
sheet and the room rail of a chat read who is in the chat, add a person,
change a role, remove a person or leave, set what a new person reads, and
add or remove an agent. Eight tools do the same from the chat:

* :func:`chat_room` reads the room of a chat (``GET /chat/sessions/{id}/room``).
* :func:`share_directory` reads the people of the organization that a chat
  can add (``GET /chat/directory``).
* :func:`share_chat` adds ONE named person of the directory
  (``POST /chat/sessions/{id}/participants``).
* :func:`change_chat_role` sets a role (``PATCH .../participants/{subject}``).
* :func:`remove_from_chat` removes a person, or the member leaves
  (``DELETE .../participants/{subject}``).
* :func:`set_chat_history` sets what a new person reads
  (``PATCH /chat/sessions/{id}/room`` with ``history_visibility`` alone).
* :func:`add_chat_agent` and :func:`remove_chat_agent` add or remove an
  agent that answers when someone mentions it (``POST .../agents`` with the
  role ``mentioned`` alone, ``DELETE .../agents/{name}``).

The rules:

* **The route decides.** Each tool sends the route of the room over HTTP as
  the verified member of the run, through ``chat_pin_tools._send``, the one
  sender of the chat list tools. No tool opens a database session or writes
  a Redis key. The body names no member and no org (R5).
* **Only from the member's own solo chat, on a chat that the member names
  (decision 1).** Each tool refuses in a shared room, in a WhatsApp run and
  in a run with no verified member (``chat_thread_tools._member_or_refusal``).
  A chat id is only a key: the tool finds it in the member's own chat list
  first. No write acts on the chat of this run, so "leave" never works inside
  the chat that it leaves.
* **The owner role is never given and never taken (decision 2).** A role is
  ``member`` or ``viewer``. A write never changes or removes a row whose role
  is ``owner``, the member's own row too.
* **Only a named person of the directory (decision 3).** A share names one
  person. The tool finds that person in ``GET /chat/directory`` first, and
  sends the address that the directory gives. A group, the whole
  organization, the member and an address that the directory does not list
  get plain words and no request.
* **The fields of the UI, and no more.** A share sends ``subject`` and
  ``role``. A role change sends ``role``. A history change sends
  ``history_visibility`` alone, never ``visibility`` or ``floor_mode``. An
  agent add sends ``agent_name`` and the role ``mentioned``, never
  ``primary``, which would replace the agent of the chat.
* **ONE server-built card for EVERY write.** Each write reads the chat list
  and the room first, builds its card from what the server answered, and
  shows it bound to the member (``responder``), deny by default. Only an
  approve sends. After the approve it reads the room again, and sends nothing
  when the room changed. Each add card says in plain words whether the
  person reads the whole chat or only from now on (decision 4).
* **A chat that read mail adds nobody (decision 4).** Each write says
  ``open_world=True``, so a held chat drops it also while
  ``HELD_CARD_WRITES_ORGS`` is empty. ``org-admin`` is in
  ``egress.HELD_WRITE_OWNERS``, so the owner rule drops it while that switch
  names the org. A missing mark does not prove that a chat read no mail, so
  each write also refuses at call time unless :func:`_write_held` finds a
  pack call of the main chat whose mark reads clear. It fails closed.
* **Text of other people is data.** A name, a title and an agent name can be
  the text of another member. Each read puts that text in ONE
  ``UntrustedFrame`` block. A name with a character that no person sees is
  refused before any card (``hidden_text``).
* **Dark.** The tools join the pack ``chat-threads`` of ``org-admin``. The
  pack is in no ``FOLLOWS`` entry, so it is off until the owner names it in
  the pack list of the box.

Fence: ``tests/unit/test_chat_room_tools.py``, and
``tests/unit/test_chat_room_tools_r8.py`` (R8).
"""

from __future__ import annotations

import re
from typing import Any

from acb_common import get_logger
from acb_common.brand import branded, product_name
from acb_common.name_match import exact_words, name_parts
from acb_common.paging import paged

from acb_skills import chat_pin_tools as _pin
from acb_skills import chat_thread_tools as _ct
from acb_skills.memory_tools import run_member_address
from acb_skills.tool_annotations import annotate

__all__ = [
    "CHAT_ROOM_TOOLS",
    "add_chat_agent",
    "change_chat_role",
    "chat_room",
    "remove_chat_agent",
    "remove_from_chat",
    "set_chat_history",
    "share_chat",
    "share_directory",
]

_log = get_logger("acb_skills.chat_room_tools")

#: The gateway routes. A package must not import the gateway, so the paths
#: are text here. ``test_chat_parity.py`` reads them from this source.
AGENTS_LIST_PATH = "/agent"

#: The pack-only owner whose scope a pack call of these tools binds.
OWNER = "org-admin"
#: The roles that a chat write may give (decision 2). The UI names them.
ROLES = ("member", "viewer")
#: The two answers of what a new person reads, as the route takes them.
HISTORY = ("full", "since_join")
#: The longest text of a person or an agent that a tool takes.
MAX_PERSON_CHARS = 200
#: The most people of one answer of ``GET /chat/directory``. Such an answer can leave somebody out.
DIRECTORY_MAX = 100
#: The most words of one name that the search of a person sends, one after the other.
MAX_NAME_WORDS = 4
MAX_AGENT_CHARS = 64
#: The people of one page of the directory, by default and at most. The route
#: itself answers at most 100 people.
DEFAULT_PEOPLE = 25
MAX_PEOPLE = 50
#: The most characters of the text of a card. ``ask_tools.request_confirmation``
#: cuts a longer text, so a longer card shows nothing.
CARD_DETAIL_MAX = 500
#: An agent name as the registry writes it.
_AGENT_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

_ROLE_ALIASES = {"member": "member", "contributor": "member", "viewer": "viewer",
                 "watcher": "viewer", "reader": "viewer"}
_HISTORY_ALIASES = {"full": "full", "whole": "full", "all": "full", "everything": "full",
                    "since_join": "since_join", "since join": "since_join",
                    "from join": "since_join", "from now": "since_join"}
#: The words of the UI for each role (``ShareSheet.tsx``, ``ROLE_COPY``).
ROLE_WORDS = {
    "owner": "Owner. They can add people, change the settings and delete the chat",
    "member": "Contributor. They can send messages and stop runs",
    "viewer": "Watcher. This role reads the chat and does not send",
}
ROLE_LABEL = {"owner": "Owner", "member": "Contributor", "viewer": "Watcher"}
#: What a new person reads, in plain words (decision 4).
HISTORY_WORDS = {
    "full": "They read the whole chat, also each message from before they join.",
    "since_join": "They read only the messages from now on, and no message from before.",
}

_HELD = (branded("Nothing changed. The chat changes who is in a chat only from your own main chat "
         "of Metorite, before that chat reads any email. Use Share in the chat that you "
         "want to change."))
_NO_ID = ("Send the id of a chat from your chat list. The chat does not change the chat "
          "that it runs in. Nothing changed.")
_THIS_CHAT = ("This tool does not change the chat that it runs in. Use Share in this chat, "
              "or ask from another chat of yours. Nothing changed.")
_BAD_ROLE = ("A role is Contributor (member) or Watcher (viewer). The chat never gives or "
             "takes the Owner role. Nothing changed.")
_OWNER_ROLE = ("The chat never gives or takes the Owner role. An owner does that in Share. "
               "Nothing changed.")
_BAD_HISTORY = ("Say full for the whole chat, or since_join for only the messages from when "
                "a person joins. Nothing changed.")
_NO_PERSON = "Send the name or the address of one person of your organization. Nothing changed."
_NOT_GROUP = ("The chat adds only one named person from the directory of your organization. "
              "It does not add a group or the whole organization. Use Share in that chat. "
              "Nothing changed.")
_NOT_IN_DIRECTORY = ("The directory of your organization holds no active person with that "
                     "name or address. The chat adds only a person of the directory. "
                     "Nothing changed.")
_MANY = ("More than one person of the directory has that name. Send the address of the "
         "person. Nothing changed.")
_TOO_COMMON = ("Too many people of the directory have a name like that. Send the address of the "
               "person. Nothing changed.")
_SELF = "You are in the chat already. Nothing changed."
_ALREADY_IN = ("That person is in the chat already. Change the role with change_chat_role. "
               "Nothing changed.")
_NOT_IN_ROOM = ("The chat holds no person or group with that name or address. Read the room "
                "first. Nothing changed.")
_MANY_IN_ROOM = ("More than one row of the chat matches that name or address. Send the address of "
                 "the person, or use Share in that chat. Nothing changed.")
_NO_TURNS = "The chat has no message yet. Send a message in it first. Nothing changed."
_NOT_OWNER = ("Only an owner of the chat adds people, changes roles and removes people. "
              "Nothing changed.")
_NOT_MANAGER = ("Only an owner of the chat changes what new people read and adds or removes "
                "agents. Nothing changed.")
_SAME_ROLE = "That person already has that role. Nothing changed."
_SAME_HISTORY = "The chat already has that setting. Nothing changed."
_LEAVE_OWNER = ("You are an owner of that chat, and the chat never takes the Owner role. "
                "Hand the chat over in Share, then leave there. Nothing changed.")
_LEAVE_NO_ROW = ("You are in that chat through a group or the organization, so you cannot "
                 "leave it alone. Ask an owner. Nothing changed.")
_LEAVE_ME = 'To leave a chat, send "me" as the person. Nothing changed.'
_BAD_AGENT = "Send the name of an agent as the agent list shows it. Nothing changed."
_NO_AGENT = "No agent that you can use has that name. Nothing changed."
_AGENT_IN = "That agent is in the chat already. Nothing changed."
_AGENT_NOT_IN = "That agent is not in the chat. Nothing changed."
_AGENT_PRIMARY = ("That agent answers by default in the chat, and the chat does not remove "
                  "it. Nothing changed.")
_MIXED_CASE = ("The address of that person has capital letters. A chat that Share adds such "
               "an address to does not open for that person, so the chat adds nobody. Ask "
               "your admin. Nothing changed.")
_TARGET_MARKED = ("That chat read text from outside senders, such as an email. The chat does "
                  "not let more people or agents read it. Use Share in the app. Nothing "
                  "changed.")
_TOO_MANY = ("The chat has too many people and groups to show on one card. Use Share in "
             "that chat. Nothing changed.")
_TOO_LONG = ("The card cannot show this change whole, because a name or an address is too "
             "long. Use Share in that chat. Nothing changed.")
_CHANGED = ("The chat changed after the card showed, so nothing was sent. Read the room "
            "again, then ask again.")
_UNREAD = "The chat did not answer. Nothing changed. Try again."
_SHAPE = "The chat answered in a shape that this tool cannot read. Nothing changed."
_GONE = "The chat is not open to you now. Nothing changed."
_FORBIDDEN = ("Nothing changed. Your account cannot change this chat. Ask an owner of "
              "the chat.")
_NO_ANSWER = "Nothing changed. The chat did not answer. Try again, or use Share in the chat."

_ROOM_NOTE = ("The block holds the room of the chat. Other members can write the title and "
              "their names.")
_DIRECTORY_NOTE = ("The block holds the people of your organization. Each person writes "
                   "their own name.")
_RELOAD = " The chat shows the change after you reload the page or open it again."

#: The act of a card that did nothing, for ``ask_tools.card_not_done_text``.
_NOT_DONE = {
    "share": "Nobody was added.",
    "role": "The role stays.",
    "remove": "Nobody was removed.",
    "leave": "You stay in the chat.",
    "history": "The setting stays.",
    "add_agent": "No agent was added.",
    "remove_agent": "The agent stays.",
}


# ── The hold of a write (decision 4) ────────────────────────────────────────


async def _write_held() -> bool:
    """True when this run may not change who is in a chat. STRICT.

    A missing mark does not prove that a chat read no mail: in a top-level
    run of an agent that reads stranger text, nothing marks the session. So
    a write acts ONLY when each test below passes, and any fault refuses:

    1. The run is a pack call. ``egress.PACK_CALL_KEY`` is True, and
       ``tool_packs.PACK_RUN_KEY`` names a run key. Only
       ``tool_packs.owner_scope`` sets the first, inside the pack tool of
       ``orchestrator._tool_injection._pack_call``, after that tool checked
       the run key that the executor minted. Packs load only in the stream
       run of the orchestrator, in the member's own solo web chat
       (``executor._start_pack_turn``). A run of another agent, a sub-run, a
       batch run and a direct call of the tool bind no such key.
    2. The scope names :data:`OWNER` as the agent.
    3. The run may send (``egress.no_egress_for_this_run``), it is in no
       covered chain, it is no batch run, and it delivers to no parent.
    4. This process did not see the session marked
       (``egress.read_untrusted_answer``), and the answer that the run
       boundary bound is not marked (``egress.chat_marked_now``, which reads a
       missing answer as marked).
    5. The frame names a tenant and a session.
    6. The mark of the session is clear. ``session_mark_state`` with
       ``fail_closed=True`` reads a fault of the mark store as unknown. A
       pack call of a tool that reads mail marks the session before its body
       runs (``tool_packs.marks_chat``), and a hand-off to the email agent
       marks it before the sub-run starts.

    It does not read ``HELD_CARD_WRITES_ORGS``, so it refuses with the switch
    empty and with the switch set. No tool argument reaches it."""
    try:
        from acb_common.db import current_tenant

        from acb_skills import egress
        from acb_skills.tool_packs import PACK_RUN_KEY
        from acb_skills.write_artifact import DELIVER_TO, artifact_context
    except ImportError:
        return True
    try:
        ctx = artifact_context() or {}
        if ctx.get(egress.PACK_CALL_KEY) is not True or not str(ctx.get(PACK_RUN_KEY) or ""):
            return True
        if str(ctx.get("agent_name") or "") != OWNER:
            return True
        if (egress.no_egress_for_this_run() or egress.covered_chain()
                or ctx.get("batch_thread") is True or ctx.get(DELIVER_TO)):
            return True
        if egress.read_untrusted_answer() or egress.chat_marked_now():
            return True
        if not str(ctx.get("session_id") or "") or not str(current_tenant() or ""):
            return True
        state = await egress.session_mark_state(fail_closed=True)
        return state != egress.MARK_CLEAR
    except Exception:  # fail closed: the write refuses
        return True


async def _target_marked(cid: str) -> bool:
    """True when the chat *cid* itself read outside text: its own session mark
    is not clear (decision 4, the reading of the coordinator of 2026-11-29). A
    write that widens who reads a chat refuses then, because a new reader would
    read that text. It reads the mark store for *cid* in the bound tenant, with
    ``fail_closed=True``, so a fault of the store reads as marked."""
    try:
        from acb_skills import egress

        ctx = {"session_id": cid, "batch_thread": False}
        return await egress.session_mark_state(ctx, fail_closed=True) != egress.MARK_CLEAR
    except Exception:  # fail closed
        return True


# ── Small helpers ───────────────────────────────────────────────────────────


def _in_words(text: str, cid: str = "") -> str:
    """*text* in the words of a team chat, when the chat of this run read one,
    or the chat *cid* (TC-3a, ``egress.in_words_of_mark``). It picks words only."""
    from acb_skills.egress import in_words_of_mark

    return in_words_of_mark(text, {"session_id": cid} if cid else None)


def _refusal(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, **extra}


def _shown(value: Any, width: int = 80) -> str:
    """A title on a card: one line, in quotes, with no hidden character and no
    quote of its own, so the text cannot close the quotes."""
    return '"' + " ".join(_ct._line(value or "", width).replace('"', " ").split()) + '"'


#: The characters that a name on a card loses. A name with an ``@`` could look
#: like an address, and a bracket or a quote could close the address of the
#: server.
_NAME_DROPS = str.maketrans({c: " " for c in '@()"'})


def _name(value: Any, width: int = 60) -> str:
    """A display name on a card: one line, no hidden character, and no ``@``,
    bracket or quote. A card shows it after the address of the server."""
    text = " ".join(_ct._line(value or "", width).translate(_NAME_DROPS).split())
    return text or "no name"


def _role_of(raw: Any) -> tuple[str, str]:
    """``(role, "")`` or ``("", the refusal)``. Never ``owner``."""
    text = str(raw or "").strip().lower()
    if text == "owner":
        return "", _OWNER_ROLE
    role = _ROLE_ALIASES.get(text)
    return (role, "") if role else ("", _BAD_ROLE)


def _target(raw: Any) -> tuple[str, str]:
    """``(chat id, "")`` or ``("", the refusal)`` for a write. A write needs a
    chat id, and never acts on the chat of this run (decision 1)."""
    text = str(raw or "").strip()
    if not text or text.lower() in ("this", "this chat", "current"):
        return "", _NO_ID
    cid, bad = _ct._chat_id(text)
    if bad:
        return "", bad
    if cid == _pin._session():
        return "", _THIS_CHAT
    return cid, ""


def _route_refusal(status: int, body: Any) -> dict[str, Any]:
    """The plain words of a write that the route refused."""
    detail = _pin._detail(body)
    if status == 404:
        return _refusal(_GONE, status=404)
    if status in (400, 409, 422):
        return _refusal(f"Nothing changed. {detail}" if detail else _NO_ANSWER, status=status)
    if status == 403:
        return _refusal(_FORBIDDEN, status=403)
    if status == 503:
        return _refusal(detail or _NO_ANSWER, status=503)
    return _refusal(_NO_ANSWER, status=status)


# ── The reads ───────────────────────────────────────────────────────────────


async def _room(member: str, cid: str) -> tuple[dict[str, Any] | None, str]:
    """The room of the chat *cid*, as the route answers it, or ``(None, the
    refusal)``."""
    status, body = await _pin._send("GET", f"/chat/sessions/{_ct._q(cid)}/room", member)
    if status == 0:
        return None, _UNREAD
    if status == 404:
        return None, _GONE
    if status == 403:
        return None, _FORBIDDEN
    if status != 200:
        return None, _NO_ANSWER
    if (not isinstance(body, dict) or not isinstance(body.get("you"), dict)
            or not isinstance(body.get("participants"), list)
            or not isinstance(body.get("agents"), list)
            or not isinstance(body.get("settings"), dict)):
        return None, _SHAPE
    return body, ""


def _parts(room: dict[str, Any]) -> list[dict[str, Any]]:
    return [p for p in room.get("participants") or []
            if isinstance(p, dict) and isinstance(p.get("subject"), str)]


def _agents(room: dict[str, Any]) -> list[dict[str, Any]]:
    return [a for a in room.get("agents") or []
            if isinstance(a, dict) and isinstance(a.get("agentName"), str)]


def _history(room: dict[str, Any]) -> str:
    value = str((room.get("settings") or {}).get("historyVisibility") or "full")
    return value if value in HISTORY else "full"


def _snapshot(room: dict[str, Any] | None) -> tuple[Any, ...]:
    """What a card of a room must still match when the member answers."""
    if room is None:
        return (None,)
    you = room.get("you") or {}
    settings = room.get("settings") or {}
    return (
        room.get("exists"), room.get("title"),
        tuple(sorted((str(p.get("subject")).lower(), str(p.get("role")),
                      str(p.get("status") or ""), bool(p.get("addedBy")))
                     for p in _parts(room))),
        tuple(sorted((str(a.get("agentName")), str(a.get("role"))) for a in _agents(room))),
        settings.get("visibility"), settings.get("historyVisibility"),
        you.get("role"), you.get("canInvite"), you.get("canManage"),
    )


async def _chat_of(member: str, cid: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None,
                                                  str]:
    """``(the list row, the room, "")`` of a chat of the member's own list, or
    ``(None, None, the refusal)``. A chat that the list does not hold gets
    no room read."""
    rows, why = await _ct._list(member)
    if rows is None:
        return None, None, why
    row = _ct._find(rows, cid)
    if row is None:
        return None, None, _ct._NOT_IN_LIST
    room, why = await _room(member, cid)
    if room is None:
        return None, None, why
    return row, room, ""


def _title(row: dict[str, Any], room: dict[str, Any]) -> str:
    return _shown(room.get("title") or row.get("title") or "New chat", 60)


@annotate(read_only=True, idempotent=True, open_world=False)
async def chat_room(chat_id: str = "") -> dict[str, Any]:
    """Read who is in a chat of your chat list: the people, their roles, the agents and what a new person reads. It changes nothing.

    Args:
        chat_id: the id of the chat from the chat list. Empty is this chat.
    """
    member, refused = _ct._member_or_refusal()
    if refused:
        return _refusal(refused)
    cid, bad = _ct._chat_id(chat_id)
    if bad:
        return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    you = room.get("you") or {}
    shown = {
        "chat": _ct._line(room.get("title") or row.get("title") or "New chat"),
        "this_chat": cid == _pin._session(),
        "people": [{"subject": _ct._line(p.get("subject"), 320),
                    "name": _ct._line(p.get("displayName") or p.get("subject")),
                    "kind": _ct._line(p.get("kind"), 12),
                    "role": ROLE_LABEL.get(str(p.get("role")), "Watcher"),
                    "active": str(p.get("status") or "active") == "active"}
                   for p in _parts(room)],
        "agents": [{"name": _ct._line(a.get("agentName"), MAX_AGENT_CHARS),
                    "answers": "by default" if a.get("role") == "primary" else "when mentioned"}
                   for a in _agents(room)],
        "new_people_read": ("the whole chat" if _history(room) == "full"
                            else "only from when they join"),
        "open_to_the_organization": str((room.get("settings") or {}).get("visibility")) == "org",
        "your_role": ROLE_LABEL.get(str(you.get("role")), "none"),
        "you_can_add_people": you.get("canInvite") is True,
        "you_can_change_settings": you.get("canManage") is True,
    }
    block, frame = _ct._block("CHAT ROOM", shown)
    return {"ok": True, "room": block, "people": len(shown["people"]),
            "note": frame.note(_ROOM_NOTE)}


def _people(body: Any) -> list[dict[str, Any]] | None:
    """The people of a directory answer, or None for a shape that is wrong.
    Groups are left out: the chat adds only a person (decision 3)."""
    if not isinstance(body, dict) or not isinstance(body.get("people"), list):
        return None
    return [p for p in body["people"] if isinstance(p, dict) and p.get("kind") == "person"
            and run_member_address(p.get("subject")) is not None]


async def _named(member: str, text: str) -> tuple[list[dict[str, Any]] | None, str]:
    """The people of the directory that *text* can name: each one that :func:`_match` can take.

    The route finds one part of a name, and an accent does not count there. An apostrophe does. So a
    name goes as its longest word, and "O'Brien" finds the one with the curly apostrophe too (task
    7548). Each word stands in each name that fits. So one answer that is not full holds them all,
    and a full one tries the next word. With only full answers, a second person can be missing.
    One person at most has an address, so an address takes each answer."""
    if run_member_address(text) is not None:
        return await _directory(member, text)
    parts = name_parts(text)
    for words in sorted(dict.fromkeys(parts), key=len, reverse=True)[:MAX_NAME_WORDS] or [text]:
        people, full, why = await _search(member, words)
        if not full:
            return people, why
    return None, _TOO_COMMON


async def _directory(member: str, words: str) -> tuple[list[dict[str, Any]] | None, str]:
    people, _full, why = await _search(member, words)
    return people, why


async def _search(member: str, words: str) -> tuple[list[dict[str, Any]] | None, bool, str]:
    """``(the people, True when the answer is full, "")``, or ``(None, False, the refusal)``."""
    status, body = await _pin._send("GET", f"/chat/directory?q={_ct._q(words)}", member)
    if status == 0:
        return None, False, _UNREAD
    if status == 403:
        return None, False, _FORBIDDEN
    if status != 200:
        return None, False, _NO_ANSWER
    people = _people(body)
    if people is None:
        return None, False, _SHAPE
    return people, len(body["people"]) >= DIRECTORY_MAX, ""


@annotate(read_only=True, idempotent=True, open_world=False)
async def share_directory(query: str = "", offset: int = 0,
                          limit: int = DEFAULT_PEOPLE) -> dict[str, Any]:
    """Read the people of your organization that a chat can add: the name and the address of each. It changes nothing.

    Args:
        query: words of the name or the address. Empty lists the first people.
        offset: the first row of the page.
        limit: the rows of one page.
    """
    member, refused = _ct._member_or_refusal()
    if refused:
        return _refusal(refused)
    words = " ".join(str(query or "").split())
    hidden = _ct._hidden(words)
    if hidden is not None:
        return hidden
    if len(words) > MAX_PERSON_CHARS or not words.isprintable():
        return _refusal(_ct._BAD_FILTER)
    people, why = await _directory(member, words)
    if people is None:
        return _refusal(why)
    page = paged(people, offset, limit, default=DEFAULT_PEOPLE, maximum=MAX_PEOPLE,
                 noun="people")
    rows = [{"address": _ct._line(p.get("subject"), 320),
             "name": _ct._line(p.get("displayName") or p.get("subject"))}
            for p in page.items]
    block, frame = _ct._block("ORGANIZATION DIRECTORY", rows)
    return {"ok": True, "people": block, "total": page.total, "shown": len(rows),
            "page": page.line, "note": frame.note(_DIRECTORY_NOTE)}


# ── The cards ───────────────────────────────────────────────────────────────


async def _card(act: str, title: str, detail: str, member: str, cid: str,
                room: dict[str, Any]) -> dict[str, Any] | None:
    """ONE card, then a second read of the room. None when the write may go,
    else the answer: the card did nothing, or the room changed. A card that
    the card seam would cut shows nothing: the member must read it whole."""
    if len(detail) > CARD_DETAIL_MAX:
        return _refusal(_TOO_LONG)
    if not await _ct._approved(title, detail, member):
        from acb_skills import ask_tools

        return _refusal(ask_tools.card_not_done_text(_NOT_DONE[act]))
    again, why = await _room(member, cid)
    if again is None:
        return _refusal(why, decision="approved")
    if _snapshot(again) != _snapshot(room):
        return _refusal(_CHANGED, decision="approved")
    return None


async def _write(act: str, method: str, path: str, member: str,
                 body: dict[str, Any] | None = None) -> tuple[int, Any]:
    status, answer = await _pin._send(method, path, member, body)
    _log.info("chat_room_tool.sent", act=act, status=status)
    return status, answer


async def _start(chat_id: Any) -> tuple[str, str, dict[str, Any] | None]:
    """The common start of each write: ``(member, chat id, None)``, or a
    refusal as the last item. The hold refuses before any request."""
    member, refused = _ct._member_or_refusal()
    if refused:
        return "", "", _refusal(refused)
    if await _write_held():
        return "", "", _refusal(_in_words(_HELD))
    cid, bad = _target(chat_id)
    if bad:
        return "", "", _refusal(bad)
    return member, cid, None


def _person_text(raw: Any) -> tuple[str, str]:
    """``(the text of a person, "")`` or ``("", the refusal)``."""
    text = str(raw or "").strip()
    hidden = _ct._hidden(text)
    if hidden is not None:
        return "", str(hidden["error"])
    if not text or len(text) > MAX_PERSON_CHARS or not text.isprintable():
        return "", _NO_PERSON
    lower = text.lower()
    if lower in ("org", "everyone", "everybody", "all", "the organization",
                 "the whole organization", "my organization") or lower.startswith("group:"):
        return "", _NOT_GROUP
    return text, ""


def _match(entries: list[dict[str, Any]], text: str, key: str,
           name: str) -> list[dict[str, Any]]:
    """The entries whose address equals *text*, or else whose whole name has the words of it. Case,
    an accent and the order of the words do not count, and each sign, such as an apostrophe, only
    ends a word. So the caller sees two people with near names (task 7548). A name with no letter
    must be equal."""
    address = run_member_address(text)
    if address is not None:
        return [e for e in entries if str(e.get(key) or "").lower() == address.lower()]
    wanted = exact_words(text)
    if not wanted:
        return [e for e in entries if str(e.get(name) or "").strip().casefold() == text.casefold()]
    return [e for e in entries if exact_words(str(e.get(name) or "")) == wanted]


# ── share_chat ──────────────────────────────────────────────────────────────


def _pick_person(member: str, room: dict[str, Any], people: list[dict[str, Any]],
                 text: str) -> tuple[str, str, str]:
    """``(address, name, "")`` of the one person of the directory that *text*
    names, or ``("", "", the refusal)`` (decision 3)."""
    found = _match(people, text, "subject", "displayName")
    if not found:
        return "", "", _NOT_IN_DIRECTORY
    if len(found) > 1:
        return "", "", _MANY
    address = str(found[0].get("subject")).strip()
    subject = address.lower()
    if subject == member.lower():
        return "", "", _SELF
    if any(str(p.get("subject")).lower() == subject for p in _parts(room)):
        return "", "", _ALREADY_IN
    if address != subject:
        # The route writes the subject in lower case, and the room rule
        # compares the exact address of the reader. Such a person could not
        # open the chat after the share.
        return "", "", _MIXED_CASE
    name = str(found[0].get("displayName") or subject)
    hidden = _ct._hidden(name)
    if hidden is not None:
        return "", "", str(hidden["error"])
    return subject, name, ""


def _share_card(subject: str, name: str, role: str, row: dict[str, Any],
                room: dict[str, Any]) -> str:
    """The text of the card of a share. It says what the person reads
    (decision 4): the route writes a join mark for the new row, so
    ``since_join`` limits that person, and ``full`` does not."""
    detail = (f"Add {subject} ({_name(name)}) to {_title(row, room)}. "
              f"Role: {ROLE_WORDS[role]}. {HISTORY_WORDS[_history(room)]} "
              f"{product_name()} deletes the summary of this chat that it keeps for you, because the "
              "chat is no longer yours alone.")
    if role == "viewer":
        detail += _send_note(room, None)
    if str((room.get("settings") or {}).get("visibility") or "private") == "private":
        detail += " The chat becomes a shared chat."
    return detail + " A shared chat uses only what each person in it may use."


@annotate(read_only=False, idempotent=False, open_world=True)
async def share_chat(chat_id: str, person: str, role: str = "member") -> dict[str, Any]:
    """Add one named person of your organization's directory to a chat of your chat list, after one card. Only an owner of the chat can.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        person: the name or the address of one person of the directory.
        role: member (Contributor) or viewer (Watcher). Never owner.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    picked, bad = _role_of(role)
    if bad:
        return _refusal(bad)
    text, bad = _person_text(person)
    if bad:
        return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    if room.get("exists") is not True:
        return _refusal(_NO_TURNS)
    if (room.get("you") or {}).get("canInvite") is not True:
        return _refusal(_NOT_OWNER)
    people, why = await _named(member, text)
    if people is None:
        return _refusal(why)
    subject, name, why = _pick_person(member, room, people, text)
    if why:
        return _refusal(why)
    if await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid))
    detail = _share_card(subject, name, picked, row, room)
    stopped = await _card("share", "Share this chat?", detail, member, cid, room)
    if stopped is not None:
        return stopped
    if await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid), decision="approved")
    again, why = await _named(member, text)
    if again is None:
        return _refusal(why, decision="approved")
    if [str(p.get("subject")).lower() for p in _match(again, text, "subject",
                                                      "displayName")] != [subject]:
        return _refusal(_CHANGED, decision="approved")
    status, body = await _write("share", "POST", f"/chat/sessions/{_ct._q(cid)}/participants",
                                member, {"subject": subject, "role": picked})
    if status != 200:
        return _route_refusal(status, body)
    return {"ok": True, "shared": True, "decision": "approved", "role": ROLE_LABEL[picked],
            "answer": f"Added the person to the chat as a {ROLE_LABEL[picked]}." + _RELOAD}


# ── change_chat_role and remove_from_chat ───────────────────────────────────


def _in_room(room: dict[str, Any], text: str) -> tuple[dict[str, Any] | None, str]:
    """The one participant of *room* that *text* names, or ``(None, the
    refusal)``. A row of a group or of the organization matches by its
    subject or its name too."""
    parts = _parts(room)
    found = [p for p in parts if str(p.get("subject")).lower() == text.lower()]
    if not found:
        # Signs count in the name of a group: "C#" is not "C++". An address names no group.
        rooms = [p for p in parts if str(p.get("subject")).lower().startswith("group:")
                 or str(p.get("subject")).lower() == "org"]
        found = (_match([p for p in parts if p not in rooms], text, "subject", "displayName")
                 + [p for p in rooms if str(p.get("displayName") or "").strip().casefold()
                    == text.casefold() and run_member_address(text) is None])
    if not found:
        return None, _NOT_IN_ROOM
    # Two near names come before the owner check, else an owner gives a false reason.
    if len({str(p.get("subject")).lower() for p in found}) > 1:
        return None, _MANY_IN_ROOM
    # Each row whose subject equals the match with no case counts. One owner
    # among them refuses (decision 2), and two rows refuse too.
    same = [p for p in parts
            if str(p.get("subject")).lower() == str(found[0].get("subject")).lower()]
    if any(str(p.get("role")) == "owner" for p in [*found, *same]):
        return None, _OWNER_ROLE
    if len(found) > 1 or len(same) > 1:
        return None, _MANY_IN_ROOM
    return found[0], ""


def _who(part: dict[str, Any], member: str = "") -> str:
    """A participant on a card: the subject of the server first, then the name
    with no ``@``, bracket or quote."""
    subject = str(part.get("subject"))
    if subject == "org":
        return "the row of the whole organization"
    name = _name(part.get("displayName") or subject)
    if subject.startswith("group:"):
        return f"the group {subject} ({name})"
    if member and subject.lower() == member.lower():
        return f"you ({subject})"
    return f"{subject} ({name})"


def _org_row(room: dict[str, Any]) -> dict[str, Any] | None:
    return next((p for p in _parts(room) if p.get("subject") == "org"), None)


def _groups(room: dict[str, Any], leave_out: str = "") -> list[dict[str, Any]]:
    return [p for p in _parts(room) if str(p.get("subject")).startswith("group:")
            and p.get("subject") != leave_out]


def _paths(room: dict[str, Any], leave_out: str) -> tuple[str, bool, list[str], list[str]]:
    """Each path that still holds a person after the row *leave_out* goes, as
    ``resolve_room_access`` folds them: the most capable matching row wins.

    Returns ``(the source that holds EVERY member, whether it lets them send,
    the groups that may hold them, the groups of those that let a person
    send)``. The source is the row of the whole organization or the
    visibility ``org``, or "" when neither holds. A group row holds only its
    own members, so the card can say only "if the group holds them"."""
    org_open = str((room.get("settings") or {}).get("visibility")) == "org"
    org = _org_row(room) if leave_out != "org" else None
    source = ("the row of the whole organization stays" if org is not None
              else "the chat is open to the whole organization" if org_open else "")
    sends = org is not None and str(org.get("role")) in ("owner", "member")
    groups = _groups(room, leave_out)
    return (source, sends, [_who(g) for g in groups],
            [_who(g) for g in groups if str(g.get("role")) in ("owner", "member")])


def _access_words(room: dict[str, Any], leave_out: str, *, you: bool = False) -> str:
    """The sentences of what a person still reads and sends after the row
    *leave_out* goes. Read and send are each true when ANY path that stays
    gives them, so no sentence says "cannot" while a path can still give it."""
    they, them = ("you", "you") if you else ("they", "them")
    cap = they.capitalize()
    source, sends, groups, send_groups = _paths(room, leave_out)
    if source and sends:
        return f" But {source}, so {they} can still open it, read it and send in it."
    if source:
        words = f" But {source}, so {they} can still open it and read it."
        if send_groups:
            return words + (f" {cap} can send in it only if {', '.join(send_groups)} holds "
                            f"{them}.")
        return words + f" {cap} can no longer send in it."
    if not groups:
        return f" {cap} can no longer open it, read it or send in it."
    words = f" {cap} can no longer open it or read it, unless {', '.join(groups)} holds {them}."
    if send_groups:
        return words + (f" {cap} can no longer send in it, unless {', '.join(send_groups)} "
                        f"holds {them}.")
    return words + f" {cap} can no longer send in it."


def _send_note(room: dict[str, Any], part: dict[str, Any] | None) -> str:
    """The sentence for a card that gives the role ``viewer``: another row can
    still let the person send. Empty when no row can."""
    _source, sends, _groups_left, send_groups = _paths(room,
                                                       str((part or {}).get("subject")))
    if sends:
        return " But the row of the whole organization still lets them send."
    if send_groups:
        return f" But they can still send if {', '.join(send_groups)} holds them."
    return ""


def _part_text(raw: Any) -> tuple[str, str]:
    """The text of a participant: a name, an address, ``org`` or ``group:x``."""
    text = str(raw or "").strip()
    hidden = _ct._hidden(text)
    if hidden is not None:
        return "", str(hidden["error"])
    if not text or len(text) > MAX_PERSON_CHARS or not text.isprintable():
        return "", _NO_PERSON
    return text, ""


@annotate(read_only=False, idempotent=False, open_world=True)
async def change_chat_role(chat_id: str, person: str, role: str) -> dict[str, Any]:
    """Change the role of a person in a chat of your chat list, after one card. Only an owner of the chat can.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        person: the name or the address of the person, as the room shows it.
        role: member (Contributor) or viewer (Watcher). Never owner.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    picked, bad = _role_of(role)
    if bad:
        return _refusal(bad)
    text, bad = _part_text(person)
    if bad:
        return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    if (room.get("you") or {}).get("canInvite") is not True:
        return _refusal(_NOT_OWNER)
    part, why = _in_room(room, text)
    if part is None:
        return _refusal(why)
    hidden = _ct._hidden(str(part.get("displayName") or ""))
    if hidden is not None:
        return hidden
    now = str(part.get("role"))
    if now == "owner":
        return _refusal(_OWNER_ROLE)
    if now == picked:
        return _refusal(_SAME_ROLE)
    detail = (f"In {_title(row, room)}, {_who(part, member)} goes from "
              f"{ROLE_LABEL.get(now, now)} to {ROLE_WORDS[picked]}. What they read stays "
              "the same.")
    if picked == "viewer":
        detail += _send_note(room, part)
    stopped = await _card("role", "Change a role in this chat?", detail, member, cid, room)
    if stopped is not None:
        return stopped
    subject = str(part.get("subject"))
    status, body = await _write(
        "role", "PATCH", f"/chat/sessions/{_ct._q(cid)}/participants/{_ct._q(subject)}",
        member, {"role": picked})
    if status != 200:
        return _route_refusal(status, body)
    return {"ok": True, "changed": True, "decision": "approved", "role": ROLE_LABEL[picked],
            "answer": f"Changed the role to {ROLE_LABEL[picked]}." + _RELOAD}


def _leave_card(member: str, room: dict[str, Any],
                title: str) -> tuple[dict[str, Any] | None, str, str]:
    """``(the member's own row, the card text, "")``, or ``(None, "", the
    refusal)``. The member never leaves as an owner (decision 2)."""
    mine = [p for p in _parts(room) if str(p.get("subject")).lower() == member.lower()]
    if not mine:
        return None, "", _LEAVE_NO_ROW
    if any(str(p.get("role")) == "owner" for p in mine):
        return None, "", _LEAVE_OWNER
    if len(mine) > 1:
        return None, "", _MANY_IN_ROOM
    detail = (f"You leave {title}, and only an owner can add you again."
              + _access_words(room, str(mine[0].get("subject")), you=True))
    return mine[0], detail, ""


def _remove_card(member: str, room: dict[str, Any], text: str, title: str,
                 org_open: bool) -> tuple[dict[str, Any] | None, str, str]:
    """``(the row to remove, the card text, "")``, or ``(None, "", the
    refusal)``. An owner row is never removed (decision 2)."""
    if (room.get("you") or {}).get("canInvite") is not True:
        return None, "", _NOT_OWNER
    part, why = _in_room(room, text)
    if part is None:
        return None, "", why
    hidden = _ct._hidden(str(part.get("displayName") or ""))
    if hidden is not None:
        return None, "", str(hidden["error"])
    if str(part.get("role")) == "owner":
        return None, "", _OWNER_ROLE
    if str(part.get("subject")).lower() == member.lower():
        return None, "", _LEAVE_ME
    subject = str(part.get("subject"))
    detail = f"Remove {_who(part, member)} from {title}."
    if subject == "org" or subject.startswith("group:"):
        who = "the organization" if subject == "org" else "the group"
        detail += (f" Each person of {who} whom no other row of the chat names loses the "
                   "chat.")
        if subject == "org" and org_open:
            detail += (" The chat stays open to the whole organization, so each member can "
                       "still open it and read it. A member can still send in it only if "
                       "another row holds them.")
        elif subject != "org":
            source, sends, _groups_left, send_groups = _paths(room, subject)
            if source:
                detail += (f" But {source}, so each of them can still open it and read it"
                           + (", and send in it." if sends else "."))
                if not sends and send_groups:
                    detail += (f" They can send in it only if {', '.join(send_groups)} holds "
                               "them.")
    else:
        detail += _access_words(room, subject)
    return part, detail, ""


@annotate(read_only=False, destructive=True, idempotent=False, open_world=True)
async def remove_from_chat(chat_id: str, person: str) -> dict[str, Any]:
    """Remove a person from a chat of your chat list, or leave it with person "me", after one card. You never leave the chat that this runs in.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        person: the name or the address of the person, or "me" to leave.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    raw = str(person or "").strip()
    leave = raw.lower() in ("me", "myself", "i") or raw.lower() == member.lower()
    text = member
    if not leave:
        text, bad = _part_text(raw)
        if bad:
            return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    org_open = str((room.get("settings") or {}).get("visibility")) == "org"
    if leave:
        part, detail, why = _leave_card(member, room, _title(row, room))
        act, card_title = "leave", "Leave this chat?"
    else:
        part, detail, why = _remove_card(member, room, text, _title(row, room), org_open)
        act, card_title = "remove", "Remove from this chat?"
    if part is None:
        return _refusal(why)
    stopped = await _card(act, card_title, detail, member, cid, room)
    if stopped is not None:
        return stopped
    subject = str(part.get("subject"))
    status, body = await _write(
        act, "DELETE", f"/chat/sessions/{_ct._q(cid)}/participants/{_ct._q(subject)}", member)
    if status != 200:
        return _route_refusal(status, body)
    words = "You left the chat." if act == "leave" else "Removed them from the chat."
    return {"ok": True, "removed": True, "left": act == "leave", "decision": "approved",
            "answer": words + _RELOAD}


# ── set_chat_history ────────────────────────────────────────────────────────


def _listed(items: list[str], shown: int, noun: str) -> str:
    """*items*, with the first *shown* named and an exact count of the rest.
    *noun* is ``people`` or ``groups``."""
    if len(items) <= shown:
        return ", ".join(items)
    rest = len(items) - shown
    word = noun if rest != 1 else {"people": "person", "groups": "group"}[noun]
    if not shown:
        return f"{rest} {word}"
    return f"{', '.join(items[:shown])} and {rest} more {word}"


def _history_card(member: str, room: dict[str, Any], title: str, value: str) -> str | None:
    """The text of the card, from the rows that are in the room now, or None
    when no true text fits on one card.

    It says what ``gateway.rooms.resolve_room_access`` does. The limit of
    ``since_join`` is the join mark of the row that names the reader
    directly, whatever its role. Only the share route writes a join mark, and
    it writes ``added_by`` in the same row. The owner row of the creator and
    the rows of the backfills have neither. So a person row with ``addedBy``
    reads only from its join, and a person row with none reads the whole chat.
    A reader through a group row, the row of the organization or the
    visibility ``org`` has no direct row, so that reader reads the whole chat.
    A list that is too long names its first people and counts the rest
    exactly. The text keeps the most names that fit in :data:`CARD_DETAIL_MAX`."""
    people = [p for p in _parts(room) if not str(p.get("subject")).startswith("group:")
              and p.get("subject") != "org"]
    marked = [_who(p, member) for p in people if p.get("addedBy")]
    whole = [_who(p, member) for p in people if not p.get("addedBy")]
    groups = [_who(g) for g in _groups(room)]
    org_open = (_org_row(room) is not None
                or str((room.get("settings") or {}).get("visibility")) == "org")
    for shown in range(max(len(marked), len(whole), len(groups)), -1, -1):
        detail = _history_text(title, value, _listed(marked, shown, "people"),
                               _listed(whole, shown, "people"),
                               _listed(groups, shown, "groups"), org_open)
        if len(detail) <= CARD_DETAIL_MAX:
            return detail
    return None


def _history_text(title: str, value: str, marked: str, whole: str, groups: str,
                  org_open: bool) -> str:
    if value == "full":
        if marked:
            detail = (f"In {title}, these people can then read the whole chat, also the "
                      f"messages from before Share added them: {marked}.")
        else:
            detail = f"In {title}, nobody in the chat reads more after this change."
        return detail + " A person whom Share adds later reads the whole chat too."
    if marked:
        detail = (f"In {title}, these people then read only the messages from when Share "
                  f"added them: {marked}.")
    else:
        detail = f"In {title}, nobody in the chat reads less after this change."
    if whole:
        detail += f" These people still read the whole chat: {whole}."
    if groups:
        detail += (f" A person who reads through {groups}, and whom no row names, "
                   "still reads the whole chat.")
    if org_open:
        detail += (" A member of the organization whom no row names still reads the whole "
                   "chat.")
    return detail + " A person whom Share adds later reads only from then on."


@annotate(read_only=False, idempotent=False, open_world=True)
async def set_chat_history(chat_id: str, history: str) -> dict[str, Any]:
    """Set what a new person reads in a chat of your chat list, after one card: full is the whole chat, since_join is from when they join. Only an owner can.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        history: full, or since_join.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    value = _HISTORY_ALIASES.get(" ".join(str(history or "").strip().lower().split()))
    if value is None:
        return _refusal(_BAD_HISTORY)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    if room.get("exists") is not True:
        return _refusal(_NO_TURNS)
    if (room.get("you") or {}).get("canManage") is not True:
        return _refusal(_NOT_MANAGER)
    now = _history(room)
    if now == value:
        return _refusal(_SAME_HISTORY)
    if value == "full" and await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid))
    detail = _history_card(member, room, _title(row, room), value)
    if detail is None:
        return _refusal(_TOO_MANY)
    stopped = await _card("history", "Change what new people read?", detail, member, cid, room)
    if stopped is not None:
        return stopped
    if value == "full" and await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid), decision="approved")
    status, body = await _write("history", "PATCH", f"/chat/sessions/{_ct._q(cid)}/room",
                                member, {"history_visibility": value})
    if status != 200:
        return _route_refusal(status, body)
    words = ("New people now read the whole chat." if value == "full"
             else "New people now read only from when they join.")
    return {"ok": True, "changed": True, "decision": "approved", "history": value,
            "answer": words + _RELOAD}


# ── add_chat_agent and remove_chat_agent ────────────────────────────────────


def _agent_name(raw: Any) -> tuple[str, str]:
    text = str(raw or "").strip().lower()
    if not text or len(text) > MAX_AGENT_CHARS or not _AGENT_NAME.match(text):
        return "", _BAD_AGENT
    return text, ""


async def _usable_agents(member: str) -> tuple[set[str] | None, str]:
    """The names of the agent list of the member, as the agent picker reads it."""
    status, body = await _pin._send("GET", AGENTS_LIST_PATH, member)
    if status == 0:
        return None, _UNREAD
    if status != 200:
        return None, _NO_ANSWER
    if not isinstance(body, list):
        return None, _SHAPE
    return {str(a.get("name")) for a in body if isinstance(a, dict) and a.get("name")}, ""


def _mention(name: str) -> str:
    return "@" + (name[6:] if name.startswith("agent-") else name)


@annotate(read_only=False, idempotent=False, open_world=True)
async def add_chat_agent(chat_id: str, agent: str) -> dict[str, Any]:
    """Add an agent to a chat of your chat list, after one card. It answers only when someone mentions it. Only an owner can.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        agent: the name of the agent, as the agent list shows it.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    name, bad = _agent_name(agent)
    if bad:
        return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    if room.get("exists") is not True:
        return _refusal(_NO_TURNS)
    if (room.get("you") or {}).get("canManage") is not True:
        return _refusal(_NOT_MANAGER)
    if any(str(a.get("agentName")) == name for a in _agents(room)):
        return _refusal(_AGENT_IN)
    usable, why = await _usable_agents(member)
    if usable is None:
        return _refusal(why)
    if name not in usable:
        return _refusal(_NO_AGENT)
    if await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid))
    detail = (f"Add the agent {_shown(name, MAX_AGENT_CHARS)} to {_title(row, room)}. It "
              f"answers only when someone types {_mention(name)}, and then it reads the "
              "messages of the chat. The agent that answers by default stays.")
    if room.get("isShared") is True:
        detail += " Each person in the chat who can send can mention it."
    stopped = await _card("add_agent", "Add an agent to this chat?", detail, member, cid, room)
    if stopped is not None:
        return stopped
    if await _target_marked(cid):
        return _refusal(_in_words(_TARGET_MARKED, cid), decision="approved")
    status, body = await _write("add_agent", "POST", f"/chat/sessions/{_ct._q(cid)}/agents",
                                member, {"agent_name": name, "role": "mentioned"})
    if status != 200:
        return _route_refusal(status, body)
    return {"ok": True, "added": True, "decision": "approved",
            "answer": f"Added the agent. Type {_mention(name)} in the chat to ask it." + _RELOAD}


@annotate(read_only=False, idempotent=False, open_world=True)
async def remove_chat_agent(chat_id: str, agent: str) -> dict[str, Any]:
    """Remove an agent that answers when mentioned from a chat of your chat list, after one card. Only an owner can.

    Args:
        chat_id: the id of the chat from the chat list. It is never this chat.
        agent: the name of the agent, as the room shows it.
    """
    member, cid, stop = await _start(chat_id)
    if stop is not None:
        return stop
    name, bad = _agent_name(agent)
    if bad:
        return _refusal(bad)
    row, room, why = await _chat_of(member, cid)
    if room is None or row is None:
        return _refusal(why)
    if (room.get("you") or {}).get("canManage") is not True:
        return _refusal(_NOT_MANAGER)
    found = [a for a in _agents(room) if str(a.get("agentName")) == name]
    if not found:
        return _refusal(_AGENT_NOT_IN)
    if found[0].get("role") == "primary":
        return _refusal(_AGENT_PRIMARY)
    detail = (f"Remove the agent {_shown(name, MAX_AGENT_CHARS)} from {_title(row, room)}. "
              f"It no longer answers when someone types {_mention(name)}. Its earlier "
              "messages stay in the chat.")
    stopped = await _card("remove_agent", "Remove an agent from this chat?", detail, member,
                          cid, room)
    if stopped is not None:
        return stopped
    status, body = await _write("remove_agent", "DELETE",
                                f"/chat/sessions/{_ct._q(cid)}/agents/{_ct._q(name)}", member)
    if status != 200:
        return _route_refusal(status, body)
    return {"ok": True, "removed": True, "decision": "approved",
            "answer": "Removed the agent from the chat." + _RELOAD}


#: Each tool of this module, in the order of its skill family.
CHAT_ROOM_TOOLS = (chat_room, share_directory, share_chat, change_chat_role, remove_from_chat,
                   set_chat_history, add_chat_agent, remove_chat_agent)
