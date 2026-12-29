"""The core types of the company model, and the one check of a model body (WS-ONT ONT-1a).

Spec: ``project-docs/specs/company_model.md`` §3.2 and §3.3.

:data:`CORE_TYPES` is the one home in code of the ten core types of
``knowledge_graph.md`` §3.1a. :func:`validate_model` checks a pack body or a
company body. An attribute uses the field vocabulary of ``studio_fields``, so
this module holds no list of field types.

**Pure.** No gateway import, no SQL and no I/O, so each reader can import it.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

from acb_common.studio_fields import (
    MAX_FIELDS_PER_OBJECT,
    storable_text,
    validate_field_spec,
)

#: The core types: the type id to its meaning. The order is the order of §3.3.
CORE_TYPES: Mapping[str, str] = MappingProxyType({
    "person": "A human that the company knows, such as a member or a contact.",
    "company": "An organization that the company deals with, such as a customer or a supplier.",
    "deal": "A possible sale that the company works to win.",
    "invoice": "A bill that asks for the payment of goods or services.",
    "thread": "A conversation of messages, such as a mail thread or a WhatsApp conversation.",
    "task": "A piece of work that a person or an agent must do.",
    "page": "A written page that the company keeps in its Knowledge app.",
    "project": "A set of work with one goal.",
    "event": "A meeting or an appointment at a time.",
    "document": "A file that holds content, such as a drawing or a contract.",
})

#: The shape of a type id, and of each other part id of a body. It equals the
#: slug of ``crm_sync/catalogue``, because SEM-20 drops a longer type id.
TYPE_ID_PATTERN = r"[a-z][a-z0-9_]{0,39}"
#: The words that are never a type id. SEM-20 writes ``unmapped`` for no type.
RESERVED_TYPE_IDS = frozenset({"unmapped"})
#: The layers that are data. The core layer is code.
LAYERS: tuple[str, ...] = ("pack", "company")
LINK_COUNTS: tuple[str, ...] = ("one_one", "one_many", "many_one", "many_many")
#: Allowed on each part with no check of the value. ONT-1b owns these keys.
PROVENANCE_KEYS: tuple[str, ...] = ("basis", "confidence", "version")

MAX_NAME_CHARS = 80
#: A meaning, and the text of a rule or a question.
MAX_MODEL_TEXT_CHARS = 500
MAX_ITEMS = 200
MAX_STATES = 40
#: The most problems of one body. One more entry then says that more exist.
MAX_PROBLEMS = 100
MORE_PROBLEMS = "There are more problems. Correct these first."
#: A key of the body that a path repeats is cut at this length.
MAX_PATH_KEY_CHARS = 40
#: The categories that a name cannot hold: a control and an invisible format character.
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf"})
#: The two joiners, ZWNJ and ZWJ. A name in Hindi, Malayalam or Persian can need
#: one between two letters. They are Cf, so ``_hidden`` makes the exception.
_JOINERS = "\u200c\u200d"
#: The canonical combining class of each virama, such as U+094D and U+0D4D.
_VIRAMA = 9

#: The parts of a field spec that are a concern of a store, and not of a model.
_STORE_KEYS: tuple[str, ...] = ("hot", "lines", "fill", "sensitivity")
#: The top-level keys of a body, each with the keys that one item may hold.
_PART_KEYS: Mapping[str, frozenset[str]] = MappingProxyType({
    "areas": frozenset({"id", "name", "core_types"}),
    "types": frozenset({"id", "name", "meaning", "area", "kind_of", "attributes", "states"}),
    "links": frozenset({"id", "name", "from", "to", "count", "attributes"}),
    "rules": frozenset({"id", "text", "area", "types"}),
    "measures": frozenset({"id", "name", "meaning", "area", "types"}),
    "questions": frozenset({"id", "text", "area"}),
})
_ID_RE = re.compile(TYPE_ID_PATTERN, re.ASCII)


@dataclass(frozen=True)
class PartProblem:
    """One problem of a model body. ``path`` reads ``types[2].attributes[0].type``."""

    path: str
    message: str


@dataclass(frozen=True)
class _Check:
    """What each part of one run reads, and the list that takes the problems."""

    out: list[PartProblem]
    types: frozenset[str]
    areas: frozenset[str]
    links: set[tuple[str, str, str]]

    def add(self, path: str, message: str) -> None:
        if len(self.out) < MAX_PROBLEMS:
            self.out.append(PartProblem(path, message))
        elif len(self.out) == MAX_PROBLEMS:
            self.out.append(PartProblem("", MORE_PROBLEMS))


def _join(path: str, part: str) -> str:
    if not part:
        return path
    return f"{path}.{part}" if path else part


def _path_key(key: Any) -> str:
    """A key of the body as a path holds it: text that UTF-8 takes, and not long."""
    if not isinstance(key, str):
        return "?"
    text = key.encode("utf-8", "backslashreplace").decode("utf-8")
    if len(text) <= MAX_PATH_KEY_CHARS:
        return text
    return f"{text[:MAX_PATH_KEY_CHARS]}..."


def _hidden(text: str) -> bool:
    """True when *text* holds a character that a reader cannot see.

    A joiner is legal between two letters of a script that is not Latin. Marks can
    stand on each side, as in the Bengali ra, ZWJ, virama, ya. It is also legal at
    the end of a word after a virama, as older Malayalam writes it."""
    for i, char in enumerate(text):
        if unicodedata.category(char) not in _HIDDEN_CATEGORIES:
            continue
        if char not in _JOINERS or not _joinable(text[:i]):
            return True
        after = text[i + 1:]
        ends_word = not after or unicodedata.category(after[0])[0] in "ZP"
        if ends_word and unicodedata.combining(text[i - 1]) == _VIRAMA:
            continue
        while after and unicodedata.category(after[0])[0] == "M":
            after = after[1:]
        if not _joinable(after[:1]):
            return True
    return False


def _joinable(text: str) -> bool:
    """True when *text* ends in a letter of a script that is not Latin, with or
    without marks after that letter."""
    for char in reversed(text):
        kind = unicodedata.category(char)[0]
        if kind == "L":
            return "LATIN" not in unicodedata.name(char, "LATIN")
        if kind != "M":
            return False
    return False


def _same(text: str) -> str:
    """The form that two names share when they look the same: NFKC, no case, no
    joiner, and one space for each run of white space."""
    for joiner in _JOINERS:
        text = text.replace(joiner, "")
    folded = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(unicodedata.normalize("NFKC", folded).split())


def _list(check: _Check, raw: Any, path: str, cap: int = MAX_ITEMS) -> list[Any]:
    """*raw* as a list of at most *cap* items, or an empty list with a problem."""
    if not isinstance(raw, list):
        check.add(path, "This must be a list.")
    elif len(raw) > cap:
        check.add(path, f"This list holds at most {cap} items.")
    else:
        return raw
    return []


def _text(check: _Check, raw: Any, path: str, cap: int) -> str | None:
    """*raw* when it is text that a model can keep, or None with a problem."""
    if isinstance(raw, str) and raw.strip() and len(raw) <= cap and storable_text(raw):
        return raw
    check.add(path, f"This must be text of 1 to {cap} characters, with no NUL.")
    return None


def _name(check: _Check, raw: Any, path: str) -> str | None:
    """*raw* when it is a name with no hidden character, or None with a problem."""
    name = _text(check, raw, path, MAX_NAME_CHARS)
    if name is None or not _hidden(name):
        return name
    check.add(path, "A name holds no control character and no invisible character.")
    return None


def _once(check: _Check, raw: str | None, path: str, seen: set[str]) -> None:
    """A problem when *seen* holds a text that looks the same as *raw*."""
    if raw is None:
        return
    folded = _same(raw)
    if folded in seen:
        check.add(path, "This is in the list two times.")
    seen.add(folded)


def _part_id(check: _Check, item: Mapping[str, Any], path: str, seen: set[str]) -> str | None:
    raw = item.get("id")
    at = f"{path}.id"
    if not isinstance(raw, str) or not _ID_RE.fullmatch(raw):
        check.add(at, "An id is lower-case letters, digits and _, a letter first, at most 40.")
        return None
    _once(check, raw, at, seen)
    return raw


def _ref(check: _Check, raw: Any, path: str, known: Collection[str], word: str) -> None:
    if not isinstance(raw, str) or raw not in known:
        check.add(path, f"This is not a known {word}.")


def _type_refs(check: _Check, item: Mapping[str, Any], path: str) -> None:
    """The ``types`` of a rule or a measure: one known type or more."""
    at = f"{path}.types"
    raw = item.get("types")
    if raw is None or raw == []:
        check.add(at, "Name one type or more.")
        return
    for i, one in enumerate(_list(check, raw, at)):
        _ref(check, one, f"{at}[{i}]", check.types, "type")


def _attribute(check: _Check, raw: Any, path: str) -> None:
    """One attribute: a field spec of ``studio_fields``, with no store concern."""
    if not isinstance(raw, Mapping):
        check.add(path, "An attribute is an object with a key and a type.")
        return
    for key in _STORE_KEYS:
        if key in raw:
            check.add(f"{path}.{key}", "A model holds no store setting. Remove it.")
    spec = {k: v for k, v in raw.items() if k not in PROVENANCE_KEYS and k not in _STORE_KEYS}
    problems = validate_field_spec(spec, objects=check.types)
    to = spec.get("to")
    if spec.get("type") == "relation" and isinstance(to, str) and "." in to:
        # The field check takes a target such as `crm.deal`. A model names a type.
        check.add(f"{path}.to", "A relation names a type of the model by its id.")
        problems = [p for p in problems if p.path != "to"]
    for problem in problems:
        # The path of an unknown key is the key itself.
        at = _path_key(problem.path)
        check.add(_join(path, at), problem.message)


def _attributes(check: _Check, item: Mapping[str, Any], path: str) -> None:
    if "attributes" not in item:
        return
    at = f"{path}.attributes"
    seen: set[str] = set()
    for i, raw in enumerate(_list(check, item["attributes"], at, MAX_FIELDS_PER_OBJECT)):
        _attribute(check, raw, f"{at}[{i}]")
        key = raw.get("key") if isinstance(raw, Mapping) else None
        # A longer key is refused above. Its normal form can take minutes, so skip it.
        fits = isinstance(key, str) and len(key) <= MAX_NAME_CHARS
        _once(check, key if fits else None, f"{at}[{i}].key", seen)


def _area(check: _Check, item: Mapping[str, Any], path: str) -> None:
    _name(check, item.get("name"), f"{path}.name")
    if "core_types" not in item:
        return
    at = f"{path}.core_types"
    for i, one in enumerate(_list(check, item["core_types"], at)):
        _ref(check, one, f"{at}[{i}]", CORE_TYPES, "core type")


def _type(check: _Check, item: Mapping[str, Any], path: str) -> None:
    raw_id = item.get("id")
    if isinstance(raw_id, str) and (raw_id in CORE_TYPES or raw_id in RESERVED_TYPE_IDS):
        check.add(f"{path}.id", "A core type or a reserved word cannot be a new type.")
    _text(check, item.get("meaning"), f"{path}.meaning", MAX_MODEL_TEXT_CHARS)
    _ref(check, item.get("area"), f"{path}.area", check.areas, "area")
    if item.get("kind_of") is not None:
        _ref(check, item["kind_of"], f"{path}.kind_of", CORE_TYPES, "core type")
    _attributes(check, item, path)
    if "states" not in item:
        return
    at = f"{path}.states"
    seen: set[str] = set()
    for i, one in enumerate(_list(check, item["states"], at, MAX_STATES)):
        state = _name(check, one, f"{at}[{i}]")
        _once(check, state, f"{at}[{i}]", seen)


def _link(check: _Check, item: Mapping[str, Any], path: str) -> None:
    name = _name(check, item.get("name"), f"{path}.name")
    start, end, count = item.get("from"), item.get("to"), item.get("count")
    _ref(check, start, f"{path}.from", check.types, "type")
    _ref(check, end, f"{path}.to", check.types, "type")
    if not isinstance(count, str) or count not in LINK_COUNTS:
        check.add(f"{path}.count", f"A count is one of {', '.join(LINK_COUNTS)}.")
    _attributes(check, item, path)
    if name is not None and isinstance(start, str) and isinstance(end, str):
        three = (start, _same(name), end)
        if three in check.links:
            check.add(path, "This link is in the list two times.")
        check.links.add(three)


def _rule(check: _Check, item: Mapping[str, Any], path: str) -> None:
    _text(check, item.get("text"), f"{path}.text", MAX_MODEL_TEXT_CHARS)
    _ref(check, item.get("area"), f"{path}.area", check.areas, "area")
    _type_refs(check, item, path)


def _measure(check: _Check, item: Mapping[str, Any], path: str) -> None:
    _name(check, item.get("name"), f"{path}.name")
    _text(check, item.get("meaning"), f"{path}.meaning", MAX_MODEL_TEXT_CHARS)
    _ref(check, item.get("area"), f"{path}.area", check.areas, "area")
    _type_refs(check, item, path)


def _question(check: _Check, item: Mapping[str, Any], path: str) -> None:
    _text(check, item.get("text"), f"{path}.text", MAX_MODEL_TEXT_CHARS)
    if item.get("area") is not None:
        _ref(check, item["area"], f"{path}.area", check.areas, "area")


_PARTS = MappingProxyType({
    "areas": _area,
    "types": _type,
    "links": _link,
    "rules": _rule,
    "measures": _measure,
    "questions": _question,
})


def _part(check: _Check, part: str, raw: Any) -> None:
    """Each item of one top-level list: its shape, its id and then its own rules."""
    ids: set[str] = set()
    names: set[str] = set()
    for i, item in enumerate(_list(check, raw, part)):
        path = f"{part}[{i}]"
        if not isinstance(item, Mapping):
            check.add(path, "This must be an object.")
            continue
        for key in item:
            if key not in _PART_KEYS[part] and key not in PROVENANCE_KEYS:
                check.add(f"{path}.{_path_key(key)}", "This key is not known. Remove it.")
        _part_id(check, item, path, ids)
        if part == "types":
            name = _name(check, item.get("name"), f"{path}.name")
            _once(check, name, f"{path}.name", names)
        _PARTS[part](check, item, path)


def _ids_of(body: Mapping[str, Any], part: str) -> set[str]:
    """The well-formed ids of one list, read before any check, so that a part
    can name a part that comes later."""
    raw = body.get(part)
    if not isinstance(raw, list):
        return set()
    found = (item.get("id") for item in raw if isinstance(item, Mapping))
    return {one for one in found if isinstance(one, str) and _ID_RE.fullmatch(one)}


def validate_model(body: Any, *, layer: str, known_types: Collection[str] = (),
                   known_areas: Collection[str] = ()) -> list[PartProblem]:
    """Every problem of one model body. An empty list means the body is valid.

    *body* is plain JSON and each top-level key is an optional list. *layer* is
    one of :data:`LAYERS`. *known_types* and *known_areas* are the ids of the
    layers below, and the core types are always known. A company type with the
    id of a pack type passes, because the company type wins (§3.8). It never
    raises on a bad body, and it does not change the body. It gives at most
    :data:`MAX_PROBLEMS` problems, and then one that says that more exist.
    """
    out: list[PartProblem] = []
    if layer not in LAYERS:
        out.append(PartProblem("layer", f"A layer is one of {', '.join(LAYERS)}."))
    if not isinstance(body, Mapping):
        out.append(PartProblem("", "A model body is an object."))
        return out
    types = {*CORE_TYPES, *(t for t in known_types if isinstance(t, str)), *_ids_of(body, "types")}
    areas = {*(a for a in known_areas if isinstance(a, str)), *_ids_of(body, "areas")}
    check = _Check(out, frozenset(types), frozenset(areas), set())
    for key in body:
        if key not in _PART_KEYS:
            check.add(_path_key(key), "This key is not known. Remove it.")
    for part in _PART_KEYS:
        if part in body:
            _part(check, part, body[part])
    return out
