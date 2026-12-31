"""The sensitivity level of the fields of a Studio app (WS-STU SHARE-2a, task 6585).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-2.md``. A field takes
``sensitivity``: ``normal``, ``personal`` or ``restricted``.
``studio_fields.py`` holds the grammar of one field, and ``studio_access.py``
holds the key ``reveal`` of a grant. This module holds the rules that need the
rules, the grants or the other objects of the package.

* **Taint** (:func:`package_levels`). A formula, a roll-up or a lookup fills its
  target from fields. The target takes the highest level of them. A chain keeps
  the level, also through another object.
* **The refusals** (:func:`level_problems`). Each one names an object and a field.
* **The exports** (:func:`export_problems`, BRAIN-9a). No export gives a field with
  a level, also when the field takes it from its inputs.
* **The search by meaning** (:func:`search_problems`, BRAIN-10a). It reads no field with a level,
  because the text of the field goes to a vendor.
* **The views** (:func:`read_problems`). No view filters, sorts, groups or measures a
  ``restricted`` field, because the door refuses that read for every person.
* **What a publish opens** (:func:`readers`, :func:`opened`, :func:`raw_opened`): who reads a
  sensitive field now and did not before, and each level that went down. The sync and each card ask it.
  :func:`more_roles` finds a right that only two roles together get. :func:`chat_opened` finds a field
  that a member read in the app only, and now reads in the AI chat too (task 6886).
* **What a publish closes** (:func:`closed_objects`): an open object that takes an ``access``.
* **What a restore opens** (:func:`reach`, BRAIN-4b). It has the one rule of the readers, :func:`_needs`.
* **The levels of an old version** (:func:`levels_over`): each version on top of the one before it.

A2 (``studio_manifest.py``) and the object store
(``gateway/studio/objects_store.py``) call the same functions, and neither keeps
a copy. A2 sees the manifest only. The store adds the stored levels, so a level
that the manifest leaves out still binds.

⚠️ One reader of a value asks this module: the read of an export of another app
(``gateway/studio/app_exports.py``, BRAIN-9a). For each other reader, ``_View`` of
the store hides the value, from the stored levels (SHARE-2b,
``studio_access.scope_for``). Pure: no gateway import, no SQL and no I/O.
Fences: ``tests/unit/test_studio_sensitivity.py`` and ``test_studio_sensitivity_r8.py``.
"""

from __future__ import annotations

import heapq
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from typing import Any

from acb_common.studio_access import (
    SURFACE_APP,
    SURFACE_CHAT,
    AccessError,
    Grant,
    Viewer,
    access_reads,
    close_inputs,
    parse_access,
    rollup_withheld,
    same_access,
    source_scope,
    with_formulas,
    withheld_keys,
)
from acb_common.studio_fields import NORMAL, RESTRICTED, SENSITIVITIES, FieldSpec
from acb_common.studio_rules import (
    FORMULA,
    GROUP_SUM_MIN,
    HIERARCHY,
    LOOKUP,
    ROLLUP,
    TIMER,
    UNIQUE,
    Rule,
    rule_reads,
    source_reads,
    stored_rules,
)


@dataclass(frozen=True)
class LevelObject:
    """One object of a package. A field with ``sensitivity`` None declares no
    level, so its level is the one of *stored*, by field key, or ``normal``.
    ``access`` None is an open object. *was* holds the stored rules, of before a
    publish. A target still holds the values of a rule that the publish drops."""

    name: str
    fields: Sequence[FieldSpec]
    rules: Sequence[Rule] = ()
    access: Sequence[Grant] | None = None
    stored: Mapping[str, str] = dc_field(default_factory=dict)
    was: Sequence[Rule] = ()


@dataclass(frozen=True)
class LevelProblem:
    """One refusal: the object, the field, one sentence, and the rule when a rule
    is the reason. The sentence names no value."""

    object: str
    field: str
    message: str
    rule: str = ""


def rank(level: str) -> int:
    """The place of *level* in ``studio_fields.SENSITIVITIES``. A higher one is stricter."""
    return SENSITIVITIES.index(level)


def package_levels(objects: Sequence[LevelObject]) -> dict[str, dict[str, str]]:
    """The level of each field of each object, by object name and field key, after
    each formula, roll-up and lookup raised its target. The stored rules of
    ``was`` count too. It never raises, so a name or a key that is used twice
    takes the highest level of the two."""
    return _taint(objects)[0]


def export_problems(objects: Sequence[LevelObject], exports: object) -> list[LevelProblem]:
    """BRAIN-9a. Each field with a level that an entry of *exports* gives to other
    apps. *exports* is the ``exports`` list of a manifest. An entry of another shape,
    or one that names no field of *objects*, is a refusal of A2 and not of here."""
    levels = package_levels(objects)
    out: list[LevelProblem] = []
    for e in exports if isinstance(exports, list) else ():
        name, keys = (e.get("object"), e.get("fields")) if isinstance(e, Mapping) else (None, None)
        own = levels.get(name, {}) if isinstance(name, str) else {}
        for key in dict.fromkeys(k for k in (keys if isinstance(keys, list) else ())
                                 if isinstance(k, str)):
            level = own.get(key, NORMAL)
            if level != NORMAL:
                out.append(LevelProblem(name, key, f"Field `{key}` of `{name}` is {level}, so no "
                                        "export gives it. Remove it from `exports`."))
    return out


def search_problems(objects: Sequence[LevelObject],
                    semantic: Mapping[str, Sequence[str]]) -> list[LevelProblem]:
    """BRAIN-10a. Each field with a level that ``search.fields`` names. *semantic* gives
    these keys by object name. A key that names no field is a refusal of A2."""
    levels = package_levels(objects) if semantic else {}
    return [LevelProblem(name, key, f"Field `{key}` of `{name}` is {level}, so no search by meaning "
                         "reads it. Remove it from `search.fields`.")
            for name, keys in semantic.items() for key in dict.fromkeys(keys)
            if (level := levels.get(name, {}).get(key, NORMAL)) != NORMAL]


def _taint(objects: Sequence[LevelObject]) -> tuple[
        dict[str, dict[str, str]], dict[tuple[str, str], str]]:
    """The levels, and the source ``object.field`` of each field that only a rule of
    ``was`` raised."""
    levels: dict[str, dict[str, str]] = {}
    for o in objects:
        own = levels.setdefault(o.name, {})
        for f in o.fields:
            own[f.key] = max(own.get(f.key, NORMAL),
                             f.sensitivity or o.stored.get(f.key, NORMAL), key=rank)
    # The new rules come first, so *dropped* names only what a dropped rule adds.
    filled = [(o.name, r, False) for o in objects for r in o.rules]
    filled += [(o.name, r, True) for o in objects for r in o.was if r not in o.rules]
    filled = [x for x in filled if x[1].kind in (FORMULA, ROLLUP, LOOKUP)]
    # Each field that a rule reads, as the object, the key and the words of a refusal.
    reads = [[(name, k, f"{name}.{k}") for k in sorted(rule_reads(rule))]
             + [(str(rule.source), k, f"{rule.source}.{k}") for k in source_reads(rule)]
             for name, rule, _ in filled]
    readers: dict[tuple[str, str], list[int]] = {}
    for i, keys in enumerate(reads):
        for at in {(name, key) for name, key, _ in keys}:
            readers.setdefault(at, []).append(i)
    dropped: dict[tuple[str, str], str] = {}
    # The rounds of a fixpoint, in the order of *filled*. A rule runs again only when a field that it
    # reads went up. The visit of each other rule changes nothing, so the answer is the one of a full
    # round. A full round for each step made the time grow with the square of a chain of rules.
    todo = [(0, i) for i in range(len(filled))]
    queued = set(range(len(filled)))
    while todo:
        turn, i = heapq.heappop(todo)
        queued.discard(i)
        name, rule, gone = filled[i]
        own, target = levels[name], str(rule.target)
        if target not in own:
            continue
        most, where = max(((levels.get(obj, {}).get(key, NORMAL), words) for obj, key, words in reads[i]),
                          key=lambda r: rank(r[0]), default=(NORMAL, ""))
        if rank(most) <= rank(own[target]):
            continue
        own[target] = most
        dropped.pop((name, target), None)
        if gone:
            dropped[name, target] = where
        for j in readers.get((name, target), ()):
            if j not in queued:
                queued.add(j)
                heapq.heappush(todo, (turn if j > i else turn + 1, j))
    return levels, dropped


def level_problems(objects: Sequence[LevelObject],
                   links: Collection[tuple[str, str]] = ()) -> list[LevelProblem]:
    """Each field whose level does not fit its object. *links* adds pairs of an
    object and a field that links each line to its record, for a caller that
    does not hold the parent object. A level that a dropped rule leaves behind
    also names its source."""
    levels, dropped = _taint(objects)
    via = set(links) | {(str(f.to), f.lines) for o in objects for f in o.fields if f.lines}
    out: list[LevelProblem] = []
    for o in objects:
        for f in o.fields:
            level = levels[o.name][f.key]
            if level == NORMAL:
                continue
            was = dropped.get((o.name, f.key))
            tail = f" It still holds values of `{was}`." if was else ""
            out.extend(LevelProblem(o.name, f.key, f"Field `{f.key}` is {level}, {why}{tail}", rule)
                       for why, rule in _reasons(o, f, level, (o.name, f.key) in via))
    return out


def _reasons(o: LevelObject, f: FieldSpec, level: str, via: bool) -> Iterator[tuple[str, str]]:
    """Why the field *f* cannot have the *level*, each with the name of its rule."""
    if f.sensitivity is not None and f.sensitivity != level:
        # An explicit lower level would read as a publish that lowers it.
        yield f"because it reads a {level} field. Declare that level, or remove `sensitivity`.", ""
    if f.key in access_reads(o.access):
        yield "and a `where` of `access` reads it. Read another field.", ""
    if via:
        yield "and it links each line to its record. Remove the level.", ""
    if level == RESTRICTED:
        if o.access is None:
            yield f"so `{o.name}` needs `access`. An open object holds no restricted field.", ""
        if f.hot:
            yield "so it cannot be hot. Turn it cold.", ""
    for rule in o.rules:
        # A tree and a timer read each record with no viewer, so they take no level.
        keyed = rule.kind in (HIERARCHY, TIMER) or (
            level == RESTRICTED and rule.kind in (UNIQUE, GROUP_SUM_MIN))
        if keyed and f.key in rule.hot_keys():
            yield f"and rule `{rule.name}` reads it. Remove the rule or the level.", rule.name


# --- the views, and what a publish opens. Each reads plain JSON and never raises ---


@dataclass(frozen=True)
class FieldRead:
    """One use of a field in a view: the JSON path, the view, the object, the field and the
    act (``filter``, ``sort``, ``group`` or ``measure``)."""

    path: str
    view: str
    object: str
    field: str
    act: str


def _maps(value: Any) -> list[tuple[int, Mapping[str, Any]]]:
    items = value if isinstance(value, list | tuple) else ()
    return [(i, x) for i, x in enumerate(items) if isinstance(x, Mapping)]


def _view_object(view: Mapping[str, Any], uses: Mapping[str, str]) -> str | None:
    """The object whose records *view* reads: the one of its source action, else ``object``."""
    source = view.get("source") if isinstance(view.get("source"), Mapping) else {}
    used = uses.get(str(source.get("action")), "")
    if used.startswith("object:"):
        return used.removeprefix("object:").split(".")[0]
    found = source.get("object") or view.get("object")
    return found if isinstance(found, str) else None


def field_reads(views: Any, actions: Any) -> list[FieldRead]:
    """Each field that a view of a manifest filters, sorts, groups or measures: the ``source.args``
    of a table, a board, a chart or a stat, and the ``sort`` and the ``group_by`` of the view. The
    ``start`` of a calendar is a filter: the screen asks the door for the days that it shows."""
    uses: dict[str, str] = {}
    for _i, a in _maps(actions):
        uses.setdefault(str(a.get("id")), str(a.get("uses")))
    out: list[FieldRead] = []
    for vi, view in _maps(views):
        name = _view_object(view, uses)
        if name is None:
            continue
        source = view.get("source")
        args = source.get("args") if isinstance(source, Mapping) else None
        args = args if isinstance(args, Mapping) else {}
        at = f"$.views[{vi}]"
        found: list[tuple[str, Any, str]] = [
            (f"{at}.sort", view.get("sort"), "sort"), (f"{at}.group_by", view.get("group_by"), "group")]
        if view.get("block") == "calendar":
            found.append((f"{at}.start", view.get("start"), "filter"))
        for key, act in (("filter", "filter"), ("sort", "sort"), ("group_by", "group"), ("measures", "measure")):
            part, base = args.get(key), f"{at}.source.args.{key}"
            if isinstance(part, Mapping):  # one sort, or one group
                found.append((f"{base}.field", part.get("field"), act))
            found += [(f"{base}[{i}].field", x.get("field"), act) for i, x in _maps(part)]
        out += [FieldRead(path, str(view.get("id")), name, key, act)
                for path, key, act in found if isinstance(key, str)]
    return out


def read_problems(reads: Iterable[FieldRead],
                  levels: Mapping[str, Mapping[str, str]]) -> list[tuple[FieldRead, str]]:
    """Each read of a ``restricted`` field, with one sentence. No sentence holds a value."""
    return [(r, f"View `{r.view}` has a {r.act} on field `{r.field}` of `{r.object}`, which is restricted. "
                "That works for no person. Remove it.")
            for r in reads if levels.get(r.object, {}).get(r.field) == RESTRICTED]


#: The level of each field, by object name and field key.
Levels = Mapping[str, Mapping[str, str]]
#: The role of a right that each member who reaches the app holds. No role takes this name.
EVERY = "*"
#: The line of a card for a new right of :func:`more_roles`. The publish dialog
#: writes it as an item of its list, with no capital and no full stop (``manifestDiff.ts``).
MORE_ROLES = "A member with more than one role can read more."
#: The role of a row of :func:`chat_opened` for a right that only two roles or more give together.
MORE = "+"
#: The words of a card for an object of :func:`closed_objects`, after its name. The twin is there too.
NO_ROLE_LOSES = "a person with no role for it no longer sees its records"


#: What a field needs: one of the roles of EACH set. A set with :data:`EVERY` asks for no role, and an
#: empty set holds nobody. By object and field key.
_Needs = dict[str, dict[str, list[frozenset[str]]]]


def _needs(objects: Sequence[LevelObject], levels: Levels, surface: str) -> _Needs:
    """THE one rule of who sees a field on *surface*, on a record that each grant of the member reads. It
    asks the helpers of the door (``objects_store._build_view``) about each role alone. *levels* holds the
    level of EACH field.

    The door joins the roles of a member in one way only. A field shows when some role shows the field
    itself, some role shows each field that a formula reads, and ONE role reads the whole source of each
    roll-up and lookup (``Scope.shows_all``). So these sets are the whole answer for each set of roles.
    :func:`_seen` and :func:`more_roles` read them, and no other code decides a right."""
    held = {o.name: {k: v for k, v in levels.get(o.name, {}).items() if v != NORMAL} for o in objects}
    kept = {o.name: withheld_keys(held[o.name], surface, owner=False, is_open=o.access is None)
            for o in objects}
    who = {r: Viewer("reader@studio.invalid", surface=surface, roles=frozenset(() if r == EVERY else (r,)))
           for r in (EVERY, *_roles(objects))}
    scopes = {o.name: {r: source_scope(o.access, v, name=o.name, rules=tuple(o.rules), sensitive=held[o.name])
                       for r, v in who.items()} for o in objects}
    nobody: frozenset[str] = frozenset()

    def of_object(o: LevelObject) -> dict[str, list[frozenset[str]]]:
        rules, own = tuple(o.rules), scopes[o.name]
        away = rollup_withheld(rules, kept)
        reads: dict[str, list[frozenset[str]]] = {}
        for rule in rules:
            if rule.kind in (ROLLUP, LOOKUP) and rule.target is not None:
                source, keys = scopes.get(str(rule.source), {}), source_reads(rule)
                reads.setdefault(rule.target, []).append(
                    frozenset(r for r, scope in source.items() if scope.shows_all(keys)))

        def one(key: str) -> list[frozenset[str]]:
            if key in kept[o.name] or key in away:
                return [nobody]
            return [frozenset(r for r, scope in own.items()
                              if scope.open or any(key not in g.hide for g in scope.grants)), *reads.get(key, ())]
        each: dict[str, list[frozenset[str]]] = {}
        out = {}
        for key in levels.get(o.name, {}):
            for k in (inputs := close_inputs((key,), rules)):
                if k not in each:
                    each[k] = one(k)
            out[key] = list(dict.fromkeys(q for k in sorted(inputs) for q in each[k]))
        return out
    return {o.name: of_object(o) for o in objects}


def _shows(needs: Iterable[frozenset[str]], roles: Collection[str]) -> bool:
    """True when a member with *roles* fills each need."""
    return all(EVERY in q or any(r in q for r in roles) for q in needs)


def _seen(needs: _Needs, roles: Collection[str]) -> dict[str, frozenset[str]]:
    """The keys that each object shows to a member with *roles*."""
    return {name: frozenset(k for k, q in own.items() if _shows(q, roles)) for name, own in needs.items()}


def _roles(objects: Sequence[LevelObject]) -> list[str]:
    return sorted({g.role for o in objects for g in o.access or ()})


def _has_level(levels: Levels) -> bool:
    return any(level != NORMAL for own in levels.values() for level in own.values())


def readers(objects: Sequence[LevelObject], levels: Levels,
            surface: str = SURFACE_APP) -> dict[str, set[tuple[str, str]]]:
    """Who, beside the owner, reads a sensitive field: each pair of a role and a field key, by object, for a
    member with that ONE role in the app (:func:`_seen`). *levels* holds the level of each field
    (:func:`package_levels`, or the stored ones). A member with no role is :data:`EVERY`, and a role has no
    pair for a key that EVERY reads. :func:`more_roles` covers a member with more than one role. *surface* is
    the app, or the AI chat for :func:`chat_opened`."""
    out: dict[str, set[tuple[str, str]]] = {o.name: set() for o in objects}
    if not _has_level(levels):
        return out
    needs = _needs(objects, levels, surface)
    for role in (EVERY, *_roles(objects)):
        for name, keys in _seen(needs, () if role == EVERY else (role,)).items():
            out[name] |= {(role, k) for k in keys
                          if levels[name][k] != NORMAL and (EVERY, k) not in out[name]}
    return out


def reach(objects: Sequence[LevelObject], levels: Levels) -> dict[str, dict[str, dict[str, int]]]:
    """BRAIN-4b. The fields that each role reads, by object: 1 in the app only, 2 in the chat also. The
    role "" is each person with the app, for an open object. Another role has a row for an open object only
    when it reads other fields there, because a roll-up reads a closed object. The card of a restore
    compares two versions with it. It has the rule of :func:`readers`, and it gives normal fields too."""
    out: dict[str, dict[str, dict[str, int]]] = {o.name: {} for o in objects}
    in_app, in_chat = (_needs(objects, levels, s) for s in (SURFACE_APP, SURFACE_CHAT))
    for role in ("", *_roles(objects)):
        roles = (role,) if role else ()
        app, chat = _seen(in_app, roles), _seen(in_chat, roles)
        for o in objects:
            found = {k: 2 if k in chat[o.name] else 1 for k in app[o.name]}
            if (o.access is None and found != out[o.name].get("")) or any(
                    g.role == role for g in o.access or ()):
                out[o.name][role] = found
    return out


def more_roles(before: Sequence[LevelObject], was: Levels, after: Sequence[LevelObject],
               now: Levels, *, chat: bool = False) -> set[tuple[str, str]]:
    """The sensitive fields that some member with more than one role reads in *after* and not in *before*, when
    no line of :func:`opened` names a role of that member. Each row is an object and a field key. *was* and
    *now* hold the level of each field.

    It is exact. A member did not read the field when one need of *before* holds none of the roles. So the
    most that such a member can hold is each role out of that need. A role that reads the field alone now has
    a line of its own, so it goes too. More roles never show less, so when that member does not read the field
    in *after*, no smaller one does. An equal app gives nothing: the same need is still empty.

    With *chat*, it is the AI chat, and only for a member who read the field in the app before
    (:func:`chat_opened`). More roles never show less, so the same largest member answers that too. A role that
    only *before* names counts there: it gave the app right, and it gives nothing now."""
    if len(roles := _roles(after)) < 2 or not _has_level(now):
        return set()
    surface = SURFACE_CHAT if chat else SURFACE_APP
    old, new = (_needs(o, levels, surface) for o, levels in ((before, was), (after, now)))
    in_app = _needs(before, was, SURFACE_APP) if chat else {}
    gone = [r for r in _roles(before) if r not in roles]
    out: set[tuple[str, str]] = set()
    for name, own in new.items():
        for key, needs in own.items():
            if now[name][key] == NORMAL or _shows(needs, ()):
                continue
            rest = [r for r in roles if not _shows(needs, (r,))]
            # A field that *before* does not hold showed to nobody.
            nobody = [frozenset[str]()]
            for q in old.get(name, {}).get(key, nobody):
                most = [r for r in rest if r not in q]
                if EVERY not in q and _shows(needs, most) and (
                        not chat or _shows(in_app.get(name, {}).get(key, nobody),
                                           [*most, *(r for r in gone if r not in q)])):
                    out.add((name, key))
    return out


def chat_opened(before: Sequence[LevelObject], was: Levels, after: Sequence[LevelObject],
                now: Levels) -> dict[str, list[tuple[str, str]]]:
    """Task 6886. The sensitive fields that the AI chat of a member reads in *after* and not in *before*, by
    object: each pair of a role and a field key, sorted. The role is :data:`MORE` when only two roles or more
    give the right together.

    An open object gives no sensitive value to the chat (``withheld_keys``). So its first ``access`` opens a
    ``personal`` field to the chat of a role that read it in the app all along, and no line of :func:`opened`
    says so. A row of :func:`opened` says that the role reads the field now, so no pair of it is here too."""
    out: dict[str, list[tuple[str, str]]] = {o.name: [] for o in after}
    if not _has_level(now):
        return out
    app_was, app_now = readers(before, was), readers(after, now)
    chat_was, chat_now = readers(before, was, SURFACE_CHAT), readers(after, now, SURFACE_CHAT)
    both = more_roles(before, was, after, now, chat=True)
    for name in out:
        said = set(opened(app_was.get(name, set()), app_now[name]))
        out[name] = [p for p in opened(chat_was.get(name, set()), chat_now[name])
                     if p not in said and (EVERY, p[1]) not in said]
        out[name] += sorted((MORE, key) for obj, key in both if obj == name)
    return out


def closed_objects(before: Any, after: Any) -> list[str]:
    """The objects that each member reads in the manifest *before* and that take an ``access`` in *after*,
    sorted. A member with no role there then reads no record. Only for an app with a level (SHARE-2c-2c), so
    a card of each other app does not change. Both carry their stored levels (:func:`with_levels`)."""
    was, now = _raw_objects(before), _raw_objects(after)
    if not any(_has_level(package_levels(objects)) for objects in (was, now)):
        return []
    is_open = {o.name for o in was if o.access is None}
    return sorted({o.name for o in now if o.access is not None and o.name in is_open})


def opened(before: Collection[tuple[str, str]], after: Collection[tuple[str, str]]) -> list[tuple[str, str]]:
    """The pairs of *after* that no pair of *before* gave, sorted. A role loses nothing to :data:`EVERY`."""
    return sorted((r, k) for r, k in after if (r, k) not in before and (EVERY, k) not in before)


def _raw_objects(manifest: Any) -> list[LevelObject]:
    """The objects of a manifest. It never raises. A level that this code does not know counts as
    ``restricted``. A rule or a grant that it cannot read gives nothing, and A2 refuses that manifest."""
    def spec(f: Mapping[str, Any]) -> FieldSpec:
        level = f.get("sensitivity")
        known = level is None or (isinstance(level, str) and level in SENSITIVITIES)
        return FieldSpec(key=f["key"], type="text", sensitivity=level if known else RESTRICTED)

    def grants(raw: Any) -> list[Grant] | None:
        if raw is None:
            return None
        out: list[Grant] = []
        for _i, g in _maps(raw):
            with suppress(AccessError):
                out += parse_access([dict(g)]) or ()
        return out

    doc = manifest if isinstance(manifest, Mapping) else {}
    return [LevelObject(
        o["name"], [spec(f) for _j, f in _maps(o.get("fields")) if isinstance(f.get("key"), str)],
        stored_rules([dict(r) for _j, r in _maps(o.get("rules"))]), grants(o.get("access")))
        for _i, o in _maps(doc.get("objects")) if isinstance(o.get("name"), str)]


def raw_levels(manifest: Any) -> dict[str, dict[str, str]]:
    """:func:`package_levels` of a manifest that no check saw. THE one read of a level from raw JSON."""
    return package_levels(_raw_objects(manifest))


def levels_over(versions: Iterable[Any]) -> dict[str, dict[str, str]]:
    """The level of each field after each manifest of *versions*, oldest first, as the sync stores them
    (``objects_store._plan_levels``). A version that leaves out a level, or that drops the rule or the field,
    keeps the level of before. A rule that a version drops still counts for that version.

    ⚠️ No version says if its objects held records. A version that drops a rule and raises an input of it in
    one step raises the target here, and the store does so only with records."""
    out: dict[str, dict[str, str]] = {}
    was: dict[str, Sequence[Rule]] = {}
    for manifest in versions:
        objects = [replace(o, stored=out.get(o.name, {}), was=was.get(o.name, ())) for o in _raw_objects(manifest)]
        for name, own in package_levels(objects).items():
            out[name] = {**out.get(name, {}), **own}
        was = {o.name: o.rules for o in objects}
    return out


def names_level(manifest: Any) -> bool:
    """True when a field of *manifest* declares a level."""
    doc = manifest if isinstance(manifest, Mapping) else {}
    return any(f.get("sensitivity") is not None
               for _i, o in _maps(doc.get("objects")) for _j, f in _maps(o.get("fields")))


def with_levels(manifest: Any, levels: Levels) -> Any:
    """*manifest* with the level of *levels* on each field that declares none, because a level that a
    manifest leaves out stays (``objects_store._plan_levels``). The input does not change."""
    if not isinstance(manifest, Mapping) or not _has_level(levels):
        return manifest

    def field(name: Any, f: Any) -> Any:
        own = levels.get(name, {}) if isinstance(name, str) else {}
        if not isinstance(f, Mapping) or f.get("sensitivity") is not None or not isinstance(f.get("key"), str):
            return f
        level = own.get(f["key"], NORMAL)
        return f if level == NORMAL else {**f, "sensitivity": level}

    def obj(o: Any) -> Any:
        if not isinstance(o, Mapping) or not isinstance(o.get("fields"), list):
            return o
        return {**o, "fields": [field(o.get("name"), f) for f in o["fields"]]}

    objects = manifest.get("objects")
    return {**manifest, "objects": [obj(o) for o in objects]} if isinstance(objects, list) else manifest


def as_installed(live: Any, installed: Any) -> Any:
    """What a member of an install of the version *installed* reads now, as a manifest. It is *live*, less each
    object that the install does not hold with the same ``access``, because the door refuses that one
    (``studio_access.scope_for``), and less each field that it does not declare. The input does not change."""
    if not isinstance(live, Mapping) or not isinstance(live.get("objects"), list):
        return live
    stored = {o.name: o.access for o in _raw_objects(live)}
    held = {o.name: o for o in _raw_objects(installed)}
    objects = []
    for o in live["objects"]:
        own = held.get(o.get("name")) if isinstance(o, Mapping) else None
        if own is None or own.name not in stored or not same_access(own.access, stored[own.name]):
            continue
        keys = {f.key for f in own.fields}
        objects.append({**o, "fields": [f for f in o.get("fields") or []
                                        if isinstance(f, Mapping) and f.get("key") in keys]})
    return {**live, "objects": objects}


def install_levels(live: Any, installed: Any, stored: Levels) -> dict[str, dict[str, str]]:
    """Task 6942. The level of each field of *live* for another app that reads through an install of the version
    *installed*, as the door decides it. *stored* holds the levels of the store, for a field that *live* declares
    with none. A table that the door refuses to the install (:func:`as_installed`) is not in the answer. The rules
    of *installed* count too, because a field can still hold their values (``app_exports._levels_now``). A roll-up
    or a lookup of a refused table is ``restricted`` here, with each formula that reads it (``rollup_hidden``)."""
    cut = as_installed(live, installed)
    kept = {o.name for o in _raw_objects(cut)}
    was = {o.name: o.rules for o in _raw_objects(installed)}
    objects = [replace(o, was=was.get(o.name, ())) for o in _raw_objects(with_levels(live, stored))]
    levels = package_levels(objects)
    out: dict[str, dict[str, str]] = {}
    for o in objects:
        shut = with_formulas(frozenset(
            str(r.target) for r in o.rules
            if r.kind in (ROLLUP, LOOKUP) and r.target is not None and str(r.source) not in kept), tuple(o.rules))
        if o.name in kept:
            out[o.name] = {k: RESTRICTED if k in shut else level for k, level in levels.get(o.name, {}).items()}
    return out


def raw_readers(manifest: Any, surface: str = SURFACE_APP) -> list[tuple[str, str, str]]:
    """Each object, role and field of :func:`readers` in a manifest, sorted."""
    objects = _raw_objects(manifest)
    return sorted({(name, r, k) for name, pairs in readers(objects, package_levels(objects), surface).items()
                   for r, k in pairs})


def raw_reach(manifest: Any) -> dict[str, dict[str, dict[str, int]]]:
    """:func:`reach` of a manifest that no check saw, with the levels that it declares."""
    objects = _raw_objects(manifest)
    return reach(objects, package_levels(objects))


def raw_more_roles(old: Any, new: Any) -> set[tuple[str, str]]:
    """:func:`more_roles` of two manifests that carry their stored levels (:func:`with_levels`)."""
    was, now = _raw_objects(old), _raw_objects(new)
    return more_roles(was, package_levels(was), now, package_levels(now))


def raw_chat_opened(old: Any, new: Any) -> list[tuple[str, str, str]]:
    """Each object, role and field of :func:`chat_opened`, for two manifests that carry their stored levels
    (:func:`with_levels`), sorted by object."""
    was, now = _raw_objects(old), _raw_objects(new)
    found = chat_opened(was, package_levels(was), now, package_levels(now))
    return [(name, role, key) for name in sorted(found) for role, key in found[name]]


def raw_opened(old: Any, new: Any) -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str, str]]]:
    """What *new* opens against *old*: each object, role and field of a new right, and each object and
    field whose level goes down, with both levels. Both carry their stored levels (:func:`with_levels`)."""
    was, now = raw_levels(old), raw_levels(new)
    pairs: tuple[dict[str, set[tuple[str, str]]], ...] = ({}, {})
    for held, doc in zip(pairs, (old, new), strict=True):
        for name, role, key in raw_readers(doc):
            held.setdefault(name, set()).add((role, key))
    before, after = pairs
    return ([(name, r, k) for name in sorted(after) for r, k in opened(before.get(name, set()), after[name])],
            sorted((o, k, was[o][k], level) for o, own in now.items() for k, level in own.items()
                   if o in was and k in was[o] and rank(level) < rank(was[o][k])))
