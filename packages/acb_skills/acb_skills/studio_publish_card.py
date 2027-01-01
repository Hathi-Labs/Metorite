"""The publish card of a Studio app: what a publish changes, in plain words.

Spec: ``project-docs/specs/ai_studio.md`` section 6.3 and ``ai_studio_rows/G16.md``
("The publish card"). For an org on ``STUDIO_CODE_FIRST_ORGS``, ``studio_publish``
shows ONE card before each publish. The card says what changed since the live
version. This module makes that text. The tool reads the two versions, shows
the card and sends the publish.

**Nothing hides.** :func:`parts_of` splits a manifest and its files into parts, and
each bit of them is in exactly one part. So a change of any part is a row of the
card. The card that the member sees (:func:`payload`) holds every row, whole: a long
row goes on in the next row, and no row ends with a count. Only the TEXT for the model
(:func:`card_text`) may count rows, and never in a chat that read outside mail. A row
that widens what the app may do (a line of ``studio_consent.widens``) counts in no
text: it shows, or the card is refused and nothing is published.

**What the member never sees.** No id, no hash and no « » mark. The text for the model
and for a chat with no card (:func:`card_text`) ends with the two hashes. They bind the
text to the exact draft, so a late approval of one card never fits another draft.

**Linear work.** A member writes the files, so each pass over them is linear: a hostile
file of 5 MiB costs a few seconds in a thread, and it stops no other tenant.

Pure. No I/O, and it never raises on a value of another shape. The TypeScript twin of
the READER is ``src/lib/studio/publishCard.ts``. Fence:
``tests/unit/test_studio_publish_card.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

from acb_common.studio_consent import consent, widens
from acb_common.studio_search_text import newly_sent
from acb_common.studio_sensitivity import (
    NO_ROLE_LOSES,
    Levels,
    closed_objects,
    raw_levels,
    with_levels,
)

from acb_skills.hidden_text import strip_hidden

#: The most characters of one row of the card. A longer row goes on in the next one
#: (:func:`wrapped`). It holds one whole connection scope
#: (``studio_manifest.MAX_CONNECTION_SCOPE_CHARS``) and the words around it.
MAX_ROW_CHARS = 220
#: The start of a row that goes on from the row above it.
_GOES_ON = "… "
#: The most characters of the whole payload as JSON. A bigger card is refused.
MAX_CARD_CHARS = 40_000
#: The most characters of the name of the app in the title.
MAX_NAME_CHARS = 80
#: The rows of one group in the text for the model, from the first try to the last.
_TEXT_ROWS = (None, 30, 12, 6, 3)
#: The end of a line of that text which counts rows that widen the app.
_ON_THE_CARD = "more, and the card of the member lists each one"
#: Between the kind and the names of a part key. No name of a manifest holds it.
_SEP = "\x1f"
#: The imports of the frame: React and the two parts of the kit. They are no library. The map
#: engine ``maplibre-gl`` is one, so the card names it (STU-MAPS MAPS-1b-iii, task 6432).
_RUNTIME_IMPORTS = frozenset({"react", "react/jsx-runtime", "react-dom", "react-dom/client",
                              "@cc/ui/blocks", "@cc/ui/maps"})
#: The spec of an import. Each repeat is possessive or bounded, so a search is linear. A
#: text that looks like an import counts too, so the card may name one library too many.
_IMPORT = (r"(?:\bfrom\s*+|\bimport\s*+(?:\(\s*+)?+|\brequire\s*+\(\s*+)"
           r"(?:\"([^\"\n]{1,200})\"|'([^'\n]{1,200})'|`([^`\n]{1,200})`)")
_SOURCE_ENDINGS = (".ts", ".tsx")
_UUID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"

#: The groups of the card, in order, with the title of each.
GROUPS: tuple[tuple[str, str], ...] = (
    ("code", "Screens and code"),
    ("pages", "Pages and views"),
    ("data", "Data it keeps"),
    ("actions", "What it can do"),
    ("access", "New access"),
    ("libraries", "New libraries"),
    ("other", "Other changes"),
)
#: The words for a changed part of the app that has no group of its own.
_APP_WORDS = {
    "name": "The name of the app", "purpose": "The description", "logo": "The logo", "assets": "The graphics",
    "nav": "The menu", "skill": "The chat skill", "roles": "The roles",
    "runtime": "Where the code runs", "shell": "The quick actions of the app",
    "connections": "The connections", "team": "The team of the app",
}


def _digest(value: Any) -> str:
    try:
        text = json.dumps(value, sort_keys=True, ensure_ascii=True, default=repr)
    except (TypeError, ValueError):
        text = repr(value)
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


# ── The words ───────────────────────────────────────────────────────────────


def _plain(value: Any) -> str:
    """One clean line, never cut: no hidden character, no « » mark, and white space made one space."""
    text = strip_hidden(str(value if value is not None else "")).replace("«", "").replace("»", "")
    return " ".join(text.split())


def _words(key: Any) -> str:
    """``estimate_aggregate`` gives "Estimate aggregate". A text with a space or a capital stays. Never cut."""
    text = _plain(key)
    if not text or " " in text or text != text.lower():
        return text
    said = text.replace("_", " ").replace("-", " ").strip()
    return said[:1].upper() + said[1:]


def wrapped(text: str, width: int = MAX_ROW_CHARS) -> list[str]:
    """*text* as rows of at most *width* characters. Each character of it is in one row."""
    out: list[str] = []
    at = 0
    while at < len(text) or not out:
        room = width - (len(_GOES_ON) if out else 0)
        end = at + room
        if end < len(text):
            space = text.rfind(" ", at + room // 2, end + 1)
            end = space if space > at else end
        out.append((_GOES_ON if out else "") + text[at:end].strip())
        at = end
    return out


def _distinct(texts: Iterable[str]) -> list[str]:
    """Each text once for each thing that it names. Two things with one name read "Send (1 of 2)" and
    "Send (2 of 2)", so no thing hides behind another one."""
    rows = list(texts)
    many = Counter(rows)
    seen: Counter[str] = Counter()
    out: list[str] = []
    for text in rows:
        seen[text] += 1
        out.append(text if many[text] == 1 else f"{text} ({seen[text]} of {many[text]})")
    return out


def _row(text: str, *, reach: bool = False, short: str | None = None, adds: bool = False) -> dict[str, Any]:
    """One row. *reach* is a row that widens what the app may do: no count hides it. *short* is the same
    row in fewer words, for the text of the model. *adds* is a new table or a new field."""
    return {"text": text, "reach": reach, "short": short or text, "adds": adds}


# ── The parts ───────────────────────────────────────────────────────────────


def parts_of(manifest: Any, files: Mapping[str, str] | None = None) -> dict[str, str]:
    """Each part of an app, as a key and a short hash.

    The key is the kind and the names (``field`` + table + field). Each item of the lists of
    the manifest is one part, each other top-level key is one ``app`` part, and each file is
    one part. An item with no name goes in the ``app`` part of its list, so nothing is lost."""
    out: dict[str, str] = {}
    rest = dict(manifest) if isinstance(manifest, Mapping) else {}
    for kind, key in (("page", "pages"), ("view", "views"), ("action", "actions"),
                      ("workflow", "workflows"), ("connection", "connections"), ("table", "objects")):
        raw = rest.pop(key, None)
        odd: list[Any] = [] if raw is None or isinstance(raw, list) else [raw]
        for item in _list(raw):
            name = _name_of(kind, item)
            if name is None:
                odd.append(item)
            elif kind == "table":
                _put_table(out, name, item)
            else:
                _put(out, item, kind, name)
        if odd:
            _put(out, odd, "app", key)
    for key, value in rest.items():
        if value is not None:
            _put(out, value, "app", str(key))
    for path, text in (files or {}).items():
        _put(out, text, "file", str(path))
    return out


def _put(out: dict[str, str], value: Any, *names: str) -> None:
    base = key = _SEP.join(n.replace(_SEP, " ") for n in names)
    n = 2
    while key in out:  # two items with one name are two parts
        key = f"{base}{_SEP}#{n}"
        n += 1
    out[key] = _digest(value)


def _name_of(kind: str, item: Any) -> str | None:
    """The name of an item of a list of the manifest, or None for an item with none."""
    if kind == "connection" and isinstance(item, str):
        return item
    found = item.get("name" if kind in ("connection", "table") else "id") if isinstance(item, Mapping) else None
    return found if isinstance(found, str) else None


def _put_table(out: dict[str, str], name: str, obj: Mapping[str, Any]) -> None:
    """The parts of one table: each field, its rules, its access, its sample rows, and the rest."""
    own = dict(obj)
    fields = own.pop("fields", None)
    lost: list[Any] = [] if fields is None or isinstance(fields, list) else [fields]
    for f in _list(fields):
        if isinstance(f, Mapping) and isinstance(f.get("key"), str):
            _put(out, f, "field", name, f["key"])
        else:
            lost.append(f)
    for key in ("rules", "access", "samples"):
        if own.get(key) is not None:
            _put(out, own[key], key, name)
        own.pop(key, None)
    _put(out, [own, lost], "table", name)


class _Changes:
    """The parts that are new, changed and gone, by kind: the lists of the names of each."""

    def __init__(self, before: Mapping[str, str], after: Mapping[str, str]) -> None:
        self.new: dict[str, list[tuple[str, ...]]] = {}
        self.changed: dict[str, list[tuple[str, ...]]] = {}
        self.gone: dict[str, list[tuple[str, ...]]] = {}
        for key, value in after.items():
            if key not in before:
                self._add(self.new, key)
            elif before[key] != value:
                self._add(self.changed, key)
        for key in before:
            if key not in after:
                self._add(self.gone, key)

    @staticmethod
    def _add(into: dict[str, list[tuple[str, ...]]], key: str) -> None:
        kind, *names = key.split(_SEP)
        into.setdefault(kind, []).append(tuple(names))

    def each(self, kind: str) -> list[tuple[str, tuple[str, ...]]]:
        """Each change of *kind* as its state and its names: the new ones first."""
        return [(state, names) for state, found in
                (("new", self.new), ("changed", self.changed), ("removed", self.gone))
                for names in found.get(kind, [])]


# ── The names, in words ─────────────────────────────────────────────────────


class _Names:
    """The words of the parts of an app. The newest manifest wins, and a part that only the
    old one holds keeps its old words. A part that neither holds reads as its name."""

    def __init__(self, *manifests: Any) -> None:
        self.words: dict[tuple[str, ...], str] = {}
        self.screens: dict[str, str] = {}
        for m in reversed([x for x in manifests if isinstance(x, Mapping)]):
            for kind, key in (("page", "pages"), ("view", "views"), ("action", "actions"),
                              ("workflow", "workflows")):
                for item in _list(m.get(key)):
                    if isinstance(item, Mapping) and isinstance(item.get("id"), str):
                        self._set((kind, item["id"]), item.get("title"), item.get("name"), item["id"])
            for view in _list(m.get("views")):
                if isinstance(view, Mapping) and isinstance(view.get("screen"), str):
                    title = view.get("title")
                    if isinstance(title, str) and title.strip():
                        self.screens[view["screen"].casefold()] = _plain(title)
            for obj in _list(m.get("objects")):
                if not (isinstance(obj, Mapping) and isinstance(obj.get("name"), str)):
                    continue
                self._set(("table", obj["name"]), obj.get("label"), obj["name"])
                for f in _list(obj.get("fields")):
                    if isinstance(f, Mapping) and isinstance(f.get("key"), str):
                        self._set(("field", obj["name"], f["key"]), f.get("label"), f["key"])

    def _set(self, key: tuple[str, ...], *texts: Any) -> None:
        for text in texts:
            if isinstance(text, str) and _plain(text):
                self.words[key] = _words(text)
                return

    def of(self, kind: str, *names: str) -> str:
        return self.words.get((kind, *names)) or _words(names[-1] if names else kind) or "Unnamed"

    def screen(self, name: str) -> str:
        return self.screens.get(name.casefold()) or _words(name)


def _and(items: Iterable[str]) -> str:
    got = [i for i in items if i]
    return got[0] if len(got) == 1 else f"{', '.join(got[:-1])} and {got[-1]}" if got else ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ── The code ────────────────────────────────────────────────────────────────


def _line_counts(old: str, new: str) -> tuple[int, int]:
    """The lines added and the lines removed between two texts. It counts each line, with no order, so a
    line that only moved counts in neither. That is linear work for any text: ``difflib`` takes 24 seconds
    on one hostile file of 16 KB."""
    was, now = Counter(old.splitlines()), Counter(new.splitlines())
    return sum((now - was).values()), sum((was - now).values())


def _unit(path: str) -> tuple[str, str]:
    """The unit of the app that a file belongs to: the kind, and the name."""
    parts = path.split("/")
    if parts[0] == "screens" and len(parts) > 1:
        return "screen", re.sub(r"\.tsx?$", "", parts[1])
    if parts[0] == "modules" and len(parts) > 1:
        return "server", parts[1]
    return "shared", path


def code_rows(old: Mapping[str, str], new: Mapping[str, str], names: _Names) -> list[dict[str, Any]]:
    """One row for each screen, and one for each other unit of code, that changed. Each file
    that changed counts in exactly one row."""
    units: dict[tuple[str, str], dict[str, Any]] = {}
    held_before = {_unit(p) for p in old}
    held_now = {_unit(p) for p in new}
    for path in sorted(set(old) | set(new)):
        if old.get(path) == new.get(path):
            continue
        kind, name = key = _unit(path)
        added, removed = _line_counts(old.get(path, ""), new.get(path, ""))
        row = units.setdefault(key, {"kind": kind, "name": name, "added": 0, "removed": 0})
        row["added"] += added
        row["removed"] += removed
    out: list[dict[str, Any]] = []
    for key, row in units.items():
        state = "new" if key not in held_before else "removed" if key not in held_now else "changed"
        kind, name = key
        title = (names.screen(name) if kind == "screen"
                 else _words(name) if kind == "server" else _plain(name))
        out.append({"text": title, "kind": kind, "state": state,
                    "added": row["added"], "removed": row["removed"]})
    order = {"screen": 0, "server": 1, "shared": 2}
    return sorted(out, key=lambda r: (order[r["kind"]], r["text"]))


_CODE_NOUN = {"screen": "screen", "server": "code that runs on the server", "shared": "code that the screens share"}


def code_line(row: Mapping[str, Any]) -> str:
    """A row of code in words: ``Calculator (screen): 40 lines added, 12 removed``."""
    noun = _CODE_NOUN.get(str(row.get("kind")), "code")
    state = row.get("state")
    head = f"{row.get('text')} ({'new ' if state == 'new' else ''}{noun}{', removed' if state == 'removed' else ''})"
    added, removed = int(row.get("added") or 0), int(row.get("removed") or 0)
    if state == "removed":
        return head
    if not (added or removed):  # a line moved, or only the white space at an end changed
        return f"{head}: changed"
    said = f"{_plural(added, 'line')} added" if added else ""
    if removed:
        said = f"{said}, {removed} removed" if said else f"{_plural(removed, 'line')} removed"
    return f"{head}: {said}"


def _no_comments(text: str) -> str:
    """*text* with a space in place of each comment. It takes a ``//`` inside a quoted text for a comment
    too, so :func:`libraries_of` reads the text with its comments as well. Linear: after one ``/*`` that
    nothing closes, no later one is looked for."""
    out: list[str] = []
    at, pos, closes = 0, 0, True
    while (pos := text.find("/", pos)) >= 0:
        two = text[pos:pos + 2]
        end = -1
        if two == "//":
            end = text.find("\n", pos)
            end = len(text) if end < 0 else end
        elif two == "/*" and closes:
            end = text.find("*/", pos + 2)
            closes = end >= 0
            end = end + 2 if end >= 0 else -1
        if end < 0:
            pos += 1
            continue
        out.append(text[at:pos])
        at = pos = end
    out.append(text[at:])
    return " ".join(out)


def libraries_of(files: Mapping[str, str]) -> set[str]:
    """The libraries that the source files import. React, the kit and a file of the app are none. It reads
    each file with its comments and without them, so it may name one library too many."""
    found: set[str] = set()
    for path, text in files.items():
        if not path.endswith(_SOURCE_ENDINGS):
            continue
        for source in (text, _no_comments(text)):
            for raw in {m.group(1) or m.group(2) or m.group(3) for m in re.finditer(_IMPORT, source)}:
                spec = _plain(raw)
                if spec and spec not in _RUNTIME_IMPORTS and not spec.startswith((".", "/", "data:", "http")):
                    found.add(spec)
    return found


# ── The manifest ────────────────────────────────────────────────────────────


def _data_rows(ch: _Changes, names: _Names, widened: set[str]) -> list[dict[str, Any]]:
    """One row for each table whose fields, rules or access changed. *widened* names the tables whose
    fields widen what the app may do: no count hides the row of one."""
    rows: list[tuple[str, str, str, bool]] = []  # the table, the text, the short text, and what it adds
    new_tables = list(dict.fromkeys(n[0] for n in ch.new.get("table", [])))
    gone_tables = list(dict.fromkeys(n[0] for n in ch.gone.get("table", [])))
    fields: dict[str, dict[str, list[str]]] = {}
    for state, (table, *key) in ch.each("field"):
        fields.setdefault(table, {}).setdefault(state, []).append(names.of("field", table, key[0] if key else "?"))
    said: dict[str, list[str]] = {}
    brief: dict[str, list[str]] = {}
    for table in new_tables:
        got = _distinct(fields.get(table, {}).get("new", []))
        head = f"New table: {names.of('table', table)}"
        rows.append((table, head + (f" ({', '.join(got)})" if got else ""),
                     head + (f" ({_plural(len(got), 'field')})" if got else ""), True))
    for table in gone_tables:
        text = f"The table {names.of('table', table)} goes away"
        rows.append((table, text, text, False))
    for table, states in fields.items():
        if table in new_tables or table in gone_tables:
            continue
        for state in ("new", "changed", "removed"):
            got = _distinct(states.get(state, []))
            if got:
                said.setdefault(table, []).append(f"{state} {'field' if len(got) == 1 else 'fields'} {_and(got)}")
                brief.setdefault(table, []).append(f"{len(got)} {state} {'field' if len(got) == 1 else 'fields'}")
    # A rule or an access list of a NEW table is worth its own words: it runs, or it hides rows.
    for kind, word, first in (("table", "changed settings", ""), ("rules", "changed rules", "rules"),
                              ("access", "a change to who can see it", "a limit on who can see it")):
        for _state, (table, *_rest) in ch.each(kind):
            text = first if table in new_tables else "" if table in gone_tables else word
            if text and text not in said.get(table, []):
                said.setdefault(table, []).append(text)
                brief.setdefault(table, []).append(text)
    for table, parts in said.items():
        head = names.of("table", table)
        rows.append((table, f"{head}: {_and(parts)}", f"{head}: {_and(brief[table])}", any(
            p.startswith(("new field ", "new fields ")) for p in parts)))
    texts = _distinct(text for _t, text, _s, _a in rows)
    shorts = _distinct(short for _t, _x, short, _a in rows)
    return [_row(text, reach=table in widened, short=short, adds=adds)
            for (table, _x, _s, adds), text, short in zip(rows, texts, shorts, strict=True)]


#: The record verbs of an object action, in the words of the card.
_VERBS = {"create": "add", "update": "change", "delete": "delete", "list": "list", "get": "open",
          "aggregate": "count", "tree": "list", "history": "read the history of", "runs": "read the workflow runs of",
          "render": "make documents from"}


def _action_rows(ch: _Changes, new: Any, old: Any, names: _Names) -> list[dict[str, Any]]:
    """The actions that are new, changed and gone. The plain record actions of one table, such as
    ``object:quote.create``, fold into one row. Each other action has its own."""
    def said(manifest: Any, ids: set[str]) -> list[str]:
        out: list[str] = []
        verbs: dict[str, list[str]] = {}
        for a in _list(manifest.get("actions") if isinstance(manifest, Mapping) else None):
            if not (isinstance(a, Mapping) and a.get("id") in ids):
                continue
            uses, title = a.get("uses"), a.get("title")
            m = re.fullmatch(r"object:([a-z][a-z0-9_]{0,80})\.([a-z_]{1,40})", uses) if isinstance(uses, str) else None
            if m and m.group(2) in _VERBS and not a.get("set") and not (isinstance(title, str) and _plain(title)):
                verbs.setdefault(m.group(1), []).append(_VERBS[m.group(2)])
            else:
                out.append(names.of("action", str(a.get("id"))))
        for table, got in verbs.items():
            words = _and(dict.fromkeys(got))
            out.append(f"{words[:1].upper()}{words[1:]} {names.of('table', table)}")
        return out

    ids = {state: {n[0] for s, n in ch.each("action") if s == state} for state in ("new", "changed", "removed")}
    rows = [f"New: {line}" for line in said(new, ids["new"])]
    rows += [f"Changed: {names.of('action', i)}" for i in sorted(ids["changed"])]
    rows += [f"Removed: {line}" for line in said(old, ids["removed"])]
    return [_row(t) for t in _distinct(rows)]


_ACCOUNTS = {"org": "one shared account", "member": "the account of each person"}
_READ_OPS = frozenset({"list", "get", "aggregate", "tree"})
_OP_WORDS = {"create": "adds", "update": "changes", "delete": "deletes", "render": "makes documents from",
             "history": "reads the history of", "runs": "reads the workflow runs of"}


def _service(raw: str) -> str:
    """The own name of a connection, a provider or a tool server. Never the label of a table: an app could
    give a table the name of a provider, and a harmless label. ``gmail``, ``api:gmail`` and ``mcp:gmail``
    are three things, so the last two say what they are, in the words of the Integrations page."""
    # The names of the grammar: ``gmail``, ``api:acme``, ``mcp:erp`` and the tool ``mcp:erp.post_entry``.
    parts = raw[4:].split(".", 1) if raw.startswith("mcp:") else [raw.removeprefix("api:")]
    what = (" (an API connection)" if raw.startswith("api:")
            else " (an MCP server)" if raw.startswith("mcp:") and len(parts) == 1 else "")
    return (" ".join(_words(p) for p in parts if p.strip()) or "a connected service") + what


def _records(ops: str, what: str) -> str:
    """The operations of a "Reads" or a "Writes" line, in words: "Adds and changes Quotes"."""
    got = [o.strip() for o in ops.split(",")]
    said = _and(dict.fromkeys("reads" if o in _READ_OPS else _OP_WORDS.get(o, o.replace("_", " ")) for o in got))
    return f"{said[:1].upper()}{said[1:]} {what}"


def access_line(line: str, names: _Names, workflows: Mapping[str, str] | None = None) -> str:
    """One line of ``widens`` in plain words, never cut. A line of a shape that is not known keeps its own
    words with no mark, so a new kind of reach never hides. *workflows* gives the name of each workflow
    that the member can read, by its id."""
    m = re.fullmatch(r"(?:Reads|Writes) `([^`]*)`: (.*)\.", line)
    if m:
        return _records(m.group(2), names.of("table", m.group(1)))
    m = re.fullmatch(r"Needs the (?:MCP server|connection) `([^`]*)` with the ([a-z ]*) account(?:, for the scopes (.*))?\.", line)
    if m:
        who = _and(_ACCOUNTS.get(a.strip(), a.strip()) for a in m.group(2).split(" and "))
        tail = f". It asks for: {_plain(m.group(3))}" if m.group(3) else ""
        return f"Connects to {_service(m.group(1))} with {who}{tail}"
    m = re.fullmatch(r"Uses the ([a-z ]*) account for `([^`]*)`\.", line)
    if m:
        return f"Uses {_ACCOUNTS.get(m.group(1), m.group(1))} for {_service(m.group(2))}"
    m = re.fullmatch(r"Asks `([^`]*)` for the scopes (.*)\.", line)
    if m:
        return f"Asks {_service(m.group(1))} for more rights: {_plain(m.group(2))}"
    m = re.fullmatch(r"Sends through `([^`.]*)\.?([^`]*)`\.", line)
    if m:
        act = _plain(m.group(2).replace("_", " ").replace(".", " "))
        return f"Sends through {_service(m.group(1))}" + (f" ({act})" if act else "")
    m = re.fullmatch(r"Starts workflow `([^`]*)`\.", line)
    if m:
        name = _plain((workflows or {}).get(m.group(1).lower()))
        return f"Starts the workflow {name}" if name else "Starts a workflow that this card cannot name"
    m = re.fullmatch(r"Changes the `([^`]*)` rules of `([^`]*)`: (.*)\.", line)
    if m:
        return f"Changes the {_spaced(m.group(1))} rules of {names.of('table', m.group(2))}: {_plain(m.group(3))}"
    m = re.fullmatch(r"Shows the field `([^`.]*)\.([^`]*)` to the role `([^`]*)`\.", line)
    if m:
        return f"The role {_plain(m.group(3))} can now read the sensitive field {_field(m, names)}"
    m = re.fullmatch(r"Shows the field `([^`.]*)\.([^`]*)` in the AI chat of (?:the role `([^`]*)`|a member with more than one role)\.", line)
    if m:
        who = f"the role {_plain(m.group(3))}" if m.group(3) else "a member with more than one role"
        return f"In the AI chat, {who} can now read the sensitive field {_field(m, names)} too"
    m = re.fullmatch(r"Shows the field `([^`.]*)\.([^`]*)` to every member who reaches the app\.", line)
    if m:
        return f"Every member who reaches the app can read the sensitive field {_field(m, names)}"
    m = re.fullmatch(r"Lets the role `([^`]*)` change the records of `([^`]*)`\.", line)
    if m:
        return f"The role {_plain(m.group(1))} can now change the records of {names.of('table', m.group(2))}"
    m = re.fullmatch(r"Lowers the level of the field `([^`.]*)\.([^`]*)` from (\w+) to (\w+)\.", line)
    if m:
        return f"The field {_field(m, names)} is less protected: it goes from {m.group(3)} to {m.group(4)}"
    for pattern, kind, words in _LINES:
        m = re.fullmatch(pattern, line)
        if m:
            raw = m.group(1)
            return words.format(names.of(kind, raw) if kind else _service(raw) if raw.startswith("mcp:") else _spaced(raw))
    plain = re.sub(r"`([^`]*)`", lambda x: _spaced(x.group(1)), line)
    return _plain(plain.replace("the consent", "this card")).rstrip(".")


def _field(m: re.Match[str], names: _Names) -> str:
    return f"{names.of('field', m.group(1), m.group(2))} of {names.of('table', m.group(1))}"


def _spaced(raw: str) -> str:
    """An internal name with spaces: ``tasks.create`` gives "tasks create". Never cut."""
    text = _plain(raw)
    return text if " " in text else text.replace("_", " ").replace(".", " ")


#: A line of ``widens`` with one name: the pattern, the kind of the name (a part of this app, or ""), the words.
_LINES: tuple[tuple[str, str, str], ...] = (
    (r"Opens `([^`]*)` to every member who reaches the app\.", "table", "Opens {} to every member who reaches the app"),
    (r"Changes who can see `([^`]*)`\.", "table", "Changes who can see {}"),
    (r"Changes the record tabs of `([^`]*)`\.", "table", "Changes the record tabs of {}"),
    (r"Changes the source of the view `([^`]*)`\.", "view", "Changes the source of the view {}"),
    (r"Changes the fields that the action `([^`]*)` sets\.", "action", "Changes the fields that the action {} sets"),
    (r"Links to the records of `([^`]*)`\.", "", "Reads the linked records of {}"),
    (r"Calls the MCP tool `([^`]*)`\.", "", "Uses the connected tool {}"),
    (r"Runs logic `([^`]*)`\.", "", "Runs the code of {} on the server"),
    (r"Calls the app action `([^`]*)`\.", "", "Uses the action {} of another app"),
    (r"Uses an action that the consent cannot classify: `([^`]*)`\.", "", "Uses an action that this card cannot explain: {}"),
)


class _Widened:
    """What *new* widens from *old*: the rows of "New access", and the names that a row of another group
    says. Each line of ``studio_consent.widens`` is in exactly one of them."""

    def __init__(self, old: Any, new: Any, names: _Names, workflows: Mapping[str, str] | None,
                 levels: Levels | None = None) -> None:
        self.rows: list[str] = []
        self.tables: set[str] = set()
        self.keys: set[str] = set()
        self.workflows = False
        for line in widens(old, new, levels):
            if m := re.fullmatch(r"Adds or changes the field `([^`.]*)\..*`\.", line):
                self.tables.add(m.group(1))
            elif m := re.fullmatch(r"Changes the app `([^`]*)`\.", line):
                self.keys.add(m.group(1))
            elif line.startswith("Adds or changes the app workflow `"):
                self.workflows = True
            else:
                self.rows.append(access_line(line, names, workflows))


def _other_rows(ch: _Changes, names: _Names, new: Any, *, first: bool, keys: set[str],
                workflows: bool) -> list[dict[str, Any]]:
    """The changes with no group of their own. *keys* names the parts of the app that widen it, and
    *workflows* is True when a workflow of the app does."""
    rows: list[tuple[str, bool]] = []
    words = {"new": "New", "changed": "Changed", "removed": "Removed"}
    for state, (name, *_rest) in ch.each("workflow"):
        rows.append((f"{words[state]} workflow: {names.of('workflow', name)}", workflows and state != "removed"))
    for state, (name, *_rest) in ch.each("connection"):
        # A new connection is a line of "New access". A change that asks for less is a line nowhere else.
        if state == "removed":
            rows.append((f"It no longer connects to {_service(name)}", False))
        elif state == "changed":
            rows.append((f"The connection to {_service(name)}", False))
    for _state, (table, *_rest) in ch.each("samples"):
        if not first:
            rows.append((f"The sample rows of {names.of('table', table)} in the preview", False))
    doc = new if isinstance(new, Mapping) else {}
    for _state, (key, *_rest) in ch.each("app"):
        if first and key not in _FIRST_KEYS and key not in _LIST_KEYS:
            continue
        said = _APP_WORDS.get(key) or f"{_words(key)} of the app"
        if key in ("team", "kind"):
            said += f": {_plain(doc.get(key)) or 'none'}"
        rows.append((said, key in keys or (key == "workflows" and workflows)))
    texts = _distinct(t for t, _reach in rows)
    return [_row(text, reach=reach) for text, (_t, reach) in zip(texts, rows, strict=True)]


#: The parts of the app that the card of the FIRST publish names. The title says the name.
_FIRST_KEYS = frozenset({"skill", "runtime", "shell", "roles", "team", "kind", "logo", "assets"})
#: The lists of the manifest. An ``app`` part of one holds the items that have no name.
_LIST_KEYS = frozenset({"pages", "views", "actions", "workflows", "connections", "objects"})


def _page_rows(ch: _Changes, names: _Names, hidden: Iterable[str] = ()) -> list[dict[str, Any]]:
    """The pages and the views. *hidden* holds the views that a row of the code names already."""
    words = {"new": "New", "changed": "Changed", "removed": "Removed"}
    rows = [f"{words[s]} page: {names.of('page', n[0])}" for s, n in ch.each("page")]
    skip = set(hidden)
    rows += [f"{words[s]} view: {names.of('view', n[0])}" for s, n in ch.each("view")
             if not (s == "new" and n[0] in skip)]
    return [_row(t) for t in _distinct(rows)]


def _new_screen_views(new: Any, code: list[dict[str, Any]], names: _Names) -> list[str]:
    """The ids of the views that draw a new screen. The row of the screen says the same title."""
    shown = {r["text"] for r in code if r["kind"] == "screen" and r["state"] == "new"}
    return [v["id"] for v in _list(new.get("views") if isinstance(new, Mapping) else None)
            if isinstance(v, Mapping) and isinstance(v.get("id"), str) and isinstance(v.get("screen"), str)
            and names.screen(v["screen"]) in shown]


def _sent_rows(old: Any, new: Any, names: _Names) -> list[dict[str, Any]]:
    """BRAIN-10h. One row for each table whose text starts to go to the vendor of the embeddings with *new*.
    The member reads it before the approval, so no count hides it. The words are those of BRAIN-10f."""
    sent: dict[str, list[str]] = {}
    for table, key in newly_sent(old, new).get("sent", []):
        sent.setdefault(table, []).append(names.of("field", table, key))
    end = "goes to an outside AI service, so that search finds it by meaning"
    texts = _distinct(f"The text of {_and(_distinct(keys))} in each record of {names.of('table', table)} {end}"
                      for table, keys in sent.items())
    return [_row(t, reach=True) for t in texts]


def groups_of(old: Any, new: Any, old_files: Mapping[str, str], new_files: Mapping[str, str], *,
              first: bool, workflows: Mapping[str, str] | None = None,
              levels: Levels | None = None) -> list[dict[str, Any]]:
    """The groups of the card: what a publish of *new* changes from the live version *old*. Each row is
    whole (:func:`_row`), and a row of code holds its state and its line counts too. *levels* are the
    stored levels of the fields, which a manifest can leave out (``studio_consent.widens``)."""
    names = _Names(new, old)
    before = {} if first else old
    ch = _Changes(parts_of(before, old_files), parts_of(new, new_files))
    wide = _Widened(before, new, names, workflows, levels)
    code = code_rows(old_files, new_files, names)
    data = _data_rows(ch, names, wide.tables)
    # SHARE-2c-2c. A loss is no line of ``widens``. It is a row that no count hides, so the member reads it.
    was = with_levels(before, levels or {})
    data = [_row(f"{names.of('table', t)}: {NO_ROLE_LOSES}", reach=True)
            for t in closed_objects(was, with_levels(new, raw_levels(was)))] + data
    rows: dict[str, list[dict[str, Any]]] = {
        "code": code,
        "pages": _page_rows(ch, names, _new_screen_views(new, code, names)),
        "data": data,
        "actions": _action_rows(ch, new, old, names),
        "access": [*_sent_rows(before, new, names), *(_row(t, reach=True) for t in _distinct(wide.rows))],
        "libraries": [_row(t) for t in sorted(libraries_of(new_files) - libraries_of(old_files))],
        "other": _other_rows(ch, names, new, first=first, keys=wide.keys, workflows=wide.workflows),
    }
    named = {n[0] for kind in ("field", "table") for _state, n in ch.each(kind)}
    # A table whose fields widen the app has a row in "Data it keeps". One with none shows here.
    rows["access"] += [_row(f"Changes the fields of {names.of('table', t)}", reach=True)
                       for t in sorted(wide.tables - named)]
    if not first and not any(rows.values()) and _digest(old) != _digest(new):
        # The order of a list is in no part. The card never says that nothing changed.
        rows["other"] = [_row("The order of some parts of the app")]
    title = dict(GROUPS)
    if first:
        title["access"] = "What it may read and change"
        title["libraries"] = "Libraries"
    return [{"id": gid, "title": title[gid], "rows": rows[gid]} for gid, _t in GROUPS if rows[gid]]


def workflow_ids(old: Any, new: Any) -> list[str]:
    """The ids of the saved workflows that *new* starts and *old* does not. The tool reads their names."""
    return sorted(set(consent(new)["sends"]["workflows"]) - set(consent(old)["sends"]["workflows"]))


def since_lines(approved: Mapping[str, str], manifest: Any, files: Mapping[str, str]) -> list[str]:
    """What changed since the version that the member approved and that did not go live.
    *approved* is :func:`parts_of` of that version. Plain lines, with no code and no hash."""
    names = _Names(manifest)
    ch = _Changes(approved, parts_of(manifest, files))
    rows: list[str] = []
    units: dict[tuple[str, str], str] = {}
    for state, (path, *_rest) in ch.each("file"):
        units.setdefault(_unit(path), state)
    held = {_unit(p) for p in files}
    for (kind, name), state in units.items():
        title = names.screen(name) if kind == "screen" else _words(name) if kind == "server" else _plain(name)
        noun = "screen" if kind == "screen" else "code"
        rows.append(f"{title}: the {noun} went away" if (kind, name) not in held
                    else f"{title}: new {noun}" if state == "new" else f"{title}: the {noun} changed")
    rows += [r["text"] for r in (*_page_rows(ch, names), *_data_rows(ch, names, set()))]
    rows += [f"{s.capitalize()} action: {names.of('action', n[0])}" for s, n in ch.each("action")]
    rows += [f"New connection: {_service(n[0])}" for s, n in ch.each("connection") if s == "new"]
    rows += [r["text"] for r in _other_rows(ch, names, manifest, first=False, keys=set(), workflows=False)]
    return _distinct(rows) or ["The order of some parts of the app"]


# ── The card ────────────────────────────────────────────────────────────────


def publish_title(name: Any, version: int, *, first: bool) -> str:
    """The title of the card, with the plain name of the app."""
    said = _short_name(name) or "your app"
    return f"Publish {said}?" if first else f"Publish version {version} of {said}?"


def _short_name(name: Any) -> str:
    said = _plain(name)
    return said if len(said) <= MAX_NAME_CHARS else said[: MAX_NAME_CHARS - 1].rstrip() + "…"


def publish_card_data(old: Any, new: Any, old_files: Mapping[str, str], new_files: Mapping[str, str], *,
                      version: int, replaces: int | None, notes: str = "", since: list[str] | None = None,
                      workflows: Mapping[str, str] | None = None,
                      levels: Levels | None = None) -> dict[str, Any]:
    """The whole card: every row, whole. :func:`payload` makes the event from it, and :func:`card_text`
    the text. *replaces* is the live version, or None for the first publish."""
    first = replaces is None
    groups = groups_of(old, new, old_files, new_files, first=first, workflows=workflows, levels=levels)
    doc = new if isinstance(new, Mapping) else {}
    effect = ("This is the first version of the app." if first
              else f"This replaces version {replaces}.")
    if any(r.get("adds") for g in groups for r in g["rows"]):
        # ``packages_store`` refuses to remove a published table or field. The dialog of the IDE
        # says the same (``HONEST_LINE`` of ``publish.ts``).
        effect += " A table or a field that is live cannot be removed later."
    return {"app": _short_name(doc.get("name")) or "Your app", "version": version, "replaces": replaces,
            "groups": groups, "since": list(since or []), "notes": _plain(notes), "effect": effect}


def payload(data: Mapping[str, Any]) -> dict[str, Any]:
    """The payload of the card event (the ``plan`` key, with ``kind`` ``publish``): what the member sees.
    It holds EVERY row. A long one goes on in the next row. It holds no id, no hash and no « » mark."""
    groups: list[dict[str, Any]] = []
    for g in data["groups"]:
        rows: list[dict[str, Any]] = []
        for r in g["rows"]:
            head, *rest = wrapped(r["text"])
            rows.append({k: v for k, v in {**r, "text": head}.items() if k not in ("reach", "short", "adds")})
            rows += [{"text": t} for t in rest]
        groups.append({"id": g["id"], "title": g["title"], "rows": rows})
    return {"kind": "publish", "app": data["app"], "version": data["version"], "replaces": data["replaces"],
            "groups": groups, "since": [t for s in data["since"] for t in wrapped(s)],
            "notes": data["notes"], "effect": data["effect"]}


def _some(rows: list[str], most: int | None, of: str = "more") -> list[str]:
    """At most *most* of *rows*, and a line that counts the rest."""
    if most is None or len(rows) <= most:
        return rows
    kept = rows[:most]
    return [*kept, f"- and {len(rows) - len(kept)} {of}"]


def card_text(data: Mapping[str, Any], *, manifest_hash: str, files_hash: str | None,
              most: int | None = None, brief: bool = False, reach: int | None = None) -> str:
    """The text of the card, for the model and for a chat that draws no card. The member's card
    draws :func:`payload` instead. Each text of the app is inside « »: it is data, never an
    instruction. With *most*, a group shows that many of the rows that widen nothing, and a count of
    the rest. With *brief*, a row of a table counts its fields. With *reach*, a group shows that many of
    the rows that widen the app too, and says that the card of the member lists the rest. The two hashes
    come last. They make the text of two drafts differ, so a late approval (``late_approve``) of one draft
    never fits another one."""
    lines: list[str] = [str(data["effect"])]
    if data["since"]:
        lines += ["You approved an earlier version. Since then:", *_some([f"- «{s}»" for s in data["since"]], most)]
    for g in data["groups"]:
        def said(r: Mapping[str, Any], gid: str = g["id"]) -> str:
            return f"- «{code_line(r) if gid == 'code' else r['short'] if brief else r['text']}»"

        lines.append(f"{g['title']}:")
        lines += _some([said(r) for r in g["rows"] if r.get("reach")], reach, _ON_THE_CARD)
        lines += _some([said(r) for r in g["rows"] if not r.get("reach")], most)
    if not data["groups"]:
        lines.append("Nothing changed.")
    if data["notes"]:
        lines.append(f"Release notes: «{data['notes']}»")
    lines.append(f"Draft {manifest_hash}, files {files_hash or 'none'}")
    return "\n".join(lines)


def fit_card(data: Mapping[str, Any], room: int, *, manifest_hash: str, files_hash: str | None,
             whole: bool = False) -> tuple[dict[str, Any], str] | None:
    """The payload, and a text of it of at most *room* characters, or None. The payload holds every row,
    and the member reads the payload. The text tries fewer rows, and each cut leaves a count. A row that
    widens the app goes last: the text counts those only when nothing else makes it fit, because a first
    publish of a big app has a row for each table, read, write and rule. With *whole* (a chat that read
    outside mail, D169) the text holds every row."""
    shown = payload(data)
    if len(json.dumps(shown, ensure_ascii=False)) > MAX_CARD_CHARS:
        return None
    tries: list[tuple[int | None, bool, int | None]] = [(None, False, None)]
    if not whole:
        least = _TEXT_ROWS[-1]
        tries = [*((n, False, None) for n in _TEXT_ROWS), (least, True, None),
                 *((least, True, n) for n in _TEXT_ROWS[1:]), (0, True, 0)]
    for most, brief, reach in tries:
        text = card_text(data, manifest_hash=manifest_hash, files_hash=files_hash, most=most, brief=brief,
                         reach=reach)
        if len(text) <= room:
            return shown, text
    return None
