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

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field
from typing import Any

from acb_common.studio_access import Grant, access_reads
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


def manifest_levels(objects: object) -> dict[str, dict[str, str]]:
    """:func:`package_levels` of the raw ``objects`` of a manifest that no check saw.
    A level that this code does not know counts as ``restricted``. A rule that it
    cannot read raises no level, and A2 refuses that manifest. It never raises."""
    def spec(key: str, level: Any) -> FieldSpec:
        known = level is None or (isinstance(level, str) and level in SENSITIVITIES)
        return FieldSpec(key=key, type="text", sensitivity=level if known else RESTRICTED)

    def items(o: Mapping[str, Any], key: str) -> list[Any]:
        found = o.get(key)
        return found if isinstance(found, list) else []

    return package_levels([LevelObject(
        o["name"], [spec(f["key"], f.get("sensitivity")) for f in items(o, "fields")
                    if isinstance(f, Mapping) and isinstance(f.get("key"), str)],
        stored_rules(items(o, "rules")))
        for o in (objects if isinstance(objects, list) else [])
        if isinstance(o, Mapping) and isinstance(o.get("name"), str)])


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
    dropped: dict[tuple[str, str], str] = {}
    grown = True
    while grown:
        grown = False
        for name, rule, gone in filled:
            own, source = levels[name], levels.get(str(rule.source), {})
            target = str(rule.target)
            if target not in own:
                continue
            reads = [(own.get(k, NORMAL), f"{name}.{k}") for k in sorted(rule_reads(rule))]
            reads += [(source.get(k, NORMAL), f"{rule.source}.{k}") for k in source_reads(rule)]
            most, where = max(reads, key=lambda r: rank(r[0]), default=(NORMAL, ""))
            if rank(most) > rank(own[target]):
                own[target] = most
                grown = True
                dropped.pop((name, target), None)
                if gone:
                    dropped[name, target] = where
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
