"""What Mira answers in a linked WhatsApp group, from the chat (FO-71b, task 6764).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, "The chat tools of
Part 5". The page Team chats holds the same acts. Five tools, for an admin:

* :func:`whatsapp_answers` reads the state of each linked group, or the settings of one
  (``GET /team-chats``, ``GET /team-chats/{id}/answers``).
* :func:`set_whatsapp_answers` turns the answers of ONE group on or off, or changes what
  Mira may share there, after ONE card (``POST /team-chats/{id}/answers``).
* :func:`pause_whatsapp_answers` pauses one group or every group, after ONE card
  (``POST /team-chats/{id}/answers/pause``).
* :func:`whatsapp_people` lists who is in the groups (``GET /team-chats/people``), and
  asks WhatsApp again for one group (``POST /team-chats/people/refresh``).
* :func:`say_who_is` says who ONE person is, after ONE card (``POST
  /team-chats/people/match``, ``/unmatch`` and ``/guest``).

The rules, beside the ones of ``whatsapp_group_tools`` (the route decides, the member's
own chat only, a clear chat for a write, one untrusted block for the text of others):

* **The card is the consent.** A turn-on shows the whole notice, and only Approve sends
  ``notice_confirmed``. The card names each project and each detail that Mira may share.
* **The race rule.** After Approve the tool reads the settings or the person again. It
  sends nothing when something changed.
* **No match from a name.** A person writes any name in WhatsApp. So no answer suggests a
  member, and :func:`say_who_is` takes the id of the person and a member that the admin
  names. The card says that the name proves nothing.
* **No whole phone number** goes to the model or on a card, also not as a name. They get
  the last four digits.
* **One thing, one line.** A card never shows two projects, two teams or two groups in the
  same words, and it never cuts one. The tool then sends the admin to the page.
* A log line holds a code and a status only.

Fences: ``tests/unit/test_whatsapp_answer_tools.py`` and
``tests/unit/test_whatsapp_answer_tools_r8.py`` (R8).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal
from urllib.parse import quote

from acb_common import get_logger

from acb_skills import chat_pin_tools as _pin
from acb_skills import chat_room_tools as _cr
from acb_skills import chat_thread_tools as _ct
from acb_skills import team_chat_tools as _tc
from acb_skills import whatsapp_group_tools as _wg
from acb_skills.tool_annotations import annotate

__all__ = [
    "WHATSAPP_ANSWER_TOOLS",
    "pause_whatsapp_answers",
    "say_who_is",
    "set_whatsapp_answers",
    "whatsapp_answers",
    "whatsapp_people",
]

_log = get_logger("acb_skills.whatsapp_answer_tools")
_Stop = _wg._Stop

#: The characters of a title or a name on a card.
SHOWN = 200
#: A run of seven digits or more, with any sign between them: a phone number.
_PHONE = re.compile(r"\+?\d(?:[\W_]*\d){6,}")

PEOPLE_PATH = "/team-chats/people"
REFRESH_PATH = "/team-chats/people/refresh"
MATCH_PATH = "/team-chats/people/match"
UNMATCH_PATH = "/team-chats/people/unmatch"
GUEST_PATH = "/team-chats/people/guest"

_NOTHING = _wg._NOTHING
#: The state of a group -> the words of the page (``SILENT_LINES`` of ``answers.ts``).
STATES = {
    "off": "Mira does not answer here.",
    "on": "Mira answers a person of the company who tags her.",
    "waiting": "The answers are on, and Mira is silent: she does not know everyone in this group.",
    "paused": "The answers are on, and an admin paused them.",
    "away": "The answers are on, and the number of the company is not connected to WhatsApp.",
    "capped": "The answers are on, and Mira gave many in a short time. She starts again by "
              "herself within an hour.",
}
#: The kinds of record, with the words of the page (``KINDS`` of ``answers.ts``).
KINDS = {"deals": "Deals", "leads": "Leads", "contacts": "Contacts",
         "organizations": "Companies"}
_HELD = ("Nothing changed. This chat read text from outside, such as a message of a group or an "
         "email, so it cannot change what Mira does in a group. Start a new chat and ask there, "
         "or use the page Team chats.")
_ON_THE_PAGE = f"Choose it on the page Team chats. {_NOTHING}"
_NOTE = "The people of each group write its title and their own names. A name proves nothing."
_NOT_ON = "Mira cannot answer in WhatsApp groups for this organization yet."
_NO_GROUP = f"No linked group has that name. Read whatsapp_answers for the names. {_NOTHING}"
_MANY = f"More than one linked group fits that name. Send the id of one. {_NOTHING}"
_NO_TEAM = f"Say which team of the company the group belongs to. {_NOTHING}"
_BAD_TEAM = f"The company has no team with that name. {_NOTHING}"
_TWO_TEAMS = f"More than one team of the company has that name. {_ON_THE_PAGE}"
_NO_TASKS = f"People cannot ask for a task in this organization yet. {_NOTHING}"
_NO_PERSON = f"No linked group holds a person with that id. Read whatsapp_people again. {_NOTHING}"
_TWO_PERSONS = f"Two people of this group look the same here. {_ON_THE_PAGE}"
_NO_MEMBER = (f"Ask the admin which member of the company this is. Never take it from the name in "
              f"WhatsApp. {_NOTHING}")
_SAME = "It is so already. Nothing changed."
_CHANGED = "This changed while the card was open, so nothing was sent. Read it again, then ask again."
_MAYBE = "There was no clear answer, so the change may have worked. Read it again before you try again."
_NO_ANSWER = "The team chats did not answer. Try again in a minute."
#: The code of a route -> the sentence of the tool.
_ROUTE_WORDS = {
    "not_found": _NOT_ON,
    "no_chat": "This group is not linked to WhatsApp now.",
    "not_linked": "This group is not linked to WhatsApp now.",
    "changed": "Another admin changed this at the same time. Read it again.",
    "no_team": "The company has no such team.",
    "team_cannot_open": "This team cannot open all that you chose. Read the choices again.",
    "no_person": "This person is not in a linked group now.",
    "verified": "A member verified this phone, so nobody else can be matched to it. If that member "
                "has left, approve the person as a guest.",
    "no_id": "WhatsApp does not show who this person is, so nobody can match them. If they are a "
             "member, ask them to link their own WhatsApp first. Else approve them as a guest.",
    "is_member": "This person is a member of the company, not a guest.",
    "not_active": "That member has no active account.",
    "busy": "Another person changes the team chats now. Try again in a minute.",
    "db_busy": "The server is busy for a moment. Try again.",
}


def notice(admin: str) -> str:
    """The notice for the group, word for word as the page makes it (``answersNotice``
    of ``answers.ts``). Fence: ``test_the_notice_is_the_one_of_the_page``."""
    return ("Our AI, Mira, reads this group for the company, and now she can answer here. "
            "If you work with us, tag Mira and ask your question. "
            "She answers in this group, so everyone here sees the answer. "
            "She uses what people said here, and work that we choose to share with this group. "
            f"Ask {admin} if you have a question.")


# ── The routes ──────────────────────────────────────────────────────────────


def _words(status: int, body: Any) -> str:
    """The plain words of an answer that is not good."""
    if status == 403:
        return _wg._NOT_ADMIN
    detail = body.get("detail") if isinstance(body, dict) else None
    code = str(detail.get("code") or "") if isinstance(detail, dict) else ""
    return _ROUTE_WORDS.get(code or ("not_found" if status == 404 else ""), "")


async def _get(act: str, path: str, member: str) -> dict[str, Any]:
    status, body = await _pin._send("GET", path, member)
    if status != 200 or not isinstance(body, dict):
        _log.info("whatsapp_answer_tool.refused", act=act, status=status)
        raise _Stop(_words(status, body) or _NO_ANSWER)
    return body


async def _post(act: str, path: str, member: str, body: dict[str, Any], *,
                timeout: float = _pin.TIMEOUT_S) -> dict[str, Any]:
    """Send the ONE write, after Approve."""
    status, answer = await _pin._send("POST", path, member, body, timeout=timeout)
    _log.info("whatsapp_answer_tool.sent", act=act, status=status)
    if status == 200:
        return answer if isinstance(answer, dict) else {}
    # A route can commit and then fail on the read of its answer, so a fault of the server
    # is never "nothing changed", also when it has a code.
    if status == 0 or status >= 500:
        raise _Stop(_MAYBE)
    said = _words(status, answer)
    raise _Stop(f"{said or 'The change was refused.'} {_NOTHING}")


async def _start() -> str:
    """The member of a write. It refuses before any request."""
    member = _wg._member()
    await _still_clear()
    return member


async def _still_clear() -> None:
    if await _cr._write_held():
        raise _Stop(_HELD)


async def _linked(member: str) -> list[dict[str, Any]]:
    """Each linked group: its id, its title and its state."""
    body = await _get("list", _wg.CHATS_PATH, member)
    if body.get("can_manage") is not True:
        raise _Stop(_wg._NOT_ADMIN)
    rows = [r for r in body.get("chats") or () if isinstance(r, dict)]
    found = [{"id": str(r.get("id")), "title": str(r.get("title") or ""), "state": r["answers"]}
             for r in rows if r.get("answers") in STATES]
    if not found:
        raise _Stop("No WhatsApp group is linked, or Mira cannot answer in groups for this "
                    "organization yet.")
    return found


def _pick(groups: list[dict[str, Any]], asked: Any) -> dict[str, Any]:
    """The one linked group that *asked* names: by the id, else by the title, else by
    a part of the title."""
    raw = str(asked or "").strip()
    want = _tc.plain_words(raw)
    names = [(g, _tc.plain_words(g["title"])) for g in groups]
    found = ([g for g in groups if raw and g["id"] == raw]
             or [g for g, name in names if want and name == want]
             or [g for g, name in names if want and f" {want} " in f" {name} "])
    if not found:
        raise _Stop(_NO_GROUP)
    if len(found) > 1:
        raise _Stop(_MANY)
    return found[0]


def _one_title(groups: list[dict[str, Any]], title: Any) -> str:
    """The title for a card. It refuses a title that does not name one group."""
    shown = _shown(title)
    if not str(title or "").strip():
        raise _Stop(f"This group has no name to show on a card. {_ON_THE_PAGE}")
    if [_shown(g.get("title")) for g in groups].count(shown) > 1:
        raise _Stop(f"Another linked group has the same name. {_ON_THE_PAGE}")
    return shown


async def _settings(member: str, gid: str, team: str = "") -> dict[str, Any]:
    more = f"?team={quote(team, safe='')}" if team else ""
    return await _get("settings", f"/team-chats/{gid}/answers{more}", member)


def _shown(value: Any) -> str:
    """The title of a group or the name of a project, as one line of a card."""
    return _ct._line(value or "", SHOWN).replace("«", "").replace("»", "").strip() or "no name"


# ── The settings in words ───────────────────────────────────────────────────


def _same(a: Any, b: Any) -> bool:
    return bool(_tc.plain_words(a)) and _tc.plain_words(a) == _tc.plain_words(b)


def _team(page: dict[str, Any], asked: str) -> str:
    """The slug of the team that *asked* names."""
    fits = ([t["slug"] for t in page["teams"] if asked == t["slug"]]
            or [t["slug"] for t in page["teams"] if _same(asked, t["name"])])
    if not fits:
        raise _Stop(_BAD_TEAM)
    name = _team_name(page, fits[0])
    if len(fits) > 1 or [_shown(t["name"]) for t in page["teams"]].count(name) > 1:
        raise _Stop(_TWO_TEAMS)
    return fits[0]


def _projects(page: dict[str, Any], asked: list[str]) -> list[str]:
    """The ids of the projects that *asked* names, out of what the team can open."""
    out: list[str] = []
    for one in asked:
        fits = [p["id"] for p in page["choices"]["projects"]
                if one == p["id"] or _same(one, p["name"])
                or _same(one, f"{p.get('parent') or ''} {p['name']}")]
        if not fits:
            raise _Stop(f"This team can open no project with the name {_cr._shown(one)}. Read "
                        f"whatsapp_answers with that team for the names. {_NOTHING}")
        if len(fits) > 1:
            raise _Stop(f"More than one project has the name {_cr._shown(one)}. Send the id of "
                        f"one, from whatsapp_answers. {_NOTHING}")
        out += [i for i in fits if i not in out]
    return out


def _records(page: dict[str, Any], asked: list[str]) -> dict[str, list[str]]:
    """``["Deals: Next step, Amount"]`` as the route takes it."""
    if asked and not page["choices"]["records"]:
        raise _Stop(f"This team cannot open the customer records. {_NOTHING}")
    out: dict[str, list[str]] = {}
    for one in asked:
        head, _, tail = str(one).partition(":")
        kind = next((k for k, label in KINDS.items() if _same(head, label) or _same(head, k)), None)
        if kind is None:
            raise _Stop(f"The kinds of record are {', '.join(KINDS.values())}. {_NOTHING}")
        out.setdefault(kind, [])
        for name in filter(None, (n.strip() for n in tail.split(","))):
            key = next((d["key"] for d in page["details"][kind]
                        if name == d["key"] or _same(name, d["label"])), None)
            if key is None and _same(name, "the name"):
                continue  # The name of a record is always in, and the read says so.
            if key is None:
                offered = ", ".join(d["label"] for d in page["details"][kind])
                raise _Stop(f"The details of {KINDS[kind]} are {offered}. {_NOTHING}")
            out[kind] += [key] if key not in out[kind] else []
    return out


def _project_words(project: dict[str, Any]) -> str:
    parent = f" of «{_shown(project['parent'])}»" if project.get("parent") else ""
    return f"The tasks of the project «{_shown(project['name'])}»{parent}"


def _clear_share(page: dict[str, Any], share: dict[str, Any]) -> None:
    """Refuse a share that a card cannot show as itself: a project whose words fit
    another project too, or a name that the card would cut."""
    lines = [_project_words(p) for p in page["choices"]["projects"]]
    for p in page["choices"]["projects"]:
        if p["id"] not in share["projects"]:
            continue
        if lines.count(_project_words(p)) > 1 or len(p["name"]) > SHOWN:
            raise _Stop(f"A card cannot show clearly which project you mean. {_ON_THE_PAGE}")


def _share_words(page: dict[str, Any], share: dict[str, Any]) -> list[str]:
    """One line for each project and each kind that Mira may share."""
    names = {p["id"]: p for p in page["choices"]["projects"]}
    out = [_project_words(names[pid]) for pid in share["projects"]]
    for kind, keys in share["records"].items():
        labels = {d["key"]: d["label"] for d in page["details"][kind]}
        out.append(f"{KINDS[kind]}: " + ", ".join(["the name", *(labels[k].lower() for k in keys)]))
    return out


def _team_name(page: dict[str, Any], slug: str | None) -> str:
    return next((_shown(t["name"]) for t in page["teams"] if t["slug"] == slug), "")


# ── The people in words ─────────────────────────────────────────────────────


def _name(person: dict[str, Any], width: int = 60) -> str:
    """The name that the person wrote, with no whole phone number. A person with no name in
    a file from WhatsApp has the number as the name."""
    plain = unicodedata.normalize("NFKC", str(person.get("name") or ""))  # circled digits
    return _PHONE.sub("(a phone number)", _ct._line(plain, width))


def _phone_end(person: dict[str, Any]) -> str:
    digits = "".join(c for c in str(person.get("phone") or "") if c.isdigit())
    return digits[-4:] if len(digits) > 4 else ""


def _status(person: dict[str, Any]) -> str:
    if person.get("member"):
        how = "verified by the member" if person.get("how") == "verified" else "matched by an admin"
        who = _wg._person_name(person.get("member_name"), str(person["member"]))
        return f"{who} ({person['member']}), a member of the company, {how}"
    return "a guest" if person.get("guest") else "not known"


async def _people(member: str) -> list[dict[str, Any]]:
    body = await _get("people", PEOPLE_PATH, member)
    return [g for g in body.get("groups") or () if isinstance(g, dict)]


def _find(groups: list[dict[str, Any]], pid: str) -> tuple[dict[str, Any], dict[str, Any]]:
    for g in groups:
        for p in g.get("people") or ():
            if pid and p.get("id") == pid:
                return g, p
    raise _Stop(_NO_PERSON)


def _one_person(groups: list[dict[str, Any]], pid: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """The group and the person for a card. It refuses a person who looks on the card like
    another person of the group: the admin could give a stranger the rights of a member."""
    group, person = _find(groups, pid)
    look = (_tc.plain_words(_shown(_name(person))), _phone_end(person))
    if any(p.get("id") != pid and (_tc.plain_words(_shown(_name(p))), _phone_end(p)) == look
           for p in group.get("people") or ()):
        raise _Stop(_TWO_PERSONS)
    return group, person


# ── The tools ───────────────────────────────────────────────────────────────


@annotate(read_only=True, idempotent=True, open_world=False)
async def whatsapp_answers(group: str = "", team: str = "") -> dict[str, Any]:
    """Read if Mira answers in the linked WhatsApp groups, and why she is silent. With a group, read its settings and what its team can share. For an admin. It reads no message and changes nothing.

    Args:
        group: the name or the id of a linked group. Empty lists each linked group.
        team: another team of the company, to see what that team could share.
    """
    try:
        member = _wg._member()
        groups = await _linked(member)
        if not str(group or "").strip():
            rows: Any = [{"id": g["id"], "name": _shown(g["title"]), "state": g["state"],
                          "means": STATES[g["state"]]} for g in groups]
        else:
            picked = _pick(groups, group)
            page = await _settings(member, picked["id"])
            # The read of another team holds only what THAT team can open, also of the share.
            shares = _share_words(page, page["share"]) if page["on"] else []
            if str(team or "").strip():
                page = await _settings(member, picked["id"], _team(page, team.strip()))
            rows = {
                "id": picked["id"], "name": _shown(picked["title"]), "state": picked["state"],
                "means": STATES[picked["state"]], "team": _team_name(page, page["team"]) or None,
                "paused_here": page["paused"]["group"],
                "paused_everywhere": page["paused"]["company"],
                "shares": shares,
                "people_may_ask_for_a_task": page["tasks"],
                "teams": [_shown(t["name"]) for t in page["teams"]],
                "choices_of": _team_name(page, page["choices"]["team"]) or None,
                "projects": [{"id": p["id"], "name": _shown(p["name"]), "parent": p.get("parent")}
                             for p in page["choices"]["projects"]],
                "records": {KINDS[k]: [d["label"] for d in v] for k, v in page["details"].items()}
                if page["choices"]["records"] else {},
            }
    except _Stop as exc:
        return _wg._refusal(str(exc))
    block, frame = _ct._block("WHATSAPP ANSWERS", rows)
    return {"ok": True, "groups": block, "note": frame.note(_NOTE)}


@annotate(read_only=False, idempotent=False, open_world=True)
async def set_whatsapp_answers(
    group: str, on: bool, team: str = "", projects: list[str] | None = None,
    records: list[str] | None = None, tasks: bool | None = None,
) -> dict[str, Any]:
    """Turn Mira's answers in one linked WhatsApp group on or off, or change what she may share there, after one card. For an admin only.

    A turn-on needs a team and starts with nothing shared: Mira then uses only what people
    said in the group. The admin posts the notice of the card in the group first. Leave a
    value out to keep it. Off removes the settings of the group.

    Args:
        group: the name or the id of a linked group.
        on: true to let Mira answer, false to stop it.
        team: the team of the company that the group belongs to.
        projects: the projects whose tasks Mira may share, by name. An empty list shares none.
        records: the customer records that she may share, such as "Deals" or "Deals: Next step, Amount". An empty list shares none.
        tasks: true when a person of the company may ask Mira in the group to make a task.
    """
    try:
        member = await _start()
        groups = await _linked(member)
        picked = _pick(groups, group)
        gid, title = picked["id"], _one_title(groups, picked["title"])
        before = await _settings(member, gid)
        if not on:
            if not before["on"]:
                raise _Stop(_SAME)
            chosen, body = "", {"on": False}
            heading, rows = "Turn off Mira's answers in this group?", [
                ("group", f"Group: «{title}»"),
                ("off", "Mira stops at once. The settings of this group go away."),
                ("again", "A new start needs a new notice. A pause keeps the settings.")]
            text = "Approve to turn the answers off. Reject to leave them as now."
        else:
            # A saved team counts by its id alone: a removed one never becomes a team of that name.
            wanted = team.strip() or before["team"]
            if not (team.strip() or wanted in [t["slug"] for t in before["teams"]]):
                raise _Stop(_NO_TEAM)
            chosen = _team(before, wanted)
            # The choices of that team. The read has the same settings.
            before = await _settings(member, gid, chosen)
            kept = before["share"]
            share = {"projects": list(kept["projects"]) if projects is None
                     else _projects(before, projects),
                     "records": dict(kept["records"]) if records is None
                     else _records(before, records)}
            if tasks and before["tasks"] is None:
                raise _Stop(_NO_TASKS)
            may_ask = bool(before["tasks"]) if tasks is None else tasks
            starts = not before["on"]
            body = {"on": True, "team": chosen, "share": share, "seen": before["seen"],
                    "tasks": None if before["tasks"] is None else may_ask,
                    "notice_confirmed": starts}
            if not starts and (chosen, share, may_ask) == (
                    before["team"], kept, bool(before["tasks"])):
                raise _Stop(_SAME)
            _clear_share(before, share)
            lines = _share_words(before, share)
            rows = [("group", f"Group: «{title}»"),
                    ("team", f"The group belongs to the team «{_team_name(before, chosen)}»."),
                    ("base", "Mira uses what people said in this group. Everyone there sees her "
                             "answers.")]
            rows += [(f"share {i}", f"She may also share: {line}")
                     for i, line in enumerate(lines, 1)]
            if not lines:
                rows.append(("nothing", "She shares nothing else."))
            if before["tasks"] is not None:
                rows.append(("tasks", "A person of the company may ask her for a task. The task "
                                      "waits for the Yes of that person." if may_ask else
                             "Nobody can ask her for a task there."))
            heading = ("Turn on Mira's answers in this group?" if starts
                       else "Change what Mira may do in this group?")
            text = "Approve to save this. Reject to leave it as now."
            if starts:
                admin = (await _wg._person(member, "me"))[1]
                rows.append(("notice", f"The notice: {notice(admin)}"))
                text = ("Post the notice below in the WhatsApp group and pin it first. Approve "
                        "says that you did.")
        await _wg._approved(heading, title, text, rows)
        if await _settings(member, gid, chosen) != before:
            raise _Stop(_CHANGED)
        await _still_clear()
        await _post("save", f"/team-chats/{gid}/answers", member, body)
    except _Stop as exc:
        return _wg._refusal(str(exc))
    return {"ok": True, "decision": "approved", "on": on,
            "answer": "Saved. Read whatsapp_answers to see if Mira answers there now or why she "
                      "is silent." if on else "Saved. Mira does not answer in this group now.",
            "open": f"/team-chats/{gid}"}


@annotate(read_only=False, idempotent=True, open_world=True)
async def pause_whatsapp_answers(paused: bool, group: str = "") -> dict[str, Any]:
    """Pause Mira's answers in one linked WhatsApp group or in every group, or end that pause, after one card. The settings stay. For an admin only.

    Args:
        paused: true to pause, false to let her answer again.
        group: the name or the id of a linked group. Empty means every group of the company.
    """
    try:
        member = await _start()
        groups = await _linked(member)
        one = bool(str(group or "").strip())
        picked = _pick(groups, group) if one else groups[0]
        where = "group" if one else "company"
        gid = picked["id"]
        title = _one_title(groups, picked["title"]) if one else "Every group"
        now = (await _settings(member, gid))["paused"]
        if now[where] is paused:
            raise _Stop(_SAME)
        rows = [("where", f"Group: «{title}»" if one
                 else f"Every linked group of the company: {len(groups)}")]
        if paused:
            rows.append(("stop", "Mira stops at once. The settings stay."))
        else:
            rows.append(("go", "Mira answers again where the answers are on."))
            if one and now["company"]:
                rows.append(("still", "The pause of every group stays, so she is still silent."))
        await _wg._approved(
            "Pause Mira's answers?" if paused else "Let Mira answer again?",
            title, "Approve to do this. Reject to leave it as now.", rows)
        if (await _settings(member, gid))["paused"] != now:
            raise _Stop(_CHANGED)
        await _still_clear()
        await _post("pause", f"/team-chats/{gid}/answers/pause", member,
                    {"where": where, "paused": paused})
    except _Stop as exc:
        return _wg._refusal(str(exc))
    return {"ok": True, "decision": "approved", "paused": paused, "where": where}


@annotate(read_only=True, idempotent=True, open_world=False)
async def whatsapp_people(
    group: str = "", only_unknown: bool = False, ask_again: bool = False,
) -> dict[str, Any]:
    """List the people of the linked WhatsApp groups and who each one is: a member, a guest or not known. Mira is silent in a group while she does not know one person there. For an admin.

    Never guess who a person is from the name. A person writes any name in WhatsApp.

    Args:
        group: the name or the id of a linked group. Empty lists every group.
        only_unknown: true lists only the people who are not known.
        ask_again: true asks WhatsApp who is in this one group now. It needs a group. When WhatsApp does not answer, Mira is silent there until an ask works.
    """
    try:
        member = _wg._member()
        want = ""
        if str(group or "").strip():
            want = _pick(await _linked(member), group)["id"]
        if ask_again:
            if not want:
                raise _Stop("Name the one group to ask WhatsApp for.")
            await _still_clear()
            status, body = await _pin._send("POST", REFRESH_PATH, member, {"chat_id": want},
                                            timeout=_wg.WAIT_S)
            if status != 200 or not isinstance(body, dict):
                _log.info("whatsapp_answer_tool.refused", act="refresh", status=status)
                raise _Stop(_words(status, body) or _wg._route_words(status, body) or _NO_ANSWER)
        groups = [g for g in await _people(member) if not want or g.get("chat_id") == want]
    except _Stop as exc:
        return _wg._refusal(str(exc))
    rows = [{
        "group": _shown(g.get("title")), "list_is_whole": g.get("known") is True,
        "not_known": g.get("unmatched"),
        "people": [{"id": p.get("id"), "name_in_whatsapp": _name(p) or None,
                    "phone_ends_in": _phone_end(p) or None, "is": _status(p),
                    "member": p.get("member")}
                   for p in g.get("people") or ()
                   if not only_unknown or _status(p) == "not known"],
    } for g in groups]
    block, frame = _ct._block("WHATSAPP PEOPLE", rows)
    return {"ok": True, "groups": block, "note": frame.note(_NOTE)}


@annotate(read_only=False, idempotent=False, open_world=True)
async def say_who_is(
    person_id: str, who: Literal["member", "guest", "not known"], member: str = "",
) -> dict[str, Any]:
    """Say who one person of a linked WhatsApp group is, after one card. For an admin only.

    The admin says who it is. Never take a member from the name in WhatsApp, and never
    propose one: a person writes any name there.

    Args:
        person_id: the id of the person, from whatsapp_people.
        who: member for a person of the company, guest for an outsider that the admin approves in this one group, not known to take a match or an approval away.
        member: the name or the address of the member, as the admin said it. Only for who = member.
    """
    try:
        me = await _start()
        pid = str(person_id or "").strip()
        everyone = await _people(me)
        group, person = _one_person(everyone, pid)
        title = _one_title(everyone, group.get("title"))
        ends = _phone_end(person)
        rows = [
            ("group", f"Group: «{title}»"),
            ("person", f"Name in WhatsApp: «{_shown(_name(person))}»"
                       + (f", phone ends in {ends}" if ends else ", with no phone number")),
            ("proof", "The person wrote that name, so it proves nothing. Approve only if you know "
                      "this person."),
            ("now", f"Now: {_status(person)}")]
        if who == "member":
            if not str(member or "").strip():
                raise _Stop(_NO_MEMBER)
            if person.get("how") == "verified":
                raise _Stop(f"{_ROUTE_WORDS['verified']} {_NOTHING}")
            address, name = await _wg._person(me, str(member).strip())
            if str(person.get("member") or "").lower() == address:
                raise _Stop(_SAME)
            path, body = MATCH_PATH, {"person_id": pid, "member": address}
            rows.append(("then", f"Then: {name} ({address}). This holds in every linked group. "
                                 "Mira answers this person with the rights of that member."))
        elif who == "guest":
            if person.get("guest"):
                raise _Stop(_SAME)
            if person.get("member"):
                raise _Stop(f"{_ROUTE_WORDS['is_member']} {_NOTHING}")
            path, body = GUEST_PATH, {"person_id": pid, "guest": True}
            rows.append(("then", "Then: a guest of this one group. The guest gets no answer. While a "
                                 "guest is there, Mira shares only what people said in the group."))
        elif who == "not known":
            if person.get("member"):
                if person.get("how") == "verified":
                    raise _Stop(f"{_ROUTE_WORDS['verified']} {_NOTHING}")
                path, body = UNMATCH_PATH, {"person_id": pid}
                then = ("a guest of this group, and not known in each other group"
                        if person.get("guest") else
                        "not known. Mira is silent in each group of this person")
            elif person.get("guest"):
                path, body = GUEST_PATH, {"person_id": pid, "guest": False}
                then = "not known. Mira is silent in this group"
            else:
                raise _Stop(_SAME)
            rows.append(("then", f"Then: {then}."))
        else:
            raise _Stop(f"who is member, guest or not known. {_NOTHING}")
        await _wg._approved("Is this right?", title,
                            "Approve to save who this person is. Reject to leave it as now.", rows)
        if _one_person(await _people(me), pid)[1] != person:
            raise _Stop(_CHANGED)
        await _still_clear()
        await _post("who", path, me, body)
    except _Stop as exc:
        return _wg._refusal(str(exc))
    return {"ok": True, "decision": "approved", "is": who}


#: The tools of the pack, in the order of its skill family.
WHATSAPP_ANSWER_TOOLS = (whatsapp_answers, set_whatsapp_answers, pause_whatsapp_answers,
                         whatsapp_people, say_who_is)
