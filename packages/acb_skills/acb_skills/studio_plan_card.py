"""The structured plan card of a Studio build (STU-CF-R2, task 5548).

``studio_plan`` shows ONE card and waits. Its text (``plan_card_text``) is for the
model and for a chat that cannot draw a card: it holds « » marks, ids and counts
("Actions (6): «estimate_aggregate»"). A member must never read those (owner,
2026-12-07: "The text in the card doesn't seem to be formatted properly"). So the
card event also carries THIS payload, built from the same manifest, and the
browser draws sections from it (``StudioPlanBody.tsx``). The text stays for old
clients.

Pure, and it never raises. It reads any value. Each text is one line, with no
hidden character and no « » mark, and each list is capped, so the event stays
small. A name that the manifest does not give in words (an action id, a page id)
is made readable (``estimate_aggregate`` gives "Estimate aggregate"). That is a
fallback, and a ``title`` or a ``label`` of the manifest always wins.

The TypeScript twin of the READER is ``src/lib/studio/planCard.ts``. Fence:
``tests/unit/test_studio_plan_card.py``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Iterable
from typing import Any

from acb_skills.hidden_text import strip_hidden

#: The caps of the payload. A plan above them still shows, with a "more" count.
MAX_NAME_CHARS = 80
MAX_LINE_CHARS = 200
MAX_GAP_CHARS = 300
MAX_SCREENS = 12
MAX_OBJECTS = 12
MAX_FIELDS = 14
MAX_ACTIONS = 14
MAX_CONNECTIONS = 10
MAX_CUSTOM = 12
MAX_READY = 12
MAX_FILES = 20
MAX_WORKFLOWS = 12
MAX_VIEWS = 20
#: The most lines of what changed on a plan card, and the most characters of one. The card gate cuts a text
#: of more than 4,000 characters, and a cut card takes no late yes (``late_approve.act_of``).
MAX_SINCE_LINES = 6
MAX_SINCE_CHARS = 90

#: A field type in plain words. A type that is not here shows as its own name, readable.
_TYPE_WORDS = {
    "longText": "long text", "richText": "formatted text", "money": "amount", "datetime": "date and time",
    "checkbox": "yes or no", "select": "choice", "multiSelect": "choices", "person": "person",
    "relation": "link", "file": "file", "geo": "place", "autonumber": "number that counts up",
    "number": "number", "date": "date", "url": "link", "email": "email", "phone": "phone",
    "rating": "rating", "duration": "duration", "quantity": "quantity", "percent": "percent",
}


def _one(value: Any, limit: int = MAX_LINE_CHARS) -> str:
    """One clean line: no hidden character, no « » mark, white space made one space, cut at *limit*."""
    text = strip_hidden(str(value if value is not None else "")).replace("«", "").replace("»", "")
    line = " ".join(text.split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def readable(key: Any) -> str:
    """``estimate_aggregate`` gives "Estimate aggregate". A text with a space or a capital stays."""
    text = _one(key, MAX_NAME_CHARS)
    if not text or " " in text or text != text.lower():
        return text
    words = text.replace("_", " ").replace("-", " ").strip()
    return words[:1].upper() + words[1:]


def _named(item: Any, *keys: str) -> str:
    """The first of *keys* that *item* holds as a text, in words."""
    if isinstance(item, dict):
        for key in keys:
            if isinstance(item.get(key), str) and item[key].strip():
                return readable(item[key])
    return ""


def _capped(rows: list[Any], cap: int) -> tuple[list[Any], int]:
    return rows[:cap], max(0, len(rows) - cap)


def _screens(manifest: dict[str, Any], first: bool = False) -> tuple[list[dict[str, str]], int]:
    pages = manifest.get("pages") if isinstance(manifest.get("pages"), list) else []
    views = manifest.get("views") if isinstance(manifest.get("views"), list) else []
    titles = {str(v.get("id")): _named(v, "title", "id") for v in views if isinstance(v, dict)}
    rows: list[dict[str, str]] = []
    if pages:
        for page in pages:
            if not isinstance(page, dict):
                continue
            cells = list(page.get("cells") or [])
            for part in [*(page.get("tabs") or []), *(page.get("sections") or [])]:
                if isinstance(part, dict):
                    cells.extend(part.get("cells") or [])
            shown = [titles.get(str(c.get("view")), "") for c in cells if isinstance(c, dict)]
            shown = [s for s in dict.fromkeys(shown) if s]
            line = f"Shows {', '.join(shown[:4])}" if shown else ""
            rows.append({"name": _named(page, "title", "id") or "Screen", "line": _one(line)})
    else:
        for view in views:
            if isinstance(view, dict):
                kind = "Custom screen" if view.get("screen") else readable(view.get("block") or "")
                if first and view.get("screen"):
                    kind = ""  # every screen is code in this mode, so the words say nothing
                rows.append({"name": _named(view, "title", "id") or "Screen", "line": _one(kind)})
    shown_rows, more = _capped(rows, MAX_SCREENS)
    return shown_rows, more


def _data(manifest: dict[str, Any], first: bool = False) -> tuple[list[dict[str, Any]], int]:
    rows: list[dict[str, Any]] = []
    for obj in manifest.get("objects") or []:
        if not isinstance(obj, dict):
            continue
        fields: list[str] = []
        for f in obj.get("fields") or []:
            if not isinstance(f, dict):
                continue
            name = _named(f, "label", "key")
            kind = str(f.get("type") or "text")
            word = _TYPE_WORDS.get(kind)
            fields.append(f"{name} ({word})" if word and not first else name)
        shown, more = _capped([f for f in fields if f], MAX_FIELDS)
        rows.append({"name": _named(obj, "label", "name") or "Table", "fields": shown, "more": more})
    return _capped(rows, MAX_OBJECTS)


def _connections(manifest: dict[str, Any]) -> tuple[list[str], int]:
    """Each connection, with its account when it declares one (STU-I9a), as the text of the card shows it:
    the member sees whose account the app uses (STU-LAND review P2.3)."""
    out: list[str] = []
    for c in manifest.get("connections") or []:
        name = readable(c) if isinstance(c, str) else _named(c, "name")
        if not name:
            continue
        account = _one(c.get("as"), 80) if isinstance(c, dict) and isinstance(c.get("as"), str) else ""
        out.append(f"{name} as {account}" if account else name)
    return _capped(out, MAX_CONNECTIONS)


#: The record verbs of an object action, in the words of the card.
_RECORD_VERBS = {"create": "add", "update": "change", "delete": "delete", "list": "list",
                 "get": "", "aggregate": "", "history": "", "runs": "", "tree": "list"}


def _actions(manifest: dict[str, Any]) -> tuple[list[str], int]:
    """Each action in words. The record actions of one object (``object:<o>.<op>``)
    fold into ONE line, such as "Add, change, delete and list purchase requests",
    so the card never lists "Purchase request get" and its siblings."""
    verbs: dict[str, list[str]] = {}
    out: list[str] = []
    for a in manifest.get("actions") or []:
        uses = a.get("uses") if isinstance(a, dict) else None
        m = re.fullmatch(r"object:([a-z][a-z0-9_]*)\.([a-z_]+)", uses) if isinstance(uses, str) else None
        if m and m.group(2) in _RECORD_VERBS and not (a.get("title") or "").strip():
            if m.group(1) not in verbs:
                verbs[m.group(1)] = []
                out.append("\x00" + m.group(1))
            verb = _RECORD_VERBS[m.group(2)]
            if verb and verb not in verbs[m.group(1)]:
                verbs[m.group(1)].append(verb)
            continue
        named = _named(a, "title", "id")
        if named:
            out.append(named)
    lines: list[str] = []
    for item in out:
        if item.startswith("\x00"):
            obj = item[1:]
            vs = [v for v in ("add", "change", "delete", "list") if v in verbs[obj]] or ["read"]
            vs += [v for v in verbs[obj] if v not in vs]
            said = vs[0] if len(vs) == 1 else ", ".join(vs[:-1]) + " and " + vs[-1]
            noun = readable(obj).lower()
            lines.append((said[0].upper() + said[1:]) + " " + (noun if noun.endswith("s") else noun + "s"))
        else:
            lines.append(item)
    return _capped(lines, MAX_ACTIONS)


def _pieces(pieces: Any) -> tuple[list[dict[str, str]], int, list[str]]:
    """The custom pieces (at most :data:`MAX_CUSTOM`), the count of the custom pieces past the cap, and the
    ready-made needs. The count keeps the card honest: a custom piece past the cap still shows as "more"."""
    custom: list[dict[str, str]] = []
    ready: list[str] = []
    for p in pieces if isinstance(pieces, list) else []:
        if not isinstance(p, dict):
            continue
        if p.get("source") == "prebuilt":
            need = _one(p.get("need"), MAX_LINE_CHARS)
            if need:
                ready.append(need)
        else:
            custom.append({"kind": _one(p.get("kind"), 20) or "screen", "need": _one(p.get("need"), MAX_LINE_CHARS),
                           "gap": _one(p.get("gap"), MAX_GAP_CHARS)})
    shown, more = _capped(custom, MAX_CUSTOM)
    return shown, more, ready[:MAX_READY]


def _icon(manifest: dict[str, Any]) -> str | None:
    for section in manifest.get("nav") or []:
        for row in (section.get("rows") if isinstance(section, dict) else None) or []:
            if isinstance(row, dict) and isinstance(row.get("icon"), str) and row["icon"].strip():
                return _one(row["icon"], 40)
    return None


def _runtime(kind: str, first: bool = False) -> str:
    if first:
        # The plan card of a code-first org says only what a member must know: a server runs part of it.
        return "Part of it runs on a server." if kind in ("sandbox", "packages") else ""
    if kind in ("sandbox", "packages"):
        return "It runs on the sandbox. That is not priced yet."
    return "It runs in the browser. It costs nothing on the server."


def _workflows(manifest: dict[str, Any]) -> tuple[list[str], int]:
    out = [_named(w, "title", "name", "id") for w in manifest.get("workflows") or []]
    return _capped([w for w in out if w], MAX_WORKFLOWS)


def _views(manifest: dict[str, Any]) -> tuple[list[str], int]:
    """The views by name, when the app has pages. With no page, the screens ARE the views."""
    if not (isinstance(manifest.get("pages"), list) and manifest["pages"]):
        return [], 0
    out = [_named(v, "title", "id") for v in manifest.get("views") or []]
    return _capped([v for v in out if v], MAX_VIEWS)


def _skill(manifest: dict[str, Any]) -> str:
    skill = manifest.get("skill")
    if not isinstance(skill, dict):
        return ""
    n = len(skill["actions"]) if isinstance(skill.get("actions"), list) else 0
    return f"A skill for the chat, with {n} action{'' if n == 1 else 's'}."


def _nav(manifest: dict[str, Any]) -> str:
    nav = manifest.get("nav")
    if not (isinstance(nav, list) and nav):
        return ""
    rows = sum(len(x["rows"]) for x in nav if isinstance(x, dict) and isinstance(x.get("rows"), list))
    return (f"{len(nav)} menu section{'' if len(nav) == 1 else 's'}, "
            f"{rows} menu row{'' if rows == 1 else 's'}")


def _files_summary(lines: list[str] | None) -> dict[str, Any] | None:
    """The head line of the Files section: ``Files: N code files, M lines, hash H. ...``."""
    for line in lines or []:
        m = re.match(r"^Files: (\d+) code files?, (\d+) lines?, hash ([0-9a-f]{1,64})\.", line)
        if m:
            return {"count": int(m.group(1)), "lines": int(m.group(2)), "hash": m.group(3)}
    return None


def _files(lines: list[str] | None) -> list[dict[str, Any]]:
    """The rows of the Files section: its text lines are ``- «path»: N lines, M characters``."""
    rows: list[dict[str, Any]] = []
    for line in lines or []:
        m = re.match(r"^- «(.+?)»: (\d+) lines?", line)
        if m:
            rows.append({"path": _one(m.group(1), 120), "lines": int(m.group(2))})
    return rows[:MAX_FILES]


#: The most characters of :func:`plan_json`. A manifest of the chat holds at most 24,000 (``studio_tools.
#: MAX_MANIFEST_CHARS``), and the rest is room for the escapes.
MAX_PLAN_JSON_CHARS = 32_000
#: The characters that could close a fence, or pose as a mark or a platform tag.
_MARKS = frozenset("<>[]«»")
_FORGED_ANSWER = re.compile(r"(my\s+answer\s*):", re.IGNORECASE)


def plan_json(manifest: Any) -> str | None:
    """*manifest*, WHOLE, as one line of JSON for the run of a late yes (task 6012), or None when it is too
    big or JSON cannot hold it. ``json.loads`` gives the same manifest back, so a save of it has the hash
    that the member approved.

    The names in it are the words of a member, so the text is inert: each character that could close a
    fence, pose as a platform tag or hide is a ``\\u`` escape. Only a string can hold one."""
    try:
        text = _inert(manifest)
    except (TypeError, ValueError, RecursionError):
        return None
    return text if len(text) <= MAX_PLAN_JSON_CHARS else None


def _inert(value: Any) -> str:
    if isinstance(value, dict):
        return "{" + ",".join(f"{_inert(str(k))}:{_inert(v)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_inert(v) for v in value) + "]"
    if not isinstance(value, str):
        return json.dumps(value, allow_nan=False)
    text = json.dumps(value, ensure_ascii=False)
    text = "".join(f"\\u{ord(c):04x}" if c in _MARKS else json.dumps(c)[1:-1] if ord(c) > 126 and _odd(c) else c
                   for c in text)
    return _FORGED_ANSWER.sub(lambda m: m.group(1) + "\\u003a", text)


def _odd(char: str) -> bool:
    """True for a character that no person sees, or that looks like another one."""
    return unicodedata.category(char)[0] in "CZ" or unicodedata.normalize("NFKC", char) != char


def since_card_lines(lines: list[str]) -> tuple[str, ...]:
    """What changed since the last plan card, as the card shows it: short lines, and a count of the rest."""
    shown, more = _capped(lines, MAX_SINCE_LINES)
    return (*(_one(x, MAX_SINCE_CHARS) for x in shown), *([f"and {more} more"] if more else []))


#: SHARE-1c-5, dark: a save can show one more card in a run that holds text of another member.
_SHARED_LINE = ("This chat holds text of an app or a skill of another member, so a save can show one more "
                "card.")


def approve_line(held: bool, first: bool = False, shared: bool = False) -> str:
    """What Approve does, in one sentence, for the member. With *first* (an org on
    ``STUDIO_CODE_FIRST_ORGS``) the plan card publishes nothing: a publish shows its own card. With
    *shared* (SHARE-1c-5) and not *held*, it also says that a save can show one more card."""
    if first and shared and not held:
        return f"{approve_line(held, first)} {_SHARED_LINE}"
    if first:
        return "Approve starts the build. Nothing goes live: you approve the publish later, on its own card."
    if held:
        from acb_skills.egress import in_words_of_mark

        return in_words_of_mark(
            "Approve starts the build. This chat read outside mail, so a save and a publish each show one more "
            "card. When the app is published, its tables are made in your organization.")
    if shared:
        return (f"Approve saves and publishes this app now. {_SHARED_LINE} Its tables are made in your "
                "organization, and a publish cannot be undone yet.")
    return ("Approve saves and publishes this app now, with no other card. Its tables are made in your "
            "organization, and a publish cannot be undone yet.")


def plan_card_data(manifest: Any, *, held: bool = False, added: list[dict[str, str]] | None = None,
                   skipped: list[str] | None = None, pieces: Any = None, audience: Any = None,
                   files: list[str] | None = None, runtime: str = "none", parts: int = 0,
                   tables: str = "", first: bool = False, since: Iterable[str] = (),
                   shared: bool = False) -> dict[str, Any]:
    """The sections of the plan card, from the manifest that the member approves.

    Each section of the text of the card (``studio_tools.plan_card_text``) has its twin here, so the card
    hides nothing that Approve publishes (STU-LAND, task 5554). *parts* and *tables* are the Parts line and
    the tables line of that text (``parts_count`` and ``structure_line``), which the caller passes.

    With *first* (STU-PLAN-CARD, task 5554) the card reads in five seconds. The payload then holds plain
    words only: no type mark on a field, no parts count, no tables line, no menu line and no cost line.
    The text of the card for the model does not change. *since* is what changed since the last card of this
    app, in words (``studio_publish_card.since_lines``)."""
    doc = manifest if isinstance(manifest, dict) else {}
    screens, screens_more = _screens(doc, first)
    data, data_more = _data(doc, first)
    actions, actions_more = _actions(doc)
    connections, connections_more = _connections(doc)
    workflows, workflows_more = _workflows(doc)
    views, views_more = _views(doc)
    custom, custom_more, ready = _pieces(pieces)
    notes: list[str] = []
    if added:
        names = list(dict.fromkeys(readable(a["uses"][len("object:"):].split(".")[0]) for a in added))
        notes.append(f"Added the actions to create, change and delete a record for {', '.join(names[:5])}.")
    if skipped:
        notes.append(f"Record actions were NOT added for {', '.join(readable(s) for s in skipped[:5])}, "
                     "because the app is too big. Split the app to get them.")
    changed = [_one(line) for line in since]
    if changed:
        notes += ["Changed since the last card:", *changed]
    return {
        "name": _named(doc, "name", "id") or "Your app",
        "icon": _icon(doc),
        "purpose": _one(doc.get("purpose"), MAX_LINE_CHARS) if isinstance(doc.get("purpose"), str) else "",
        "screens": screens, "screens_more": screens_more,
        "data": data, "data_more": data_more,
        "actions": actions, "actions_more": actions_more,
        "connections": connections, "connections_more": connections_more,
        "workflows": workflows, "workflows_more": workflows_more,
        "views": views, "views_more": views_more,
        "skill": _skill(doc),
        "nav": "" if first else _nav(doc),
        "parts": parts if isinstance(parts, int) and parts > 0 and not first else 0,
        "tables": _one(tables, MAX_LINE_CHARS) if isinstance(tables, str) and not first else "",
        "audience": _one(audience, 120) if isinstance(audience, str) else "",
        "custom": custom, "custom_more": custom_more, "ready_made": ready,
        "files": _files(files),
        "files_summary": _files_summary(files),
        "notes": notes,
        "runtime": _runtime(runtime, first),
        "cost": "" if first else "Build cost: not priced yet.",
        "first": bool(first),
        "approve": approve_line(held, first, shared),
        "held": bool(held),
    }
