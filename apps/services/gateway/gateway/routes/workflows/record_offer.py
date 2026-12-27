"""What the workflow helper may write into a Studio app (WS-STU BRAIN-5e).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5e, task 6690. The caller
is ``copilot.py`` only. ``core.studio_write_on`` is the one reader of the flag, and with
an org off the flag :func:`load` gives None, so the helper does what it did before.

**The offer** (:func:`load`). The owner of the workflow gets the lists of the live apps
that the owner owns, with one create action each. It holds no update and no delete. No
record is read. A field that the card hides, a field that the store fills and a type
that no step copies stay out. Their names never reach the model.

**A link to a CRM record** (BRAIN-5g-3) is in the offer with its ``kind``, and
``record_links`` decides which links these are and which two fit. A link takes a copied
value only, so each fixed value is a problem. The model could name no record there that
the owner chose.

**The names are data.** A member wrote each name, so each one goes through
``record_write.shown`` into ONE ``UntrustedFrame`` block. The words outside it are ours.

**The answer** (:func:`problems`, :func:`settle`). The code checks each new or changed
write against the offer. A stored write with an equal ``graph.studio_write_prints``
entry stays, for each member. The chat tool saves a graph that has issues, so
:func:`settle` drops the whole graph when a bad write is left after the repair round.

The offer is no security boundary. The save, the publish, the card and the write keep
their checks (``crud.py``, ``publish.py``, ``record_write.py``).
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from acb_common.studio_fields import NAME_PATTERN, FieldError, FieldSpec, check_value, is_blank
from acb_common.studio_manifest import parse_uses
from acb_skills.studio_tools import MAX_WORKFLOW_DESCRIPTION_CHARS
from acb_skills.untrusted import UntrustedFrame, neutralise
from gateway.routes.workflows import record_links, record_values, record_write
from gateway.routes.workflows.core import _log, _uid, studio_write_on
from gateway.routes.workflows.engine import record_refs
from gateway.routes.workflows.engine.graph import APPROVED_STEP_TYPES, studio_write_prints

MAX_APPS = 10
MAX_LISTS = 20
MAX_FIELDS = 30
#: The most characters of the lines of the lists. The rules and the frame come on top, so the
#: whole message holds at most 12,500 (``BRAIN-5.md``, 5e, point 5).
MAX_CHARS = 8_000
#: Where the chat tool ``studio_workflow_build`` cuts the reply of the helper.
REPLY_CHARS_MAX = MAX_WORKFLOW_DESCRIPTION_CHARS
#: The characters of the reply that the words of :func:`_trigger_words` leave for the model.
_MODEL_MIN = 200
#: The most characters of one name in those words, when the whole names do not fit.
_NAME_SHORT = 40

#: The words of the pair that the editor drops (``studioWritePair`` in ``studioWrite.ts``).
GATE_LABEL = "Approve the record"
GATE_MESSAGE = "Add this record to the app?"
WRITE_LABEL = "Add a record"

_WRITE = "studio_write"
#: The keys of a create step. A create never holds a ``record_id``.
_KEYS = frozenset({"package_id", "action", "data", record_refs.SOURCE_KEY})
_VALUE_REF = re.compile(r"\{\{\s*trigger\.record\b")


@dataclass(frozen=True)
class OfferedList:
    """One list of one app, with the action that adds a record to it."""

    app: str
    package_id: str
    object: str
    label: str
    action: str
    fields: tuple[FieldSpec, ...]
    #: True when the list has more fields than :data:`MAX_FIELDS`.
    more: bool = False

    def field(self, key: Any) -> FieldSpec | None:
        return next((f for f in self.fields if f.key == key), None)

    def line(self) -> str:
        """The list as ONE line of JSON, each name through ``record_write.shown``."""
        said: dict[str, Any] = {
            "app": record_write.shown(self.app), "package_id": self.package_id,
            "list": record_write.shown(self.label), "object": self.object,
            "action": self.action, "fields": [_field_words(f) for f in self.fields]}
        if self.more:
            said["more_fields"] = True
        return json.dumps(said, ensure_ascii=False)


@dataclass(frozen=True)
class Offer:
    """What the member of this turn may add. ``author`` is False for a member who does
    not own the workflow, and the offer is then empty."""

    author: bool = False
    lists: tuple[OfferedList, ...] = ()
    #: The message that the prompt gets, or "" for none.
    text: str = field(default="", repr=False)


def _whole_options(f: FieldSpec) -> list[str]:
    """The options that the block shows letter for letter. The store compares the exact
    text, so an option that the block would change is left out. A copied value can hold it."""
    return [o for o in f.options or () if record_write.shown(o) == o and neutralise(o, "") == o]


def _field_words(f: FieldSpec) -> dict[str, Any]:
    said: dict[str, Any] = {"key": f.key, "type": f.type}
    if (kind := record_links.link_kind(f)) is not None:
        said["kind"] = kind  # the one name of the kind, and never an older name
    if f.label:
        said["label"] = record_write.shown(f.label)
    for flag in ("required", "many"):
        if getattr(f, flag):
            said[flag] = True
    if f.options is not None:
        whole = _whole_options(f)
        said["options"] = whole
        if len(whole) < len(f.options):
            said["more_options"] = True
    for bound in ("min", "max"):
        if getattr(f, bound) is not None:
            said[bound] = getattr(f, bound)
    return said


# ── The offer ───────────────────────────────────────────────────────────────

_RULES = """\
RECORD STEPS. The maker owns this workflow, so you may add one more kind of step: a step that \
adds ONE record to a list of an app of the maker. The block below holds each list that you may use.
- The step is always a pair: an approval node, then a "studio_write" node with one edge from that \
approval and from nothing else. One approval clears one studio_write. Labels: "Approve the record" \
and "Add a record". The approval message is "Add this record to the app?".
- config of studio_write: {"package_id", "action", "data", "source"} and no other key. Copy \
"package_id" and "action" from the line of the list that gets the record. "data" maps the field \
"key" of that list to a value. Set each field with "required". Use only keys of that line.
- "source" is {"package_id", "object"} of the list whose change starts the workflow, from its own \
line. Always set it when the maker names that list.
- A value is a fixed value, or it is exactly "{{trigger.record.<key>}}" with a "key" of the source \
list. A reference is the whole value, with no other text. Its field and the field of the target \
have the same "type" and the same "many". Nothing converts.
- A "relation" is a link to a CRM record of its "kind". It takes only a reference, to a link with \
the same "kind" and the same "many". Never write an id, a name or an object in it, also when the \
maker gives you one. If the maker asks for a link, or it has "required", and the source list has \
no such link, or there is no source list, say in "reply" which link is missing and return \
"graph": null.
- Fixed values: text, longText, url, email, select: a string (select: one of "options"); phone: \
"+" and digits; number: a number; checkbox: true or false; date: "YYYY-MM-DD"; datetime: with an \
offset, "2026-01-31T09:00:00+05:30"; money: {"minor": <whole number>, "currency": "INR"}; percent: \
whole basis points (1% is 100); duration: whole seconds; rating: a whole number from "min" to \
"max"; multiSelect: a list of "options"; "many": a list of values.
- "more_options" means that the field has options that you do not see. Leave it out, or use a value \
of the record.
- This step only adds. It never changes a record and never deletes one, so never set "record_id". \
If the maker asks for that, say that you cannot build it, and return "graph": null.
- Keep a studio_write that the current graph holds exactly as it is, or remove it when the maker asks.
- An event of Studio records says that a record changed, and not what changed. So each change of a \
record asks the maker. A request such as "only when the status is approved" needs a condition, and \
the graph cannot hold it: the maker sets it in the trigger. Build the step, and name that condition \
in "reply" with the label of the field and the value: "In the trigger, set: only when Status becomes \
Approved". It is ONE field that gets ONE value. The field is text, select, number, date or checkbox, \
with no "many", and a select takes one of its "options". You cannot build "or", "is not", "more \
than" or a second condition, so say that. With no condition, tell the maker: "Each change of a \
request asks you", with the name of the list. Never put {{trigger.record.<key>}} in a node other \
than studio_write. This limit is for Studio records only. A condition on another trigger, such as \
the stage of a CRM deal, stays possible.
- You cannot set the trigger. In "reply", say which trigger the maker must add: an event of Studio \
records, with the app and the kind of record. Say also that the maker approves each write on a card.
- A field that is sensitive, computed, a file, a person or a link to something else than a CRM \
record is not in the block. If the maker needs one, or a list that is not there, say so and return "graph": null.
"""
_MISSING = ("Some lists or fields are not in the block, because it has a size limit. If the maker "
            "names one that you do not see, say so.\n")
_NOTE = "The block holds the apps, the lists and the fields that people named in Studio."
_LABEL = "STUDIO APPS"
#: The whole message for an owner with no list to offer.
_NONE = ("You cannot add a step that writes a record into an app, because {why}. If the maker asks "
         "for one, say so and return \"graph\": null.")
_NONE_THERE = "the maker owns no live app with a list that such a step can add a record to"
_NONE_FITS = "no list of the apps of the maker fits in the size limit of this message"


def _creates(manifest: Any) -> dict[str, str]:
    """The first plain create action of each list, as ``verbMap`` of the editor picks it.
    An action with a ``set`` writes values that the step does not show."""
    actions = manifest.get("actions") if isinstance(manifest, Mapping) else None
    found: dict[str, str] = {}
    for entry in actions if isinstance(actions, list) else []:
        if not isinstance(entry, Mapping) or entry.get("set") is not None:
            continue
        ref = parse_uses(entry.get("uses"))
        action = entry.get("id")
        if (ref is not None and ref.source == "object" and ref.op == "create"
                and isinstance(action, str)):
            found.setdefault(str(ref.object), action)
    return found


def _open_fields(obj: Any) -> tuple[FieldSpec, ...] | None:
    """The fields of *obj* that a step may set or copy, and its links to CRM records, or None when a required one is
    not among them, or shows no option. A create could then never pass."""
    kept: list[FieldSpec] = []
    for f in obj.fields:
        if (record_write._must_hide(f, f.key) or f.key in obj.computed or f.fill is not None
                or f.lines is not None
                or not (record_values.COPIES.get(f.type, False) or record_links.link_kind(f))):
            if f.required:
                return None
            continue
        if f.required and f.options is not None and not _whole_options(f):
            return None
        kept.append(f)
    return tuple(kept)


def _capped(fields: tuple[FieldSpec, ...]) -> tuple[FieldSpec, ...] | None:
    """At most :data:`MAX_FIELDS` fields. Each required one stays, in the order of the app."""
    if len(fields) <= MAX_FIELDS:
        return fields
    first = sorted(fields, key=lambda f: not f.required)[:MAX_FIELDS]
    if sum(f.required for f in fields) > MAX_FIELDS:
        return None
    return tuple(f for f in fields if f in first)


def _stem(word: str) -> str:
    """*word* with no plural end. Both sides of a compare go through it, so a stem need
    not be a word."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith(("ses", "xes", "zes", "ches", "shes")):
        word = word[:-2]
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us")):
        word = word[:-1]
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def _words(said: Any) -> str:
    """The stems of *said*, with one space around each. So ``in`` finds whole words."""
    return " " + "".join(f"{_stem(w)} " for w in re.findall(r"[^\W_]+", str(said or "").casefold()))


def _ranked(found: list[OfferedList], request: str, stored: Any,
            earlier: str = "") -> list[OfferedList]:
    """*found* with the lists that this turn needs first: a list or an app that *request*
    names, then one that the *earlier* turns name ("yes, do that" names none), then the lists
    and the apps of a stored write and of its source. The others keep their order, the newest
    app first. The sort is stable, and no model decides."""
    configs = [_config(n) for n in _nodes(stored) if studio_write_prints({"nodes": [n]})]
    targets = {(str(c.get("package_id")), str(c.get("action"))) for c in configs}
    sources = {s for c in configs if (s := record_refs.source_of(c)) is not None}
    held = {pid for pid, _part in targets | sources}

    def named(name: str, asked: str) -> bool:
        return bool(name.strip()) and len(_words(name)) > 1 and _words(name) in asked

    turns = (_words(request), _words(earlier))

    def rank(one: OfferedList) -> int:
        for base, asked in zip((0, 3), turns, strict=True):
            listed = named(one.label, asked) or named(one.object, asked)
            app = named(one.app, asked)
            if listed or app:
                return base + (0 if listed and app else 1 if listed else 2)
        if (one.package_id, one.action) in targets or (one.package_id, one.object) in sources:
            return 6
        return 7 if one.package_id in held else 8

    return sorted(found, key=rank)


def _collect(apps: Iterable[Any], objects: Mapping[str, Any]) -> tuple[list[OfferedList], bool]:
    """Each list of *apps* that a step can write, and True when one has too many required
    fields. The fields cap is here, and :func:`build` holds the other caps."""
    out: list[OfferedList] = []
    cut = False
    for app in apps:
        creates = _creates(app.manifest)
        for obj in objects.get(app.id, ()):
            action = creates.get(obj.name)
            # A list with a `writer` takes records from its logic module only.
            fields = None if action is None or obj.writer is not None else _open_fields(obj)
            if not fields:
                continue
            shown = _capped(fields)
            if shown is None:
                cut = True
                continue
            out.append(OfferedList(
                app=str(app.name or ""), package_id=app.id, object=obj.name,
                label=str(obj.label or obj.name), action=str(action), fields=shown,
                more=len(shown) < len(fields)))
    return out, cut


def _message(lists: list[OfferedList], cut: bool) -> str:
    if not lists:
        return _NONE.format(why=_NONE_FITS if cut else _NONE_THERE)
    frame = UntrustedFrame.new()
    return (_RULES + (_MISSING if cut else "") + frame.note(_NOTE) + "\n"
            + frame.wrap(_LABEL, "\n".join(one.line() for one in lists)))


def build(apps: Iterable[Any], objects: Mapping[str, Any], request: str = "",
          stored: Any = None, earlier: str = "") -> Offer:
    """The offer of an owner from the live *apps* and their lists, for the *request* of the
    member, the *earlier* turns and the *stored* graph. A list that does not fit is left out whole, so no line
    is cut. The rank comes before each cap."""
    found, cut = _collect(apps, objects)
    lists: list[OfferedList] = []
    used: set[str] = set()
    room = MAX_CHARS + 1  # the last line has no line break after it
    for one in _ranked(found, request, stored, earlier):
        size = len(one.line()) + 1
        if (size > room or len(lists) >= MAX_LISTS
                or (one.package_id not in used and len(used) >= MAX_APPS)):
            cut = True
            continue
        cut = cut or one.more
        used.add(one.package_id)
        room -= size
        lists.append(one)
    return Offer(author=True, lists=tuple(lists), text=_message(lists, cut))


async def load(db: Any, row: Any, user: Any, request: str = "", stored: Any = None,
               history: Iterable[Mapping[str, Any]] = ()) -> Offer | None:
    """The offer for *user* on the workflow *row*, or None with the org off the flag.
    *request*, the *history* of the talk and the *stored* graph give the order only
    (:func:`_ranked`). The org comes from the stored row, and the member from the session (R5)."""
    from gateway.routes.workflows.crud import _is_author
    from gateway.studio import objects_store, packages_store

    if not studio_write_on(getattr(row, "organization_id", None)):
        return None
    if not _is_author(row, user):
        return Offer()
    # The live version of each app that the member owns. An installed app of another
    # member is not in it, and neither is a draft.
    apps = [p for p in await packages_store.list_live_packages(db, _uid(user))
            if p.paused_at is None and p.status != "archived"]
    return build(apps, await objects_store.list_objects_of(db, [p.id for p in apps]),
                 request, stored, "\n".join(str(t.get("content") or "") for t in history))


def messages(offer: Offer | None) -> list[dict[str, str]]:
    """The system message of the offer, or none. With none, the prompt is as before."""
    return [{"role": "system", "content": offer.text}] if offer is not None and offer.text else []


# ── The answer ──────────────────────────────────────────────────────────────


def _nodes(graph: Any) -> list[dict[str, Any]]:
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    return [n for n in nodes if isinstance(n, dict)] if isinstance(nodes, list) else []


def _config(node: dict[str, Any]) -> dict[str, Any]:
    data = node.get("data")
    config = data.get("config") if isinstance(data, dict) else None
    return config if isinstance(config, dict) else {}


def _new_writes(graph: Any, stored: Any) -> list[dict[str, Any]]:
    """Each write of *graph* that *stored* does not hold with an equal print. The read is
    that of ``studio_write_prints``, so a type in capitals counts too."""
    kept = studio_write_prints(stored)
    return [n for n in _nodes(graph) if studio_write_prints({"nodes": [n]}) - kept]


def _id(value: Any) -> str:
    """An id of the model as text. No id is ``""``, and that names no node."""
    return str(value) if value else ""


def _gate(graph: Any, node_id: str) -> str | None:
    """The approval directly above *node_id* that clears this one step, or None. An id
    that two nodes hold names no step, and neither does an id that is not there."""
    ids = [_id(n.get("id")) for n in _nodes(graph)]
    types = {_id(n.get("id")): str(n.get("type")) for n in _nodes(graph)}
    edges = graph.get("edges")
    pairs = {(_id(e.get("source")), _id(e.get("target")))
             for e in (edges if isinstance(edges, list) else []) if isinstance(e, dict)}
    above = [a for a, b in pairs if b == node_id]
    if (not node_id or len(above) != 1 or not above[0] or types.get(above[0]) != "approval"
            or ids.count(node_id) != 1 or ids.count(above[0]) != 1):
        return None
    cleared = [b for a, b in pairs if a == above[0] and types.get(b) in APPROVED_STEP_TYPES]
    return above[0] if cleared == [node_id] else None


def _said_key(key: Any) -> str:
    """A key that the model wrote, for the repair round. Another shape is not repeated."""
    good = isinstance(key, str) and re.fullmatch(NAME_PATTERN, key, re.ASCII)
    return f"`{key}`" if good else "a key"


def _find(lists: Collection[OfferedList], package_id: Any, **part: Any) -> OfferedList | None:
    return next((one for one in lists if one.package_id == package_id
                 and all(getattr(one, k) == v for k, v in part.items())), None)


def _copies(target: FieldSpec, source: FieldSpec) -> bool:
    """True when a value of *source* copies to *target*, as ``RecordValues._fit`` decides."""
    return record_links.fits(target, source) or (
        record_values.COPIES.get(target.type, False) and target.type == source.type
        and target.many == source.many)


def _value_problems(target: OfferedList, source: OfferedList | None,
                    config: dict[str, Any]) -> list[str]:
    """What is wrong with ``data``, by the key of the field and never by a value."""
    data, refs = config["data"], record_refs.references(config)
    out: list[str] = []
    for key, value in data.items():
        f = target.field(key)
        if f is None:
            out.append(f"{_said_key(key)} is no field of the list in the block")
        elif key in refs:
            have = source.field(refs[key]) if source is not None else None
            if have is None:
                out.append(f"`{key}` takes {_said_key(refs[key])}, and the source list in the "
                           "block has no such field")
            elif not _copies(f, have):
                out.append(f"`{key}` and `{have.key}` do not have the same type, the same kind "
                           "and the same many")
        elif is_blank(value):
            continue
        elif record_links.link_kind(f) is not None:
            out.append(f"`{key}` is a link to a CRM record. It takes only a reference to a link "
                       "of the source list, and never an id, a name, an object or a list")
        else:
            try:
                check_value(f, value)
            except FieldError as exc:
                out.append(str(exc))
    for f in target.fields:
        if f.required and is_blank(data.get(f.key)):
            out.append(f"`{f.key}` is required and has no value" + (
                ". If the source list has no link of its kind, say which link is missing and "
                "return no graph" if record_links.link_kind(f) else ""))
    return out


def _write_problems(offer: Offer, graph: Any, node: dict[str, Any]) -> list[str]:
    """Why this new or changed write is not one that the offer allows."""
    if not offer.author:
        return ["only the owner of this workflow may add or change this step. Leave it out"]
    config = _config(node)
    if node.get("type") != _WRITE or set(config) - _KEYS:
        return ["it holds package_id, action, data and source only. It never changes and never "
                "deletes a record, so it has no record_id"]
    target = _find(offer.lists, config.get("package_id"), action=config.get("action"))
    if target is None:
        return ["the block has no such package_id with that action"]
    if not isinstance(config.get("data"), dict):
        return ["data must be an object"]
    out: list[str] = []
    shape = record_refs.problem(config)
    if shape is not None:
        out.append(shape)
    named = record_refs.source_of(config)
    source = None if named is None else _find(offer.lists, named[0], object=named[1])
    if record_refs.SOURCE_KEY in config and source is None:
        out.append("source names no list of the block")
    out.extend(_value_problems(target, source, config))
    if _gate(graph, _id(node.get("id"))) is None:
        out.append("it needs one approval node directly above it that clears this step only")
    return out


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def _blind_nodes(graph: Any, stored: Any) -> list[tuple[str, str]]:
    """The type and the id of each new or changed node, other than a Studio write, that reads
    a value of the record in a graph that writes a record. The event of a record change holds
    no value, so the node would read nothing."""
    if not studio_write_prints(graph):
        return []
    kept = [(n.get("id"), n.get("type"), _config(n)) for n in _nodes(stored)]
    return [(str(n.get("type") or ""), str(n.get("id") or "")) for n in _nodes(graph)
            if not studio_write_prints({"nodes": [n]})
            and (n.get("id"), n.get("type"), _config(n)) not in kept
            and any(_VALUE_REF.search(s) for s in _strings(_config(n)))]


def problems(offer: Offer | None, graph: Any, stored: Any) -> list[str]:
    """What the repair round must repair in the writes of *graph*. An unchanged stored
    write has no problem, for each member, and a removed one neither."""
    if offer is None or not isinstance(graph, dict):
        return []
    return [*_bad_writes(offer, graph, stored),
            *(f"{record_write.shown(kind)[:40]} (node {record_write.shown(nid)[:80]}): the event "
              "of a record change holds no value of the record, so only the data of a "
              "studio_write may name one. Remove it"
              for kind, nid in _blind_nodes(graph, stored))]


def _bad_writes(offer: Offer, graph: Any, stored: Any) -> list[str]:
    return [f"studio_write (node {record_write.shown(node.get('id'))[:80]}): {why}"
            for node in _new_writes(graph, stored)
            for why in _write_problems(offer, graph, node)]


REFUSED = ("I could not build a correct step that writes a record, so I did not "
           "change the workflow. I can only add a step that adds a record to a list of an app that you own. Name the app, the "
           "list and a value for each field that it needs. A link to a CRM record can only come from the record that starts the workflow. You can also add the step yourself: "
           "search for \"Add a record\" in the list of steps.")
REFUSED_OTHER = ("Only the owner of this workflow can add or change a step that writes a record. "
                 "So I did not change the workflow.")
REFUSED_CONDITION = ("The step that writes a record can use a value of the record that changed, and no "
                     "other step can. So I did not change the workflow. The trigger can test one value: at the top of the page, the owner of the workflow can open the trigger and "
                     "set the one field and the value that start the workflow. Without that, each change of "
                     "the record asks the owner of the workflow, who can answer No.")


def _like_the_editor(graph: Any, stored: Any, node: dict[str, Any]) -> None:
    """Give a good write, and an approval that is new, the exact shape that the editor
    makes. A blank value and a ``source`` with no reference mean nothing, so they go."""
    config = _config(node)
    kept: dict[str, Any] = {
        "package_id": config["package_id"], "action": config["action"],
        "data": {k: v for k, v in config["data"].items() if not is_blank(v)}}
    if record_refs.references(config):
        kept[record_refs.SOURCE_KEY] = config[record_refs.SOURCE_KEY]
    node["data"] = {"label": WRITE_LABEL, "config": kept}
    gate = _gate(graph, _id(node.get("id")))
    if gate is None or gate in {_id(n.get("id")) for n in _nodes(stored)}:
        return
    for above in _nodes(graph):
        if _id(above.get("id")) == gate:
            above["data"] = {"label": GATE_LABEL, "config": {"message": GATE_MESSAGE}}


def _set_fields(offer: Offer, config: dict[str, Any]) -> list[FieldSpec]:
    """The fields of the target that the good write *config* gives a value."""
    target = _find(offer.lists, config["package_id"], action=config["action"])
    return [f for f in target.fields if not is_blank(config["data"].get(f.key))] if target else []


def _trigger_words(offer: Offer, writes: list[dict[str, Any]]) -> str:
    """What the owner must do for the new *writes*. The code says it, because the graph
    cannot hold the trigger and the model can forget it. The words leave :data:`_MODEL_MIN`
    characters of the reply for the model. When they do not, each name is cut, and then one
    text names no list."""
    sources = [record_refs.source_of(_config(n)) for n in writes]
    named = dict.fromkeys(
        one for s in sources if s is not None
        and (one := _find(offer.lists, s[0], object=s[1])) is not None)
    end = ["Add it in the trigger at the top of the page. You approve each write on a card."]
    if any(record_links.link_kind(f) for n in writes for f in _set_fields(offer, _config(n))):
        end.append("The card shows the name of each linked CRM record. If you cannot open one in "
                   "the CRM, the step stops and adds nothing.")
    if None in sources:
        end.insert(0, "To start it, this workflow needs an event of Studio records for the app and "
                      "the kind of record that you want, or a schedule.")

    def said(most: int | None) -> str:
        out = []
        for one in named:
            app, label = (_short(record_write.shown(n), most) for n in (one.app, one.label))
            out.append(f"To start it, this workflow needs an event of Studio records for the app "
                       f"\"{app}\" and the kind of record \"{label}\", as Record created or "
                       f"Record updated. Each change of a \"{label}\" that this trigger hears asks "
                       "you. To be asked for one value only, set the condition in the same trigger.")
        return " ".join([*out, *end])

    for text in (said(None), said(_NAME_SHORT)):
        if len(text) <= REPLY_CHARS_MAX - _MODEL_MIN:
            return text
    return " ".join(["To start it, this workflow needs an event of Studio records for each list "
                     "that a new step names as its source, as Record created or Record updated. "
                     "Each change that such a trigger hears asks you. To be asked for one value "
                     "only, set the condition in the same trigger.", *end])


def _short(said: str, most: int | None) -> str:
    """*said* in at most *most* characters. A cut text ends with ``...``."""
    return said if most is None or len(said) <= most else said[:most - 3].rstrip() + "..."


def settle(offer: Offer | None, result: dict[str, Any], stored: Any) -> None:
    """The last word on the answer, after the repair round. It checks the graph itself, so
    a round that stopped early cannot let a bad write through. A bad write takes the whole
    graph with it, and a plain reply replaces the words of the model."""
    graph = result.get("graph")
    if offer is None or not isinstance(graph, dict):
        return
    wrong = problems(offer, graph, stored)
    if wrong:
        _log.info("workflows.copilot_write_refused", problems=len(wrong), author=offer.author)
        why = (REFUSED_CONDITION if not _bad_writes(offer, graph, stored)
               else REFUSED if offer.author else REFUSED_OTHER)
        result.update(graph=None, reply=why, _issues=[], _problems=[])
        return
    writes = _new_writes(graph, stored)
    if writes:
        ours = _trigger_words(offer, writes)
        said = _short(str(result.get("reply") or "").strip(), REPLY_CHARS_MAX - len(ours) - 2)
        result["reply"] = f"{said}\n\n{ours}".strip()
        for node in writes:
            _like_the_editor(graph, stored, node)
