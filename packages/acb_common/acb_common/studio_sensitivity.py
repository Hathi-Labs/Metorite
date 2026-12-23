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
* **The views** (:func:`read_problems`). No view filters, sorts, groups or measures a
  ``restricted`` field, because the door refuses that read for every person.
* **What a publish opens** (:func:`raw_reveals`, :func:`raw_lowered`), for each card.

A2 (``studio_manifest.py``) and the object store
(``gateway/studio/objects_store.py``) call the same functions, and neither keeps
a copy. A2 sees the manifest only. The store adds the stored levels, so a level
that the manifest leaves out still binds.

⚠️ No reader of a value asks this module. ``_View`` of the store hides the value,
from the stored levels (SHARE-2b, ``studio_access.scope_for``). Pure: no gateway import, no SQL and no I/O.
Fences: ``tests/unit/test_studio_sensitivity.py`` and ``test_studio_sensitivity_r8.py``.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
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
    of a table, a board, a chart or a stat, and the ``sort`` and the ``group_by`` of the view."""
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


def raw_reveals(manifest: Any) -> list[tuple[str, str, str]]:
    """Each object, role and field of a ``reveal`` in a manifest, sorted."""
    doc = manifest if isinstance(manifest, Mapping) else {}
    return sorted({(str(o.get("name")), str(g.get("role")), k)
                   for _i, o in _maps(doc.get("objects")) for _j, g in _maps(o.get("access"))
                   for k in (g["reveal"] if isinstance(g.get("reveal"), list) else ()) if isinstance(k, str)})


def raw_lowered(old: Any, new: Any) -> list[tuple[str, str, str, str]]:
    """Each object and field whose declared level goes down, with both levels. A field that
    declares no level now keeps its stored one, so it is not in the list."""
    def levels(manifest: Any) -> dict[tuple[str, str], str]:
        doc = manifest if isinstance(manifest, Mapping) else {}
        return {(str(o.get("name")), str(f.get("key"))): f["sensitivity"]
                for _i, o in _maps(doc.get("objects")) for _j, f in _maps(o.get("fields"))
                if isinstance(f.get("sensitivity"), str) and f["sensitivity"] in SENSITIVITIES}
    was, now = levels(old), levels(new)
    return sorted((o, k, was[o, k], level) for (o, k), level in now.items()
                  if (o, k) in was and rank(level) < rank(was[o, k]))
