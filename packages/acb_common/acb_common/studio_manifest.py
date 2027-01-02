"""The Studio package manifest, schema v1, and its one validator (STU-A2).

Spec: ``project-docs/specs/ai_studio.md`` section 3 (the model), 3.6 (the
example), 3.7 (the refusals) and 5 (the blocks).

**One manifest, one validator.** The gateway routes, the builder tools and the
skill tool pack all call :func:`validate_manifest`. It is pure data. It
imports no gateway code and does no I/O. The catalog is an INPUT: a map of
action id to class letter. With no catalog, only structure is checked.

**Each error is a path and one sentence.** A model can act on it. A message
has at most 25 words. A key that a later slice will lift is "reserved": the
message names the slice, as ``rules`` names C6.

**The TypeScript twin** is ``workbench/control_plane/src/lib/studio/manifest.ts``.
``tests/unit/test_studio_manifest_ts_parity.py`` holds the two equal. The JSON
Schema export is ``studio_manifest.schema.json`` beside this file.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from acb_common.app_manifests import STUDIO_LIST_COLUMNS, studio_read_op
from acb_common.app_manifests.base import APP_ID_PATTERN, CLASSES, OP_PATTERN, UUID_PATTERN
from acb_common.app_manifests.shell_manifest import _CONTRIBUTES_KEYS as _P0_POINTS
from acb_common.app_manifests.shell_manifest import SHELL_DIR
from acb_common.connector_list import connector as _connector
from acb_common.secret_shapes import SECRET_SHAPES, is_secret_field_key, is_secret_key
from acb_common.studio_access import AccessError, check_access_fit, parse_access, parse_roles
from acb_common.studio_fields import (
    FIELD_TYPES,
    MAX_FIELDS_PER_OBJECT,
    MAX_HOT_PER_OBJECT,
    MAX_HOT_PER_ORG,
    MAX_LABEL_CHARS,
    MAX_OBJECTS_PER_PACKAGE,
    NAME_PATTERN,
    NORMAL,
    RESTRICTED,
    SENSITIVITIES,
    FieldError,
    FieldSpec,
    check_value,
    is_blank,
    lines_problem,
    notes_problem,
    off_list_target,
    parse_field_spec,
    validate_field_spec,
)
from acb_common.studio_rules import (
    ConstraintError,
    RollupSource,
    check_rules_fit,
    parse_rules,
)
from acb_common.studio_sensitivity import (
    LevelObject,
    export_problems,
    field_reads,
    level_problems,
    package_levels,
    raw_levels,
    read_problems,
    search_problems,
)

STUDIO_VERSION = 1

#: The one list of field types is `studio_fields.FIELD_TYPES` (C1). This module
#: imports it and keeps no copy, and a caller may import it from here too.

BLOCKS: tuple[str, ...] = (
    "table", "form", "detail", "board", "chart", "stat", "calendar",
    "timeline", "mindMap", "processFlow", "checklist", "map", "markdown", "tree",
    "recordPdf", "code",
)  # fmt: skip

#: The five record verbs of an object. ``studio_tools.complete_record_actions``
#: adds an action for each of them, and ``manifestDiff.ts`` folds them.
RECORD_OPS: tuple[str, ...] = ("list", "get", "create", "update", "delete")

#: Each verb of an ``object:<name>.<op>`` action: the record verbs, the
#: aggregate of C2b (STU-D4b), the tree read of C18 (STU-D18-2a), the change
#: history of one record (C4a-2), the render of one record into a PDF in its
#: ``file`` field (STU-D13c) and the workflow runs of one record (STU-D22c-1).
#: No action is added for the aggregate, the tree, the history, the render or
#: the runs by itself, so a package declares it.
#: :data:`RENDER_OP` names the render, so the door and the catalog read one name.
RENDER_OP = "render"
OBJECT_OPS: tuple[str, ...] = (*RECORD_OPS, "aggregate", "tree", "history", RENDER_OP, "runs")

#: The class of each object verb (STU-B2a, ``ai_studio.md`` §3.2). It is the
#: one source of the class of an ``object:<name>.<op>`` action. The B1 catalog
#: (``catalog_rows``) gives the class of each other source. A read is A, and an
#: aggregate, a tree, a history and the runs (D22c-1) are reads. A create or an update is B, because the app can undo
#: it. A delete is C. A render (D13c) is B: it reads one record and writes one
#: field of that record. ``test_studio_action_door.py`` holds these keys equal to
#: :data:`OBJECT_OPS`.
OBJECT_OP_CLASSES: dict[str, str] = {
    "list": "A",
    "get": "A",
    "create": "B",
    "update": "B",
    "delete": "C",
    "aggregate": "A",
    "tree": "A",
    "history": "A",
    "render": "B",
    "runs": "A",
}

#: The head of the refusal of a view source that writes (STU-B2c-1, fix round 1).
#: A page reads each source when it opens, on window focus and on refresh, with
#: no click. So a source must resolve to a read: an object ``list`` or ``get``,
#: or an action of class A in the catalog. `_check_view_source` refuses each
#: other source. A test reads this text, so keep it stable.
SOURCE_NOT_A_READ = "A view source must read data."

#: STU-I11a-f1: the value that a member's catalog gives an ``mcp:`` action of a
#: server that the member may not use. It is no class. `_check_uses` answers it
#: with :data:`CONNECTION_NOT_ALLOWED`, and names no tool and no server.
CONNECTION_REFUSED = "connection_refused"
#: The sentence of that refusal. The skill route uses it too, so keep it stable.
CONNECTION_NOT_ALLOWED = (
    "You may not use the connection of that action. Ask an admin to give you access to it.")

#: The 13 contribution points of package_host.md section 4.
CONTRIBUTION_POINTS: tuple[str, ...] = (
    "nav", "page", "jobs", "search", "needs", "cards", "skill", "actions",
    "triggers", "agent", "slot", "fields", "settings",
)  # fmt: skip

#: A `contributes` key is a point of section 4 or a P0-only key that the shell loader reads.
#: The loader owns the second list (`_CONTRIBUTES_KEYS`), so this module keeps no copy of it.
ALLOWED_POINTS: frozenset[str] = frozenset(CONTRIBUTION_POINTS) | frozenset(_P0_POINTS)

#: The host records that a package may extend (package_host.md section 8.3, PKG-14a-2).
#: A copy of `HOST_RECORD_KINDS` in `gateway/package_host/field_values.py`, because this
#: package cannot import the gateway. `tests/unit/test_studio_field_claims.py` holds the
#: two equal, so a change to one without the other fails there.
HOST_RECORD_KINDS: tuple[str, ...] = ("task", "crm.lead", "crm.contact", "crm.company", "crm.deal")
#: The most entries of `contributes.fields` in one manifest (PKG-14a-2).
MAX_HOST_FIELDS = 20
#: The keys of one entry of `contributes.fields`: the record kind and a field spec of
#: `studio_fields` without `required`, `hot` and `to`.
HOST_FIELD_KEYS: frozenset[str] = frozenset({"record", "key", "type", "label", "many", "options"})
#: The parts of a field spec that an extension field cannot set. The same set as
#: `REFUSED_SPEC_KEYS` of `field_values.py`, and the same test holds the two equal.
HOST_FIELD_REFUSED_KEYS: frozenset[str] = frozenset({"required", "hot", "to", "sensitivity"})
#: The types that an extension field cannot have. The same set as `REFUSED_TYPES`
#: of `field_values.py`.
HOST_FIELD_REFUSED_TYPES: frozenset[str] = frozenset({"relation", "file", "autonumber"})

#: Points that only a shipped `system` file holds. An anchor is the guide's contract with the
#: shipped shell code (assistant_guide.md section 5.7), so a package never declares one.
SYSTEM_ONLY_POINTS: frozenset[str] = frozenset({"anchors"})

#: The error type of a field that only a `studio` manifest must hold.
_STUDIO_NEEDS = "studio_needs_field"

#: The caps that bound the work. Each refusal names a path and one sentence.
MAX_DOC_BYTES = 1024 * 1024
MAX_STRING_CHARS = 20_000
MAX_LIST_ITEMS = 500
MAX_DEPTH = 20  # the same bound as `_GENUI_MAX_DEPTH` in `acb_skills/write_artifact.py`

#: STU-CF-R3. The sample rows that an object may carry for the preview of the Studio IDE: at most this
#: many rows for each object, and at most this many bytes of JSON for each object. The live door never
#: reads them, and publish never writes them to the object store.
MAX_SAMPLE_ROWS = 8
MAX_SAMPLE_BYTES = 8 * 1024

#: A key that v1 refuses, and the slice that lifts the refusal.
# `rules` is an object key since C6 (a list beside `fields`). `state_machine` and `states`
# stay refused, so a rule has one spelling. A formula is a rule of kind `formula` (C7a),
# so the key `formula` has no use and C7a lifts its refusal.
# `formula` and `rollup` stay refused as field types, so a formula and a roll-up have
# one spelling each: a rule of that kind in the rules list (C7a, C7b).
RESERVED_KEYS: dict[str, str] = {
    "rules": "C6",
    "state_machine": "C6",
    "states": "C6",
    "code": "L1",
}
RESERVED_FIELD_TYPES: dict[str, str] = {"formula": "C7a", "rollup": "C7b"}
#: The refusal of a field of type `rollup`: the roll-up is a rule, so one spelling holds.
_ROLLUP_TYPE_MESSAGE = (
    "Field type `rollup` is not a field type. Fill a field with a rule of kind `rollup` "
    "in the `rules` of its object."
)
#: The refusal of a field of type `formula`: the formula is a rule, so one spelling holds.
_FORMULA_TYPE_MESSAGE = (
    "Field type `formula` is not a field type. Fill a field with a rule of kind `formula` "
    "in the `rules` of its object."
)
#: L1b D1 lifts `code` into `BLOCKS`. `custom` and `customUi` stay reserved.
RESERVED_BLOCKS: dict[str, str] = {"custom": "L1", "customUi": "L1"}

#: Subtrees that hold member data, not structure. The reserved-key scan skips them.
_DATA_KEYS = frozenset({"set", "where", "when", "args", "fixed"})

_NAME = NAME_PATTERN
#: OPM-1a. The name of one logic module, as ``logic:<name>`` and the object
#: option ``writer`` name it. ``gateway.studio.logic.MODULES`` holds modules by
#: this name. The CHECK ``studio_objects_writer_name`` (migration 562) holds
#: the same shape.
LOGIC_NAME = _NAME
_DASHED = r"[a-z][a-z0-9_-]{0,47}"
#: L1b D1. The name of one custom screen: the `screen` of a `code` view. It names
#: the file `screens/<Name>.tsx` of the files of a version, with the case of the
#: letters ignored, or the old folder `screens/<name>/` (L1b-2 D9).
SCREEN_NAME = _DASHED
_OPS = "|".join(OBJECT_OPS)
#: BRAIN-9a. The reads of ``app:<package uuid>.<object>.<op>``, an export of another app.
EXPORT_OPS: tuple[str, ...] = ("list", "get")

#: STU-I1a. The name of one MCP server of the registry. It equals ``NAME_RE``
#: of ``gateway/connections/mcp.py``. This package cannot import the gateway,
#: so ``test_package_host_resolve.py`` holds the two equal.
MCP_SERVER_NAME = r"[a-z0-9][a-z0-9-]{0,48}[a-z0-9]"
#: STU-B1b-1. The name of one MCP tool in ``mcp:<server>.<tool>``. MCP lets a
#: tool name hold letters of both cases, digits, ``_`` and ``-``. This grammar
#: refuses a dot (the dot ends the server key), a colon, a slash, a space and
#: each character outside ASCII. A name is at most 64 characters, the cap of a
#: model tool name. A tool whose name this refuses gives no catalog row.
MCP_TOOL_NAME = r"[A-Za-z0-9_][A-Za-z0-9_-]{0,63}"

# `fullmatch` everywhere: Python `$` also matches before a final newline.
_USES_RE = re.compile(
    rf"(?:object:(?P<obj>{_NAME})\.(?P<op>{_OPS})"
    rf"|integration:(?P<integ>{_NAME}(?:\.{_NAME})?)"
    rf"|workflow:(?P<wf>{UUID_PATTERN})"
    rf"|logic:(?P<logic>{LOGIC_NAME})"
    rf"|mcp:(?P<mcp_server>{MCP_SERVER_NAME})\.(?P<mcp_tool>{MCP_TOOL_NAME})"
    rf"|app:(?P<xpkg>{UUID_PATTERN})\.(?P<xobj>{_NAME})\.(?P<xop>{'|'.join(EXPORT_OPS)})"
    rf"|(?P<app>{APP_ID_PATTERN})\.(?P<appop>{OP_PATTERN}))"
)

#: STU-I1a. The most connections that one package names.
MAX_CONNECTIONS = 32
#: STU-I1a. The grammar of one name of ``connections``: an MCP server of the
#: registry (``mcp:<server>``), or a provider id such as ``zoho``. I1 checks
#: the grammar only. IN-11 adds the check that the connector list holds it.
#: API-5 adds an API connection of a template (``api:<template>``), such as
#: ``api:zoho_books`` (``api_connections.md`` §2.2). The connector list holds
#: that id, and each id of the list matches this grammar.
CONNECTION_NAME_RE = re.compile(rf"mcp:{MCP_SERVER_NAME}|api:{_NAME}|{_NAME}")
#: STU-I9a. The two whose-account values of a connection need.
CONNECTION_AS = ("org", "member")
#: STU-I9a. The most scopes, and the longest scope, of one connection need.
MAX_CONNECTION_SCOPES = 16
MAX_CONNECTION_SCOPE_CHARS = 200
#: STU-I1a. The refusal of a field whose key names a secret
#: (``secret_shapes.is_secret_field_key``: a whole secret name, so
#: ``token_number`` passes). A test reads this text, so keep it stable.
SECRET_FIELD = (
    "A field must not hold a secret. Name the provider in `connections`, "
    "and the registry keeps its key."
)

_COLOR_KEYS = frozenset({"color", "colour", "font", "fontsize", "font_size", "font-size"})
_STYLE_KEYS = frozenset({
    "style", "styles", "theme", "background", "bg", "fill", "stroke", "border", "accent", "tint",
})  # fmt: skip
_NAMED_COLORS = frozenset({
    "red", "green", "blue", "yellow", "orange", "purple", "pink", "black", "white",
    "gray", "grey", "brown", "cyan", "magenta", "teal", "navy", "maroon", "olive",
    "lime", "aqua", "silver", "gold", "indigo", "violet", "crimson", "coral",
})  # fmt: skip
_HEX_RE = re.compile(r"#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
_COLOR_FN_RE = re.compile(r"\b(?:rgb|rgba|hsl|hsla)\s*\(", re.IGNORECASE)
_PX_RE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?px\b", re.IGNORECASE)


class ManifestError(BaseModel):
    """One refusal: a JSON path and one sentence a model can act on."""

    path: str
    message: str


@dataclass(frozen=True)
class UsesRef:
    """The parts of one ``uses`` value of the A2 grammar (STU-B2a).

    ``source`` is ``object``, ``manifest`` (an ``<app>.<op>`` door op),
    ``integration``, ``workflow``, ``logic`` (STU-B4a) or ``mcp``
    (STU-B1b-1), the source names of the B1 catalog. ``logic`` is a
    first-party logic module: ``logic`` holds its name. ``mcp`` is one tool of
    an MCP server of the org: ``server`` holds the registry key of the server,
    and ``tool`` holds the tool name.
    ``object`` and ``op`` are set for an ``object:`` value. ``app`` and
    ``op`` are set for a door op (STU-B2b-2b): ``op`` then holds the door op
    name of that app. A workflow sets none of them.
    ``api`` (CONN-3, task 7440) is the name of an "Add API" connection, and ``op``
    is its operation. Only ``integration:<name>.<op>`` sets them. The grammar
    cannot tell a tool of a workflow with the same shape. The door can.
    ``app_export`` (BRAIN-9a) is a read of another Studio app: ``package``
    holds its UUID in lower case, and ``object`` and ``op`` name the export.
    That ``object`` is never an object of the app that declares the action.
    """

    source: Literal["object", "manifest", "integration", "workflow", "logic", "mcp", "app_export"]
    object: str | None = None
    op: str | None = None
    app: str | None = None
    logic: str | None = None
    server: str | None = None
    tool: str | None = None
    package: str | None = None
    api: str | None = None

    @property
    def connection(self) -> str | None:
        """The connection of the company that the value reads (CONN-3), as the manifest names
        it: ``mcp:<server>`` or ``api:<name>``. None for each other value."""
        if self.source == "mcp" and self.server:
            return f"mcp:{self.server}"
        if self.source == "integration" and self.api:
            return f"api:{self.api}"
        return None


def parse_uses(uses: object) -> UsesRef | None:
    """The parts of *uses*, or None when it is not of the A2 grammar."""
    if not isinstance(uses, str):
        return None
    m = _USES_RE.fullmatch(uses)
    if m is None:
        return None
    if m.group("obj"):
        return UsesRef(source="object", object=m.group("obj"), op=m.group("op"))
    if m.group("integ"):
        api, _, api_op = m.group("integ").partition(".")
        # CONN-3: a value with one part names no operation, so it is no read of an API.
        return (UsesRef(source="integration", api=api, op=api_op) if api_op
                else UsesRef(source="integration"))
    if m.group("wf"):
        return UsesRef(source="workflow")
    if m.group("logic"):
        return UsesRef(source="logic", logic=m.group("logic"))
    if m.group("mcp_server"):
        return UsesRef(source="mcp", server=m.group("mcp_server"), tool=m.group("mcp_tool"))
    if m.group("xpkg"):
        return UsesRef(source="app_export", package=m.group("xpkg").lower(),
                       object=m.group("xobj"), op=m.group("xop"))
    return UsesRef(source="manifest", app=m.group("app"), op=m.group("appop"))


def skill_rules(manifest: object) -> str:
    """The rules that the author wrote for the chat, ``skill.instructions``, or "" with none
    (BRAIN-1, tasks 6645 and 6984). It is text of a member. It never raises."""
    skill = manifest.get("skill") if isinstance(manifest, Mapping) else None
    raw = skill.get("instructions") if isinstance(skill, Mapping) else None
    return raw.strip() if isinstance(raw, str) else ""


def skill_reads(manifest: object) -> frozenset[str] | None:
    """The objects that the skill of *manifest* reads, or None when it reads none.
    None says nothing, so a caller then stops nothing (BRAIN-1, task 6645).

    An item is the id of a declared action, or an ``object:<name>.<verb>`` text. A create, an
    update or a delete is no read. It takes a stored manifest and never raises."""
    skill = manifest.get("skill") if isinstance(manifest, Mapping) else None
    listed = skill.get("actions") if isinstance(skill, Mapping) else None
    declared = manifest.get("actions") if isinstance(manifest, Mapping) else None
    uses = {a["id"]: a.get("uses") for a in (declared if isinstance(declared, list) else [])
            if isinstance(a, Mapping) and isinstance(a.get("id"), str)}
    refs = [parse_uses(uses.get(item, item)) for item in (listed if isinstance(listed, list) else [])
            if isinstance(item, str)]
    return frozenset(str(r.object) for r in refs if r is not None and r.source == "object"
                     and r.op not in ("create", "update", "delete")) or None


@dataclass(frozen=True)
class OutsideReads:
    """What the actions of a manifest read outside their own app (BRAIN-8a, BRAIN-9a).

    ``core`` is true for a CRM record or a project task. ``exports`` holds the package id
    and the object of each read of another Studio app. ``connections`` is true for an
    action of a connected server (CONN-1), or of an "Add API" connection that the manifest
    names (CONN-3). A tool of a workflow has the same shape, and it is no read.
    ``package_host.viewer.reads_outside`` drops it while the flag of the read leaves the org
    out."""

    core: bool = False
    exports: frozenset[tuple[str, str]] = frozenset()
    connections: bool = False

    def __bool__(self) -> bool:
        return self.core or bool(self.exports) or self.connections

    def __or__(self, other: OutsideReads) -> OutsideReads:
        return OutsideReads(self.core or other.core, self.exports | other.exports,
                            self.connections or other.connections)


def outside_reads(manifest: object) -> OutsideReads:
    """The :class:`OutsideReads` of *manifest*. It never raises.

    A copy that a member saves in an app reaches the owner of the app, who may not open
    the source. So an app with a core read (``app_manifests.STUDIO_APPS``) saves no record
    for a member who is not its owner (owner answer of 2026-12-23, task 6541). An app with a
    read of an export saves one only when the owner of the other app allows it (BRAIN-9c,
    task 6542). ``package_host.viewer.core_app`` is the one caller that decides."""
    from acb_common.app_manifests import studio_read_op

    actions = manifest.get("actions") if isinstance(manifest, Mapping) else None
    refs = [r for a in (actions or ()) if isinstance(a, Mapping)
            and (r := parse_uses(a.get("uses"))) is not None]
    listed = manifest.get("connections") if isinstance(manifest, Mapping) else None
    named = {item[0] for raw in (listed if isinstance(listed, list) else ())
             if (item := connection_item(raw)) is not None}
    return OutsideReads(
        core=any(r.source == "manifest" and studio_read_op(r.app, r.op) is not None for r in refs),
        exports=frozenset((str(r.package), str(r.object)) for r in refs if r.source == "app_export"),
        connections=any(r.source == "mcp" or (r.api is not None and r.connection in named)
                        for r in refs))


def ever_exported(exports: Sequence[object], object_name: str) -> frozenset[str]:
    """BRAIN-9c. Each field key that one of *exports* gives of *object_name*. *exports* holds
    the ``exports`` list of each version of an app. Pure.

    The keys are the raw names, and not the answer of :func:`exported_fields`. A field that
    holds a level now is not in that answer, and an old tab can still hold its value."""
    return frozenset(
        key for entries in exports if isinstance(entries, list) for e in entries
        if isinstance(e, Mapping) and e.get("object") == object_name
        and isinstance(e.get("fields"), list) for key in e["fields"] if isinstance(key, str))


def copy_allowed(exports: object, object_name: str, needed: frozenset[str]) -> bool:
    """BRAIN-9c. True when *exports*, the ``exports`` list of one version, lets another app
    keep each field of *needed* of the object *object_name*. Pure, and it fails closed: no
    entry, two entries, another shape or a mark that is not the value true give False."""
    mine = [e for e in (exports if isinstance(exports, list) else ())
            if isinstance(e, Mapping) and e.get("object") == object_name]
    if len(mine) != 1 or mine[0].get("copy") is not True:
        return False
    fields = mine[0].get("fields")
    return isinstance(fields, list) and needed <= {f for f in fields if isinstance(f, str)}


#: BRAIN-9a. The field types that no export gives. A relation leaks an id or a title
#: of a record, and the lines of a record are a relation. A file needs its own read.
EXPORT_REFUSED_TYPES: frozenset[str] = frozenset({"relation", "file"})


def exported_fields(manifest: object, object_name: str,
                    levels: Mapping[str, Mapping[str, str]] | None = None,
                    ) -> frozenset[str] | None:
    """BRAIN-9a. The field keys that *manifest* lets other apps read of the object
    *object_name*, or None when it exports nothing of that object.

    Pure, and it fails closed: a key that the object does not declare, or whose
    type no export gives, leaves the answer. So does a field that is ``personal`` or
    ``restricted`` in *manifest*, computed fields included (SHARE-2a). ⚠️ The stored
    level can be higher, so a reader asks ``studio/app_exports.py`` and not this alone.

    *levels* is ``raw_levels`` of *manifest*, for a caller that asks
    for more than one object. None computes it here."""
    if not isinstance(manifest, Mapping):
        return None
    entries, objects = manifest.get("exports"), manifest.get("objects")
    entry = next((e for e in (entries if isinstance(entries, list) else ())
                  if isinstance(e, Mapping) and e.get("object") == object_name), None)
    declared = next((o for o in (objects if isinstance(objects, list) else ())
                     if isinstance(o, Mapping) and o.get("name") == object_name), None)
    if entry is None or declared is None:
        return None
    fields, asked = declared.get("fields"), entry.get("fields")
    if not isinstance(fields, list) or not isinstance(asked, list):
        return None
    open_keys = {f["key"] for f in fields if isinstance(f, Mapping) and isinstance(f.get("key"), str)
                 and f.get("type") not in EXPORT_REFUSED_TYPES and not f.get("lines")}
    own = (raw_levels(manifest) if levels is None else levels).get(object_name, {})
    return frozenset(k for k in asked if isinstance(k, str) and k in open_keys
                     and own.get(k) == NORMAL) or None


def action_class(uses: object, catalog: Mapping[str, str]) -> str | None:
    """The class letter of one ``uses`` value, or None when it has no class.

    THE one rule (STU-J2b-3c). An ``object:<o>.<op>`` value takes its class
    from :data:`OBJECT_OP_CLASSES`. Each other value takes the class of its
    row in *catalog*, a map of action id to class letter. A value outside the
    A2 grammar, a value that the catalog does not hold, and a class that is
    not of :data:`CLASSES` give None. Pure. The gateway (``_named_row``) and
    the approve card of the chat call it. ``_check_view_source`` keeps its own
    shape, and ``test_studio_manifest.py`` holds the two equal."""
    ref = parse_uses(uses)
    if ref is None:
        return None
    cls = OBJECT_OP_CLASSES.get(str(ref.op)) if ref.source == "object" else catalog.get(str(uses))
    return cls if cls in CLASSES else None


# --- the schema ------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ConnectionNeed(_Strict):
    """STU-I9a. One connection that the app needs, with the account it uses.

    ``as_`` (written ``as`` in the manifest) is ``org`` or ``member``. With
    none, :func:`connection_as` gives the default of the connector list.
    ``scopes`` are the scopes that the app asks for. They are a declaration
    only: no credential is read from them."""

    name: str
    as_: Literal["org", "member"] | None = Field(default=None, alias="as")
    scopes: list[str] | None = None
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=False)


class FieldDef(_Strict):
    key: str = Field(pattern=rf"^{_NAME}$")
    # The one list, `studio_fields.FIELD_TYPES`. A tuple in `Literal[...]` is
    # the same as its members written out, so the schema export is unchanged.
    type: Literal[FIELD_TYPES]  # type: ignore[valid-type]
    label: str | None = None
    required: bool = False
    many: bool = False
    options: list[str] | None = None
    to: str | None = None
    #: The field gets a row in the index side table of C1 (`studio_record_hot`).
    hot: bool = False
    #: C14. The bounds of a `rating`, the units of a `quantity` and the format of a
    #: `barcode`. `studio_fields._check_extras` holds the rules of each.
    min: int | None = None
    max: int | None = None
    units: list[str] | None = None
    #: C24a. The ranges of a `quantity` in its base unit, and the conversions to it.
    #: `studio_fields._check_ranges` holds the rules. The flag is computed on read.
    normal: dict[str, Any] | None = None
    critical: dict[str, Any] | None = None
    conversions: list[dict[str, Any]] | None = None
    format: str | None = None
    #: C13. A lines relation: the field of the object `to` that names this one.
    #: `studio_fields.lines_problem` holds the rule of the object it names.
    lines: str | None = None
    #: C15a. The parts of an `autonumber`: the text before the number, the pad
    #: width and `never` or `day`. `studio_fields._check_extras` holds the rules.
    prefix: str | None = None
    pad: int | None = None
    reset: str | None = None
    #: C23a. The code system of a `coded` field, as `ICD-10`.
    system: str | None = None
    #: D22b-1. The store fills the field on a create: a `person` with the author,
    #: a `datetime` with the database clock. `studio_fields._check_fill` holds the rule.
    fill: Literal["author", "created"] | None = None
    #: SHARE-2a. How sensitive the value is. None says nothing, so the stored level
    #: stays. `studio_sensitivity.level_problems` holds the rules.
    sensitivity: Literal[SENSITIVITIES] | None = None  # type: ignore[valid-type]


#: The cap of the tabs of a record page (STU-AF5b, §5.5). `lib/studio/manifest.ts` holds the same
#: number as `MAX_RECORD_TABS`, and `recordCaps.test.ts` checks it against the schema file.
MAX_RECORD_TABS = 6


class RecordDef(_Strict):
    #: The tab ids, in order. `_check_record` refuses a duplicate. Without `record`, rule 3 of
    #: §5.5 gives the default tabs.
    tabs: list[Literal["details", "lines", "related", "files"]] = Field(
        min_length=1, max_length=MAX_RECORD_TABS
    )


#: BRAIN-10a. The most fields of one object that the search by meaning reads.
MAX_SEARCH_FIELDS = 4
#: The field types that hold a text to embed.
SEARCH_FIELD_TYPES: frozenset[str] = frozenset({"text", "longText", "richText"})


class SearchDef(_Strict):
    """BRAIN-10a. The opt-in of one object to the search by meaning. The text of each field goes
    to the vendor of the embeddings. `_check_search` holds the rules."""

    fields: list[Annotated[str, Field(pattern=rf"^{_NAME}$")]] = Field(
        min_length=1, max_length=MAX_SEARCH_FIELDS)
    semantic: Literal[True]

    @field_validator("semantic", mode="before")
    @classmethod
    def _only_true(cls, value: object) -> object:
        """``Literal[True]`` takes 1 and 1.0, because they equal True."""
        if value is not True:
            raise PydanticCustomError("not_true", "Use true.")
        return value


class ObjectDef(_Strict):
    name: str = Field(pattern=rf"^{_NAME}$")
    #: The CHECK `studio_objects_label` of C1 holds the same cap.
    label: str | None = Field(default=None, max_length=MAX_LABEL_CHARS)
    fields: list[FieldDef] = Field(default_factory=list)
    #: The constraints and state machines of the object (C6). The one parser is
    #: `studio_rules.parse_rules`, and `_check_objects` calls it.
    rules: list[dict[str, Any]] = Field(default_factory=list)
    #: C8a. The grant of each role on this object. None means an open object. The
    #: one parser is `studio_access.parse_access`, and `_check_access` calls it.
    access: list[dict[str, Any]] | None = None
    #: The tabs of the record page of this object (STU-AF5b). None means the defaults.
    record: RecordDef | None = None
    #: OPM-1a. A record of the object never changes and never goes. The store
    #: and a database trigger refuse an update and a delete. A publish cannot
    #: turn it off again.
    append_only: bool = False
    #: OPM-1a. The one logic module that may create, change and delete records
    #: of the object. None means any path. The store checks it, and the
    #: database does not.
    writer: str | None = Field(default=None, pattern=rf"^{LOGIC_NAME}$")
    #: D22b-1. The object holds the comments of the object that it names.
    #: `_check_notes` holds the rules, with `studio_fields.notes_problem`.
    notes_of: str | None = Field(default=None, pattern=rf"^{_NAME}$")
    #: STU-CF-R3. The rows that the preview of the Studio IDE shows for this object. A row holds field
    #: keys only, and the preview gives each row the id of its place (`s1`, `s2`, ...). Only the
    #: preview reads them: publish and the live door never do. `_check_samples` holds the rules.
    samples: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_SAMPLE_ROWS)
    #: BRAIN-10a. The search by meaning reads these fields. None means that it reads none.
    search: SearchDef | None = None


class ActionDef(_Strict):
    id: str = Field(pattern=rf"^{OP_PATTERN}$")
    uses: str
    title: str | None = None
    set: dict[str, Any] | None = None


class ExportDef(_Strict):
    """BRAIN-9a. One object that other apps may read, and the fields that they get.
    No entry means that no other app reads the object. `_check_exports` holds the rules.
    BRAIN-9c: `copy` is true or absent. With it, another app may keep what it reads."""

    object: str = Field(pattern=rf"^{_NAME}$")
    fields: list[Annotated[str, Field(pattern=rf"^{_NAME}$")]] = Field(min_length=1)
    #: The key ``copy`` hides a method of the model, so it has an alias. A factory gives the
    #: default, so the schema names no null, and a null is a refusal.
    copy_: Literal[True] = Field(default_factory=lambda: None, alias="copy")  # type: ignore[assignment, return-value]
    model_config = ConfigDict(extra="forbid", strict=True, populate_by_name=False)

    @field_validator("copy_", mode="before")
    @classmethod
    def _only_true(cls, value: object) -> object:
        """``Literal[True]`` takes 1 and 1.0, because they equal True."""
        if value is not True:
            raise PydanticCustomError("not_true", "Use true, or leave the key out.")
        return value


class Source(_Strict):
    object: str | None = None
    action: str | None = None
    args: dict[str, Any] | None = None


class Card(_Strict):
    title: str | None = None
    meta: list[str] = Field(default_factory=list)


#: The icon names of the icon list as a type (the same 42 names as `NAV_ICONS`, which is the tuple that the tests read).
NavIconName = Literal[
    "Home", "LayoutDashboard", "LayoutGrid", "List", "ListChecks", "Table",
    "Kanban", "Calendar", "CalendarDays", "Clock", "Users", "User",
    "Briefcase", "Handshake", "Inbox", "Mail", "Phone", "MessageCircle",
    "FileText", "Files", "FolderOpen", "Tag", "Star", "Flag",
    "Bell", "Bookmark", "Wallet", "Receipt", "Package", "Truck",
    "MapPin", "Wrench", "Settings", "ClipboardList", "CheckSquare", "Target",
    "Trophy", "Lightbulb", "BookOpen", "Layers", "Activity", "Sparkles",
]  # fmt: skip


#: STU task 4848. The field types that a form of a logic action may declare as
#: its own inputs. Each one has a control in the Form block and a plain JSON
#: value. `manifest.ts` holds the same list as `FORM_INPUT_TYPES`.
FORM_INPUT_TYPES: tuple[str, ...] = (
    "text", "longText", "number", "money", "date", "datetime", "checkbox",
    "select", "relation", "url", "email", "phone",
)  # fmt: skip
#: STU task 4848. The caps of a form of a logic action. `manifest.ts` holds the
#: same numbers. The most lines is the write cap of one logic batch
#: (`gateway.studio.logic.MAX_WRITES_PER_BATCH`).
MAX_FORM_INPUTS = 16
MAX_LINE_FIELDS = 12
MAX_FORM_LINES = 50
MAX_WHEN_VALUES = 16
#: STU task 4848. The body key of the client idempotency key. No input and no
#: lines group may take it.
FORM_KEY = "key"


class FormWhen(_Strict):
    """STU task 4848. The input shows only when the select input ``field``
    holds one of ``values``. `_check_form_inputs` holds the rules."""

    field: str = Field(pattern=rf"^{_NAME}$")
    values: list[str] = Field(min_length=1, max_length=MAX_WHEN_VALUES)


class FormInputDef(_Strict):
    """STU task 4848. One input that a form of a logic action declares itself.
    `studio_fields.validate_field_spec` checks it as a field, so a select needs
    its options and a relation names its target object."""

    key: str = Field(pattern=rf"^{_NAME}$")
    type: Literal[FORM_INPUT_TYPES]  # type: ignore[valid-type]
    label: str | None = Field(default=None, max_length=MAX_LABEL_CHARS)
    required: bool = False
    options: list[str] | None = None
    to: str | None = None
    when: FormWhen | None = None


class LinesDef(_Strict):
    """STU task 4848. The lines group of a form of a logic action: a list of
    rows with their own inputs. The body sends it as ``<key>: [{...}]``, at
    most ``max`` rows."""

    key: str = Field(default="lines", pattern=rf"^{_NAME}$")
    label: str | None = Field(default=None, max_length=MAX_LABEL_CHARS)
    fields: list[FormInputDef] = Field(min_length=1, max_length=MAX_LINE_FIELDS)
    max: int = Field(ge=1, le=MAX_FORM_LINES)


#: STU task 4849. The caps of the row actions of a table view. `manifest.ts`
#: holds the same numbers.
MAX_ROW_ACTIONS = 3
MAX_ROW_ARGS = 8
#: STU task 4849. The most constant body values of one row action, and the
#: longest text constant. `manifest.ts` holds the same numbers.
MAX_ROW_FIXED = 4
MAX_FIXED_CHARS = 80
#: STU task 4849. Body names that no row action sends, in `args` or `fixed`.
#: The door takes the tenant and the member from the session, never the body,
#: and `key` is the client key of a logic form.
ROW_RESERVED_NAMES: frozenset[str] = frozenset({
    FORM_KEY, "org", "org_id", "organization_id", "tenant", "tenant_id",
    "member", "member_email", "user", "user_id", "actor", "email",
})
#: STU task 4849. The one shape of a row action arg: ``row.<field>``. The
#: button sends the value of that field of the row that the member sees.
ROW_BINDING_RE = re.compile(rf"row\.({_NAME})")
#: OPM-1e-4. The longest question text of a row action. `manifest.ts` holds
#: the same number.
MAX_CONFIRM_TEXT_CHARS = 160


class RowActionDef(_Strict):
    """STU task 4849. A button on each row of a table view. It runs the declared
    action ``action`` with each arg bound to a field of the row.
    `_check_row_actions` holds the rules."""

    action: str = Field(pattern=rf"^{OP_PATTERN}$")
    label: str = Field(min_length=1, max_length=MAX_LABEL_CHARS, pattern=r"\S")
    #: Arg name to ``row.<field>``. `_check_row_actions` checks each one.
    args: dict[str, str] = Field(default_factory=dict, max_length=MAX_ROW_ARGS)
    #: STU task 4849. Constant body values, such as ``kind: "reversal"``. The
    #: body is these values with the bound args over them.
    fixed: dict[str, Annotated[str, Field(max_length=MAX_FIXED_CHARS)] | bool | int | float] = Field(
        default_factory=dict, max_length=MAX_ROW_FIXED)
    #: The button asks before it runs. An action that writes must set it.
    confirm: bool = False
    #: OPM-1e-4. The field that names the row in the question, as
    #: ``row.<field>``. A relation names its record by its title, never its id.
    subject: str | None = None
    #: OPM-1e-4. The question text, in place of the default sentence. It says
    #: what the act changes, such as the whole posting of a row. Plain text.
    confirm_text: str | None = Field(default=None, min_length=1,
                                     max_length=MAX_CONFIRM_TEXT_CHARS, pattern=r"\S")


def _plain_text(v: str) -> str:
    """Text for a person: not blank, and no control character (the NUL, the tab, the escape)."""
    if not v.strip():
        raise ValueError("Write some text. A blank value is not allowed.")
    if any(ord(c) < 32 or 127 <= ord(c) < 160 for c in v):
        raise ValueError("Write plain text with no control character.")
    return v


#: STU-LY-5a. The caps of the steps of a form view. `manifest.ts` holds the same numbers.
MAX_FORM_STEPS = 10
MAX_STEP_TITLE = 60


class StepDef(_Strict):
    """STU-LY-5a. One step of a form view: a title and the fields that it asks for.
    `_check_form_steps` holds the rules."""

    title: Annotated[str, AfterValidator(_plain_text)] = Field(max_length=MAX_STEP_TITLE)
    fields: list[str] = Field(min_length=1)


class ViewDef(_Strict):
    id: str = Field(pattern=rf"^{_DASHED}$")
    block: Literal[
        "table", "form", "detail", "board", "chart", "stat", "calendar",
        "timeline", "mindMap", "processFlow", "checklist", "map", "markdown", "tree",
        "recordPdf", "code",
    ]  # fmt: skip
    title: str | None = None
    source: Source | None = None
    object: str | None = None
    fields: list[str] = Field(default_factory=list)
    submit: str | None = None
    group_by: str | None = None
    card: Card | None = None
    start: str | None = None
    end: str | None = None
    columns: list[str] = Field(default_factory=list)
    sort: str | None = None
    actions: list[str] = Field(default_factory=list)
    text: str | None = None
    #: STU-LOOK-2: an icon of the icon list before the title of a stat tile. `_check_view` allows it on a stat view only.
    icon: NavIconName | None = None
    #: STU-LOOK-2b: a target for a stat tile. The tile draws the share of it as a bar. A stat view only.
    target: float | None = Field(default=None, gt=0, le=1_000_000_000_000, strict=True)
    #: STU-LOOK-2c: a table view draws its rows as cards (the Gallery block of D19a). A table view only.
    emphasis: Literal["card"] | None = None
    #: STU-LOOK-2c: the file field of the view's object that gives the image at the top of a card.
    #: `_check_card` allows it with `emphasis: "card"` only.
    cover: str | None = None
    #: STU task 4848. The own inputs and the lines group of a form whose `submit`
    #: is a logic action. `_check_form_inputs` allows them on such a form only.
    inputs: list[FormInputDef] = Field(default_factory=list, max_length=MAX_FORM_INPUTS)
    lines: LinesDef | None = None
    #: STU task 4849. A button on each row of a table view. `actions` stays a
    #: list of action ids, so this key is new and optional.
    row_actions: list[RowActionDef] = Field(default_factory=list, max_length=MAX_ROW_ACTIONS)
    #: L1b D1. The custom screen of a `code` view: the file `screens/<Name>.tsx` of the
    #: files of the version (L1b-2 D9). `_check_view` needs it on a `code` view and refuses it on each other.
    screen: str | None = Field(default=None, pattern=rf"^{SCREEN_NAME}$")
    #: STU-LY-5a: the steps of a form of an object. Each field of the form sits in one step.
    #: None is a form with no steps. `_check_form_steps` allows them on such a form only.
    steps: list[StepDef] | None = Field(default=None, min_length=1, max_length=MAX_FORM_STEPS)


#: The caps of the page shape (STU-D11a). `pageModel.ts` holds the same numbers, and
#: `pageModel.test.ts` checks them against the `maxItems` of the schema file.
MAX_PAGES = 8
MAX_TABS_PER_PAGE = 8
MAX_CELLS_PER_PAGE = 12
MAX_COLS = 4
#: STU-AF7. `sections` group the cells of a page. The cells of all sections together
#: still obey `MAX_CELLS_PER_PAGE`, which `_check_pages` holds.
MAX_SECTIONS_PER_PAGE = 6
MAX_CELLS_PER_SECTION = 6
MAX_HEADER_TEXT = 160
MAX_SECTION_TITLE = 60
MAX_COUNT_LABEL = 40


class CellDef(_Strict):
    #: A view of `views`. The check that it exists is `_check_pages`.
    view: str = Field(pattern=rf"^{_DASHED}$")
    #: Columns the cell spans. `_check_pages` refuses a span wider than `cols`.
    span: int | None = Field(default=None, ge=1, le=MAX_COLS)


class SideDef(_Strict):
    view: str = Field(pattern=rf"^{_DASHED}$")


class TabDef(_Strict):
    id: str = Field(pattern=rf"^{_DASHED}$")
    title: str = Field(min_length=1, pattern=r"\S")
    cells: list[CellDef] = Field(max_length=MAX_CELLS_PER_PAGE)


#: The page presets (STU-LY-0, ``specs/studio_layouts.md`` section 6). The enum is closed: a later
#: preset joins it in the slice of its block. ``PRESET_REGIONS`` gives the regions of each:
#: region -> (block type, most views, required). ``manifest.ts`` holds the same table.
LAYOUTS: tuple[str, ...] = (
    "table_workspace", "list_detail", "board", "dashboard", "work_queue", "approval_queue",
    "app_home",
)  # fmt: skip
_LIST_DETAIL = {"list": ("table", 1, True), "detail": ("detail", 1, True)}
PRESET_REGIONS: dict[str, dict[str, tuple[str, int, bool]]] = {
    "table_workspace": {"main": ("table", 1, True)},
    "list_detail": _LIST_DETAIL,
    "board": {"main": ("board", 1, True)},
    "dashboard": {
        "kpis": ("stat", 6, True),
        "charts": ("chart", 4, False),
        "worklist": ("table", 1, False),
    },
    "work_queue": _LIST_DETAIL,
    "approval_queue": _LIST_DETAIL,
    # LOOK-1: the first screen of an app. No region is required, so an app can start with the
    # greeting alone. `recent` is the only region name that is new.
    "app_home": {
        "kpis": ("stat", 4, False),
        "worklist": ("table", 1, False),
        "recent": ("table", 1, False),
    },
}
REGION_NAMES: tuple[str, ...] = ("list", "main", "detail", "kpis", "charts", "worklist", "recent")
MAX_REGION_VIEWS = 6
#: STU-LY-2b. The most actions that the bulk bar of a table workspace offers.
#: `manifest.ts` holds the same number.
MAX_BULK_ACTIONS = 3


class HeaderCount(_Strict):
    #: An object of `objects`. The page counts its records through the door, so the
    #: app must declare `object:<name>.list` for the count to show. A2 does not refuse a
    #: count with no such action (STU-AF7b): publish and rollback run A2 on stored
    #: manifests, so a new refusal could fail one. `checkDraft` (`draftProblems.ts`)
    #: warns the author in the Problems panel of the IDE.
    object: str = Field(pattern=rf"^{_NAME}$")
    #: What the count names, such as "visits". The label of the object when it is missing.
    label: Annotated[str, AfterValidator(_plain_text)] | None = Field(
        default=None, max_length=MAX_COUNT_LABEL
    )


class HeaderDef(_Strict):
    #: One sentence, as text. The renderer never reads it as markup.
    text: Annotated[str, AfterValidator(_plain_text)] = Field(max_length=MAX_HEADER_TEXT)
    count: HeaderCount | None = None


class SectionDef(_Strict):
    #: The key of the folded state that a viewer keeps, so it stays the same on a rename.
    id: str = Field(pattern=rf"^{_DASHED}$")
    title: Annotated[str, AfterValidator(_plain_text)] = Field(max_length=MAX_SECTION_TITLE)
    cells: list[CellDef] = Field(min_length=1, max_length=MAX_CELLS_PER_SECTION)


class PageDef(_Strict):
    id: str = Field(pattern=rf"^{_DASHED}$")
    title: str | None = None
    #: STU-AF7. One sentence and a count, drawn by `PageHeader`. None draws no header.
    header: HeaderDef | None = None
    cols: int = Field(default=2, ge=1, le=MAX_COLS)
    tabs: list[TabDef] = Field(default_factory=list, max_length=MAX_TABS_PER_PAGE)
    cells: list[CellDef] = Field(default_factory=list, max_length=MAX_CELLS_PER_PAGE)
    #: STU-AF7. Groups of cells that fold. A page holds tabs, cells or sections, and one only.
    sections: list[SectionDef] = Field(default_factory=list, max_length=MAX_SECTIONS_PER_PAGE)
    side: SideDef | None = None
    #: A preset replaces the grid (owner, 2026-11-14). A page with a `layout` has `regions`
    #: and no tabs, cells or side. `_check_pages` holds the rest.
    layout: Literal[
        "table_workspace", "list_detail", "board", "dashboard", "work_queue", "approval_queue",
        "app_home",
    ] | None = None
    regions: dict[str, list[str]] = Field(default_factory=dict, max_length=len(REGION_NAMES))
    #: STU-LY-2b. The ids of the actions that the bulk bar of a table workspace runs once for each
    #: selected record. `_check_bulk` holds the rules. With none, the page draws no bar.
    bulk: list[str] = Field(default_factory=list, max_length=MAX_BULK_ACTIONS)

#: The caps of the rail (STU-AF2a, D219). `lib/studio/manifest.ts` holds the same numbers, and
#: `navCaps.test.ts` checks them against the `maxItems` of the schema file.
#: This `nav` is not the `nav` contribution point of `CONTRIBUTION_POINTS`. That point
#: (`contributes.nav`) adds a row to the shell sidebar. This `nav` lays out the rail of one app.
MAX_NAV_SECTIONS = 4
MAX_NAV_ROWS = 12
#: A rail shows at most this many counts (STU-AF3a). `navCaps.test.ts` holds the TS twin equal.
MAX_NAV_COUNTS = 8

#: The icons of a rail row (STU-AF2a). Each name is a Lucide name that `lib/icons.tsx` draws.
#: The names come from the icons of the built-in app rails (`lib/nav.ts`, the CRM rail, the
#: Knowledge rail and the Projects tree) and from the common names of a business app.
#: `NAV_ICONS` in `lib/studio/manifest.ts` is the twin. `test_studio_manifest_ts_parity.py`
#: holds the two equal.
NAV_ICONS: tuple[str, ...] = (
    "Home", "LayoutDashboard", "LayoutGrid", "List", "ListChecks", "Table",
    "Kanban", "Calendar", "CalendarDays", "Clock", "Users", "User",
    "Briefcase", "Handshake", "Inbox", "Mail", "Phone", "MessageCircle",
    "FileText", "Files", "FolderOpen", "Tag", "Star", "Flag",
    "Bell", "Bookmark", "Wallet", "Receipt", "Package", "Truck",
    "MapPin", "Wrench", "Settings", "ClipboardList", "CheckSquare", "Target",
    "Trophy", "Lightbulb", "BookOpen", "Layers", "Activity", "Sparkles",
)  # fmt: skip


class NavRow(_Strict):
    #: A page of `pages`. The check that it exists is `_check_nav`.
    page: str = Field(pattern=rf"^{_DASHED}$")
    icon: NavIconName | None = None
    label: str | None = Field(default=None, min_length=1, pattern=r"\S")
    #: `true` asks the client to show a count of the rows of the page. `_check_nav` needs a
    #: table or board view on the page. The filter and the sort stay on that view, never here.
    count: bool | None = None


class NavSection(_Strict):
    title: str = Field(min_length=1, pattern=r"\S")
    rows: list[NavRow] = Field(max_length=MAX_NAV_ROWS)


class Trigger(_Strict):
    record: str | None = None
    when: dict[str, Any] | None = None
    schedule: str | None = None


class WorkflowDef(_Strict):
    id: str = Field(pattern=rf"^{_DASHED}$")
    trigger: Trigger | None = None
    graph: str | None = None


class SkillExample(_Strict):
    prompt: str
    action: str | None = None
    args: dict[str, Any] | None = None


class Skill(_Strict):
    description: str
    instructions: str = ""
    actions: list[str] = Field(default_factory=list)
    cards: list[str] = Field(default_factory=list)
    knowledge: list[str] = Field(default_factory=list)
    examples: list[SkillExample] = Field(default_factory=list)


class ShellJob(_Strict):
    verb: str
    view: str


class ShellNeed(_Strict):
    object: str
    where: dict[str, Any] | None = None


class Shell(_Strict):
    jobs: list[ShellJob] = Field(default_factory=list)
    needs: list[ShellNeed] = Field(default_factory=list)
    search: list[str] = Field(default_factory=list)


MAX_RUNTIME_PACKAGES = 20
_PKG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_PKG_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+!_-]{0,31}$")


class RuntimeDef(_Strict):
    """Where member code runs (STU-B7a, ai_studio.md 19.3). Four kinds. It has no
    `hosts` key on purpose, so `_Strict` refuses one."""

    kind: Literal["none", "browser", "sandbox", "packages"] = "none"
    #: Package name to exact version. Only kind `packages` reads it.
    packages: dict[str, str] = Field(default_factory=dict, max_length=MAX_RUNTIME_PACKAGES)

    @field_validator("packages")
    @classmethod
    def _packages_are_pinned(cls, v: dict[str, str]) -> dict[str, str]:
        for name, version in v.items():
            if not _PKG_NAME_RE.fullmatch(name) or not _PKG_VERSION_RE.fullmatch(version):
                raise ValueError("a package is a name and an exact version")
        return v


def runtime_kind(manifest: Any) -> str:
    """The runtime kind of a manifest (model or dict). No key means `none`."""
    rt = manifest.get("runtime") if isinstance(manifest, dict) else getattr(manifest, "runtime", None)
    kind = rt.get("kind") if isinstance(rt, dict) else getattr(rt, "kind", None)
    return kind if isinstance(kind, str) and kind else "none"


class AssetRef(_Strict):
    """One graphic of an app (WS-STU STU-ART, task 6523). The bytes live in `studio_app_assets`."""

    #: The 64 hex digits of the SHA-256 of the stored picture. Never a URL and never data.
    stamp: str = Field(pattern=r"^[0-9a-f]{64}$")
    kind: Literal["icon", "illustration", "banner", "cover"]


class Manifest(_Strict):
    studio: Literal[1]

    @field_validator("studio", mode="before")
    @classmethod
    def _studio_is_the_integer_one(cls, v: Any) -> Any:
        # `Literal[1]` also accepts `True` and `1.0`, even in strict mode.
        if type(v) is not int:
            raise ValueError("`studio` must be the whole number 1")
        return v

    kind: Literal["studio", "system"] = "studio"
    id: str = Field(pattern=rf"^{_DASHED}$")
    # Required for `studio`. A `system` file (a P0 shell manifest) holds neither.
    name: str | None = None
    purpose: str | None = None
    team: str | None = None
    #: STU-LOGO (task 5588). The stamp of the app logo: the first 12 hex digits of the SHA-256
    #: of the 256 px PNG. The bytes live in `studio_package_logos`, never in the manifest, so
    #: the stamp is no URL and no data. The route that writes the logo writes the stamp, and a
    #: manifest with no `logo` shows the glyph that the UI draws today.
    logo: str | None = Field(default=None, pattern=r"^[0-9a-f]{12}$")
    #: STU-ART (task 6523). The graphics of the app, by name. An absent key keeps the stored map,
    #: and `{}` means no graphics. `manifest_hash` leaves the key out, as it leaves `logo` out.
    assets: dict[Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")], AssetRef] | None = Field(
        default=None, max_length=40)
    #: STU-I1a. The registry connections that the app needs. `_check_connections`
    #: holds the grammar, and an unmet name makes the install `needs_setup`.
    #: STU-I9a: an item is a name, or ``{name, as, scopes}``. A plain name is
    #: as before, and :func:`connection_as` gives its default account.
    connections: list[str | ConnectionNeed] = Field(default_factory=list)
    #: C8a. The roles of the app. An install maps each one to members (C8b).
    #: `studio_access.parse_roles` is the one check.
    roles: list[str] = Field(default_factory=list)
    objects: list[ObjectDef] = Field(default_factory=list)
    actions: list[ActionDef] = Field(default_factory=list)
    #: BRAIN-9a. What other apps may read, with the access of the member who runs them.
    exports: list[ExportDef] = Field(default_factory=list)
    views: list[ViewDef] = Field(default_factory=list)
    #: How the views sit on a page (STU-D11a). A view stays one block.
    pages: list[PageDef] = Field(default_factory=list, max_length=MAX_PAGES)
    #: The rail of the app (STU-AF2a). Each row names a page of `pages`.
    nav: list[NavSection] = Field(default_factory=list, max_length=MAX_NAV_SECTIONS)
    workflows: list[WorkflowDef] = Field(default_factory=list)
    skill: Skill | None = None
    # The old `shell` block stays as it is. Its job shape (`verb`, `view`) differs from the
    # P0 job shape in `contributes.jobs`, so the two are not merged.
    shell: Shell | None = None
    # PKG-5a: package_host.md sections 3.1, 4, 5.4 and 8. Loose by design.
    # PKG-14 to PKG-16 give `slots`, `needs` and `overrides` their meaning.
    # PKG-14a-2: `_check_host_fields` checks `contributes.fields`. The schema stays loose.
    contributes: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)
    extends: str | None = Field(default=None, pattern=rf"^{_DASHED}$")
    slots: list[dict[str, Any]] = Field(default_factory=list)
    needs: list[dict[str, Any]] = Field(default_factory=list)
    overrides: list[dict[str, Any]] = Field(default_factory=list)
    #: STU-B7a. Where member code runs. No key means kind `none`. B4 and B5 move it onto `logic[]`.
    runtime: RuntimeDef | None = None

    @field_validator("contributes")
    @classmethod
    def _points_are_known(
        cls, v: dict[str, list[dict[str, Any]]], info: ValidationInfo
    ) -> dict[str, list[dict[str, Any]]]:
        allowed = ALLOWED_POINTS
        if info.data.get("kind") != "system":
            allowed = ALLOWED_POINTS - SYSTEM_ONLY_POINTS
        unknown = sorted(set(v) - allowed)
        if unknown:
            raise PydanticCustomError("unknown_point", "Unknown point.", {"point": unknown[0]})
        return v

    @model_validator(mode="after")
    def _studio_needs_a_name(self) -> Manifest:
        missing = [f for f in ("name", "purpose") if getattr(self, f) is None]
        if self.kind == "studio" and missing:
            raise PydanticCustomError(
                _STUDIO_NEEDS, "A studio manifest needs its name and purpose.", {"fields": missing}
            )
        return self


# --- the validator ---------------------------------------------------------


_GOT = " Got `"


def _short(value: Any, limit: int = 40) -> str:
    """The echo of a bad value: one line, at most ``limit`` characters."""
    text = value if isinstance(value, str) else repr(value)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _got(value: Any) -> str:
    return f"{_GOT}{_short(value)}`."


def _cap(text: str, limit: int = 25) -> str:
    """Cut the head to ``limit`` words. The ` Got `...`` tail stays last and whole."""
    head, sep, tail = text.partition(_GOT)
    words = head.split()
    if len(words) > limit:
        head = " ".join(words[: limit - 1]) + " ..."
    return head + sep + tail


def _path(loc: list[Any]) -> str:
    out = "$"
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out


def _err(path: str, message: str, limit: int = 25) -> ManifestError:
    return ManifestError(path=path, message=_cap(message, limit))


def _reserved(name: str, slice_id: str, what: str = "") -> str:
    return f"{what}`{_short(name)}` is reserved for slice {slice_id} and v1 does not accept it."


def _limit_error(doc: Any) -> ManifestError | None:
    """The first cap that ``doc`` breaks, or ``None``. Iterative, so depth cannot overflow."""
    total = 0
    stack: list[tuple[Any, list[Any], int]] = [(doc, [], 0)]
    while stack:
        node, loc, depth = stack.pop()
        if depth > MAX_DEPTH:
            return _err(_path(loc), f"The nesting is deeper than {MAX_DEPTH} levels. Flatten it.")
        if isinstance(node, dict):
            total += 2 + sum(len(str(k)) + 4 for k in node)
            stack.extend((v, [*loc, k], depth + 1) for k, v in node.items())
        elif isinstance(node, list):
            if len(node) > MAX_LIST_ITEMS:
                return _err(
                    _path(loc), f"This list has more than {MAX_LIST_ITEMS} items. Split it."
                )
            total += 2 + len(node)
            stack.extend((v, [*loc, i], depth + 1) for i, v in enumerate(node))
        elif isinstance(node, str):
            if len(node) > MAX_STRING_CHARS:
                return _err(
                    _path(loc),
                    f"This text is longer than {MAX_STRING_CHARS} characters. Shorten it.",
                )
            total += len(node) + 2
        elif node is None or isinstance(node, (bool, int, float)):
            total += 8
        else:
            return _err(_path(loc), "This value is not JSON. Use text, numbers, lists and objects.")
        if total > MAX_DOC_BYTES:
            return _err(
                "$", f"The manifest is larger than {MAX_DOC_BYTES // 1048576} MiB. Shorten it."
            )
    return None


def _scan(
    node: Any,
    loc: list[Any],
    out: list[ManifestError],
    key: str = "",
    secret: bool = False,
    depth: int = 0,
) -> None:
    """Walk the raw document for the reserved, style and credential refusals.

    ``_limit_error`` runs first, so the depth is bounded. The guard stays as a backstop.
    ``secret`` is true under a key whose name says it holds a secret.
    """
    if depth > MAX_DEPTH:
        return
    if isinstance(node, dict):
        for k, v in node.items():
            here = [*loc, k]
            lk = str(k).lower()
            in_object = k == "rules" and len(loc) == 2 and loc[0] == "objects"
            # STU-CF-R3: a key of a sample row is a field key of its object, such as `colour`. `_check_samples`
            # holds it to the declared fields, so this scan skips the key and the style names of its value.
            in_sample = len(loc) == 4 and loc[0] == "objects" and loc[2] == "samples"
            if (isinstance(k, str) and k in RESERVED_KEYS and key not in _DATA_KEYS
                    and not in_object):
                out.append(_err(_path(here), _reserved(k, RESERVED_KEYS[k], "Key ")))
                continue
            if lk in _COLOR_KEYS and not in_sample:
                out.append(
                    _err(
                        _path(here),
                        f"Key `{_short(k)}` is a style choice. A manifest names none."
                        " The renderer owns the look.",
                    )
                )
                continue
            sub_key = "" if in_sample else key if key in _DATA_KEYS else lk
            _scan(v, here, out, sub_key, secret or is_secret_key(k), depth + 1)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _scan(v, [*loc, i], out, key, secret, depth + 1)
    elif isinstance(node, str):
        p = _path(loc)
        if _HEX_RE.fullmatch(node.strip()) or _COLOR_FN_RE.search(node):
            out.append(_err(p, "A colour literal is not allowed. The renderer owns every colour."))
        elif key in _STYLE_KEYS and node.strip().lower() in _NAMED_COLORS:
            out.append(
                _err(
                    p,
                    f"A colour name is not allowed. The renderer owns every colour.{_got(node)}",
                )
            )
        if _PX_RE.search(node):
            out.append(_err(p, "A pixel size is not allowed. The renderer owns every size."))
        if (secret and node.strip()) or any(rx.search(node) for _, rx in SECRET_SHAPES):
            out.append(
                _err(p, "This value looks like a credential. Remove it and use a connection.")
            )


def _connection_union_error(loc: list[Any], typ: str, out: list[ManifestError]) -> bool:
    """STU-I9a. True when the error is the noise of the ``connections`` union:
    the text branch (dropped), or a whole item of the wrong type (one sentence)."""
    if loc[:1] != ["connections"]:
        return False
    if len(loc) == 3 and loc[2] == "str":
        return True
    if len(loc) == 2 and typ == "model_type":
        out.append(_err(_path(loc), "A connection is a name, or an object with `name`, "
                                    "`as` and `scopes`."))
        return True
    return False


_FIXED_TYPE_MESSAGE = (f"A constant is text of at most {MAX_FIXED_CHARS} characters, "
                       "a number, true or false.")


def _fixed_union_error(loc: list[Any], out: list[ManifestError]) -> bool:
    """STU task 4849. A value of ``row_actions[].fixed`` is a union. Pydantic
    gives one error for each branch, with the branch tag in the path. This gives
    one error for the value, at ``fixed.<name>``."""
    if len(loc) < 6 or loc[0] != "views" or loc[2] != "row_actions" or loc[4] != "fixed":
        return False
    path = _path(loc[:6])
    # The branches of one value come one after the other, so the last error tells.
    if not out or out[-1].path != path:
        out.append(_err(path, _FIXED_TYPE_MESSAGE))
    return True


def _type_message(loc: list[Any], val: Any) -> tuple[str, int]:
    """The refusal of an unknown ``type``, and its word cap. STU task 4848: an own
    input of a logic form (``views[].inputs`` or ``views[].lines``) takes the
    shorter list :data:`FORM_INPUT_TYPES`."""
    if loc[:1] == ["views"] and ("inputs" in loc or "lines" in loc):
        return (
            "A form input takes one of these types: "
            f"{', '.join(FORM_INPUT_TYPES[:-1])} or {FORM_INPUT_TYPES[-1]}.{_got(val)}",
            25 + len(FORM_INPUT_TYPES),
        )
    if val == "formula":
        return _FORMULA_TYPE_MESSAGE, 25
    if val == "rollup":
        return _ROLLUP_TYPE_MESSAGE, 25
    if isinstance(val, str) and val in RESERVED_FIELD_TYPES:
        return _reserved(val, RESERVED_FIELD_TYPES[val], "Field type "), 25
    return (
        "Field type is unknown. "
        f"Use {', '.join(FIELD_TYPES[:-1])} or {FIELD_TYPES[-1]}.{_got(val)}",
        25 + len(FIELD_TYPES),
    )


#: STU-ISO-1. The most shape errors that one check gives. A list of 32,000 empty fields
#: gives two errors for each field, and no person reads so many.
MAX_SHAPE_ERRORS = 2_000


def _structure_errors(exc: ValidationError, skip: set[str]) -> list[ManifestError]:
    """The refusals of the shape. The filters below drop the noise of a union, so the cap
    counts what is left. A cut before them could leave no refusal of a bad manifest."""
    out: list[ManifestError] = []
    for e in exc.errors():
        if len(out) >= MAX_SHAPE_ERRORS:
            break
        # STU-I9a: an item of `connections` is a union. The tag of a branch is
        # not part of the path, and the text branch adds no second error.
        loc = [x for x in e["loc"] if x != "ConnectionNeed"]
        if _connection_union_error(loc, e["type"], out) or _fixed_union_error(loc, out):
            continue
        path = _path(loc)
        last = loc[-1] if loc else ""
        typ = e["type"]
        val = e.get("input")
        limit = 25
        if typ == _STUDIO_NEEDS:
            out.extend(_err(f"$.{f}", f"`{f}` is required here.") for f in e["ctx"]["fields"])
            continue
        if path in skip:
            continue
        if typ == "unknown_point":
            point = _short(e["ctx"]["point"])
            out.append(
                _err(
                    path,
                    f"`{point}` is not a contribution point. Use a point of package_host.md section 4.",
                )
            )
            continue
        if typ == "extra_forbidden":
            msg = f"`{_short(last)}` is not a v1 manifest key. Remove it."
        elif last == "block" and typ == "literal_error":
            if isinstance(val, str) and val in RESERVED_BLOCKS:
                msg = _reserved(val, RESERVED_BLOCKS[val], "Block ")
            else:
                msg = f"Block is unknown. Use {', '.join(BLOCKS[:-1])} or {BLOCKS[-1]}.{_got(val)}"
                limit = 25 + len(BLOCKS)
        elif last == "icon" and typ == "literal_error":
            msg = f"Icon is not in the icon list. Use a name of `NAV_ICONS`.{_got(val)}"
        elif last == "type" and typ == "literal_error":
            msg, limit = _type_message(loc, val)
        elif typ == "too_long" and "max_length" in (e.get("ctx") or {}):
            msg = f"This list holds at most {e['ctx']['max_length']} items. Remove the extra ones."
        elif typ == "missing":
            msg = f"`{_short(last)}` is required here."
        elif typ == "not_true":
            leave = "search by meaning, remove `search`" if last == "semantic" else "copy, leave the key out"
            msg = f"`{_short(last)}` takes the value true only. For no {leave}."
        else:
            msg = f"Value is not valid here. {e['msg']}."
        out.append(_err(path, msg, limit))
    return out


def _dupes(items: list[str], base: str, what: str, out: list[ManifestError]) -> None:
    seen: set[str] = set()
    for i, ident in enumerate(items):
        if ident in seen:
            out.append(
                _err(
                    f"{base}[{i}]",
                    f"The {what} `{_short(ident)}` is used twice. Each must be unique.",
                )
            )
        seen.add(ident)


def _check_own_exports(m: Manifest, package_id: str | None, out: list[ManifestError]) -> None:
    """BRAIN-9a. An ``app:`` action reads ANOTHER app. *package_id* is the UUID of the
    package of *m*, which the manifest does not hold, so the store gives it."""
    own = str(package_id or "").lower()
    for i, a in enumerate(m.actions):
        ref = parse_uses(a.uses)
        if own and ref is not None and ref.source == "app_export" and ref.package == own:
            out.append(_err(f"$.actions[{i}].uses", "An app reads its own records with "
                            "object:<name>.<op>, not through an export." + _got(a.uses)))


def _export_problem(f: FieldDef) -> str | None:
    """BRAIN-9a. Why no export gives a field of the type of *f*, or None. The refusal
    of a sensitive field is ``studio_sensitivity.export_problems``, because the level
    needs the rules of the package (:func:`_check_levels`)."""
    if f.type in EXPORT_REFUSED_TYPES or f.lines is not None:
        return (f"An export cannot give the field `{_short(f.key)}`, because it is a relation, "
                "lines or a file.")
    return None


def _check_exports(m: Manifest, out: list[ManifestError]) -> None:
    """BRAIN-9a. Each entry of ``exports`` names a declared object once, and declared
    fields of it once each (:func:`_export_problem` says which fields no export gives).
    An object comes once, so a manifest holds at most as many entries as objects."""
    objects = {o.name: o for o in m.objects}
    _dupes([e.object for e in m.exports], "$.exports", "exported object", out)
    for i, e in enumerate(m.exports):
        path = f"$.exports[{i}]"
        o = objects.get(e.object)
        if o is None:
            _undeclared(f"{path}.object", "Object", e.object, "this manifest", out)
            continue
        _dupes(e.fields, f"{path}.fields", "exported field", out)
        fields = {f.key: f for f in o.fields}
        for fi, key in enumerate(e.fields):
            f = fields.get(key)
            problem = (f"Field `{_short(key)}` is not a field of object `{_short(e.object)}`."
                       if f is None else _export_problem(f))
            if problem is not None:
                out.append(_err(f"{path}.fields[{fi}]", problem))


def _check_search(m: Manifest, out: list[ManifestError]) -> None:
    """BRAIN-10a. An object with ``search`` is in ``shell.search`` too, and each field is a
    declared text field of one value, once. The levels are in :func:`_check_levels`. The store
    checks the stored levels and the flag of the org."""
    listed = m.shell.search if m.shell is not None else []
    for oi, o in enumerate(m.objects):
        if o.search is None:
            continue
        path = f"$.objects[{oi}].search"
        if o.name not in listed:
            out.append(_err(path, f"Object `{_short(o.name)}` is not in `shell.search`. Add it there, "
                            "or remove `search`."))
        _dupes(o.search.fields, f"{path}.fields", "search field", out)
        fields = {f.key: f for f in o.fields}
        for fi, key in enumerate(o.search.fields):
            f = fields.get(key)
            if f is None:
                out.append(_err(f"{path}.fields[{fi}]",
                                f"Field `{_short(key)}` is not a field of object `{_short(o.name)}`."))
            elif f.type not in SEARCH_FIELD_TYPES or f.many:
                out.append(_err(f"{path}.fields[{fi}]", f"Field `{_short(key)}` is not one text. Name a "
                                "text, longText or richText field without `many`."))


def _undeclared(path: str, kind: str, name: str, where: str, out: list[ManifestError]) -> None:
    out.append(_err(path, f"{kind} `{_short(name)}` is not declared in {where}."))


def _check_uses(
    a: ActionDef, path: str, objects: dict[str, set[str]], catalog: Mapping[str, str] | None
) -> ManifestError | None:
    m = _USES_RE.fullmatch(a.uses)
    if not m:
        return _err(
            path,
            "Not an action id. Use object:<name>.<op>, <app>.<op>, "
            "integration:<action>, workflow:<uuid>, logic:<name>, "
            f"mcp:<server>.<tool> or app:<uuid>.<object>.<op>.{_got(a.uses)}",
        )
    if m.group("obj"):
        if m.group("obj") not in objects:
            return _err(
                path, f"Object `{_short(m.group('obj'))}` is not declared in this manifest."
            )
        return None
    if catalog is None:
        return None
    cls = catalog.get(a.uses)
    if cls is None:
        return _err(
            path,
            "That action is not in the catalog. Pick one that the catalog serves." + _got(a.uses),
        )
    if cls == CONNECTION_REFUSED:
        return _err(path, CONNECTION_NOT_ALLOWED)
    if cls not in CLASSES:
        return _err(path, f"That action has the unknown class `{_short(cls)}`.{_got(a.uses)}")
    if cls == "X":
        return _err(
            path,
            "That action is class X. It is on no door and a package cannot use it." + _got(a.uses),
        )
    return None


def _check_record_pdf(
    p: str,
    v: ViewDef,
    src_obj: str | None,
    specs: Mapping[str, Mapping[str, FieldDef]],
    uses: Collection[str],
    out: list[ManifestError],
) -> None:
    """A `recordPdf` view (STU-D13d) names its object, one `file` field with no `many`, and the
    object has a declared `object:<object>.render` action. ``viewBlocks.mapView`` and
    ``draftProblems.ts`` give the same problems in the browser. An object or a field that the
    manifest does not declare gets the refusal of `_check_view`, so this check skips it. A view of
    another block passes with no check."""
    if v.block != "recordPdf" or (v.object and src_obj and v.object != src_obj):
        return
    obj = v.object or src_obj
    if obj is None:
        out.append(_err(f"{p}.object", "A recordPdf view names the object of its record. Add `object`."))
        return
    if obj not in specs:
        return
    if not v.fields:
        out.append(_err(f"{p}.fields", "A recordPdf view names one file field in `fields`."))
    elif len(v.fields) > 1:
        out.append(_err(f"{p}.fields", "A recordPdf view names exactly one field. Keep the file field only."))
    else:
        spec = specs[obj].get(v.fields[0])
        if spec is not None and spec.type != "file":
            out.append(_err(f"{p}.fields[0]", f"Field `{_short(spec.key)}` is not a file field. Name a file field."))
        elif spec is not None and spec.many:
            out.append(_err(f"{p}.fields[0]",
                            f"Field `{_short(spec.key)}` holds many files. Name a file field with no `many`."))
    if f"object:{obj}.render" not in uses:
        out.append(_err(p, f"Declare an action that uses `object:{_short(obj)}.render`, so the view can make the PDF."))


def _check_code_view(p: str, v: ViewDef, out: list[ManifestError]) -> None:
    """L1b D1. A `code` view names its `screen`, and reads no `source`, `object` or
    `fields`: the screen reads through the door itself. Each other block takes no `screen`."""
    if v.block != "code":
        if v.screen is not None:
            out.append(_err(f"{p}.screen", "A screen sits on a code view. Remove it, or use a code view."))
        return
    if v.screen is None:
        out.append(_err(f"{p}.screen", "A code view names its screen, the file screens/<Name>.tsx of the files."))
    for key, bad in (("source", v.source is not None), ("object", v.object is not None),
                     ("fields", bool(v.fields))):
        if bad:
            out.append(_err(f"{p}.{key}", f"A code view takes no `{key}`. The screen reads through the door itself."))


#: BRAIN-8b-2: the keys of a view that a table of a core list never holds. Each of them needs an
#: object of the app, or it would act on the loaded page only.
_NO_CORE_KEYS = ("object", "fields", "row_actions", "actions", "submit", "emphasis", "cover",
                 "card", "sort", "group_by", "start", "end")


def core_view_problems(vi: int, v: ViewDef, uses: str | None) -> list[ManifestError]:
    """BRAIN-8b-2. The refusals of the view *v* whose source action has *uses*, when that is a
    core read. A core list draws as a read-only table with its own ``columns``. Another view of a
    core read shows nothing, so it is refused. The view names a declared action and never the list
    itself, so the no-save rule (:func:`outside_reads`) counts it."""
    app, _, op = uses.partition(".") if isinstance(uses, str) else ("", "", "")
    if studio_read_op(app, op) is None:
        return []
    p, out = f"$.views[{vi}]", []
    known = [key for key, _, _ in STUDIO_LIST_COLUMNS.get(str(uses), ())]
    if v.block != "table" or not known:
        return [_err(f"{p}.source.action", "Only a table view shows CRM records or project tasks. "
                     "Use a list read such as crm.list_deals." + _got(uses))]
    for key in _NO_CORE_KEYS:
        if getattr(v, key):
            out.append(_err(f"{p}.{key}", f"A table of `{uses}` takes no `{key}`. It is read only."
                            " Remove the key."))
    for key in ("object", "args"):
        if v.source and getattr(v.source, key):
            out.append(_err(f"{p}.source.{key}", f"A table of `{uses}` takes no `source.{key}`. Remove it."))
    if not v.columns:
        out.append(_err(f"{p}.columns", f"Name the columns of this table: {', '.join(known)}."))
    _dupes(v.columns, f"{p}.columns", "column", out)
    for i, key in enumerate(v.columns):
        if key not in known:
            out.append(_err(f"{p}.columns[{i}]", f"`{_short(key)}` is no column of `{uses}`. "
                            f"Use: {', '.join(known)}."))
    return out


def _core_tables(m: Manifest) -> dict[str, str]:
    """BRAIN-8b-2. The id of each view whose source action uses a core list, and that list. The
    first action of an id wins, as at the door."""
    uses: dict[str, str] = {}
    for a in m.actions:
        uses.setdefault(a.id, a.uses)
    return {v.id: read for v in m.views if v.source and v.source.action
            and (read := uses.get(v.source.action, "")) in STUDIO_LIST_COLUMNS}


def _check_core_queues(m: Manifest, out: list[ManifestError]) -> None:
    """BRAIN-8b-2. A core table opens no record, so the `detail` beside it stays empty."""
    core = _core_tables(m)
    for pi, pg in enumerate(m.pages):
        for i, vid in enumerate(pg.regions.get("list", [])):
            if vid in core:
                out.append(_err(f"$.pages[{pi}].regions.list[{i}]",
                                f"A table of {core[vid]} opens no record. Use the layout `table_workspace`."))


def core_read_problems(doc: Mapping[str, Any]) -> list[ManifestError]:
    """BRAIN-8b-2. Each refusal in the stored manifest *doc* that this slice added: those of
    :func:`core_view_problems`, a rail count of a core table, and a core table in a queue. An
    undo takes them, because the check took such a version before."""
    try:
        m = Manifest.model_validate(doc)
    except ValidationError:
        return []
    uses: dict[str, str] = {}
    for a in m.actions:
        uses.setdefault(a.id, a.uses)
    out = [e for i, v in enumerate(m.views) if v.source and v.source.action
           for e in core_view_problems(i, v, uses.get(v.source.action))]
    _check_core_queues(m, out)
    now: list[ManifestError] = []
    before: list[ManifestError] = []
    _check_nav(m, now)
    _check_nav(m, before, core=())
    return out + [e for e in now if e not in before]


def _check_card(
    p: str,
    v: ViewDef,
    src_obj: str | None,
    specs: Mapping[str, Mapping[str, FieldDef]],
    out: list[ManifestError],
) -> None:
    """STU-LOOK-2c. `emphasis: "card"` sits on a table view. `cover` sits with it, and names a
    file field of the view's object. An object that the manifest does not declare, and two
    objects that differ, get the refusal of `_check_view`, so this check skips them.
    ``draftProblems.ts`` is the twin."""
    if v.emphasis is not None and v.block != "table":
        out.append(_err(f"{p}.emphasis", "A card list is a table view. Remove `emphasis`, or use a table view."))
    if v.cover is None:
        return
    if v.emphasis != "card":
        out.append(_err(f"{p}.cover", 'A cover sits on a card list. Add `emphasis: "card"`, or remove `cover`.'))
        return
    if v.object and src_obj and v.object != src_obj:
        return
    obj = v.object or src_obj
    if obj is None:
        out.append(_err(f"{p}.object", "A cover names a field of the view's object. Add `object`."))
        return
    if obj not in specs:
        return
    spec = specs[obj].get(v.cover)
    if spec is None:
        out.append(_err(f"{p}.cover", f"Field `{_short(v.cover)}` is not a field of object `{_short(obj)}`."))
    elif spec.type != "file":
        out.append(_err(f"{p}.cover", f"Field `{_short(spec.key)}` is not a file field. Name a file field for the cover."))


def _check_view(
    vi: int,
    v: ViewDef,
    objects: dict[str, set[str]],
    action_ids: set[str],
    out: list[ManifestError],
    *,
    specs: Mapping[str, Mapping[str, FieldDef]],
    uses: Collection[str],
) -> None:
    """The refusals of one view. *specs* holds the field of each key of each object, and *uses*
    holds the `uses` of each declared action. Only the `recordPdf` check reads them (STU-D13d)."""
    p = f"$.views[{vi}]"
    _check_code_view(p, v, out)
    if v.icon is not None and v.block != "stat":
        out.append(_err(f"{p}.icon", "An icon sits on a stat view. Remove it, or use a stat view."))
    if v.target is not None and v.block != "stat":
        out.append(_err(f"{p}.target", "A target sits on a stat view. Remove it, or use a stat view."))
    src_obj = v.source.object if v.source else None
    obj = v.object or src_obj
    if v.source and v.source.action and v.source.action not in action_ids:
        _undeclared(f"{p}.source.action", "Action", v.source.action, "`actions`", out)
    if v.object and src_obj and v.object != src_obj:
        out.append(
            _err(
                f"{p}.source.object",
                "A view names one object. `object` and `source.object` differ.",
            )
        )
    for where, name in ((f"{p}.object", v.object), (f"{p}.source.object", src_obj)):
        if name is not None and name not in objects:
            _undeclared(where, "Object", name, "this manifest", out)
    if obj is not None and obj in objects and not (v.object and src_obj and v.object != src_obj):
        named: list[tuple[str, str]] = []
        named += [(f"{p}.fields[{i}]", x) for i, x in enumerate(v.fields)]
        named += [(f"{p}.columns[{i}]", x) for i, x in enumerate(v.columns)]
        for attr in ("group_by", "start", "end", "sort"):
            if getattr(v, attr):
                named.append((f"{p}.{attr}", getattr(v, attr)))
        if v.card:
            if v.card.title:
                named.append((f"{p}.card.title", v.card.title))
            named += [(f"{p}.card.meta[{i}]", x) for i, x in enumerate(v.card.meta)]
        for where, name in named:
            if name not in objects[obj]:
                out.append(
                    _err(where, f"Field `{_short(name)}` is not a field of object `{_short(obj)}`.")
                )
    if v.submit and v.submit not in action_ids:
        _undeclared(f"{p}.submit", "Action", v.submit, "`actions`", out)
    for i, name in enumerate(v.actions):
        if name not in action_ids:
            _undeclared(f"{p}.actions[{i}]", "Action", name, "`actions`", out)
    _check_record_pdf(p, v, src_obj, specs, uses, out)
    _check_card(p, v, src_obj, specs, out)


def _submits_logic(v: ViewDef, uses_by_id: Mapping[str, str]) -> bool:
    """STU task 4848. True for a form whose ``submit`` is a declared action that
    runs a logic module (``logic:<name>``)."""
    if v.block != "form" or not v.submit:
        return False
    ref = parse_uses(uses_by_id.get(v.submit))
    return ref is not None and ref.source == "logic"


def _check_when(path: str, f: FormInputDef, own: Sequence[FormInputDef],
                top: Sequence[FormInputDef], out: list[ManifestError]) -> None:
    """STU task 4848. ``when`` names a select input other than *f*: of the same
    group *own* first, else of the form *top*. That select has no ``when`` of its
    own, so no chain can show an input under a hidden select. Each value is an
    option of it."""
    if f.when is None:
        return
    name = f.when.field
    target = next((x for x in own if x.key == name), None) or next(
        (x for x in top if x.key == name), None)
    if target is None or target is f or target.type != "select":
        out.append(_err(f"{path}.when.field",
                        "A `when` names another select input of this form." + _got(name)))
        return
    if target.when is not None:
        # Verifier finding P3: a chained `when` would show an input whose select is hidden.
        out.append(_err(f"{path}.when.field",
                        "A `when` names a select input that has no `when` of its own." + _got(name)))
        return
    options = set(target.options or [])
    for i, value in enumerate(f.when.values):
        if value not in options:
            out.append(_err(f"{path}.when.values[{i}]",
                            f"This value is not an option of `{_short(name)}`." + _got(value)))


def _check_input_group(base: str, inputs: Sequence[FormInputDef], top: Sequence[FormInputDef],
                       objects: dict[str, set[str]], out: list[ManifestError]) -> None:
    """STU task 4848. One group of own inputs: the form, or its lines. Each input
    is checked as a field by the one field parser of the store."""
    _dupes([f.key for f in inputs], base, "input key", out)
    for i, f in enumerate(inputs):
        path = f"{base}[{i}]"
        raw = f.model_dump(exclude={"when"}, exclude_none=True)
        problems = validate_field_spec(raw, objects=objects)
        for problem in problems:
            tail = "" if problem.got is None else _got(problem.got)
            out.append(_err(f"{path}.{problem.path}", problem.message + tail))
        if (f.type == "relation" and f.to is not None and f.to not in objects
                and not any(p.path == "to" for p in problems)):
            # Review should-fix: consent reads `links` from the objects only, so an
            # input may not link outside the app (a core or system target).
            out.append(_err(f"{path}.to", "A form input links to an object of this app only. "
                            "Name one of its objects." + _got(f.to)))
        if is_secret_field_key(f.key):
            out.append(_err(f"{path}.key", SECRET_FIELD + _got(f.key)))
        _check_when(path, f, inputs, top, out)


def _check_form_inputs(vi: int, v: ViewDef, uses_by_id: Mapping[str, str],
                       objects: dict[str, set[str]], out: list[ManifestError]) -> None:
    """STU task 4848. A form whose ``submit`` runs a logic module declares its own
    ``inputs`` and an optional ``lines`` group, and reads no object. Each other
    view takes neither key. The body of a submit is the inputs, the rows of the
    lines group and the client key ``key``, so no input takes that name."""
    p = f"$.views[{vi}]"
    if not _submits_logic(v, uses_by_id):
        if v.inputs:
            out.append(_err(f"{p}.inputs", "Own inputs sit on a form whose `submit` is a "
                            "logic action. Remove them, or submit to a logic action."))
        if v.lines is not None:
            out.append(_err(f"{p}.lines", "A lines group sits on a form whose `submit` is a "
                            "logic action. Remove it, or submit to a logic action."))
        return
    for attr in ("object", "source", "fields"):
        if getattr(v, attr):
            out.append(_err(f"{p}.{attr}", f"A form of a logic action reads no object. "
                            f"Remove `{attr}`, and declare its own `inputs`."))
    if not v.inputs and v.lines is None:
        out.append(_err(p, "A form of a logic action needs its own `inputs`, a `lines` "
                        "group, or both."))
    _check_input_group(f"{p}.inputs", v.inputs, v.inputs, objects, out)
    for i, f in enumerate(v.inputs):
        if f.key == FORM_KEY:
            out.append(_err(f"{p}.inputs[{i}].key", f"The body key `{FORM_KEY}` holds the "
                            "client key of the submit. Use another input key."))
    if v.lines is not None:
        lk = v.lines.key
        if lk == FORM_KEY or any(f.key == lk for f in v.inputs):
            out.append(_err(f"{p}.lines.key", "A lines group key must differ from each input "
                            f"key and from `{FORM_KEY}`." + _got(lk)))
        _check_input_group(f"{p}.lines.fields", v.lines.fields, v.inputs, objects, out)


def _form_object(v: ViewDef, uses_by_id: Mapping[str, str]) -> str | None:
    """STU-LY-5a. The object of a form view, as ``pageModel.viewObjectName`` reads it:
    ``object``, else ``source.object``, else the object of the action that
    ``source.action`` or ``submit`` names."""
    if v.object:
        return v.object
    if v.source and v.source.object:
        return v.source.object
    for ref_id in (v.source.action if v.source else None, v.submit):
        ref = parse_uses(uses_by_id.get(ref_id)) if ref_id else None
        if ref is not None and ref.source == "object":
            return ref.object
    return None


def _check_form_steps(vi: int, v: ViewDef, objects: Mapping[str, ObjectDef],
                      uses_by_id: Mapping[str, str], out: list[ManifestError]) -> None:
    """STU-LY-5a. ``steps`` sit on a form of an object, and put each field of the
    form in one step. The fields of the form are those of
    ``packagePreview.formFields``: ``fields`` of the view, else each field of the
    object. An autonumber, a lines relation and the target of a `formula` or a
    `rollup` rule are left out, because no form writes them."""
    if v.steps is None:
        return
    p = f"$.views[{vi}].steps"
    if v.block != "form":
        out.append(_err(p, "Steps sit on a form view. Remove them, or use a form view."))
        return
    if _submits_logic(v, uses_by_id) or v.inputs or v.lines is not None:
        out.append(_err(p, "A form with own `inputs`, `lines` or a logic `submit` takes "
                           "no steps. Remove them."))
        return
    name = _form_object(v, uses_by_id)
    if name is None:
        out.append(_err(p, "A form with steps names its object. Add `object`."))
        return
    obj = objects.get(name)
    if obj is None:
        return  # `_check_view` or `_check_uses` refuses an object that is not declared.
    specs = {f.key: f for f in obj.fields}
    computed = {r.get("target") for r in obj.rules
                if r.get("kind") in ("formula", "rollup") and isinstance(r.get("target"), str)}
    shown = list(dict.fromkeys(k for k in v.fields if k in specs)) or list(specs)
    wanted = [k for k in shown if k not in computed
              and specs[k].type != "autonumber" and specs[k].lines is None]
    seen: set[str] = set()
    for si, step in enumerate(v.steps):
        for fi, key in enumerate(step.fields):
            where = f"{p}[{si}].fields[{fi}]"
            if key not in wanted:
                out.append(_err(where, "This is not a field that the form asks for. "
                                       "Remove it from the step." + _got(key)))
            elif key in seen:
                out.append(_err(where, "A field sits in one step only. Remove this second "
                                       "use." + _got(key)))
            seen.add(key)
    for key in wanted:
        if key not in seen:
            out.append(_err(p, f"No step holds the field `{_short(key)}`. Add it to one step."))


def _row_action_writes(uses: str, catalog: Mapping[str, str] | None) -> bool:
    """STU task 4849. True unless the action is known to be a read (class A). A
    logic module writes. With no catalog, the class of a door op is unknown, so
    it counts as a write."""
    ref = parse_uses(uses)
    if ref is not None and ref.source == "logic":
        return True
    return action_class(uses, catalog or {}) != "A"


def _row_name_ok(path: str, name: str, out: list[ManifestError]) -> bool:
    """STU task 4849. A body name of a row action: the name grammar, and not a
    name of :data:`ROW_RESERVED_NAMES`."""
    if not re.fullmatch(_NAME, name):
        out.append(_err(path, "A body name is lower case letters, digits and underscores."
                        + _got(name)))
        return False
    if name in ROW_RESERVED_NAMES:
        out.append(_err(path, "The door takes this name from the session or the form. "
                        "A row action cannot send it." + _got(name)))
        return False
    return True


def _check_row_fixed(rp: str, ra: RowActionDef, out: list[ManifestError]) -> None:
    """STU task 4849. Each constant of ``fixed`` has a good name that ``args``
    does not also bind. A float must be finite."""
    for name, value in ra.fixed.items():
        fp = f"{rp}.fixed"
        if not _row_name_ok(fp, name, out):
            continue
        if name in ra.args:
            out.append(_err(f"{fp}.{name}", "This name is in `args` and in `fixed`. "
                            "Keep it in one of them."))
        elif isinstance(value, float) and not math.isfinite(value):
            out.append(_err(f"{fp}.{name}", "A constant number must be finite."))


def _check_row_words(rp: str, ra: RowActionDef, fields: set[str] | None, obj: str,
                     asks: bool, out: list[ManifestError]) -> None:
    """OPM-1e-4. ``subject`` is ``row.<field>`` of the object. ``confirm_text``
    is one line of plain text, on a button that asks first."""
    if ra.subject is not None:
        m = ROW_BINDING_RE.fullmatch(ra.subject)
        if m is None:
            out.append(_err(f"{rp}.subject", "The subject of a row action is row.<field>, a "
                            "field of the row." + _got(ra.subject)))
        elif fields is not None and m.group(1) != "id" and m.group(1) not in fields:
            out.append(_err(f"{rp}.subject", f"Field `{_short(m.group(1))}` is not a field "
                            f"of object `{_short(obj)}`."))
    if ra.confirm_text is not None:
        if not ra.confirm_text.isprintable():
            out.append(_err(f"{rp}.confirm_text", "The question text is one line of plain "
                            "text. Remove the line breaks and the control characters."))
        elif not asks:
            out.append(_err(f"{rp}.confirm_text", "Only a button that asks first shows a "
                            "question. Set `confirm` to true, or remove the text."))


def _check_row_actions(vi: int, v: ViewDef, objects: dict[str, set[str]],
                       uses_by_id: Mapping[str, str], catalog: Mapping[str, str] | None,
                       out: list[ManifestError]) -> None:
    """STU task 4849. A row action sits on a table view of an object. It names a
    declared action, binds each arg to ``row.<field>`` of that object, and asks
    first when its action writes. The client sends the value from the row that
    the member sees, and the door still checks each run."""
    if not v.row_actions:
        return
    p = f"$.views[{vi}].row_actions"
    if v.block != "table":
        out.append(_err(p, "Row actions sit on a table view. Remove them, or use a table view."))
        return
    obj = v.object or (v.source.object if v.source else None)
    if obj is None:
        out.append(_err(p, "A row action needs a table that names an object of this app."))
        return
    fields = objects.get(obj)
    for i, ra in enumerate(v.row_actions):
        rp = f"{p}[{i}]"
        uses = uses_by_id.get(ra.action)
        if uses is None:
            _undeclared(f"{rp}.action", "Action", ra.action, "`actions`", out)
        elif not ra.confirm and _row_action_writes(uses, catalog):
            out.append(_err(f"{rp}.confirm", "This action can write, so its row button asks "
                            "first. Set `confirm` to true." + _got(ra.action)))
        _check_row_fixed(rp, ra, out)
        if not ra.args:
            out.append(_err(f"{rp}.args", "A row action binds at least one arg to a field "
                            "of the row, as row.<field>."))
        asks = ra.confirm or uses is None or _row_action_writes(uses, catalog)
        _check_row_words(rp, ra, fields, obj, asks, out)
        for arg, binding in ra.args.items():
            ap = f"{rp}.args"
            if not _row_name_ok(ap, arg, out):
                continue
            m = ROW_BINDING_RE.fullmatch(binding)
            if m is None:
                out.append(_err(f"{ap}.{arg}", "An arg of a row action is row.<field>, a field "
                                "of the row." + _got(binding)))
            elif fields is not None and m.group(1) != "id" and m.group(1) not in fields:
                out.append(_err(f"{ap}.{arg}", f"Field `{_short(m.group(1))}` is not a field "
                                f"of object `{_short(obj)}`."))


def _check_view_source(
    vi: int,
    v: ViewDef,
    uses_by_id: Mapping[str, str],
    catalog: Mapping[str, str] | None,
    out: list[ManifestError],
) -> None:
    """A view source is a read (STU-B2c-1, fix round 1).

    A page reads each source with no click, so a source that writes would
    write each time the page opens. The class of an object op comes from
    `OBJECT_OP_CLASSES`, and the class of each other action from the catalog.
    Only class A passes. With no catalog, the class of a door op is unknown,
    so publish checks it. `_check_view` and `_check_uses` refuse an id or a
    `uses` that names nothing, so this check skips them."""
    name = v.source.action if v.source else None
    uses = uses_by_id.get(name) if name else None
    ref = parse_uses(uses)
    if uses is None or ref is None:
        return
    if ref.source == "logic":
        # STU task 4848: a logic module writes, with or without a catalog. A form
        # names it as its `submit`, and never as a source.
        cls: str | None = None
    elif ref.source == "object":
        cls = OBJECT_OP_CLASSES.get(str(ref.op))
    elif catalog is None or catalog.get(uses) not in set(CLASSES) - {"X"}:
        return
    else:
        cls = catalog[uses]
    if cls != "A":
        out.append(
            _err(
                f"$.views[{vi}].source.action",
                f"{SOURCE_NOT_A_READ} Use the list or get action of an object,"
                f" or an action of class A.{_got(uses)}",
            )
        )


def _check_pages(m: Manifest, view_ids: set[str], out: list[ManifestError]) -> None:
    """A page lays out declared views. A page has tabs, cells or sections, and one only."""
    _dupes([p.id for p in m.pages], "$.pages", "page id", out)

    def cell_errors(cells: list[CellDef], base: str, cols: int) -> None:
        for ci, c in enumerate(cells):
            if c.view not in view_ids:
                _undeclared(f"{base}[{ci}].view", "View", c.view, "`views`", out)
            if c.span is not None and c.span > cols:
                out.append(_err(f"{base}[{ci}].span", f"A cell spans at most {cols} columns."))

    blocks = {v.id: v.block for v in m.views}
    objects = {o.name for o in m.objects}
    for pi, pg in enumerate(m.pages):
        p = f"$.pages[{pi}]"
        # STU-AF7: a header sits on any page, a page with a preset too.
        if pg.header and pg.header.count and pg.header.count.object not in objects:
            _undeclared(f"{p}.header.count.object", "Object", pg.header.count.object, "`objects`", out)
        _check_bulk(m, pg, p, out)
        if pg.layout or pg.regions:
            _check_layout_page(pg, p, view_ids, blocks, out)
            continue
        kinds = sum(bool(x) for x in (pg.tabs, pg.cells, pg.sections))
        if kinds > 1:
            out.append(_err(p, "A page has tabs, cells or sections, only one of them. Remove the others."))
        elif kinds == 0:
            out.append(_err(p, "A page needs tabs, cells or sections. Add one."))
        _dupes([t.id for t in pg.tabs], f"{p}.tabs", "tab id", out)
        for ti, t in enumerate(pg.tabs):
            cell_errors(t.cells, f"{p}.tabs[{ti}].cells", pg.cols)
        cell_errors(pg.cells, f"{p}.cells", pg.cols)
        _dupes([s.id for s in pg.sections], f"{p}.sections", "section id", out)
        for si, sec in enumerate(pg.sections):
            cell_errors(sec.cells, f"{p}.sections[{si}].cells", pg.cols)
        if sum(len(s.cells) for s in pg.sections) > MAX_CELLS_PER_PAGE:
            out.append(_err(f"{p}.sections", f"A page holds at most {MAX_CELLS_PER_PAGE} cells in all sections."))
        if pg.side and pg.side.view not in view_ids:
            _undeclared(f"{p}.side.view", "View", pg.side.view, "`views`", out)


def _check_layout_page(
    pg: PageDef, p: str, view_ids: set[str], blocks: dict[str, str], out: list[ManifestError]
) -> None:
    """A page with a preset: regions of declared views, and no grid (STU-LY-0)."""
    if not pg.layout:
        out.append(_err(f"{p}.regions", "`regions` needs a `layout`. Add one, or remove `regions`."))
        return
    if pg.tabs or pg.cells or pg.side:
        out.append(_err(p, "A page with a `layout` has no tabs, cells or side. Remove them."))
    if pg.sections:
        out.append(_err(f"{p}.sections", "A page with a `layout` has no sections. Remove them."))
    table = PRESET_REGIONS[pg.layout]
    for name, ids in pg.regions.items():
        rp = f"{p}.regions.{name}"
        if name not in table:
            out.append(_err(rp, f"Layout `{pg.layout}` has no region `{name}`. Use {', '.join(table)}."))
            continue
        block, cap, _ = table[name]
        if len(ids) > cap:
            out.append(_err(rp, f"Region `{name}` holds at most {cap} view{'s' if cap > 1 else ''}."))
        for i, vid in enumerate(ids):
            if vid not in view_ids:
                _undeclared(f"{rp}[{i}]", "View", vid, "`views`", out)
            elif blocks.get(vid) != block:
                out.append(_err(f"{rp}[{i}]", f"Region `{name}` takes a {block} view."))
    for name, (_block, _cap, required) in table.items():
        if required and not pg.regions.get(name):
            out.append(_err(f"{p}.regions.{name}", f"Layout `{pg.layout}` needs region `{name}`."))


def _main_object(v: ViewDef, actions: Mapping[str, ActionDef]) -> str | None:
    """STU-LY-2b. The object that the table *v* reads: its `object`, else `source.object`, else the
    object of the action that `source.action` or `submit` names. ``viewObjectName`` of
    ``pageModel.ts`` reads the same parts in the same order."""
    named = v.object or (v.source.object if v.source else None)
    if named:
        return named
    for ident in (v.source.action if v.source else None, v.submit):
        a = actions.get(ident) if ident else None
        ref = parse_uses(a.uses) if a else None
        if ref is not None and ref.source == "object":
            return ref.object
    return None


def _runs_in_bulk(a: ActionDef, obj: str) -> bool:
    """STU-LY-2b. True for an action that one record id is enough to run: an update of *obj*
    that sets its own fields, or the delete of *obj*. The body of one run is ``{id}``."""
    ref = parse_uses(a.uses)
    if ref is None or ref.source != "object" or ref.object != obj:
        return False
    if ref.op == "update":
        return bool(a.set)
    return ref.op == "delete" and not a.set


def _check_bulk(m: Manifest, pg: PageDef, p: str, out: list[ManifestError]) -> None:
    """STU-LY-2b. `bulk` sits on a table workspace. Each id is a declared action that runs on one
    record of the object of the `main` table. The owner chose declared actions only (task 3356)."""
    if not pg.bulk:
        return
    base = f"{p}.bulk"
    if pg.layout != "table_workspace":
        out.append(_err(base, "`bulk` needs the layout `table_workspace`. Remove it, or use that layout."))
        return
    _dupes(pg.bulk, base, "bulk action", out)
    main = (pg.regions.get("main") or [None])[0]
    view = next((v for v in m.views if v.id == main), None)
    # The door runs the first action of an id, so the first one wins here too.
    actions: dict[str, ActionDef] = {}
    for a in m.actions:
        actions.setdefault(a.id, a)
    # A missing or unknown `main` view has its own refusal from `_check_layout_page`.
    obj = _main_object(view, actions) if view else None
    if view is not None and obj is None:
        out.append(_err(base, "A bulk action needs a `main` table that names an object of this app."))
    for i, name in enumerate(pg.bulk):
        action = actions.get(name)
        if action is None:
            _undeclared(f"{base}[{i}]", "Action", name, "`actions`", out)
        elif obj is not None and not _runs_in_bulk(action, obj):
            out.append(_err(f"{base}[{i}]", "A bulk action updates the `main` object with a `set`, "
                            "or deletes it. Pick another." + _got(name)))


#: The views that read the rows of an object. Only these can give a count.
_COUNT_BLOCKS = frozenset({"table", "board"})


def _check_nav(m: Manifest, out: list[ManifestError], *, core: Collection[str] | None = None) -> None:
    """A rail row names a declared page. A `nav` needs `pages`, because the default
    pages of an app with none are drawn in the client, and no row can name them.

    *core* holds the ids of the tables of a core list (BRAIN-8b-2). None reads them from *m*.
    Such a table gives no count, because the rail counts records of the app."""
    page_ids = {p.id for p in m.pages}
    _dupes([sec.title for sec in m.nav], "$.nav", "section title", out)
    skip = _core_tables(m) if core is None else core
    blocks = {v.id: v.block for v in m.views if v.id not in skip}
    pages = {p.id: p for p in m.pages}

    def countable(page_id: str) -> bool:
        pg = pages[page_id]
        cells = [*pg.cells, *(c for t in pg.tabs for c in t.cells), *(c for s in pg.sections for c in s.cells)]
        ids = [c.view for c in cells] + ([pg.side.view] if pg.side else [])
        ids += [v for region in pg.regions.values() for v in region]
        return any(blocks.get(i) in _COUNT_BLOCKS for i in ids)

    counted = 0
    for si, sec in enumerate(m.nav):
        for ri, row in enumerate(sec.rows):
            if row.page not in page_ids:
                _undeclared(f"$.nav[{si}].rows[{ri}].page", "Page", row.page, "`pages`", out)
            if row.count:
                counted += 1
                if row.page in page_ids and not countable(row.page):
                    out.append(
                        _err(
                            f"$.nav[{si}].rows[{ri}].count",
                            f"Page `{_short(row.page)}` has no table or board view to count.",
                        )
                    )
    if counted > MAX_NAV_COUNTS:
        out.append(_err("$.nav", f"A rail shows at most {MAX_NAV_COUNTS} counts."))


def held_target_of(object_name: str, key: Any, to: Any,
                   held: Collection[tuple[str, str, str]]) -> str | None:
    """REL-R4a. The ``to`` that A2 takes as held at the field *key* of the
    object *object_name*, or None. It is *to* only when *held* holds the triple
    ``(object, key, to)``. *held* comes from the stored app
    (:func:`held_targets`), never from the manifest under check. So a new field
    or a changed ``to`` gets None, and the target check refuses it."""
    if isinstance(to, str) and isinstance(key, str) and (object_name, key, to) in held:
        return to
    return None


#: The parsed fields of each object of a manifest, in the order of
#: ``objects``. None stands for an object with a field refusal in the list.
_Parsed = list[list[FieldSpec] | None]


def _object_fields(oi: int, o: ObjectDef, objects: dict[str, set[str]],
                   out: list[ManifestError],
                   held: Collection[tuple[str, str, str]]) -> list[FieldSpec] | None:
    """The field checks of one object, and its parsed fields (REL-R4a repair
    round 2). This is THE one place where A2 parses a field of an object. It
    answers None only when it put a refusal of a field in *out*. So
    a later check that skips an object with no parsed fields
    (:func:`_check_rules`, :func:`_rollup_sources`, :func:`_check_lines`,
    :func:`_check_access`) skips only when its refusal is in the list. Each of
    them reads the same held targets as the field check."""
    base = f"$.objects[{oi}].fields"
    _dupes([f.key for f in o.fields], base, "field key", out)
    if len(o.fields) > MAX_FIELDS_PER_OBJECT:
        out.append(_err(base, f"An object holds at most {MAX_FIELDS_PER_OBJECT} fields."))
    if sum(f.hot for f in o.fields) > MAX_HOT_PER_OBJECT:
        out.append(_err(base, f"An object holds at most {MAX_HOT_PER_OBJECT} hot fields."))
    specs: list[FieldSpec] | None = []
    for fi, f in enumerate(o.fields):
        raw = f.model_dump()
        kept = held_target_of(o.name, f.key, f.to, held)
        problems = validate_field_spec(raw, objects=objects, held=kept)
        for problem in problems:
            tail = "" if problem.got is None else _got(problem.got)
            out.append(_err(f"{base}[{fi}].{problem.path}", problem.message + tail))
        if specs is None:
            pass
        elif not problems:
            specs.append(parse_field_spec(raw, objects=objects, held=kept))
        else:
            # The parse takes no `objects`, so a bare `to` passes on its shape,
            # as before. The later checks still run on such an object. With
            # the same held target, this parse fails only where the check
            # above found a problem, so the None has its refusal in `out`.
            try:
                specs.append(parse_field_spec(raw, held=kept))
            except FieldError:
                specs = None
        if is_secret_field_key(f.key):
            # STU-I1a: a key goes to the registry through a connection,
            # never into a form of the app. The narrow rule, because a
            # field such as `token_number` holds member data.
            out.append(_err(f"{base}[{fi}].key", SECRET_FIELD + _got(f.key)))
    return specs


def _check_objects(m: Manifest, objects: dict[str, set[str]], out: list[ManifestError],
                   held: Collection[tuple[str, str, str]] = ()) -> None:
    """The field rules are `studio_fields.validate_field_spec`, the one check
    that the object store runs too. This adds the JSON path and the caps.
    *held* is as for :func:`validate_manifest` (REL-R4a). The fields parse
    once, in :func:`_object_fields`, and the rules, the lines and the access
    read that one result."""
    if len(m.objects) > MAX_OBJECTS_PER_PACKAGE:
        out.append(_err("$.objects", f"A package holds at most {MAX_OBJECTS_PER_PACKAGE} objects."))
    # An org holds this many hot fields in all, so a package with more installs nowhere.
    if sum(f.hot for o in m.objects for f in o.fields) > MAX_HOT_PER_ORG:
        out.append(_err(
            "$.objects", f"A package holds at most {MAX_HOT_PER_ORG} hot fields, the budget of an org."))
    parsed: _Parsed = [_object_fields(oi, o, objects, out, held) for oi, o in enumerate(m.objects)]
    sources = _rollup_sources(list(zip(m.objects, parsed, strict=True)))
    for oi, o in enumerate(m.objects):
        if o.record is not None:
            _dupes(list(o.record.tabs), f"$.objects[{oi}].record.tabs", "record tab", out)
        _check_rules(o, f"$.objects[{oi}].rules", out, parsed[oi], sources)
    _check_lines(m, parsed, out)
    _check_access(m, parsed, out)
    _check_levels(m, parsed, out)
    _check_notes(m, parsed, out)
    _check_samples(m, out, parsed)


def _check_samples(m: Manifest, out: list[ManifestError],
                   parsed: _Parsed | None = None) -> None:
    """STU-CF-R3. A sample row names fields of its own object, never `id`, and the rows of one object
    fit :data:`MAX_SAMPLE_BYTES`. STU-CF-R4: each value meets the rule of its field type, the one that the
    store and the preview (`fieldCheck.ts`) hold. A file field takes no sample value. A bad value is a
    refusal with one line for each value, and never a row that the preview swaps in silence."""
    for oi, o in enumerate(m.objects):
        if not o.samples:
            continue
        base = f"$.objects[{oi}].samples"
        keys = {f.key for f in o.fields}
        for si, row in enumerate(o.samples):
            for k in row:
                if k == "id":
                    out.append(_err(f"{base}[{si}].id", "A sample row has no `id`. The preview gives each row its own id."))
                elif k not in keys:
                    out.append(_err(f"{base}[{si}].{_short(k)}",
                                    "A sample row names only fields of its object." + _got(k)))
        specs = parsed[oi] if parsed is not None and oi < len(parsed) else None
        if specs:
            _check_sample_values(o.name, specs, o.samples, base, out)
        size = len(json.dumps(o.samples, ensure_ascii=False).encode("utf-8"))
        if size > MAX_SAMPLE_BYTES:
            out.append(_err(base, f"The sample rows of one object hold at most {MAX_SAMPLE_BYTES // 1024} KiB. Shorten them."))


#: What Mira reads for a phone that fails: the rule says E.164, and a sample is easy to write with spaces.
_SAMPLE_PHONE_HINT = "use the international form with no spaces, such as +919876543210"


def _check_sample_values(name: str, specs: list[FieldSpec], rows: list[dict[str, Any]],
                         base: str, out: list[ManifestError]) -> None:
    """One refusal for each bad value of a sample row, in the order of the fields (STU-CF-R4).
    It never echoes a value. A key that is not a field has its own refusal in :func:`_check_samples`."""
    for si, row in enumerate(rows):
        for f in specs:
            where = f"samples of {_short(name)}, row {si + 1}, {f.key}"
            path = f"{base}[{si}].{f.key}"
            value = row.get(f.key)
            if f.lines is not None:
                continue
            if f.type == "file":
                # No valid sample of a file exists, so a required file field is never a fault of a sample row.
                if f.key in row and value is not None:
                    out.append(_err(path, f"{where}: a file field takes no sample value. Leave `{f.key}` out."))
                continue
            # The order of `studio_fields.validate_record`, and of `validateRecord` in `fieldCheck.ts`: a blank
            # required value fails, a missing value (None) is skipped, and any other value meets its type.
            if is_blank(value):
                if f.required:
                    out.append(_err(path, f"{where}: this field is required. Give it a value."))
                    continue
                if value is None:
                    continue
            try:
                check_value(f, value)
            except FieldError as e:
                why = _SAMPLE_PHONE_HINT if f.type == "phone" else e.message
                out.append(_err(path, f"{where}: {why}"))


def _check_notes(m: Manifest, parsed: _Parsed, out: list[ManifestError]) -> None:
    """D22b-1. A notes object names another object of the app in `notes_of`.
    It is append-only, it holds no rules, and neither it nor its parent holds
    `access` (owner answer 744a80e5). Its four fields have the one shape of
    `studio_fields.notes_problem`. Only a notes object holds a filled field.
    *parsed* is the result of :func:`_object_fields`."""
    index = {o.name: i for i, o in enumerate(m.objects)}
    for oi, o in enumerate(m.objects):
        base = f"$.objects[{oi}]"
        if o.notes_of is None:
            for fi, f in enumerate(o.fields):
                if f.fill is not None:
                    out.append(_err(f"{base}.fields[{fi}].fill",
                                    "Only a notes object takes `fill`. Add `notes_of`, or remove it."))
            continue
        parent = index.get(o.notes_of)
        if parent is None or o.notes_of == o.name:
            out.append(_err(f"{base}.notes_of",
                            "A notes object names another object of this app." + _got(o.notes_of)))
            continue
        if o.access is not None or m.objects[parent].access is not None:
            out.append(_err(f"{base}.notes_of",
                            "A notes object and its parent take no `access` yet. Remove the access."))
        if not o.append_only:
            out.append(_err(f"{base}.append_only",
                            'A notes object is append-only. Set `"append_only": true`.'))
        if o.rules:
            out.append(_err(f"{base}.rules", "A notes object takes no rules. Remove them."))
        specs = parsed[oi]
        problem = notes_problem(o.notes_of, specs) if specs is not None else None
        if problem is not None:
            out.append(_err(f"{base}.fields", problem))


def _check_notes_actions(m: Manifest, out: list[ManifestError]) -> None:
    """D22b-1. A note never changes and never goes, so no action updates or
    deletes a record of a notes object. A `set` names no filled field, because
    the store fills it and refuses a sent value."""
    notes = {o.name for o in m.objects if o.notes_of is not None}
    filled = {o.name: {f.key for f in o.fields if f.fill is not None} for o in m.objects}
    for ai, a in enumerate(m.actions):
        ref = parse_uses(a.uses)
        if ref is None or ref.source != "object" or ref.object is None:
            continue
        if ref.object in notes and ref.op in ("update", "delete"):
            out.append(_err(f"$.actions[{ai}].uses",
                            f"Records of notes object `{ref.object}` never change or go. "
                            "Remove this action."))
        for key in a.set or {}:
            if key in filled.get(ref.object, ()):
                out.append(_err(f"$.actions[{ai}].set.{key}",
                                f"Field `{key}` is filled by the store. Remove it from `set`."))


def _check_writers(m: Manifest, out: list[ManifestError]) -> None:
    """OPM-1a repair round 1. The ``writer`` of an object names a logic module
    that an action of this manifest runs (``logic:<name>``). Else no path could
    ever write a record of the object. OPM-1c repair rounds 1 and 2: such an
    object takes no ``access`` grant with a row filter or a ``hide``."""
    runs: set[str] = set()
    for a in m.actions:
        ref = parse_uses(a.uses)
        if ref is not None and ref.logic is not None:
            runs.add(ref.logic)
    for oi, o in enumerate(m.objects):
        if o.writer is not None and o.writer not in runs:
            out.append(_err(
                f"$.objects[{oi}].writer",
                "A writer names a logic module that an action of this app runs, as "
                f"`logic:{o.writer}`." + _got(o.writer)))
        if o.writer is not None and isinstance(o.access, list):
            # OPM-1c repair rounds 1 and 2: the module reads as the caller, so a
            # row filter (`where`) or a field filter (`hide`) could hide data from
            # it, and its sums would be wrong. A grant that reads all rows of all
            # fields hides nothing, so it stays allowed.
            for gi, grant in enumerate(o.access):
                if isinstance(grant, dict) and (grant.get("read") != "all" or grant.get("hide")):
                    out.append(_err(
                        f"$.objects[{oi}].access[{gi}]",
                        "An object with a writer takes only grants that read all rows and "
                        f"hide no field, because the logic module `{o.writer}` reads each "
                        'record as the caller. Use "read": "all" and no `hide`.'))


def _check_access(m: Manifest, parsed: _Parsed, out: list[ManifestError]) -> None:
    """C8a. The roles and the grants run through the one parser of the object
    store (`studio_access`). A grant names a declared role, a `where` names a
    hot person field, and `hide` names fields of the object. *parsed* is the
    result of :func:`_object_fields`, in the order of the objects."""
    try:
        roles = parse_roles(m.roles)
    except AccessError as exc:
        out.append(_err(f"$.roles{exc.path}", exc.message))
        return
    # Fix round 4 (rule 19): the field of each line object that links a line to
    # its record. A grant of the line object cannot hide it.
    vias: dict[str, set[str]] = {}
    for o in m.objects:
        for f in o.fields:
            if isinstance(f.lines, str) and isinstance(f.to, str):
                vias.setdefault(f.to, set()).add(f.lines)
    for oi, o in enumerate(m.objects):
        if o.access is None:
            continue
        path = f"$.objects[{oi}].access"
        try:
            grants = parse_access(o.access, roles)
            specs = parsed[oi]
            if specs is not None:  # None: a field refusal of `o` is in the list
                check_access_fit(grants, specs, vias.get(o.name, set()))
        except AccessError as exc:
            out.append(_err(f"{path}{exc.path}", exc.message))
    _check_open_lines(m, out)


def _check_levels(m: Manifest, parsed: _Parsed, out: list[ManifestError]) -> None:
    """SHARE-2a. The levels of the fields of the package, through the one check
    that the store runs too. Rules or an access that do not parse count as none
    here, because their own refusal is in the list."""
    objects: list[LevelObject] = []
    for o, specs in zip(m.objects, parsed, strict=True):
        try:
            rules = parse_rules(o.rules) if o.rules else ()
        except ConstraintError:
            rules = ()
        try:
            grants = parse_access(o.access)
        except AccessError:
            grants = ()
        objects.append(LevelObject(o.name, tuple(specs or ()), rules, grants))
    at = {(o.name, f.key): f"$.objects[{oi}].fields[{fi}].sensitivity"
          for oi, o in enumerate(m.objects) for fi, f in enumerate(o.fields)}
    out.extend(_err(at[p.object, p.field], p.message) for p in level_problems(objects))
    # BRAIN-9a: the store checks the exports again, with the stored levels.
    exports = [e.model_dump() for e in m.exports]
    gives = {(e.object, key): f"$.exports[{i}].fields[{fi}]"
             for i, e in enumerate(m.exports) for fi, key in enumerate(e.fields)}
    out.extend(_err(gives[p.object, p.field], p.message) for p in export_problems(objects, exports))
    # BRAIN-10a: the store checks these again too, with the stored levels.
    semantic = {o.name: o.search.fields for o in m.objects if o.search is not None}
    found = {(o.name, key): f"$.objects[{oi}].search.fields[{fi}]" for oi, o in enumerate(m.objects)
             if o.search is not None for fi, key in enumerate(o.search.fields)}
    out.extend(_err(found[p.object, p.field], p.message) for p in search_problems(objects, semantic))
    # SHARE-2c-2. The store checks the views too, for a stored level that this manifest leaves out.
    if any(s.sensitivity == RESTRICTED for o in objects for s in o.fields):
        views = [v.model_dump(include={"id", "block", "object", "source", "sort", "group_by", "start"}) for v in m.views]
        reads = field_reads(views, [a.model_dump(include={"id", "uses"}) for a in m.actions])
        out.extend(_err(r.path, said) for r, said in read_problems(reads, package_levels(objects)))


def _check_open_lines(m: Manifest, out: list[ManifestError]) -> None:
    """C8a fix round 1. The lines of a table with `access` hold its data too, so
    an object that is the lines of such a table needs its own `access`. Else
    each member would read the lines of a record that the row rule hides."""
    index = {o.name: i for i, o in enumerate(m.objects)}
    flagged: set[str] = set()
    for o in m.objects:
        if o.access is None:
            continue
        for f in o.fields:
            child = f.to if f.lines is not None and isinstance(f.to, str) else None
            if child is None or child not in index or child in flagged:
                continue
            if m.objects[index[child]].access is None:
                flagged.add(child)
                out.append(_err(f"$.objects[{index[child]}]",
                                f"Object `{child}` is the lines of `{o.name}`, which has `access`. "
                                "Give it `access` too."))


def _check_lines(m: Manifest, parsed_list: _Parsed, out: list[ManifestError]) -> None:
    """Each lines relation (C13) names an object of this app whose field points
    back, and each object is the lines of one parent at most. The rule is
    `studio_fields.lines_problem`, which the store runs too. *parsed_list* is
    the result of :func:`_object_fields`."""
    parsed = {o.name: specs for o, specs in zip(m.objects, parsed_list, strict=True)}
    owners: dict[str, str] = {}
    for oi, o in enumerate(m.objects):
        for fi, f in enumerate(o.fields):
            if f.lines is None or f.type != "relation" or not isinstance(f.to, str):
                continue
            path = f"$.objects[{oi}].fields[{fi}].lines"
            spec = next((s for s in parsed[o.name] or () if s.key == f.key), None)
            if spec is None or spec.lines is None or (f.to in parsed and parsed[f.to] is None):
                continue  # a field refusal is in the list already
            problem = lines_problem(o.name, spec, f.to if f.to in parsed else None,
                                    parsed.get(f.to))
            if problem is None and f.to in owners:
                problem = (f"`{f.to}` is the lines of `{owners[f.to]}` already. "
                           "An object is the lines of one parent.")
            if problem is not None:
                out.append(_err(path, problem))
            else:
                owners[f.to] = o.name


def _check_host_fields(m: Manifest, out: list[ManifestError]) -> None:
    """The extension fields of `contributes.fields` (package_host.md section 8.3,
    PKG-14a-2). Each entry names a host record kind and holds a field spec of
    `studio_fields` without its three refused parts. The field rules are
    `studio_fields.validate_field_spec`, the one check. This adds the record
    kind, the refused parts and types, the duplicates and the count cap."""
    entries = m.contributes.get("fields")
    if not entries:
        return
    base = "$.contributes.fields"
    if len(entries) > MAX_HOST_FIELDS:
        out.append(_err(base, f"A package declares at most {MAX_HOST_FIELDS} extension fields."))
    seen: set[tuple[str, str]] = set()
    for i, entry in enumerate(entries):
        path = f"{base}[{i}]"
        for extra in sorted(str(k) for k in entry if k not in HOST_FIELD_KEYS):
            message = (f"An extension field cannot set `{extra}`. Remove it."
                       if extra in HOST_FIELD_REFUSED_KEYS
                       else "This is not a key of an extension field. Remove it.")
            out.append(_err(f"{path}.{_short(extra)}", message))
        record = entry.get("record")
        if not isinstance(record, str) or record not in HOST_RECORD_KINDS:
            out.append(_err(
                f"{path}.record",
                f"The record kind is one of {', '.join(HOST_RECORD_KINDS)}.{_got(record)}"))
        spec = {k: v for k, v in entry.items() if k in HOST_FIELD_KEYS and k != "record"}
        for problem in validate_field_spec(spec):
            tail = "" if problem.got is None else _got(problem.got)
            where = f"{path}.{problem.path}" if problem.path else path
            out.append(_err(where, problem.message + tail))
        kind = entry.get("type")
        if isinstance(kind, str) and kind in HOST_FIELD_REFUSED_TYPES:
            out.append(_err(f"{path}.type", f"An extension field cannot have the type `{kind}`."))
        key = entry.get("key")
        if isinstance(record, str) and isinstance(key, str):
            if (record, key) in seen:
                out.append(_err(
                    f"{path}.key",
                    f"The field `{_short(key)}` of `{_short(record)}` is declared twice. "
                    "Each must be unique."))
            seen.add((record, key))


def _rollup_sources(objects: Sequence[tuple[ObjectDef, list[FieldSpec] | None]],
                    ) -> dict[str, RollupSource]:
    """The objects of the package, as the sources of a roll-up (C7b). It runs once for a
    manifest, so each rule list parses once here. One run for each object made the cost grow
    with the square of the object count (STU-CAP-1: 13 to 32 s for 1 MB).
    *objects* pairs each object with its parsed fields from
    :func:`_object_fields`. An object with no parsed fields is left out, and
    its field refusal is in the list. An object whose rules do not parse is
    left out, and :func:`_check_rules` of that object puts its refusal in the
    list."""
    out: dict[str, RollupSource] = {}
    for other, fields in objects:
        if fields is None:
            continue
        try:
            rules = parse_rules(other.rules) if other.rules else ()
        except ConstraintError:
            continue
        out[other.name] = RollupSource(other.name, tuple(fields), rules)
    return out


def _check_rules(o: ObjectDef, path: str, out: list[ManifestError],
                 specs: list[FieldSpec] | None,
                 sources: Mapping[str, RollupSource]) -> None:
    """The rules of an object run through the one parser of the object store.
    The fit check needs fields that passed their own check: *specs* from
    :func:`_object_fields`. It is None only when a field refusal of *o* is in
    the list. A roll-up reads the other objects of the package: *sources* from
    :func:`_rollup_sources`, without *o* itself."""
    if not o.rules:
        return
    try:
        rules = parse_rules(o.rules)
        if specs is not None:
            check_rules_fit(rules, specs, object_name=o.name,
                            sources={k: v for k, v in sources.items() if k != o.name})
    except ConstraintError as exc:
        out.append(_err(path, exc.message))


def _check_skill_ref(
    path: str,
    name: str,
    action_ids: set[str],
    objects: dict[str, set[str]],
    catalog: Mapping[str, str] | None,
    out: list[ManifestError],
) -> None:
    """A skill names an action by its id, or by `object:<name>.<op>` of a declared object."""
    mm = _USES_RE.fullmatch(name)
    if not (name in action_ids or (mm and mm.group("obj") in objects)):
        _undeclared(path, "Action", name, "`actions`", out)
    elif catalog is not None and catalog.get(name) == "X":
        out.append(_err(path, "That action is class X. A package cannot use it." + _got(name)))


def _check_set_keys(
    ai: int, a: ActionDef, objects: dict[str, set[str]], out: list[ManifestError]
) -> None:
    """A create or update action sets only fields of its target object.

    STU-F10b-2a (decision 4): a ``set`` binds a create or an update only. A
    ``set`` with a key on another verb of an object, such as a delete or a
    read, is an error at ``$.actions[i].set`` that names the verb. The door
    refuses it at run time too (``invoke.BAD_SET``)."""
    m = _USES_RE.fullmatch(a.uses)
    if m and m.group("obj") and a.set and m.group("op") not in ("create", "update"):
        out.append(
            _err(
                f"$.actions[{ai}].set",
                f"Only a create or an update can set fields, and this action is `{m.group('op')}`.",
            )
        )
        return
    if not (m and m.group("obj") in objects and m.group("op") in ("create", "update")):
        return
    for key in a.set or {}:
        if key not in objects[m.group("obj")]:
            out.append(
                _err(
                    f"$.actions[{ai}].set.{key}",
                    f"Field `{_short(key)}` is not a field of object `{m.group('obj')}`.",
                )
            )


def _check_skill(
    skill: Skill,
    action_ids: set[str],
    view_ids: set[str],
    objects: dict[str, set[str]],
    catalog: Mapping[str, str] | None,
    out: list[ManifestError],
) -> None:
    for i, name in enumerate(skill.actions):
        _check_skill_ref(f"$.skill.actions[{i}]", name, action_ids, objects, catalog, out)
    for i, ex in enumerate(skill.examples):
        if ex.action is not None:
            _check_skill_ref(
                f"$.skill.examples[{i}].action", ex.action, action_ids, objects, catalog, out
            )
    for i, name in enumerate(skill.cards):
        if name not in view_ids:
            _undeclared(f"$.skill.cards[{i}]", "Card", name, "`views`", out)


def _check_links(
    m: Manifest,
    objects: dict[str, set[str]],
    catalog: Mapping[str, str] | None,
    out: list[ManifestError],
) -> None:
    action_ids = {a.id for a in m.actions}
    view_ids = {v.id for v in m.views}
    for wi, w in enumerate(m.workflows):
        rec = w.trigger.record if w.trigger else None
        if rec is not None and rec not in objects:
            _undeclared(f"$.workflows[{wi}].trigger.record", "Object", rec, "this manifest", out)

    if m.skill:
        _check_skill(m.skill, action_ids, view_ids, objects, catalog, out)
    if m.shell:
        for i, j in enumerate(m.shell.jobs):
            if j.view not in view_ids:
                _undeclared(f"$.shell.jobs[{i}].view", "View", j.view, "`views`", out)
        for i, n in enumerate(m.shell.needs):
            if n.object not in objects:
                _undeclared(f"$.shell.needs[{i}].object", "Object", n.object, "this manifest", out)
        for i, name in enumerate(m.shell.search):
            if name not in objects:
                _undeclared(f"$.shell.search[{i}]", "Object", name, "this manifest", out)


def connection_as(name: str, declared: Any = None) -> str:
    """STU-I9a. The account that a connection need uses: ``org`` or ``member``.

    A declared ``org`` or ``member`` wins. Else a known connector gives the
    ``scope`` of its row in the connector list (IN-11, the one seam), and an
    unknown name is ``org``. Pure."""
    if declared in CONNECTION_AS:
        return str(declared)
    row = _connector(name) if isinstance(name, str) else None
    return "member" if row is not None and row.get("scope") == "member" else "org"


def connection_item(raw: Any) -> tuple[str, str] | None:
    """STU-I9a. ``(name, as)`` of one item of ``connections``, as written in a
    stored manifest (a text, or an object), or None when it has no name or its `as` is invalid. Pure."""
    if isinstance(raw, str):
        return raw, connection_as(raw)
    if isinstance(raw, Mapping) and isinstance(raw.get("name"), str):
        declared = raw.get("as")
        if declared is not None and declared not in CONNECTION_AS:
            return None  # a stored `as` that the schema refuses fails closed
        return raw["name"], connection_as(raw["name"], declared)
    return None


def connection_scopes(raw: Any) -> tuple[str, ...] | None:
    """STU-I9b-1. The scopes that one item of ``connections`` asks, as written
    in a stored manifest, in order. A text or an object with no ``scopes`` gives
    ``()``. A ``scopes`` that is not a list of text, or is ``null``, gives None,
    and a caller treats None as unmet (fail closed). The strings are kept exactly: no folding of case and
    no trimming. Pure."""
    if not isinstance(raw, Mapping) or "scopes" not in raw:
        return ()
    found = raw["scopes"]
    if not isinstance(found, list) or not all(isinstance(x, str) for x in found):
        return None
    return tuple(found)


def _check_connection_scopes(path: str, scopes: list[str], out: list[ManifestError]) -> None:
    if len(scopes) > MAX_CONNECTION_SCOPES:
        out.append(_err(path, f"A connection names at most {MAX_CONNECTION_SCOPES} scopes. "
                              "Remove the extra ones."))
        return
    for j, scope in enumerate(scopes):
        if not scope or len(scope) > MAX_CONNECTION_SCOPE_CHARS or scope != "".join(scope.split()):
            out.append(_err(f"{path}[{j}]", "A scope is text with no space, and at most "
                                            f"{MAX_CONNECTION_SCOPE_CHARS} characters." + _got(scope)))
    _dupes(scopes, path, "scope", out)


def _check_connections(m: Manifest, out: list[ManifestError]) -> None:
    """STU-I1a. Each name of ``connections`` is ``mcp:<server>`` or a provider
    id (:data:`CONNECTION_NAME_RE`), once each, and at most
    :data:`MAX_CONNECTIONS` of them. The grammar only: IN-11 adds the check
    that the connector list holds the provider.

    STU-I9a: an item can be ``{name, as, scopes}``. ``as`` is checked by the
    schema. ``scopes`` are at most :data:`MAX_CONNECTION_SCOPES` words with no
    space, once each."""
    if len(m.connections) > MAX_CONNECTIONS:
        out.append(_err("$.connections", f"A package names at most {MAX_CONNECTIONS} "
                                         "connections. Remove the extra ones."))
    names = [c if isinstance(c, str) else c.name for c in m.connections]
    for i, name in enumerate(names):
        if not CONNECTION_NAME_RE.fullmatch(name):
            out.append(_err(f"$.connections[{i}]", "A connection is mcp:<server> or a "
                                                    "provider id, such as zoho." + _got(name)))
        item = m.connections[i]
        if not isinstance(item, str) and item.scopes is not None:
            _check_connection_scopes(f"$.connections[{i}].scopes", item.scopes, out)
    _dupes(names, "$.connections", "connection", out)


def _semantic_errors(m: Manifest, catalog: Mapping[str, str] | None,
                     held: Collection[tuple[str, str, str]] = (),
                     package_id: str | None = None) -> list[ManifestError]:
    out: list[ManifestError] = []
    objects = {o.name: {f.key for f in o.fields} for o in m.objects}
    action_ids = {a.id for a in m.actions}

    _check_connections(m, out)
    _dupes([o.name for o in m.objects], "$.objects", "object", out)
    _dupes([a.id for a in m.actions], "$.actions", "action id", out)
    _dupes([v.id for v in m.views], "$.views", "view id", out)
    _dupes([w.id for w in m.workflows], "$.workflows", "workflow id", out)
    _check_objects(m, objects, out, held)
    _check_exports(m, out)
    _check_search(m, out)
    _check_own_exports(m, package_id, out)
    _check_writers(m, out)
    _check_notes_actions(m, out)
    for ai, a in enumerate(m.actions):
        bad = _check_uses(a, f"$.actions[{ai}].uses", objects, catalog)
        if bad:
            out.append(bad)
        _check_set_keys(ai, a, objects, out)
    # The door runs the first action of an id, so the first one wins here too.
    uses_by_id: dict[str, str] = {}
    for a in m.actions:
        uses_by_id.setdefault(a.id, a.uses)
    specs = {o.name: {f.key: f for f in o.fields} for o in m.objects}
    all_uses = {a.uses for a in m.actions}
    object_defs = {o.name: o for o in m.objects}
    for vi, v in enumerate(m.views):
        _check_view(vi, v, objects, action_ids, out, specs=specs, uses=all_uses)
        _check_view_source(vi, v, uses_by_id, catalog, out)
        if v.source and v.source.action:
            out += core_view_problems(vi, v, uses_by_id.get(v.source.action))
        _check_form_inputs(vi, v, uses_by_id, objects, out)
        _check_form_steps(vi, v, object_defs, uses_by_id, out)
        _check_row_actions(vi, v, objects, uses_by_id, catalog, out)
    _check_pages(m, {v.id for v in m.views}, out)
    _check_core_queues(m, out)
    _check_nav(m, out)
    _check_links(m, objects, catalog, out)
    _check_host_fields(m, out)
    if m.extends is not None and m.extends == m.id:
        out.append(_err("$.extends", "A package cannot extend itself. Name the host package."
                        + _got(m.extends)))
    return out


def validate_manifest(doc: Any, *, catalog: Mapping[str, str] | None = None,
                      held: Collection[tuple[str, str, str]] = (),
                      package_id: str | None = None) -> list[ManifestError]:
    """Return every refusal for ``doc``. An empty list means the manifest is valid.

    ``catalog`` maps an action id to its class letter. With ``None``, the
    unknown-action and class X checks do not run. An ``object:`` action is
    checked against the manifest's own objects and is never looked up.

    ``held`` (REL-R4a) holds the ``(object, field key, to)`` triples of the
    stored app whose ``to`` is outside the closed list of targets
    (:func:`held_targets`). A field with the same triple passes the target
    check. A new field or a changed ``to`` gets the refusal. With no
    ``held``, each such target is refused. The caller reads the stored app.

    ``package_id`` (BRAIN-9a) is the UUID of the stored package of ``doc``. With
    it, an ``app:`` action that names this same package is refused.
    """
    if not isinstance(doc, dict):
        return [_err("$", "A manifest is a JSON object.")]
    too_big = _limit_error(doc)
    if too_big:
        return [too_big]
    scanned: list[ManifestError] = []
    _scan(doc, [], scanned)
    skip = {e.path for e in scanned}
    try:
        model = Manifest.model_validate(doc)
    except ValidationError as exc:
        errors = scanned + _structure_errors(exc, skip)
    else:
        errors = scanned + _semantic_errors(model, catalog, held, package_id)
    seen: set[tuple[str, str]] = set()
    unique: list[ManifestError] = []
    for e in errors:
        if (e.path, e.message) not in seen:
            seen.add((e.path, e.message))
            unique.append(e)
    return sorted(unique, key=lambda e: e.path)


def held_targets(doc: Any) -> frozenset[tuple[str, str, str]]:
    """REL-R4a. The ``(object, field key, to)`` triples of the relation fields
    of *doc* whose ``to`` is outside the closed list of targets
    (``studio_fields.off_list_target``). A2 took such a target before REL-R4a.
    The store and the chat tools give the triples of the STORED app to
    :func:`validate_manifest` as ``held``. Pure, and it never raises: a part
    of *doc* with the wrong shape gives no triple."""
    found: set[tuple[str, str, str]] = set()
    objects = doc.get("objects") if isinstance(doc, Mapping) else None
    for o in objects if isinstance(objects, list) else ():
        name = o.get("name") if isinstance(o, Mapping) else None
        fields = o.get("fields") if isinstance(o, Mapping) else None
        if not isinstance(name, str) or not isinstance(fields, list):
            continue
        for f in fields:
            if (isinstance(f, Mapping) and f.get("type") == "relation"
                    and isinstance(f.get("key"), str) and off_list_target(f.get("to"))):
                found.add((name, f["key"], f["to"]))
    return frozenset(found)


def _canonical(value: Any) -> Any:
    """*value* with each zero float written as ``0.0``. A ``jsonb`` number is a
    numeric, and a numeric has no sign of zero, so the store keeps ``-0.0`` as
    ``0.0`` (G1c review round 2). An int stays an int."""
    if isinstance(value, float) and value == 0.0:
        return 0.0
    if isinstance(value, dict):
        return {k: _canonical(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_canonical(v) for v in value]
    return value


def _sorted_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      default=repr)


def manifest_hash(manifest: Any) -> str:
    """The SHA-256 of the canonical JSON of *manifest*: sorted keys, no space,
    each zero float as ``0.0``, UTF-8. Pure, and it never raises (STU-G1c).

    THE one hash of a draft. The package store compares it under its row lock
    (``packages_store.publish_version`` and ``update_manifest``), and the chat
    tools send it as ``based_on`` and key the approval of a plan on it.

    The hash of a manifest that the store took equals the hash of the stored
    manifest. The store keeps a manifest as ``jsonb``, which changes two
    things: it orders the keys in its own way, and it drops the sign of a
    zero. The sorted keys and the written zero cover both. A float keeps its
    shortest decimal text, and the store refuses an exponent, a NaN and a
    float of 10^15 or more (``packages_store.first_bad_value``). Fences: the
    R8 tests a and g of ``test_studio_chat_build_r8.py``.

    **The key ``logo`` is left out (STU-LOGO).** The stamp of the app logo is
    set by the logo route, after a plan card was approved, and by no manifest
    edit. A hash that counted it would void the approved plan and the
    ``based_on`` of an open save each time a logo was made. A manifest with no
    ``logo`` hashes as it did before.

    **The key ``assets`` is left out too (STU-ART)**, for the same reason. The
    places that ask "did anything change" compare ``assets`` themselves
    (``packages_store._same_pictures``)."""
    if isinstance(manifest, dict) and ("logo" in manifest or "assets" in manifest):
        manifest = {k: v for k, v in manifest.items() if k not in ("logo", "assets")}
    text = _sorted_json(manifest)
    if "-0.0" in text:  # only then can a zero have a sign, and the walk is slow (STU-ISO-1)
        text = _sorted_json(_canonical(manifest))
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def validate_shell_manifests(directory: Path | None = None) -> list[ManifestError]:
    """Run :func:`validate_manifest` on every P0 shell file. Return all refusals.

    Each path starts with the file name, so one list names the file and the key.
    The loader (`shell_manifest.py`) stays the strict reader of these files.
    """
    out: list[ManifestError] = []
    for path in sorted((directory or SHELL_DIR).glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        out.extend(
            ManifestError(path=f"{path.name}{e.path[1:]}", message=e.message)
            for e in validate_manifest(doc)
        )
    return out
