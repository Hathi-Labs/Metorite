"""The publish card of a Studio app: what a publish changes, in plain words.

Spec: ``project-docs/specs/ai_studio.md`` section 6.3 and ``ai_studio_rows/G16.md``
("The publish card"). For an org on ``STUDIO_CODE_FIRST_ORGS``, ``studio_publish``
shows ONE card before each publish. The card says what changed since the live
version. This module makes that text. The tool reads the two versions, shows
the card and sends the publish.

**Nothing hides.** :func:`parts_of` splits a manifest and its files into parts, and
each bit of them is in exactly one part. So a change of any part is a row of the
card. A row may give way to a count ("and 4 more"), and a count is never left out.
The lines of "New access" never give way: each line of ``studio_consent.widens`` has
its own line, or a row of the card that says the same. A text that does not fit
refuses the card (the tool does that), and nothing is published.

**What the member never sees.** No id, no hash and no « » mark. The text for the model
and for a chat with no card (:func:`card_text`) ends with the two hashes. They bind the
text to the exact draft, so a late approval of one card never fits another draft.

Pure. No I/O, and it never raises on a value of another shape. The TypeScript twin of
the READER is ``src/lib/studio/publishCard.ts``. Fence:
``tests/unit/test_studio_publish_card.py``.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from typing import Any

from acb_common.studio_consent import widens

from acb_skills.studio_plan_card import _actions, _one, readable

#: The most rows of one group on the card. The rest is a count.
MAX_ROWS = 30
#: The most characters of one row, and of the release notes on the card.
MAX_ROW_CHARS = 200
MAX_NOTE_CHARS = 2_000
#: The most lines of one file that the line diff compares. A longer file gets the
#: counts of its changed lines with no order (:func:`_line_counts`).
MAX_DIFF_LINES = 4_000
#: Between the kind and the names of a part key. No name of a manifest holds it.
_SEP = "\x1f"
#: The imports that each screen has: React and the kit. They are no library.
_RUNTIME_IMPORTS = frozenset({"react", "react/jsx-runtime", "react-dom", "react-dom/client",
                              "@cc/ui/blocks"})
#: A spec that starts an import, with no relative path. A text that looks like an import
#: counts too, so the card may name one library too many and never one too few.
_IMPORT = (r"(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)"
           r"(?:\"([^\".][^\"\n]{0,120})\"|'([^'.][^'\n]{0,120})')")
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
#: The group whose rows never give way to a count.
NEVER_CUT = frozenset({"access"})

#: The words for a changed part of the app that has no group of its own.
_APP_WORDS = {
    "name": "The name of the app", "purpose": "The description", "logo": "The logo",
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
                        self.screens[view["screen"].casefold()] = _one(title, 80)
            for obj in _list(m.get("objects")):
                if not (isinstance(obj, Mapping) and isinstance(obj.get("name"), str)):
                    continue
                self._set(("table", obj["name"]), obj.get("label"), obj["name"])
                for f in _list(obj.get("fields")):
                    if isinstance(f, Mapping) and isinstance(f.get("key"), str):
                        self._set(("field", obj["name"], f["key"]), f.get("label"), f["key"])

    def _set(self, key: tuple[str, ...], *texts: Any) -> None:
        for text in texts:
            if isinstance(text, str) and text.strip():
                self.words[key] = readable(text)
                return

    def of(self, kind: str, *names: str) -> str:
        return self.words.get((kind, *names)) or readable(names[-1] if names else kind) or "Unnamed"

    def screen(self, name: str) -> str:
        return self.screens.get(name.casefold()) or readable(name)


def _and(items: Iterable[str]) -> str:
    got = [i for i in items if i]
    return got[0] if len(got) == 1 else f"{', '.join(got[:-1])} and {got[-1]}" if got else ""


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ── The code ────────────────────────────────────────────────────────────────


def _line_counts(old: str, new: str) -> tuple[int, int]:
    """The lines added and the lines removed between two texts."""
    a, b = old.splitlines(), new.splitlines()
    lo = 0
    while lo < len(a) and lo < len(b) and a[lo] == b[lo]:
        lo += 1
    hi = 0
    while hi < len(a) - lo and hi < len(b) - lo and a[-1 - hi] == b[-1 - hi]:
        hi += 1
    a, b = a[lo:len(a) - hi], b[lo:len(b) - hi]
    if len(a) > MAX_DIFF_LINES or len(b) > MAX_DIFF_LINES:
        same = 0
        counts: dict[str, int] = {}
        for line in a:
            counts[line] = counts.get(line, 0) + 1
        for line in b:
            if counts.get(line, 0) > 0:
                counts[line] -= 1
                same += 1
    else:
        same = sum(m.size for m in difflib.SequenceMatcher(None, a, b).get_matching_blocks())
    return len(b) - same, len(a) - same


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
                 else readable(name) if kind == "server" else _one(name, 120))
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
    if state == "removed" or not (added or removed):
        return head
    said = f"{_plural(added, 'line')} added" if added else ""
    if removed:
        said = f"{said}, {removed} removed" if said else f"{_plural(removed, 'line')} removed"
    return f"{head}: {said}"


def libraries_of(files: Mapping[str, str]) -> set[str]:
    """The libraries that the source files import. React, the kit and a file of the app are none."""
    found: set[str] = set()
    for path, text in files.items():
        if path.endswith(_SOURCE_ENDINGS):
            for m in re.finditer(_IMPORT, text):
                spec = _one(m.group(1) or m.group(2), 80)
                if spec and spec not in _RUNTIME_IMPORTS and not spec.startswith(("/", "data:", "http")):
                    found.add(spec)
    return found


# ── The manifest ────────────────────────────────────────────────────────────


def _data_rows(ch: _Changes, names: _Names) -> list[str]:
    """One row for each table whose fields, rules or access changed."""
    rows: list[str] = []
    new_tables = {n[0] for n in ch.new.get("table", [])}
    gone_tables = {n[0] for n in ch.gone.get("table", [])}
    fields: dict[str, dict[str, list[str]]] = {}
    for state, (table, *key) in ch.each("field"):
        fields.setdefault(table, {}).setdefault(state, []).append(names.of("field", table, key[0] if key else "?"))
    for table in new_tables:
        got = fields.get(table, {}).get("new", [])
        rows.append(f"New table: {names.of('table', table)}" + (f" ({', '.join(got)})" if got else ""))
    for table in gone_tables:
        rows.append(f"The table {names.of('table', table)} goes away")
    said: dict[str, list[str]] = {}
    for table, states in fields.items():
        if table in new_tables or table in gone_tables:
            continue
        for state, word in (("new", "new"), ("changed", "changed"), ("removed", "removed")):
            if states.get(state):
                got = states[state]
                said.setdefault(table, []).append(f"{word} {'field' if len(got) == 1 else 'fields'} {_and(got)}")
    for kind, word in (("table", "changed settings"), ("rules", "changed rules"), ("access", "a change to who can see it")):
        for _state, (table, *_rest) in ch.each(kind):
            if table not in new_tables and table not in gone_tables:
                said.setdefault(table, []).append(word)
    # A rule or an access list of a NEW table is worth its own words: it runs, or it hides rows.
    for kind, word in (("rules", "rules"), ("access", "a limit on who can see it")):
        for _state, (table, *_rest) in ch.each(kind):
            if table in new_tables:
                said.setdefault(table, []).append(word)
    for table, parts in said.items():
        rows.append(f"{names.of('table', table)}: {_and(parts)}")
    return rows


def _action_rows(ch: _Changes, new: Any, old: Any, names: _Names) -> list[str]:
    def said(manifest: Any, ids: set[str]) -> list[str]:
        items = [a for a in _list(manifest.get("actions") if isinstance(manifest, Mapping) else None)
                 if isinstance(a, Mapping) and a.get("id") in ids]
        out: list[str] = []
        # ``_actions`` folds the record actions of one table into one line. It caps its list, so
        # ask for a few at a time, and no line is lost.
        tables: dict[str, list[Any]] = {}
        for a in items:
            uses = a.get("uses")
            m = re.fullmatch(r"object:([a-z][a-z0-9_]*)\.[a-z_]+", uses) if isinstance(uses, str) else None
            tables.setdefault(m.group(1) if m else f"#{a.get('id')}", []).append(a)
        for group in tables.values():
            lines, _more = _actions({"actions": group})
            out.extend(lines or [names.of("action", str(group[0].get("id")))])
        return out

    ids = {state: {n[0] for s, n in ch.each("action") if s == state} for state in ("new", "changed", "removed")}
    rows = [f"New: {line}" for line in said(new, ids["new"])]
    rows += [f"Changed: {names.of('action', i)}" for i in sorted(ids["changed"])]
    rows += [f"Removed: {line}" for line in said(old, ids["removed"])]
    return rows


#: A line of ``studio_consent.widens`` that a row of another group says already: the fields of a
#: table ("Data it keeps"), the parts of the app and its workflows ("Other changes").
_SAID_ELSEWHERE = (r"Adds or changes the field `", r"Changes the app `", r"Adds or changes the app workflow `")
_ACCOUNTS = {"org": "one shared account", "member": "the account of each person"}
_READ_OPS = frozenset({"list", "get", "aggregate", "tree"})
_OP_WORDS = {"create": "adds", "update": "changes", "delete": "deletes", "render": "makes documents from",
             "history": "reads the history of", "runs": "reads the workflow runs of"}


def _token(raw: str, names: _Names) -> str:
    """A name of a widens line, in words."""
    if re.fullmatch(_UUID, raw):
        return "one of your workflows"
    if raw.startswith("mcp:"):
        return " ".join(readable(p) for p in raw[4:].split(":") if p) or "a connected service"
    table = names.words.get(("table", raw))
    if table:
        return table
    if "." in raw and " " not in raw:
        return " ".join(_one(p, 80).replace("_", " ") for p in raw.split(".") if p)
    return _one(raw, 80).replace("_", " ")


def access_line(line: str, names: _Names) -> str | None:
    """One line of ``widens`` in plain words, or None when another row says it. A line of a shape
    that is not known keeps its own words with no mark, so a new kind of reach never hides."""
    if any(line.startswith(p) for p in _SAID_ELSEWHERE):
        return None
    m = re.fullmatch(r"(Reads|Writes) `([^`]*)`: (.*)\.", line)
    if m:
        what, ops = _token(m.group(2), names), [o.strip() for o in m.group(3).split(",")]
        words = list(dict.fromkeys("reads" if o in _READ_OPS else _OP_WORDS.get(o, o.replace("_", " ")) for o in ops))
        said = _and(words)
        return f"{said[:1].upper()}{said[1:]} {what}"
    m = re.fullmatch(r"Needs the (?:MCP server|connection) `([^`]*)` with the (.*?) account(?:, for the scopes (.*))?\.", line)
    if m:
        who = _and(_ACCOUNTS.get(a.strip(), a.strip()) for a in m.group(2).split(" and "))
        tail = f". It asks for: {_one(m.group(3))}" if m.group(3) else ""
        return f"Connects to {readable(_token(m.group(1), names))} with {who}{tail}"
    m = re.fullmatch(r"Uses the (.*?) account for `([^`]*)`\.", line)
    if m:
        return f"Uses {_ACCOUNTS.get(m.group(1), m.group(1))} for {readable(_token(m.group(2), names))}"
    m = re.fullmatch(r"Sends through `([^`.]*)\.?([^`]*)`\.", line)
    if m:
        act = m.group(2).replace("_", " ").replace(".", " ")
        return f"Sends through {readable(_token(m.group(1), names))}" + (f" ({_one(act, 80)})" if act else "")
    for pattern, words in (
        (r"Links to the records of `([^`]*)`\.", "Reads the linked records of {}"),
        (r"Calls the MCP tool `([^`]*)`\.", "Uses the connected tool {}"),
        (r"Starts workflow `([^`]*)`\.", "Starts the workflow {}"),
        (r"Runs logic `([^`]*)`\.", "Runs the code of {} on the server"),
        (r"Calls the app action `([^`]*)`\.", "Uses the action {} of another app"),
        (r"Asks `([^`]*)` for the scopes .*\.", "Asks {} for more rights"),
        (r"Uses an action that the consent cannot classify: `([^`]*)`\.", "Uses an action that this card cannot explain: {}"),
    ):
        m = re.fullmatch(pattern, line)
        if m:
            said = words.format(_token(m.group(1), names))
            scopes = re.search(r"for the scopes (.*)\.$", line)
            return f"{said}: {_one(scopes.group(1))}" if scopes else said
    plain = re.sub(r"`([^`]*)`", lambda x: _token(x.group(1), names), line)
    return _one(plain.replace("the consent", "this card")).rstrip(".")


def _other_rows(ch: _Changes, names: _Names, first: bool) -> list[str]:
    rows: list[str] = []
    words = {"new": "New", "changed": "Changed", "removed": "Removed"}
    for state, (name, *_rest) in ch.each("workflow"):
        rows.append(f"{words[state]} workflow: {names.of('workflow', name)}")
    for state, (name, *_rest) in ch.each("connection"):
        # A new connection is a line of "New access". A change that asks for less is a line nowhere else.
        if state == "removed":
            rows.append(f"It no longer connects to {readable(_token(name, names))}")
        elif state == "changed":
            rows.append(f"The connection to {readable(_token(name, names))}")
    for _state, (table, *_rest) in ch.each("samples"):
        if not first:
            rows.append(f"The sample rows of {names.of('table', table)} in the preview")
    for _state, (key, *_rest) in ch.each("app"):
        if not first or key in ("skill", "runtime", "shell", "roles"):
            rows.append(_APP_WORDS.get(key) or f"{readable(key)} of the app")
    return list(dict.fromkeys(rows))


def _page_rows(ch: _Changes, names: _Names) -> list[str]:
    words = {"new": "New", "changed": "Changed", "removed": "Removed"}
    rows = [f"{words[s]} page: {names.of('page', n[0])}" for s, n in ch.each("page")]
    rows += [f"{words[s]} view: {names.of('view', n[0])}" for s, n in ch.each("view")]
    return rows


def groups_of(old: Any, new: Any, old_files: Mapping[str, str], new_files: Mapping[str, str], *,
              first: bool) -> list[dict[str, Any]]:
    """The groups of the card: what a publish of *new* changes from the live version *old*.
    Each row holds ``text``, and a row of code its state and its line counts."""
    names = _Names(new, old)
    ch = _Changes(parts_of(old if not first else {}, old_files), parts_of(new, new_files))
    access = [a for a in (access_line(line, names) for line in widens({} if first else old, new)) if a]
    code = code_rows(old_files, new_files, names)
    # A new screen and its view have one title, so the card says it once.
    told = {f"New view: {r['text']}" for r in code if r["kind"] == "screen" and r["state"] == "new"}
    rows: dict[str, list[dict[str, Any]]] = {
        "code": code,
        "pages": [{"text": t} for t in _page_rows(ch, names) if t not in told],
        "data": [{"text": t} for t in _data_rows(ch, names)],
        "actions": [{"text": t} for t in _action_rows(ch, new, old, names)],
        "access": [{"text": t} for t in dict.fromkeys(access)],
        "libraries": [{"text": t} for t in sorted(libraries_of(new_files) - libraries_of(old_files))],
        "other": [{"text": t} for t in _other_rows(ch, names, first)],
    }
    if not first and not any(rows.values()) and _digest(old) != _digest(new):
        # The order of a list is in no part. The card never says that nothing changed.
        rows["other"] = [{"text": "The order of some parts of the app"}]
    title = dict(GROUPS)
    if first:
        title["access"] = "What it may read and change"
        title["libraries"] = "Libraries"
    return [{"id": gid, "title": title[gid],
             "rows": [{**r, "text": _one(r["text"], MAX_ROW_CHARS)} for r in rows[gid]]}
            for gid, _t in GROUPS if rows[gid]]


def since_lines(approved: Mapping[str, str], manifest: Any, files: Mapping[str, str]) -> list[str]:
    """What changed since the version that the member approved and that did not go live.
    *approved* is :func:`parts_of` of that version. Short lines, with no code and no hash."""
    names = _Names(manifest)
    ch = _Changes(approved, parts_of(manifest, files))
    rows: list[str] = []
    words = {"new": "new", "changed": "changed", "removed": "removed"}
    units: dict[tuple[str, str], str] = {}
    for state, (path, *_rest) in ch.each("file"):
        units.setdefault(_unit(path), state)
    held = {_unit(p) for p in files}
    for (kind, name), state in units.items():
        title = names.screen(name) if kind == "screen" else readable(name) if kind == "server" else _one(name, 120)
        noun = "screen" if kind == "screen" else "code"
        rows.append(f"{title}: the {noun} went away" if (kind, name) not in held
                    else f"{title}: new {noun}" if state == "new" else f"{title}: the {noun} changed")
    rows += _page_rows(ch, names) + _data_rows(ch, names)
    for state, (name, *_rest) in ch.each("action"):
        rows.append(f"{words[state].capitalize()} action: {names.of('action', name)}")
    for state, (name, *_rest) in ch.each("connection"):
        rows.append(f"{words[state].capitalize()} connection: {readable(_token(name, names))}")
    rows += [r for r in _other_rows(ch, names, False) if r not in rows]
    return list(dict.fromkeys(_one(r, MAX_ROW_CHARS) for r in rows)) or ["The order of some parts of the app"]


# ── The card ────────────────────────────────────────────────────────────────


def publish_title(name: Any, version: int, *, first: bool) -> str:
    """The title of the card, with the plain name of the app."""
    said = _one(name, 80) or "your app"
    return f"Publish {said}?" if first else f"Publish version {version} of {said}?"


def publish_card_data(old: Any, new: Any, old_files: Mapping[str, str], new_files: Mapping[str, str], *,
                      version: int, replaces: int | None, notes: str = "",
                      since: list[str] | None = None) -> dict[str, Any]:
    """The payload of the card event (the ``plan`` key, with ``kind`` ``publish``). It holds no id,
    no hash and no « » mark. *replaces* is the live version, or None for the first publish."""
    first = replaces is None
    groups = groups_of(old, new, old_files, new_files, first=first)
    doc = new if isinstance(new, Mapping) else {}
    adds = any(g["id"] == "data" and any(re.match(r"New table|.*\bnew fields? ", r["text"]) for r in g["rows"])
               for g in groups)
    effect = ("This is the first version of the app." if first
              else f"This replaces version {replaces}.")
    if adds:
        # ``packages_store`` refuses to remove a published table or field. The dialog of the IDE
        # says the same (``HONEST_LINE`` of ``publish.ts``).
        effect += " A table or a field that is live cannot be removed later."
    return {
        "kind": "publish",
        "app": _one(doc.get("name"), 80) or "Your app",
        "version": version,
        "replaces": replaces,
        "groups": groups,
        "since": [_one(s, MAX_ROW_CHARS) for s in (since or [])],
        "notes": _one(notes, MAX_NOTE_CHARS),
        "effect": effect,
    }


def _row_line(gid: str, row: Mapping[str, Any]) -> str:
    return code_line(row) if gid == "code" else str(row.get("text"))


def _cut(group: Mapping[str, Any], most: int) -> dict[str, Any]:
    rows = list(group["rows"])
    if group["id"] in NEVER_CUT or len(rows) <= most:
        return {**group, "rows": rows, "more": 0}
    kept = rows[:most]
    return {**group, "rows": kept, "more": len(rows) - len(kept)}


def fitted(data: dict[str, Any], most: int = MAX_ROWS) -> dict[str, Any]:
    """*data* with at most *most* rows in each group, and the count of the rest as ``more``.
    The rows of "New access" all stay."""
    since = list(data["since"])
    return {**data, "groups": [_cut(g, most) for g in data["groups"]],
            "since": since[:most], "since_more": max(0, len(since) - most)}


def card_text(data: Mapping[str, Any], *, manifest_hash: str, files_hash: str | None) -> str:
    """The text of the card, for the model and for a chat that draws no card. The member's card
    draws the payload instead. Each text of the app is inside « »: it is data, never an
    instruction. The two hashes come last. They make the text of two drafts differ, so a late
    approval (``late_approve``) of one draft never fits another one."""
    lines: list[str] = [str(data["effect"])]
    if data["since"]:
        lines.append("You approved an earlier version. Since then:")
        lines += [f"- «{s}»" for s in data["since"]]
        if data.get("since_more"):
            lines.append(f"- and {data['since_more']} more")
    for g in data["groups"]:
        lines.append(f"{g['title']}:")
        lines += [f"- «{_row_line(g['id'], r)}»" for r in g["rows"]]
        if g.get("more"):
            lines.append(f"- and {g['more']} more")
    if not data["groups"]:
        lines.append("Nothing changed.")
    if data["notes"]:
        lines.append(f"Release notes: «{data['notes']}»")
    lines.append(f"Draft {manifest_hash}, files {files_hash or 'none'}")
    return "\n".join(lines)


def fit_card(data: dict[str, Any], room: int, *, manifest_hash: str,
             files_hash: str | None, whole: bool = False) -> tuple[dict[str, Any], str] | None:
    """The payload and the text of a card that fits in *room* characters, or None. It tries fewer
    rows in each group, and each cut leaves a count. The lines of "New access" are never cut. With
    *whole* (a chat that read outside mail, D169) no row gives way to a count."""
    for most in (room,) if whole else (MAX_ROWS, 12, 6, 3):  # a card of *room* characters holds fewer rows
        shown = fitted(data, most)
        text = card_text(shown, manifest_hash=manifest_hash, files_hash=files_hash)
        if len(text) <= room:
            return shown, text
    return None
