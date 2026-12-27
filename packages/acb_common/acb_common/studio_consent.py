"""The install consent of an app, computed from its manifest (WS-STU J6, task 1426).

Spec: ``project-docs/specs/ai_studio.md`` §14 J6 and §19.2. This module is the
BACKEND of the consent screen: a PURE function that reads a manifest (a dict) and
answers what the app reads, writes and sends, who can see it, its runtime kind
and its connections. The screen (J6b, lane-ui) draws that answer and holds no
list of its own, so a new op is never missing from the screen.
:func:`widens` compares two manifests and names each thing that the second one
adds. A version that widens asks the installer again.

**What it reads.** Only the manifest. It opens no connection, calls no model and
reads no record. The ``run_as`` member lives on the install row, not in the
manifest, so the caller passes it to :func:`consent`.

**What each part means.**

* ``reads`` and ``writes``: the object ops, grouped by object. A list, a get, an
  aggregate and a tree are reads. A create, an update and a delete are writes.
  An op comes from an ``object:<name>.<op>`` action, or from a skill or a view
  that names one with no action. A view, a shell need, a shell search and a
  workflow trigger that name an object read it, so each adds ``list``.
* ``links``: the relation targets that are not an object of this app, such as
  ``crm.deal``. Each one reads the records of another app.
* ``sends``: what leaves the app: the integration actions, the MCP tools, the
  workflows and logic modules that an action runs, the door ops of other apps
  and the workflows of the app itself. ``unknown`` holds each ``uses`` that the
  A2 grammar (``studio_manifest.parse_uses``) does not read.
* ``connections``: the names in ``connections``, split into providers and MCP
  servers. ``needs`` gives the account (``as``) and the scopes of each name.
  ``unknown`` holds each item that has no name, an invalid ``as``, invalid
  scopes or an extra key.
* ``viewers``: the roles, the objects with an ``access`` list (``restricted``)
  and those with none (``open``: every member who reaches the app reads them).
  ``access`` holds each grant list.
* ``knowledge``: the knowledge that the skill of the app reads.
* ``hooks``: ``extends`` and the items of ``contributes``, ``slots``,
  ``needs`` and ``overrides`` (the package host, PKG-5a).
* ``runtime``: the kind and the pinned packages.
* ``sensitive_fields``: the fields that carry ``sensitive: true``. The restricted
  field type of C9 is not built, so this list is empty today. A manifest that
  carries the flag is already counted, and C9 gives it its meaning.
* ``shapes``: the parts that the consent does not rank, so each change widens:
  the app ``kind``, ``id`` and ``team``, the rules of each object by kind
  (:data:`RULE_REACH`), the ``set`` of each action, the reach keys of each
  field, the record tabs, the source of each view and the shell needs.
* ``unclassified``: each top-level key that :data:`TOP_LEVEL_PARTS` does not
  name. A change to one widens.

**Fail closed.** A ``uses``, a connection item, a scope list or a top-level key
that this module cannot read shows up as a widening. It never drops out.
:data:`FIELD_PARTS` names the consent part of each field of each schema model,
and :data:`NO_REACH` gives the reason for each field that has no part. The
fence fails when the schema gains a field that the tables do not name.

**The hash of a consent (J6b-1).** :func:`consent_hash` is the one hash of
what an installer agrees to. The install route asks the installer for it, and
the store install of MKT-6 (``app_marketplace.md`` §6.1 step 7) reuses it. It
leaves out ``run_as``, because the install row holds that member, not the
manifest.

Fence: ``tests/unit/test_studio_consent.py``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from acb_common.studio_fields import NORMAL
from acb_common.studio_manifest import (
    CONNECTION_AS,
    OBJECT_OP_CLASSES,
    connection_as,
    manifest_hash,
    parse_uses,
)
from acb_common.studio_sensitivity import (
    EVERY,
    MORE,
    MORE_ROLES,
    Levels,
    raw_chat_opened,
    raw_levels,
    raw_more_roles,
    raw_opened,
    with_levels,
)

#: The runtime kinds, from the least to the most reach (``ai_studio.md`` §19.3).
RUNTIME_ORDER = ("none", "browser", "sandbox", "packages")

#: The ``UsesRef.source`` values that :func:`consent` sorts. The fence holds
#: this equal to the ``Literal`` of ``studio_manifest.UsesRef``.
USES_SOURCES = frozenset({"object", "manifest", "integration", "workflow", "logic", "mcp",
                          "app_export"})

#: Why each field with the part ``none`` can never give the app more reach.
#: The fence pins this exact list, so a field moves here only with a reason.
NO_REACH: dict[str, str] = {
    "Manifest.studio": "the schema version, always 1",
    "Manifest.name": "display text",
    "Manifest.purpose": "display text",
    "Manifest.pages": "places views, counted under views, and `PageDef.bulk` has its own part",
    "Manifest.nav": "places pages, and a row count shows the rows of a counted view",
    "ObjectDef.label": "display text",
    "ObjectDef.append_only": "only refuses an update and a delete of a record, so it takes reach away",
    "ObjectDef.writer": ("only refuses the writes of each path but one logic module, and "
                         "consent counts the module and the writes of each action"),
    "ObjectDef.notes_of": ("names the parent of a notes object (D22b-1). The `on` relation "
                           "carries the link, and the fields part reads it"),
    "ObjectDef.samples": ("the sample rows of the preview of the Studio IDE (STU-CF-R3). Only the draft "
                          "of the owner shows them. A viewer and the live door never read them"),
    "ObjectDef.search": ("an object that `shell.search` names, and consent counts that read. A vector only "
                         "picks ids, and the one reader of the store decides what a member sees"),
    "SearchDef.fields": "fields that the search of the object already reads",
    "SearchDef.semantic": "always true",
    "FieldDef.label": "display text",
    "FieldDef.required": "a check on a value that a member types, inside the app",
    "FieldDef.options": "the values of a select, inside the app",
    "FieldDef.min": "a check on a value, inside the app",
    "FieldDef.max": "a check on a value, inside the app",
    "FieldDef.units": "the units of a value, inside the app",
    "FieldDef.normal": "a flag on a value, computed on read",
    "FieldDef.critical": "a flag on a value, computed on read",
    "FieldDef.conversions": "unit factors of a value, inside the app",
    "FieldDef.system": "the code system name of a coded value, display text",
    "FieldDef.format": "the format of a barcode value",
    "FieldDef.prefix": "the text of an autonumber",
    "FieldDef.pad": "the width of an autonumber",
    "FieldDef.reset": "when an autonumber starts again",
    "ActionDef.id": "a name, and consent counts the uses and the set of each id",
    "ActionDef.title": "display text",
    "ViewDef.id": "a name, and consent counts the source of each id",
    "ViewDef.block": "how a read draws, and a form writes only through a counted action",
    "ViewDef.title": "display text",
    "ViewDef.fields": "the fields that a counted read draws, after the access rules",
    "ViewDef.group_by": "how a counted read draws",
    "ViewDef.card": "how a counted read draws",
    "ViewDef.start": "how a counted read draws",
    "ViewDef.end": "how a counted read draws",
    "ViewDef.columns": "the fields that a counted read draws, after the access rules",
    "ViewDef.sort": "the order of a counted read",
    "ViewDef.text": "display text",
    "ViewDef.icon": "an icon name before a stat title, display only",
    "ViewDef.target": "the number that a stat tile draws a bar against, display only",
    "ViewDef.emphasis": "draws the rows of a table view as cards, display only",
    "ViewDef.cover": "a file field of the object that the view already reads, display only",
    "ViewDef.screen": ("names the folder of a code view. The screen reads only the read actions "
                       "that the manifest declares (realDoor), and each action carries its own part"),
    # STU task 4848: a form of a logic action sends what a member types only
    # through its `submit`, a counted action. These keys add no read and no write.
    "ViewDef.inputs": "the inputs of a form, sent only through its counted submit action",
    "ViewDef.lines": "the rows of a form, sent only through its counted submit action",
    "FormInputDef.key": "a body key of a counted submit action",
    "FormInputDef.type": "the control of an input, inside the app",
    "FormInputDef.label": "display text",
    "FormInputDef.required": "a check on a value that a member types, inside the app",
    "FormInputDef.options": "the values of a select, inside the app",
    "FormInputDef.to": "the object that a picker searches with the member's own read access",
    "FormInputDef.when": "shows or hides an input, inside the app",
    "FormWhen.field": "names an input of the same form",
    "FormWhen.values": "the values of a select, inside the app",
    "LinesDef.key": "a body key of a counted submit action",
    "LinesDef.label": "display text",
    "LinesDef.fields": "the inputs of each row, sent only through the counted submit action",
    "LinesDef.max": "a cap on the rows that a member adds, inside the app",
    # STU-LY-5a: the steps only order the fields that a form already asks for.
    "ViewDef.steps": "the order of the fields of a form, inside the app",
    "StepDef.title": "display text",
    "StepDef.fields": "fields that the form already asks for, in one step",
    # STU task 4849: a row button runs a declared action, which `actions` counts.
    # Its args carry values of a row that the member already reads.
    "RowActionDef.label": "display text",
    "RowActionDef.args": "values of a row that the member reads, sent only through the counted action",
    "RowActionDef.confirm": "the button asks before it runs, inside the app",
    "RowActionDef.fixed": "constant values of the manifest, sent only through the counted action",
    # OPM-1e-4: the words of the question of a row button. They send nothing.
    "RowActionDef.subject": "names the row in the question by a field that the member reads, display only",
    "RowActionDef.confirm_text": "display text",
    "Card.title": "a field of a counted read",
    "Card.meta": "fields of a counted read",
    "PageDef.id": "layout", "PageDef.title": "layout", "PageDef.cols": "layout",
    "PageDef.tabs": "layout", "PageDef.cells": "layout", "PageDef.side": "layout",
    "PageDef.layout": "layout", "PageDef.regions": "layout",
    "PageDef.header": "display text", "PageDef.sections": "layout",
    "HeaderDef.text": "display text", "HeaderDef.count": "display text",
    "HeaderCount.object": "a count of the rows of an object through an action that `actions` declares, counted under reads",
    "HeaderCount.label": "display text",
    "SectionDef.id": "layout", "SectionDef.title": "layout", "SectionDef.cells": "layout",
    "TabDef.id": "layout", "TabDef.title": "layout", "TabDef.cells": "layout",
    "CellDef.view": "layout", "CellDef.span": "layout", "SideDef.view": "layout",
    "NavSection.title": "layout", "NavSection.rows": "layout",
    "NavRow.page": "layout", "NavRow.icon": "layout", "NavRow.label": "layout",
    "NavRow.count": "a count of the rows of a counted view",
    "Skill.description": "text to the model, and the counted actions bound what it does",
    "Skill.instructions": "text to the model, and the counted actions bound what it does",
    "Skill.cards": "names views, and each view is counted under views",
    "SkillExample.prompt": "text to the model",
    "SkillExample.args": "an example for the model, and the counted action bounds it",
    "Shell.jobs": "opens a view, and each view is counted under views",
    "ShellJob.verb": "display text",
    "ShellJob.view": "names a counted view",
    "Manifest.assets": "names the app's own pictures, so no record, person or outside address",
    "AssetRef.stamp": "the hash of a picture that the app already holds",
    "AssetRef.kind": "the size of the picture",
}

#: The part of the consent that reads each field of each schema model of
#: ``studio_manifest``. ``none`` is a field of :data:`NO_REACH`. The fence
#: walks the models from ``Manifest`` and fails on a field that this table
#: does not name, so a new form of the manifest cannot skip the consent.
FIELD_PARTS: dict[str, dict[str, str]] = {
    "Manifest": {
        "studio": "none", "kind": "app", "id": "app", "name": "none",
        "purpose": "none", "team": "app", "connections": "connections", "logo": "app", "assets": "none",
        "roles": "viewers", "objects": "viewers", "actions": "reads writes sends app_reads",
        "exports": "exports",
        "views": "reads sends", "pages": "none", "nav": "none",
        "workflows": "reads sends", "skill": "reads writes sends knowledge",
        "shell": "reads", "contributes": "hooks", "extends": "hooks",
        "slots": "hooks", "needs": "hooks", "overrides": "hooks", "runtime": "runtime",
    },
    "AssetRef": {"stamp": "none", "kind": "none"},
    "ConnectionNeed": {"name": "connections", "as_": "connections", "scopes": "connections"},
    "ObjectDef": {
        "name": "viewers", "label": "none", "fields": "fields links sensitive_fields",
        "rules": "rules", "access": "viewers", "record": "records",
        # OPM-1a: both options only refuse writes, so they give no reach.
        "append_only": "none", "writer": "none",
        # D22b-1: the parent of a notes object. Its `on` field carries the link.
        "notes_of": "none",
        # STU-CF-R3: sample rows for the preview only. No live read or write reads them.
        "samples": "none",
        # BRAIN-10a: how the search finds a record that `shell.search` opens.
        "search": "none",
    },
    "SearchDef": {"fields": "none", "semantic": "none"},
    "FieldDef": {
        "key": "fields", "type": "fields", "label": "none", "required": "none",
        "many": "fields", "options": "none", "to": "fields links", "hot": "fields",
        "min": "none", "max": "none", "units": "none", "normal": "none",
        "critical": "none", "conversions": "none", "format": "none",
        "lines": "fields", "prefix": "none", "pad": "none", "reset": "none",
        "system": "none",
        # D22b-1: the store writes the author of a note, and each viewer reads it.
        "fill": "fields",
        "sensitivity": "sensitive_fields",
    },
    "RecordDef": {"tabs": "records"},
    # BRAIN-9a: what other apps may read of this app.
    "ExportDef": {"object": "exports", "fields": "exports", "copy_": "exports"},
    "ActionDef": {"id": "none", "uses": "reads writes sends app_reads", "title": "none",
                  "set": "action_sets"},
    "ViewDef": {
        "id": "none", "block": "none", "title": "none", "source": "reads sends view_sources",
        "object": "reads", "fields": "none", "submit": "sends", "group_by": "none",
        "card": "none", "start": "none", "end": "none", "columns": "none",
        "sort": "none", "actions": "sends", "text": "none", "icon": "none",
        "target": "none", "inputs": "none", "lines": "none", "row_actions": "sends",
        "steps": "none",
        "emphasis": "none", "cover": "none",
        # STU-L1b: the screen of a code view reads only through the door as the viewer.
        "screen": "none",
    },
    "StepDef": {"title": "none", "fields": "none"},
    # STU task 4849: a row button names an action, as `ViewDef.actions` does.
    "RowActionDef": {"action": "sends", "label": "none", "args": "none", "fixed": "none",
                     "confirm": "none", "subject": "none", "confirm_text": "none"},
    # STU task 4848: the own inputs of a form of a logic action.
    "FormInputDef": {"key": "none", "type": "none", "label": "none", "required": "none",
                     "options": "none", "to": "none", "when": "none"},
    "FormWhen": {"field": "none", "values": "none"},
    "LinesDef": {"key": "none", "label": "none", "fields": "none", "max": "none"},
    "Source": {"object": "reads view_sources", "action": "sends view_sources",
               "args": "view_sources"},
    "Card": {"title": "none", "meta": "none"},
    "PageDef": {
        "id": "none", "title": "none", "cols": "none", "tabs": "none",
        "cells": "none", "side": "none", "layout": "none", "regions": "none",
        "header": "none", "sections": "none",
        # STU-LY-2b: the bulk bar names actions, as `ViewDef.actions` does.
        "bulk": "sends",
    },
    "HeaderDef": {"text": "none", "count": "none"},
    "HeaderCount": {"object": "none", "label": "none"},
    "SectionDef": {"id": "none", "title": "none", "cells": "none"},
    "TabDef": {"id": "none", "title": "none", "cells": "none"},
    "CellDef": {"view": "none", "span": "none"},
    "SideDef": {"view": "none"},
    "NavSection": {"title": "none", "rows": "none"},
    "NavRow": {"page": "none", "icon": "none", "label": "none", "count": "none"},
    "WorkflowDef": {"id": "sends", "trigger": "reads sends", "graph": "sends"},
    "Trigger": {"record": "reads", "when": "sends", "schedule": "sends"},
    "Skill": {
        "description": "none", "instructions": "none", "actions": "reads writes sends",
        "cards": "none", "knowledge": "knowledge", "examples": "reads writes sends",
    },
    "SkillExample": {"prompt": "none", "action": "reads writes sends", "args": "none"},
    "Shell": {"jobs": "none", "needs": "reads shell_needs", "search": "reads"},
    "ShellJob": {"verb": "none", "view": "none"},
    "ShellNeed": {"object": "reads shell_needs", "where": "shell_needs"},
    "RuntimeDef": {"kind": "runtime", "packages": "runtime"},
}

#: What each rule kind of ``studio_rules.RULE_KINDS`` does, in the line that
#: :func:`widens` writes. Each kind widens on any change, an add and a drop:
#: a guard that goes away lets more writes through, and a timer, a formula and
#: a roll-up act with no member. The fence holds the keys equal to RULE_KINDS.
RULE_REACH: dict[str, str] = {
    "range": "a guard on the writes",
    "unique": "a guard on the writes",
    "group_sum_min": "a guard on the writes",
    "state_machine": "a guard on the moves of a field",
    "formula": "writes a computed field",
    "rollup": "reads the lines of another object",
    "hierarchy": "a guard on the tree",
    "timer": "runs with no member",
    "lookup": "reads a row of another object",
}
#: The bucket of a rule whose kind is not in :data:`RULE_REACH`.
UNKNOWN_RULE = "?"
#: The field keys that decide reach. The keys of :data:`NO_REACH` are the rest.
_FIELD_REACH_KEYS = ("type", "to", "lines", "hot", "many")
_APP_KEYS = ("kind", "id", "team")
#: STU-LOGO (task 5588), STU-LAND (task 5554): the app keys that join the ``app`` part only
#: when the manifest names them. The logo stamp is what an install shows, so a new logo
#: widens. A manifest with no ``logo`` keeps the consent hash that it had before.
_APP_OPTIONAL_KEYS = ("logo",)

#: The top-level keys that :func:`consent` reads. Each other key lands in
#: ``unclassified``, and a change to it widens.
TOP_LEVEL_PARTS = frozenset(FIELD_PARTS["Manifest"])
_HOOK_LISTS = ("slots", "needs", "overrides")
_NEED_KEYS = frozenset({"name", "as", "scopes"})


def _canon(value: Any) -> str:
    """One stable text for a value of any shape, so that two can be compared."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=repr)


def _list(manifest: Any, key: str) -> list[Any]:
    found = manifest.get(key) if isinstance(manifest, Mapping) else None
    # No cut: a cut would hide an action past the cap, and a version could widen
    # there with no new consent. The manifest size cap (``MAX_DOC_BYTES``) bounds the work.
    return list(found) if isinstance(found, list) else []


def _map(manifest: Any, key: str) -> Mapping[str, Any]:
    found = manifest.get(key) if isinstance(manifest, Mapping) else None
    return found if isinstance(found, Mapping) else {}


def _sorted(items: set[str]) -> list[str]:
    return sorted(items)


class _Sink:
    """The sets that :func:`consent` fills from each place that names an action."""

    def __init__(self) -> None:
        self.reads: dict[str, set[str]] = {}
        self.writes: dict[str, set[str]] = {}
        #: BRAIN-9a. The reads of other apps: ``(package uuid, object)`` to the ops.
        self.app_reads: dict[tuple[str, str], set[str]] = {}
        self.sends: dict[str, set[str]] = {
            k: set()
            for k in ("integrations", "mcp_tools", "workflows", "logic", "door_ops", "unknown")
        }

    def read(self, obj: Any) -> None:
        if isinstance(obj, str) and obj:
            self.reads.setdefault(obj, set()).add("list")

    def uses(self, uses: Any) -> None:
        """Sort one ``uses`` value. A value that the A2 grammar does not read
        goes to ``unknown``, so it still shows up (fail closed)."""
        ref = parse_uses(uses)
        if ref is None or not isinstance(uses, str):
            self.sends["unknown"].add(uses if isinstance(uses, str) else _canon(uses))
            return
        if ref.source == "object" and ref.object and ref.op:
            # An op with no class is a write: the wider of the two.
            bucket = self.reads if OBJECT_OP_CLASSES.get(ref.op) == "A" else self.writes
            bucket.setdefault(ref.object, set()).add(ref.op)
        elif ref.source == "integration":
            self.sends["integrations"].add(uses.split(":", 1)[1])
        elif ref.source == "workflow":
            self.sends["workflows"].add(uses.split(":", 1)[1].lower())
        elif ref.source == "logic" and ref.logic:
            self.sends["logic"].add(ref.logic)
        elif ref.source == "mcp" and ref.server and ref.tool:
            self.sends["mcp_tools"].add(uses)
        elif ref.source == "manifest" and ref.app and ref.op:
            self.sends["door_ops"].add(uses)
        elif ref.source == "app_export" and ref.package and ref.object and ref.op:
            self.app_reads.setdefault((ref.package, ref.object), set()).add(ref.op)
        else:
            self.sends["unknown"].add(uses)

    def ref(self, name: Any, action_ids: set[str]) -> None:
        """A skill or a view names an action by its id, or by a ``uses`` value.
        An id is counted through ``actions``. Each other name is sorted here."""
        if name is None or (isinstance(name, str) and name in action_ids):
            return
        self.uses(name)


def _connection_need(raw: Any) -> dict[str, Any] | None:
    """``{name, as, scopes}`` of one item of ``connections``, or None when this
    module cannot read the item. ``as`` comes from :func:`connection_as`, the
    one seam, so a plain name gets the default account of the connector list."""
    if isinstance(raw, str):
        return {"name": raw, "as": connection_as(raw), "scopes": None}
    if not isinstance(raw, Mapping) or set(raw) - _NEED_KEYS:
        return None
    name, declared, scopes = raw.get("name"), raw.get("as"), raw.get("scopes")
    if not isinstance(name, str) or (declared is not None and declared not in CONNECTION_AS):
        return None
    if scopes is not None and not (
        isinstance(scopes, list) and all(isinstance(s, str) for s in scopes)
    ):
        return None
    return {
        "name": name,
        "as": connection_as(name, declared),
        "scopes": None if scopes is None else sorted(set(scopes)),
    }


def _connections(m: Mapping[str, Any]) -> dict[str, Any]:
    needs: list[dict[str, Any]] = []
    unknown: set[str] = set()
    for raw in _list(m, "connections"):
        need = _connection_need(raw)
        if need is None:
            unknown.add(_canon(raw))
        else:
            needs.append(need)
    needs.sort(key=lambda n: (n["name"], n["as"], _canon(n["scopes"])))
    names = {n["name"] for n in needs}
    return {
        "providers": sorted(c for c in names if not c.startswith("mcp:")),
        "mcp_servers": sorted(c for c in names if c.startswith("mcp:")),
        "needs": needs,
        "unknown": _sorted(unknown),
    }


def _exports(m: Mapping[str, Any]) -> list[dict[str, Any]]:
    """BRAIN-9a. ``{object, fields}`` of each export. An item of another shape gives
    its text and the field ``?``, so it still shows and widens (fail closed).

    BRAIN-9c: ``copy`` is true when the entry has the mark, and else the key is absent. So
    the hash of a consent with no mark stays as it is. A mark of another value, which no
    publish takes, counts too (fail closed).

    SHARE-2a: a field with a level is not here, because no read of an export gives it
    (``studio_manifest.exported_fields``)."""
    levels = raw_levels(m)
    raw = m.get("exports")
    items = raw if isinstance(raw, list) else ([] if raw is None else [raw])
    out: dict[str, set[str]] = {}
    copies: set[str] = set()
    for item in items:
        name = item.get("object") if isinstance(item, Mapping) else None
        if isinstance(name, str) and "copy" in item:
            copies.add(name)
        fields = item.get("fields") if isinstance(item, Mapping) else None
        if (isinstance(name, str) and isinstance(fields, list)
                and all(isinstance(f, str) for f in fields)):
            own = levels.get(name, {})
            given = {f for f in fields if own.get(f, NORMAL) == NORMAL}
            if given or not fields:
                out.setdefault(name, set()).update(given)
        else:
            out.setdefault(_canon(item), set()).add("?")
    return [{"object": o, "fields": _sorted(f), **({"copy": True} if o in copies else {})}
            for o, f in sorted(out.items())]


def _hooks(m: Mapping[str, Any]) -> dict[str, Any]:
    raw_contributes = m.get("contributes") if isinstance(m, Mapping) else None
    contributes = (
        {
            f"{point}:{_canon(item)}"
            for point, items in raw_contributes.items()
            for item in (items if isinstance(items, list) else [items])
        }
        if isinstance(raw_contributes, Mapping)
        # A value that is not a map of points still counts, as one item.
        else ({f"?:{_canon(raw_contributes)}"} if raw_contributes is not None else set())
    )
    extends = m.get("extends")
    out: dict[str, Any] = {
        "extends": None if extends is None else (
            extends if isinstance(extends, str) else _canon(extends)
        ),
        "contributes": _sorted(contributes),
    }
    for key in _HOOK_LISTS:
        value = m.get(key)
        items = value if isinstance(value, list) else ([] if value is None else [value])
        out[key] = sorted({_canon(item) for item in items})
    return out


def _fill(m: Mapping[str, Any], sink: _Sink) -> set[str]:
    """Sort each action, and each skill, view, page, shell and workflow part that
    names an action or an object. Returns the app workflows."""
    actions = _list(m, "actions")
    action_ids = {
        a["id"] for a in actions if isinstance(a, Mapping) and isinstance(a.get("id"), str)
    }
    for action in actions:
        uses = action.get("uses") if isinstance(action, Mapping) else None
        sink.uses(uses if isinstance(uses, str) else action)
    for view in _list(m, "views"):
        if not isinstance(view, Mapping):
            continue
        sink.read(view.get("object"))
        source = view.get("source") if isinstance(view.get("source"), Mapping) else {}
        sink.read(source.get("object"))
        rows = [ra.get("action") if isinstance(ra, Mapping) else ra
                for ra in _list(view, "row_actions")]
        for name in (source.get("action"), view.get("submit"), *_list(view, "actions"), *rows):
            sink.ref(name, action_ids)
    # STU-LY-2b: the bulk bar of a page runs the actions that the page names.
    for page in _list(m, "pages"):
        for name in _list(page, "bulk"):
            sink.ref(name, action_ids)
    skill = _map(m, "skill")
    for name in _list(skill, "actions"):
        sink.ref(name, action_ids)
    for example in _list(skill, "examples"):
        if isinstance(example, Mapping):
            sink.ref(example.get("action"), action_ids)
    shell = _map(m, "shell")
    for need in _list(shell, "needs"):
        sink.read(need.get("object") if isinstance(need, Mapping) else None)
    for name in _list(shell, "search"):
        sink.read(name)
    app_workflows: set[str] = set()
    for wf in _list(m, "workflows"):
        trigger = wf.get("trigger") if isinstance(wf, Mapping) else None
        sink.read(trigger.get("record") if isinstance(trigger, Mapping) else None)
        app_workflows.add(_canon(wf))
    return app_workflows


def _objects(m: Mapping[str, Any]) -> dict[str, Any]:
    """The viewers, the links and the sensitive fields of the objects."""
    objects = [o for o in _list(m, "objects")
               if isinstance(o, Mapping) and isinstance(o.get("name"), str)]
    own = {o["name"] for o in objects}
    restricted: set[str] = set()
    open_objects: set[str] = set()
    access: dict[str, str] = {}
    links: set[str] = set()
    sensitive: list[dict[str, str]] = []
    levels = raw_levels(m)
    for obj in objects:
        name = obj["name"]
        (restricted if obj.get("access") else open_objects).add(name)
        if obj.get("access"):
            access[name] = _canon(obj["access"])
        for fld in _list(obj, "fields"):
            if not isinstance(fld, Mapping):
                continue
            to = fld.get("to")
            if to is not None and to not in own:
                links.add(to if isinstance(to, str) else _canon(to))
            key = fld.get("key")
            if isinstance(key, str) and (fld.get("sensitive") is True
                                         or levels[name][key] != NORMAL):
                sensitive.append({"object": name, "field": key})
    return {
        "links": _sorted(links),
        "viewers": {
            "roles": sorted(r for r in _list(m, "roles") if isinstance(r, str)),
            "restricted": _sorted(restricted),
            "open": _sorted(open_objects),
            "access": dict(sorted(access.items())),
        },
        "sensitive_fields": sorted(sensitive, key=lambda s: (s["object"], s["field"])),
    }


def _rule_kind(rule: Any) -> str:
    kind = rule.get("kind") if isinstance(rule, Mapping) else None
    return kind if isinstance(kind, str) and kind in RULE_REACH else UNKNOWN_RULE


def _shapes(m: Mapping[str, Any]) -> dict[str, Any]:
    """The parts that widen on any change, because the consent does not rank
    them: the app keys, the rules, the ``set`` of each action, the reach keys
    of each field, the record tabs, the view sources and the shell needs."""
    rules: dict[str, dict[str, list[str]]] = {}
    fields: dict[str, str] = {}
    records: dict[str, str] = {}
    for obj in _list(m, "objects"):
        if not isinstance(obj, Mapping) or not isinstance(obj.get("name"), str):
            continue
        name = obj["name"]
        by_kind: dict[str, set[str]] = {}
        raw_rules = obj.get("rules")
        for rule in raw_rules if isinstance(raw_rules, list) else (
            [] if raw_rules is None else [raw_rules]
        ):
            by_kind.setdefault(_rule_kind(rule), set()).add(_canon(rule))
        rules[name] = {k: _sorted(v) for k, v in sorted(by_kind.items())}
        for fld in _list(obj, "fields"):
            key = fld.get("key") if isinstance(fld, Mapping) else None
            label = f"{name}.{key}" if isinstance(key, str) else f"{name}.{_canon(fld)}"
            reach = {k: fld.get(k) for k in _FIELD_REACH_KEYS} if isinstance(fld, Mapping) else fld
            if isinstance(fld, Mapping) and fld.get("fill") is not None:
                # D22b-1: only a filled field holds the key, so each stored consent
                # of a field with no `fill` keeps its text.
                reach["fill"] = fld.get("fill")
            fields[label] = _canon(reach)
        if obj.get("record") is not None:
            records[name] = _canon(obj.get("record"))
    action_sets: dict[str, str] = {}
    for action in _list(m, "actions"):
        if isinstance(action, Mapping) and isinstance(action.get("id"), str):
            # The first action of an id wins, as at the door.
            action_sets.setdefault(action["id"], _canon(action.get("set")))
    view_sources: dict[str, str] = {}
    for view in _list(m, "views"):
        if isinstance(view, Mapping) and isinstance(view.get("id"), str):
            view_sources.setdefault(view["id"], _canon(view.get("source")))
    return {
        "app": {**{k: _canon(m.get(k)) for k in _APP_KEYS},
                **{k: _canon(m.get(k)) for k in _APP_OPTIONAL_KEYS if m.get(k) is not None}},
        "rules": rules,
        "action_sets": action_sets,
        "fields": dict(sorted(fields.items())),
        "records": dict(sorted(records.items())),
        "view_sources": dict(sorted(view_sources.items())),
        "shell_needs": sorted({_canon(n) for n in _list(_map(m, "shell"), "needs")}),
    }


def consent(manifest: Any, *, run_as: str | None = None) -> dict[str, Any]:
    """What the installer agrees to. Never raises: a value that is not a
    manifest gives an empty consent. A part that this module cannot read
    lands in an ``unknown`` or ``unclassified`` list, so it still widens."""
    m: Mapping[str, Any] = manifest if isinstance(manifest, Mapping) else {}
    sink = _Sink()
    app_workflows = _fill(m, sink)
    objects = _objects(m)
    rt = m.get("runtime") if isinstance(m.get("runtime"), Mapping) else {}
    kind = rt.get("kind") if isinstance(rt.get("kind"), str) and rt.get("kind") else "none"
    packages = rt.get("packages") if isinstance(rt.get("packages"), Mapping) else {}
    sends = {k: _sorted(v) for k, v in sink.sends.items()}
    sends["app_workflows"] = _sorted(app_workflows)
    # BRAIN-9a: a key shows only when it holds something, so each stored consent
    # hash of an app with no export and no such read stays as it is.
    shared: dict[str, Any] = {}
    if exports := _exports(m):
        shared["exports"] = exports
    if sink.app_reads:
        shared["app_reads"] = [{"app": app, "object": obj, "ops": _sorted(ops)}
                               for (app, obj), ops in sorted(sink.app_reads.items())]
    return {
        **shared,
        "reads": [{"object": o, "ops": _sorted(v)} for o, v in sorted(sink.reads.items())],
        "writes": [{"object": o, "ops": _sorted(v)} for o, v in sorted(sink.writes.items())],
        "links": objects["links"],
        "sends": sends,
        "connections": _connections(m),
        "viewers": objects["viewers"],
        "knowledge": sorted({k if isinstance(k, str) else _canon(k)
                             for k in _list(_map(m, "skill"), "knowledge")}),
        "hooks": _hooks(m),
        "runtime": {
            "kind": kind,
            "packages": dict(sorted((str(k), str(v)) for k, v in packages.items())),
        },
        "sensitive_fields": objects["sensitive_fields"],
        "unclassified": {
            str(k): _canon(v) for k, v in sorted(m.items(), key=lambda kv: str(kv[0]))
            if k not in TOP_LEVEL_PARTS
        },
        "shapes": _shapes(m),
        "run_as": run_as,
    }


def consent_hash(manifest: Any) -> str:
    """THE one hash of the consent of *manifest* (WS-STU J6b-1).

    It is ``manifest_hash`` of :func:`consent` with no ``run_as`` key. Two
    manifests with the same consent give the same hash, and a change to a
    display text gives no new hash. The ``run_as`` member changes on the
    install row and not in the manifest, so it never changes the hash. Pure,
    and it never raises."""
    agreed = consent(manifest)
    agreed.pop("run_as", None)
    return manifest_hash(agreed)


def _rank(kind: str) -> int:
    return RUNTIME_ORDER.index(kind) if kind in RUNTIME_ORDER else len(RUNTIME_ORDER)


def _needs_by_name(c: dict[str, Any]) -> dict[str, tuple[set[str], set[str], bool]]:
    """Name to (accounts, scopes, a need with no scope list). A name twice
    (the validator refuses it) joins both, so neither copy hides."""
    out: dict[str, tuple[set[str], set[str], bool]] = {}
    for n in c["needs"]:
        accounts, scopes, undeclared = out.get(n["name"], (set(), set(), False))
        accounts.add(n["as"])
        scopes.update(n["scopes"] or ())
        out[n["name"]] = (accounts, scopes, undeclared or n["scopes"] is None)
    return out


def _export_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    """BRAIN-9a. A new export, a new field of one, and a new read of another app
    widen. The app is its UUID here, and an install card gives its name.
    BRAIN-9c: a new mark and a new field of a marked entry widen too."""
    given = {e["object"]: set(e["fields"]) for e in a.get("exports", ())}
    kept = {e["object"]: set(e["fields"]) for e in a.get("exports", ()) if e.get("copy")}
    for e in b.get("exports", ()):
        added = set(e["fields"]) - given.get(e["object"], set())
        if added:
            out.append(f"Lets other apps read `{e['object']}`: {', '.join(sorted(added))}.")
        copied = set(e["fields"]) - kept.get(e["object"], set()) if e.get("copy") else set()
        if copied:
            out.append(f"Lets other apps keep a copy of `{e['object']}`: {', '.join(sorted(copied))}.")
    read = {(r["app"], r["object"]): set(r["ops"]) for r in a.get("app_reads", ())}
    for r in b.get("app_reads", ()):
        ops = set(r["ops"]) - read.get((r["app"], r["object"]), set())
        if ops:
            out.append(f"Reads `{r['object']}` of the app `{r['app']}`: "
                       f"{', '.join(sorted(ops))}.")


def _connection_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    """A new name, a new account, a new scope or a dropped scope list widens.
    Both changes of ``as`` widen: ``org`` shares one account with every
    viewer, and ``member`` reaches the own account of each viewer. A need with
    no ``scopes`` declares none, so a scope after none widens. A scope list
    that goes away widens too, because the connect step can then ask for any
    scope."""
    before, after = _needs_by_name(a), _needs_by_name(b)
    for name, (accounts, scopes, undeclared) in sorted(after.items()):
        if name not in before:
            what = "MCP server" if name.startswith("mcp:") else "connection"
            line = f"Needs the {what} `{name}` with the {' and '.join(sorted(accounts))} account"
            if scopes:
                line += f", for the scopes {', '.join(sorted(scopes))}"
            out.append(line + ".")
            continue
        old_accounts, old_scopes, old_undeclared = before[name]
        for acct in sorted(accounts - old_accounts):
            out.append(f"Uses the {acct} account for `{name}`.")
        added = scopes - old_scopes
        if added:
            out.append(f"Asks `{name}` for the scopes {', '.join(sorted(added))}.")
        if undeclared and not old_undeclared:
            out.append(f"Drops the scope list of `{name}`, so it can ask for any scope.")
    for item in sorted(set(b["unknown"]) - set(a["unknown"])):
        out.append(f"Has a connection item that the consent cannot read: `{item}`.")


def _hook_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    if b["extends"] is not None and b["extends"] != a["extends"]:
        out.append(f"Extends the package `{b['extends']}`.")
    for key in ("contributes", *_HOOK_LISTS):
        if set(b[key]) - set(a[key]):
            out.append(f"Adds or changes an item of `{key}`.")


def _send_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    for item in sorted(set(b["links"]) - set(a["links"])):
        out.append(f"Links to the records of `{item}`.")
    for key, label in (
        ("integrations", "Sends through"),
        ("mcp_tools", "Calls the MCP tool"),
        ("workflows", "Starts workflow"),
        ("logic", "Runs logic"),
        ("door_ops", "Calls the app action"),
        ("unknown", "Uses an action that the consent cannot classify:"),
    ):
        for item in sorted(set(b["sends"][key]) - set(a["sends"][key])):
            out.append(f"{label} `{item}`.")
    old_wf = set(a["sends"]["app_workflows"])
    for item in b["sends"]["app_workflows"]:
        if item not in old_wf:
            wf = json.loads(item)
            wid = wf.get("id") if isinstance(wf, dict) else None
            out.append(f"Adds or changes the app workflow `{wid}`.")


def _viewer_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    # An object that had an access list and has none now is open to every viewer.
    for name in sorted(set(a["restricted"]) & set(b["open"])):
        out.append(f"Opens `{name}` to every member who reaches the app.")
    # A changed grant list can give a role more. The consent does not rank
    # grants, so each change asks again (fail closed).
    for name, grants in b["access"].items():
        old_grants = a["access"].get(name)
        if old_grants is not None and old_grants != grants:
            out.append(f"Changes who can see `{name}`.")
    for item in sorted(set(b["roles"]) - set(a["roles"])):
        out.append(f"Adds the role `{item}`.")


def _writers(manifest: Any) -> dict[str, set[str]]:
    """The roles that write each object, by its name. A role whose ``write`` this module cannot
    read is a writer too (fail closed). An object with no ``access`` has none: an install lets
    only its editors write it (``studio_access.EDITOR``)."""
    return {o["name"]: {g["role"] for g in _list(o, "access")
                        if isinstance(g, Mapping) and isinstance(g.get("role"), str)
                        and g.get("write") not in (None, False)}
            for o in _list(manifest, "objects")
            if isinstance(o, Mapping) and isinstance(o.get("name"), str)}


def _writer_lines(old: Any, new: Any, out: list[str]) -> None:
    """Each role that gets the right to write an object of *old* (task 6814), also with the first
    ``access`` list of the object. A new object has a line for each of its fields. No part of the
    consent hash holds these lines, because the hash covers the whole list."""
    before = _writers(old)
    for name, roles in sorted(_writers(new).items()):
        out += [f"Lets the role `{role}` change the records of `{name}`."
                for role in sorted(roles - before.get(name, roles))]


def _runtime_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    if _rank(b["kind"]) > _rank(a["kind"]):
        out.append(f"Runs member code: the runtime goes from `{a['kind']}` to `{b['kind']}`.")
    for pkg, ver in b["packages"].items():
        if a["packages"].get(pkg) != ver:
            out.append(f"Changes the package `{pkg}` to {ver}.")


def _rule_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    """An add, a change and a drop of a rule each widen. A new object counts
    too: its timer runs with no member from the first install."""
    for name, kinds in b.items():
        old = a.get(name, {})
        for kind in sorted(set(kinds) | set(old)):
            if set(kinds.get(kind, ())) != set(old.get(kind, ())):
                what = RULE_REACH.get(kind, "a rule that the consent cannot read")
                out.append(f"Changes the `{kind}` rules of `{name}`: {what}.")


def _shape_lines(a: dict[str, Any], b: dict[str, Any], out: list[str]) -> None:
    """Each change widens, in both directions (fail closed)."""
    for key in (*_APP_KEYS, *_APP_OPTIONAL_KEYS):
        if a["app"].get(key) != b["app"].get(key):
            out.append(f"Changes the app `{key}`.")
    _rule_lines(a["rules"], b["rules"], out)
    for aid, value in b["action_sets"].items():
        if aid in a["action_sets"] and a["action_sets"][aid] != value:
            out.append(f"Changes the fields that the action `{aid}` sets.")
    for label, value in b["fields"].items():
        if a["fields"].get(label) != value:
            out.append(f"Adds or changes the field `{label}`.")
    for name, value in b["records"].items():
        if a["records"].get(name) != value:
            out.append(f"Changes the record tabs of `{name}`.")
    for vid, value in b["view_sources"].items():
        if vid in a["view_sources"] and a["view_sources"][vid] != value:
            out.append(f"Changes the source of the view `{vid}`.")
    if set(b["shell_needs"]) - set(a["shell_needs"]):
        out.append("Adds or changes a shell need.")


def widens(old: Any, new: Any, levels: Levels | None = None,
           now: Levels | None = None) -> list[str]:
    """One sentence for each thing that *new* adds to *old* in what the
    installer agrees to. An empty list means the new version asks for nothing
    more, so it needs no new consent. A narrowing is never listed. A part that
    the consent cannot rank (a grant list, an app workflow, a hook, an
    unclassified key) is listed when it is new or changed (fail closed).
    The lines name no value of a record.

    SHARE-2c-2: *levels* are the stored levels of the fields at *old*. A manifest can leave a
    level out, and the level stays, so the manifests alone do not say each level. *now* are the stored
    levels at *new*, for an install of an older version. None takes the levels of *old*."""
    old = with_levels(old, levels or {})
    new = with_levels(new, raw_levels(old) if now is None else now)
    shown, lowered = raw_opened(old, new)
    a, b = consent(old), consent(new)
    out: list[str] = []

    def ops(kind: str, label: str) -> None:
        before = {r["object"]: set(r["ops"]) for r in a[kind]}
        for row in b[kind]:
            added = set(row["ops"]) - before.get(row["object"], set())
            if added:
                out.append(f"{label} `{row['object']}`: {', '.join(sorted(added))}.")

    ops("reads", "Reads")
    ops("writes", "Writes")
    _export_lines(a, b, out)
    _send_lines(a, b, out)
    _connection_lines(a["connections"], b["connections"], out)
    _viewer_lines(a["viewers"], b["viewers"], out)
    _writer_lines(old, new, out)
    for item in sorted(set(b["knowledge"]) - set(a["knowledge"])):
        out.append(f"The skill reads the knowledge `{item}`.")
    _hook_lines(a["hooks"], b["hooks"], out)
    _runtime_lines(a["runtime"], b["runtime"], out)
    before_s = {(s["object"], s["field"]) for s in a["sensitive_fields"]}
    for s in b["sensitive_fields"]:
        if (s["object"], s["field"]) not in before_s:
            out.append(f"Adds the sensitive field `{s['object']}.{s['field']}`.")
    # SHARE-2c-2: who reads a sensitive value now. No part of the consent hash holds these lines.
    out += [f"Shows the field `{obj}.{key}` to " + (
        "every member who reaches the app." if role == EVERY else f"the role `{role}`.")
        for obj, role, key in shown]
    out += [f"Lowers the level of the field `{obj}.{key}` from {was} to {now}."
            for obj, key, was, now in lowered]
    if raw_more_roles(old, new):
        out.append(MORE_ROLES)
    # Task 6886: a role that read the field in the app before, and now in the AI chat too.
    out += [f"Shows the field `{obj}.{key}` in the AI chat of " + (
        "a member with more than one role." if role == MORE else f"the role `{role}`.")
        for obj, role, key in raw_chat_opened(old, new)]
    _shape_lines(a["shapes"], b["shapes"], out)
    for key, value in b["unclassified"].items():
        if a["unclassified"].get(key) != value:
            out.append(f"Changes `{key}`, which the consent does not classify.")
    return out
