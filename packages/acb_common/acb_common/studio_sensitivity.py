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

A2 (``studio_manifest.py``) and the object store
(``gateway/studio/objects_store.py``) call the same functions, and neither keeps
a copy. A2 sees the manifest only. The store adds the stored levels, so a level
that the manifest leaves out still binds.

⚠️ No reader of a value asks this module yet. SHARE-2b and SHARE-2c hide the
value. Pure: no gateway import, no SQL and no I/O.
Fences: ``tests/unit/test_studio_sensitivity.py`` and ``test_studio_sensitivity_r8.py``.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from dataclasses import field as dc_field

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
)


@dataclass(frozen=True)
class LevelObject:
    """One object of a package. A field with ``sensitivity`` None declares no
    level, so its level is the one of *stored*, by field key, or ``normal``.
    ``access`` None is an open object."""

    name: str
    fields: Sequence[FieldSpec]
    rules: Sequence[Rule] = ()
    access: Sequence[Grant] | None = None
    stored: Mapping[str, str] = dc_field(default_factory=dict)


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
    each formula, roll-up and lookup raised its target."""
    levels = {o.name: {f.key: f.sensitivity or o.stored.get(f.key, NORMAL) for f in o.fields}
              for o in objects}
    filled = [(o.name, r) for o in objects for r in o.rules if r.kind in (FORMULA, ROLLUP, LOOKUP)]
    grown = True
    while grown:
        grown = False
        for name, rule in filled:
            own, source = levels[name], levels.get(str(rule.source), {})
            target = str(rule.target)
            if target not in own:
                continue
            reads = [own.get(k, NORMAL) for k in rule_reads(rule)]
            reads += [source.get(k, NORMAL) for k in source_reads(rule)]
            most = max(reads, key=rank, default=NORMAL)
            if rank(most) > rank(own[target]):
                own[target] = most
                grown = True
    return levels


def level_problems(objects: Sequence[LevelObject],
                   links: Collection[tuple[str, str]] = ()) -> list[LevelProblem]:
    """Each field whose level does not fit its object. *links* adds pairs of an
    object and a field that links each line to its record, for a caller that
    does not hold the parent object."""
    levels = package_levels(objects)
    via = set(links) | {(str(f.to), f.lines) for o in objects for f in o.fields if f.lines}
    out: list[LevelProblem] = []
    for o in objects:
        for f in o.fields:
            level = levels[o.name][f.key]
            if level == NORMAL:
                continue
            out.extend(LevelProblem(o.name, f.key, f"Field `{f.key}` is {level}, {why}", rule)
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
