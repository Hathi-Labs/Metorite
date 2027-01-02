"""The groups of the connected WhatsApp number, from the chat (TC-WA-3b, task 6231).

Spec: ``project-docs/specs/team_chats.md`` §7.12.7. The page Team chats lists the
groups of the company's WhatsApp number, links one and unlinks one. Three tools do
the same from the chat, for an admin:

* :func:`whatsapp_groups` lists the groups (``GET /team-chats/whatsapp/groups``).
* :func:`link_whatsapp_group` links ONE group, after ONE card
  (``POST /team-chats/whatsapp/link``).
* :func:`unlink_whatsapp_group` ends the link of ONE group, after ONE card
  (``POST /team-chats/whatsapp/unlink``).

The rules:

* **The route decides.** Each tool sends its route as the verified member of the run,
  through ``chat_pin_tools._send``. The flags, the right ``admin:access:manage`` and
  the org are the ones of the route (R5). The list comes first in each write, so a
  member without the right gets a refusal and no card.
* **No pairing.** No tool connects, cancels or disconnects a number. No tool reads the
  status route, because its answer can hold a QR code.
* **The member's own chat only.** ``team_chat_tools._own_chat`` runs first, before any
  request. Only an admin may see the titles (§4), and another person can read a room.
* **A write needs a clear chat.** A link names who reads a group, so it follows
  ``share_chat``: ``open_world=True``, and ``chat_room_tools._write_held`` at call
  time. A chat that read a message or a mail links and unlinks nothing.
* **The list marks no chat.** It holds titles and sizes, and no message. So "which
  groups can I link?" and then "link Dispatch" work in one chat. A title is the text
  of other people, so the list sits in ONE ``UntrustedFrame``.
* **The card is the consent.** No argument says that the notice is posted. The card
  shows the group, EACH person who can read it after the link, the period and the
  whole notice, and only Approve sends ``notice_confirmed``. A group that comes back
  keeps the readers of before, so the card names them too. A card that does not fit
  shows nothing.
* **The files.** On ``TEAM_CHATS_FILES_ORGS`` (§7.15.9), the notice says that we keep the
  photos and the files (``files_on``). The card of an unlink says how many files it deletes
  (``live_files``), also for an org that left the flag. Both come from the list of the
  groups. With no answer, a write shows no card.
* **The race rule.** After Approve, the tool reads the group and its readers again. It
  sends nothing when one of them, or ``files_on``, changed. The size of the group does not
  count. An unlink also stops when files came in and the card named none. A card that
  named some stays good, or a busy group could never be unlinked.
* **The model never sees a WhatsApp id.** An old one starts with a phone number, so a
  tool gives and takes :attr:`_Group.handle`.
* A log line holds a code and a status. It holds no title, no name and no id.

Fences: ``tests/unit/test_whatsapp_group_tools.py`` and
``tests/unit/test_whatsapp_group_tools_r8.py`` (R8).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from acb_common import get_logger
from acb_common.brand import product_name
from acb_common.paging import paged

from acb_skills import chat_pin_tools as _pin
from acb_skills import chat_room_tools as _cr
from acb_skills import chat_thread_tools as _ct
from acb_skills import org_admin_tools as _oa
from acb_skills import team_chat_tools as _tc
from acb_skills.tool_annotations import annotate

__all__ = [
    "WHATSAPP_GROUP_TOOLS",
    "link_whatsapp_group",
    "unlink_whatsapp_group",
    "whatsapp_groups",
]

_log = get_logger("acb_skills.whatsapp_group_tools")

#: The gateway routes. A package must not import the gateway, so the paths are text
#: here. ``test_chat_parity.py`` reads them from this source.
GROUPS_PATH = "/team-chats/whatsapp/groups"
LINK_PATH = "/team-chats/whatsapp/link"
UNLINK_PATH = "/team-chats/whatsapp/unlink"
#: The groups of the page, with the readers and the period of each for an admin.
CHATS_PATH = "/team-chats"

#: The gateway waits 15 s for the groups of the number (``wa_control.GROUPS_TIMEOUT_S``),
#: so the tool waits longer. Fence: ``test_the_tool_waits_longer_than_its_route``.
WAIT_S = 20.0

#: The rows of one page of the list, by default and at most.
DEFAULT_GROUPS = 50
MAX_GROUPS = 100
#: The most people that one link names. More people go on the page.
MAX_READERS = 20

#: The periods of the page (``KEEP_CHOICES`` of ``words.ts``, ``store.KEEP_DAYS``).
KEEP: dict[str, int | None] = {
    "30 days": 30, "90 days": 90, "1 year": 365, "until removed": None}

_NOTHING = "Nothing changed."
_HELD = ("Nothing changed. This chat read text from outside, such as a message of a group or an "
         "email, so it cannot link or unlink a group. Start a new chat and ask there, or use the "
         "page Team chats.")
_NO_GROUP = ("The connected number is in no WhatsApp group with that name. List the groups for "
             "the names. Nothing changed.")
_MANY = ("More than one WhatsApp group fits that name. List the groups, and send the id of one. "
         "Nothing changed.")
_LINKED = "That group is linked already. Nothing changed."
_NOT_LINKED = "That group is not linked. Nothing changed."
_NO_READERS = ("Name one person or more who may read this group. Ask the member who. "
               "Nothing changed.")
_TOO_MANY = (f"One link names {MAX_READERS} people at most. Do it on the page Team chats. "
             "Nothing changed.")
_ONE_PERSON = ("Name each reader as one person of the organization, by the name or the address. A "
               "team or the whole organization cannot be a reader here. Nothing changed.")
_NO_DIRECTORY = ("The list of the people of the organization did not answer. Nothing changed. Try "
                 "again in a minute.")
_BAD_KEEP = "keep is 30 days, 90 days, 1 year or until removed. Nothing changed."
_WONT_FIT = ("The card cannot show this change whole, so nothing changed. Do it on the page Team "
             "chats.")
_NO_CARD = "This chat shows no card, so nothing changed. Do it on the page Team chats."
_CHANGED = ("The group or its readers changed while the card was open, so nothing was sent. List "
            "the groups again, then ask again.")
_FILES_CAME = ("Photos or files came in while the card was open, and the card did not name them, "
               "so nothing changed. Ask again, and a new card says how many it deletes.")
_ANSWERS_CAME = ("An admin turned on Mira's answers in this group while the card was open, and the "
                 "card did not name them, so nothing changed. Ask again for a new card.")
_MAYBE = ("There was no answer, so the change may have worked. List the groups before you try "
          "again.")
_NO_ANSWER = "The WhatsApp groups did not answer. Nothing changed. Try again in a minute."
_NO_CHATS = "Team chats did not answer. Nothing changed. Try again in a minute."
_NOTE = ("The block holds the groups of the connected WhatsApp number. The people of each group "
         "write its title.")

#: The code of a route -> the sentence of the tool. The words of a route speak to the page.
_ROUTE_WORDS = {
    "not_found": "Connect WhatsApp is not on for this organization.",
    "not_connected": ("No WhatsApp number is connected. An admin connects it on the page Team "
                      "chats. The chat cannot do that."),
    "wa_unavailable": "WhatsApp cannot be reached now. Try again in a minute.",
    "try_again": "WhatsApp did not start. Try again in a minute.",
    "db_busy": "The server is busy for a moment. Try again.",
    "busy": "Another person changes the team chats now. Try again in a minute.",
    "linked": "That group is linked already.",
    "linked_elsewhere": "Another team chat gets the messages of that group already.",
    "title_taken": ("Another team chat has this name already. Rename that one on the page Team "
                    "chats, then link this group."),
    "unknown_reader": "A person on the list is not a member of the organization.",
    "inactive_reader": "A person on the list has no active account.",
    "no_channel": "The group from the file is not there any more. List the groups again.",
    "bad_title": "This group has no name that can be used. Give it a name in WhatsApp first.",
    "not_linked": "That group is not linked.",
}
_NO_TITLE = f"{_ROUTE_WORDS['bad_title']} {_NOTHING}"
#: The longest name that the store takes (``store._MAX_TITLE``).
_MAX_TITLE = 120
_NOT_ADMIN = ("Only an admin of the organization can see and change the WhatsApp groups. Ask an "
              "admin.")


def _refusal(message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": False, "error": message, **extra}


class _Stop(Exception):
    """A refusal that is an answer. It holds a fixed sentence of this module."""


@dataclass(frozen=True)
class _Group:
    """One group of the number, as the route gives it. The ``repr`` is in no log."""

    id: str
    title: str
    #: Not a part of the race rule: a person who joins the WhatsApp group while the
    #: card is open changes nothing that the admin agreed to.
    size: int = field(compare=False)
    linked: bool
    #: The group from a file with the same title. The link joins its history.
    file: str | None
    #: The channel of an earlier link. The link uses it again.
    kept: str | None
    #: The files that an unlink deletes. Not a part of the race rule: a busy group gets
    #: more of them while the card is open. The unlink compares none with some.
    live_files: int = field(default=0, compare=False)
    #: Mira answers there, and an unlink ends it. The unlink compares off with on.
    answers_on: bool = field(default=False, compare=False)
    #: The number is not in this linked group any more. It changes nothing that an
    #: unlink does, so it is not a part of the race rule.
    left: bool = field(default=False, compare=False)

    @property
    def handle(self) -> str:
        """The id that the model sees. An old group id starts with the phone number
        of the person who made the group, so the real id never leaves this module."""
        return "wg-" + hashlib.blake2s(self.id.encode(), digest_size=8).hexdigest()

    @property
    def channel(self) -> str | None:
        """The team chat that the link goes on with, or None for a new one. The
        channel of an earlier link wins: it holds the live id already."""
        return self.kept or self.file


#: One person: the address, and the name with no character that can mislead.
_Person = tuple[str, str]


def _person_name(name: Any, address: str) -> str:
    """The name of a person, as the page shows it (``personDisplayName``). A person
    with no real name gets the part of the address before the @, because the
    notice goes to a WhatsApp group, and it must not show an address."""
    text = str(name or "").strip()
    return _cr._name(address.split("@")[0] if not text or re.search(r"\S@\S", text) else text)


def _title(group: _Group) -> str:
    """The whole name of a group, as one line with no hidden character. The store
    takes no longer one, so a card never cuts it."""
    return _ct._line(group.title, _MAX_TITLE).replace("«", "").replace("»", "").strip()


# ── The routes ──────────────────────────────────────────────────────────────


def _route_words(status: int, body: Any) -> str:
    """The plain words of an answer that is not good."""
    if status == 403:
        return _NOT_ADMIN
    detail = body.get("detail") if isinstance(body, dict) else None
    code = str(detail.get("code") or "") if isinstance(detail, dict) else ""
    if status == 404 and not code:
        code = "not_found"
    return _ROUTE_WORDS.get(code, "")


async def _groups(member: str) -> tuple[list[_Group], bool]:
    """The groups of the number, or :class:`_Stop`. The route checks the right. The
    second value is True when Metorite keeps the photos and the files (``files_on``)."""
    status, body = await _pin._send("GET", GROUPS_PATH, member, timeout=WAIT_S)
    rows = body.get("groups") if isinstance(body, dict) else None
    if status != 200 or not isinstance(rows, list):
        _log.info("whatsapp_group_tool.refused", act="list", status=status)
        raise _Stop(_route_words(status, body) or _NO_ANSWER)
    out = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        size, live = row.get("size"), row.get("live_files")
        out.append(_Group(
            id=row["id"], title=str(row.get("title") or ""),
            size=size if isinstance(size, int) else 0, linked=row.get("linked") is True,
            file=row.get("file_channel_id") or None, kept=row.get("kept_channel_id") or None,
            live_files=live if isinstance(live, int) else 0,
            answers_on=row.get("answers_on") is True, left=row.get("left") is True))
    return out, body.get("files_on") is True


async def _channel(member: str, group: _Group) -> tuple[tuple[_Person, ...], int | None]:
    """The people who read the team chat that the link goes on with, and its period.
    It asks nothing for a new one."""
    if group.channel is None:
        return (), None
    status, body = await _pin._send("GET", CHATS_PATH, member)
    rows = body.get("chats") if status == 200 and isinstance(body, dict) else None
    row = next((r for r in rows or () if isinstance(r, dict) and r.get("id") == group.channel),
               None)
    # The page names the readers to an admin only. With no list, the card could not
    # name who reads the group, so there is no card.
    if row is None or not isinstance(row.get("readers"), list) or "keep_days" not in row:
        raise _Stop(_NO_CHATS)
    people = tuple(sorted(
        (str(r.get("email") or "").strip().lower(), _person_name(r.get("name"), str(r.get("email") or "")))
        for r in row["readers"] if isinstance(r, dict) and r.get("active") is True))
    return people, row["keep_days"]


# ── The arguments ───────────────────────────────────────────────────────────


def _fits(groups: list[_Group], asked: Any) -> list[_Group]:
    """The groups that *asked* names: by the id, else by the title, else by a
    part of the title. It looks in EACH group, linked or not. Else "link Dispatch"
    would open the card of "Dispatch North" when Dispatch is linked already."""
    text = str(asked or "").strip()
    want = _tc.plain_words(text)
    names = [(g, _tc.plain_words(g.title)) for g in groups]
    return ([g for g in groups if text and g.handle == text]
            or [g for g in groups if text and g.title.strip() == text]
            or [g for g in groups if text and g.title.strip().casefold() == text.casefold()]
            or [g for g, name in names if want and name == want]
            or [g for g, name in names if want and f" {want} " in f" {name} "])


def _pick(groups: list[_Group], asked: Any, *, linked: bool) -> _Group:
    """The one group that *asked* names. When the same name fits a linked group and
    one that is not, the group with the wanted *linked* wins."""
    fits = _fits(groups, asked)
    found = [g for g in fits if g.linked is linked] or fits
    if not found:
        raise _Stop(_NO_GROUP)
    if len(found) > 1:
        raise _Stop(_MANY)
    if found[0].linked is not linked:
        raise _Stop(_NOT_LINKED if linked else _LINKED)
    return found[0]


def _asked_people(raw: Any) -> list[str]:
    items = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    out = [str(i).strip() for i in items if str(i or "").strip()]
    if not out:
        raise _Stop(_NO_READERS)
    if len(out) > MAX_READERS:
        raise _Stop(_TOO_MANY)
    return out


async def _person(member: str, asked: str) -> _Person:
    """The one person of the directory that *asked* names. "me" is the member."""
    text, bad = ((member, "") if asked.lower() in ("me", "myself")
                 else _cr._person_text(asked))
    if bad:
        raise _Stop(_ONE_PERSON)
    people, why = await _cr._named(member, text)
    if why == _cr._TOO_COMMON:
        raise _Stop(why)
    # The sentences of ``chat_room_tools`` speak of a chat and its Share sheet.
    if people is None:
        _log.info("whatsapp_group_tool.refused", act="directory")
        raise _Stop(_NO_DIRECTORY)
    found = _cr._match(people, text, "subject", "displayName")
    if len(found) > 1:
        raise _Stop(_cr._MANY)
    if not found:
        raise _Stop("The directory of the organization holds no active person with the name or "
                    f"the address {_cr._shown(asked)}. {_NOTHING}")
    address = str(found[0].get("subject")).strip().lower()
    return address, _person_name(found[0].get("displayName"), address)


# ── The card ────────────────────────────────────────────────────────────────


def _joined(names: list[str]) -> str:
    """``joinNames`` of ``words.ts``: "Arun", "Arun and Meena", "Arun, Ravi and Meena"."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


#: The two sentences of ``words.ts``. Fence:
#: ``test_the_words_of_the_files_are_the_ones_of_the_page``.
COPIES_STAY = "Copies of files that a person saved stay with that person."
FILES_NOT_BACK = "A new link does not bring back a deleted file."
ANSWERS_GO = "Mira's answers in this group end, and she forgets what she may share."
LEFT_LINE = "The number is not in this group any more."


def group_files_go(count: int) -> str:
    """What an unlink deletes, word for word as the page says it (``filesGo`` of
    ``words.ts``). The same fence holds it."""
    what = "photo or file" if count == 1 else f"{count:,} photos and files"
    return (f"The {what} that the number brought to the group {'is' if count == 1 else 'are'} "
            "deleted. The ones from an exported file stay.")


def notice(names: list[str], admin: str, files: bool) -> str:
    """The notice for the group, word for word as the page makes it (``groupNotice``
    of ``words.ts``, §8). Fence: ``test_the_notice_is_the_one_of_the_page``."""
    kept = ("We keep the messages, the photos and the files. These people can look them up"
            if files else "These people can look it up")
    return ("Our AI, Mira, reads this group for the company. "
            f"{kept}: {_joined(names)}. "
            f"Ask {admin} if you have a question.")


def _people_count(size: int) -> str:
    return f"{size} {'person' if size == 1 else 'people'}"


def _keep_words(days: int | None) -> str:
    label = next((k for k, v in KEEP.items() if v == days), None)
    if days is None:
        return "Messages are kept until an admin removes the group."
    return f"Messages are kept for {label or f'{days} days'}."


async def _approved(title: str, detail: str, note: str, rows: list[tuple[str, str]]) -> None:
    """ONE card, or :class:`_Stop`. Only Approve returns."""
    try:
        decision, _context = await _oa._decide(title, detail, note, rows)
    except _oa._Refused:
        raise _Stop(_WONT_FIT) from None
    if decision == "no_card":
        raise _Stop(_NO_CARD)
    if decision != "approved":
        from acb_skills import ask_tools

        raise _Stop(ask_tools.card_not_done_text(_NOTHING))


async def _start() -> str:
    """The member of a write. It refuses before any request."""
    member = _member()
    if await _cr._write_held():
        raise _Stop(_HELD)
    return member


def _member() -> str:
    try:
        return _tc._own_chat()
    except _tc._Stop as exc:
        raise _Stop(f"{_tc.REFUSALS[exc.code]} {_NOTHING}") from None


async def _sent(act: str, path: str, member: str, body: dict[str, Any]) -> Any:
    """Send the ONE write, after Approve."""
    status, answer = await _pin._send("POST", path, member, body, timeout=WAIT_S)
    _log.info("whatsapp_group_tool.sent", act=act, status=status)
    if status == 200:
        return answer
    said = _route_words(status, answer)
    if not said and (status == 0 or status >= 500):
        raise _Stop(_MAYBE)
    raise _Stop(f"{said or 'The change was refused.'} {_NOTHING}")


# ── The tools ───────────────────────────────────────────────────────────────


@annotate(read_only=True, idempotent=True, open_world=False)
async def whatsapp_groups(
    words: str = "", offset: int = 0, limit: int = DEFAULT_GROUPS,
) -> dict[str, Any]:
    """List the groups of the company's connected WhatsApp number, for an admin: which are linked and which can be linked. It reads no message and changes nothing.

    Args:
        words: a part of the name of a group. Empty lists each group.
        offset: the first row of the page.
        limit: the rows of one page.
    """
    try:
        found, _files = await _groups(_member())
    except _Stop as exc:
        return _refusal(str(exc))
    want = _tc.plain_words(words)
    shown = [g for g in found if want in _tc.plain_words(g.title)]
    page = paged(shown, offset, limit, default=DEFAULT_GROUPS, maximum=MAX_GROUPS, noun="groups")
    rows = []
    for g in page.items:
        row: dict[str, Any] = {"id": g.handle, "name": _ct._line(g.title, 120) or "no name",
                               **({} if g.left else {"people": g.size}), "linked": g.linked}
        if g.left:
            row["state"] = LEFT_LINE
        if g.channel is not None:
            row["history"] = "from an earlier link" if g.kept else "from a file"
        rows.append(row)
    block, frame = _ct._block("WHATSAPP GROUPS", rows)
    return {"ok": True, "groups": block, "total": page.total, "shown": len(rows),
            "page": page.line, "note": frame.note(_NOTE)}


@annotate(read_only=False, idempotent=False, open_world=True)
async def link_whatsapp_group(
    group: str, readers: list[str],
    keep: Literal["30 days", "90 days", "1 year", "until removed"] = "1 year",
) -> dict[str, Any]:
    """Link one WhatsApp group of the connected number, so its new messages come in, after one card. For an admin only.

    The member posts the notice of the card in the group first. A group that has
    history here already joins it, and keeps its readers and its period.

    Args:
        group: the name or the id of the group, from the list of the groups.
        readers: the name or the address of each person who may read it, as the member named them. "me" is the member.
        keep: how long to keep the messages of a new group.
    """
    try:
        member = await _start()
        asked = _asked_people(readers)
        if keep not in KEEP:
            raise _Stop(_BAD_KEEP)
        found, files = await _groups(member)
        picked = _pick(found, group, linked=False)
        # The store refuses it after Approve, and the notice is in the group by then.
        # A name of hidden characters only would give a card that names no group.
        if not _title(picked) or len(picked.title.strip()) > _MAX_TITLE:
            raise _Stop(_NO_TITLE)
        before = await _channel(member, picked)
        named: dict[str, str] = {}
        for one in asked:
            address, name = await _person(member, one)
            named[address] = name
        admin = (await _person(member, "me"))[1]
        everyone = {**dict(before[0]), **named}
        rows = [("group", f"Group: «{_title(picked)}», {_people_count(picked.size)}")]
        rows += [(f"reader {i}", f"Can read it: {name} ({address})"
                  + (" - can read it already" if address in dict(before[0]) else ""))
                 for i, (address, name) in enumerate(everyone.items(), 1)]
        if picked.channel is None:
            rows.append(("keep", _keep_words(KEEP[keep])))
        else:
            source = "an earlier link" if picked.kept else "a file"
            rows += [("history", f"The history from {source} joins this group."),
                     ("keep", f"{_keep_words(before[1])} That is the period it has now.")]
        rows.append(("notice", f"The notice: {notice(list(everyone.values()), admin, files)}"))
        await _approved(
            "Link this WhatsApp group?", _title(picked),
            "Post the notice below in the WhatsApp group first. Approve says that you posted it. "
            f"Then the new messages of the group come in to {product_name()}. Only the people "
            "below can read them.", rows)
        found, files_now = await _groups(member)
        again = _again(found, picked)
        if (again != picked or files_now is not files
                or await _channel(member, again) != before):
            raise _Stop(_CHANGED)
        if await _cr._write_held():
            raise _Stop(_HELD)
        body: dict[str, Any] = {
            "group_id": picked.id, "title": picked.title, "readers": list(named),
            "keep_days": KEEP[keep], "notice_confirmed": True}
        if picked.file and not picked.kept:
            body["join_channel_id"] = picked.file
        answer = await _sent("link", LINK_PATH, member, body)
    except _Stop as exc:
        return _refusal(str(exc))
    chat = answer.get("chat") if isinstance(answer, dict) else None
    gid = str(chat.get("id") or "") if isinstance(chat, dict) else ""
    return {"ok": True, "linked": True, "decision": "approved",
            "answer": "The group is linked. Its new messages come in from now on, and the people "
                      "of the card can read them.",
            **({"open": f"/team-chats/{gid}"} if gid else {})}


def _again(groups: list[_Group], picked: _Group) -> _Group | None:
    return next((g for g in groups if g.id == picked.id), None)


@annotate(read_only=False, idempotent=False, open_world=True)
async def unlink_whatsapp_group(group: str) -> dict[str, Any]:
    """Unlink one WhatsApp group, so no new message of it comes in, after one card. For an admin only.

    The messages stay. The card says if photos and files are deleted. Do not promise that they stay.

    Args:
        group: the name or the id of a linked group, from the list of the groups.
    """
    try:
        member = await _start()
        found, files = await _groups(member)
        picked = _pick(found, group, linked=True)
        await _approved(
            "Unlink this WhatsApp group?", _title(picked) or "A group with no name",
            "Approve to stop the new messages of this group. Reject to leave it as now.",
            [("group", f"Group: «{_title(picked)}»" + (
                f". {LEFT_LINE}" if picked.left else f", {_people_count(picked.size)}")),
             ("history", "The messages that are here stay. The same people can still read them."),
             *([("files", f"{group_files_go(picked.live_files)} {COPIES_STAY} "
                          f"{FILES_NOT_BACK}")]
               if picked.live_files else []),
             *([("answers", ANSWERS_GO)] if picked.answers_on else []),
             ("again", "An admin can link the group again. The messages of the time between do "
                       "not come in.")])
        found, files_now = await _groups(member)
        again = _again(found, picked)
        if again is None or again != picked or files_now is not files:
            raise _Stop(_CHANGED)
        if again.live_files and not picked.live_files:
            raise _Stop(_FILES_CAME)
        if again.answers_on and not picked.answers_on:
            raise _Stop(_ANSWERS_CAME)
        if await _cr._write_held():
            raise _Stop(_HELD)
        await _sent("unlink", UNLINK_PATH, member, {"group_id": picked.id})
    except _Stop as exc:
        return _refusal(str(exc))
    return {"ok": True, "unlinked": True, "decision": "approved",
            "answer": "The group is unlinked. No new message of it comes in, and the history "
                      "stays." + (f" {group_files_go(again.live_files)}" if again.live_files else "")
                      + (f" {ANSWERS_GO}" if again.answers_on else "")}


#: The tools of the pack, in the order of its skill family.
WHATSAPP_GROUP_TOOLS = (whatsapp_groups, link_whatsapp_group, unlink_whatsapp_group)
