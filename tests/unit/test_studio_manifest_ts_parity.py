"""The TypeScript manifest types equal the Python schema (STU-A2).

No code generator exists. ``manifest.ts`` is hand-written and this test holds
it equal to ``studio_manifest.py`` and its exported JSON Schema, as the genUI
lockstep test does for the template catalog.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from acb_common.app_manifests.base import CLASSES
from acb_common.studio_manifest import BLOCKS, FIELD_TYPES, Manifest

ROOT = Path(__file__).resolve().parents[2]
TS = ROOT / "workbench/control_plane/src/lib/studio/manifest.ts"
SCHEMA = ROOT / "packages/acb_common/acb_common/studio_manifest.schema.json"


def _ts() -> str:
    return TS.read_text(encoding="utf-8")


def _union(name: str) -> list[str]:
    m = re.search(rf"export type {name} =(.*?);", _ts(), re.S)
    assert m, f"{name} is missing from manifest.ts"
    return [a or b for a, b in re.findall(r'"([^"]+)"|(\d+)', m.group(1))]


def _interface_keys(name: str) -> set[str]:
    m = re.search(rf"export interface {name} \{{(.*?)\n\}}", _ts(), re.S)
    assert m, f"{name} is missing from manifest.ts"
    return set(re.findall(r"^  (\w+)\??:", m.group(1), re.M))


def test_top_level_keys():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert (
        _interface_keys("StudioManifest") == set(schema["properties"]) == set(Manifest.model_fields)
    )


def test_field_types():
    assert _union("FieldType") == list(FIELD_TYPES)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$defs"]["FieldDef"]["properties"]["type"]["enum"] == list(FIELD_TYPES)


def test_block_names():
    assert _union("BlockName") == list(BLOCKS)
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$defs"]["ViewDef"]["properties"]["block"]["enum"] == list(BLOCKS)


def test_class_letters():
    assert _union("ClassLetter") == list(CLASSES)


def test_studio_version_literal():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert _union("StudioVersion") == [str(schema["properties"]["studio"]["const"])]


def test_nested_interface_keys_match_the_schema():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    pairs = {
        "FieldDef": "FieldDef",
        "ObjectDef": "ObjectDef",
        "ActionDef": "ActionDef",
        "ViewDef": "ViewDef",
        "StepDef": "StepDef",
        "WorkflowDef": "WorkflowDef",
        "Skill": "Skill",
        "Shell": "Shell",
    }
    for ts_name, defn in pairs.items():
        assert _interface_keys(ts_name) == set(schema["$defs"][defn]["properties"]), ts_name


def _interface_types(name: str) -> dict[str, str]:
    """Map each key of an interface to the text of its type."""
    m = re.search(rf"export interface {name} \{{(.*?)\n\}}", _ts(), re.S)
    assert m, f"{name} is missing from manifest.ts"
    return {k: v.strip() for k, v in re.findall(r"^  (\w+)\??:\s*(.*?);", m.group(1), re.M)}


def test_every_schema_def_has_a_ts_interface_with_the_same_keys():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert len(schema["$defs"]) >= 13
    for name, defn in schema["$defs"].items():
        assert _interface_keys(name) == set(defn["properties"]), name


def test_every_ts_interface_is_a_schema_def():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    declared = set(re.findall(r"^export interface (\w+)", _ts(), re.M))
    assert declared - {"StudioManifest", "ManifestError"} == set(schema["$defs"])


def test_typed_union_fields_name_their_union_in_ts():
    """A field that the schema types as an enum is a union in TS, never `string`."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    unions = {
        "FieldDef.type": "FieldType",
        "FormInputDef.type": "FormInputType",
        "ViewDef.block": "BlockName",
        "RuntimeDef.kind": "RuntimeKind",
        "AssetRef.kind": "AssetKind",
        "ExportDef.copy": "true",
        "SearchDef.semantic": "true",
    }
    found = 0
    for name, defn in schema["$defs"].items():
        for key, prop in defn["properties"].items():
            if "enum" in prop or "const" in prop:
                found += 1
                assert _interface_types(name)[key] == unions[f"{name}.{key}"], f"{name}.{key}"
    assert found == len(unions)
    top = _interface_types("StudioManifest")
    assert top["studio"] == "StudioVersion"


def test_connection_need():
    """STU-I9a. The TS `ConnectionNeed` has the keys and the `as` values of the schema."""
    from acb_common.studio_manifest import CONNECTION_AS

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    need = schema["$defs"]["ConnectionNeed"]
    assert _interface_keys("ConnectionNeed") == set(need["properties"])
    assert need["properties"]["as"]["anyOf"][0]["enum"] == list(CONNECTION_AS)
    assert 'as?: "org" | "member" | null;' in _ts()
    assert "connections?: Array<string | ConnectionNeed>;" in _ts()


def test_nav_icons_equal_the_ts_twin():
    from acb_common.studio_manifest import NAV_ICONS

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert _union("NavIcon") == list(NAV_ICONS)
    assert list(schema["$defs"]["NavRow"]["properties"]["icon"]["anyOf"][0]["enum"]) == list(NAV_ICONS)
    arr = re.search(r"export const NAV_ICONS[^=]*= \[(.*?)\];", _ts(), re.S)
    assert arr and re.findall(r'"(\w+)"', arr.group(1)) == list(NAV_ICONS)


def test_nav_interfaces_match_the_schema():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for name in ("NavRow", "NavSection"):
        assert _interface_keys(name) == set(schema["$defs"][name]["properties"]), name
    assert _interface_types("NavRow")["icon"] == "NavIcon | null"


def test_record_interface_and_cap_match_the_schema():
    from acb_common.studio_manifest import MAX_RECORD_TABS

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert _interface_keys("RecordDef") == set(schema["$defs"]["RecordDef"]["properties"])
    assert _interface_types("ObjectDef")["record"] == "RecordDef | null"
    assert _union("RecordTabName") == schema["$defs"]["RecordDef"]["properties"]["tabs"]["items"]["enum"]
    assert schema["$defs"]["RecordDef"]["properties"]["tabs"]["maxItems"] == MAX_RECORD_TABS
    m = re.search(r"export const MAX_RECORD_TABS = (\d+);", _ts())
    assert m and int(m.group(1)) == MAX_RECORD_TABS


def test_nav_count_cap_equals_the_ts_twin():
    from acb_common.studio_manifest import MAX_NAV_COUNTS

    m = re.search(r"export const MAX_NAV_COUNTS\s*=\s*(\d+);", _ts())
    assert m and int(m.group(1)) == MAX_NAV_COUNTS
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$defs"]["NavRow"]["properties"]["count"]["anyOf"][0] == {"type": "boolean"}


def _ts_presets(ts: str) -> dict[str, dict[str, tuple[str, int, bool]]]:
    """Read `PRESET_REGIONS` of the twin, one preset at a time, with `LIST_DETAIL` resolved."""
    region = re.compile(r'(\w+): \{ block: "(\w+)", cap: (\d+), required: (true|false) \}')

    def regions(text: str) -> dict[str, tuple[str, int, bool]]:
        return {m[1]: (m[2], int(m[3]), m[4] == "true") for m in region.finditer(text)}

    shared = ts[ts.index("const LIST_DETAIL") : ts.index("export const PRESET_REGIONS")]
    out: dict[str, dict[str, tuple[str, int, bool]]] = {}
    body = ts[ts.index("export const PRESET_REGIONS") : ts.index("export const REGION_NAMES")]
    body = body.split("= {", 1)[1]
    for name in re.findall(r"^  (\w+): ", body, re.M):
        start = body.index(f"\n  {name}: ") + 1
        nxt = re.search(r"\n  \w+: ", body[start + 3 :])
        chunk = body[start : start + 3 + nxt.start()] if nxt else body[start:]
        out[name] = regions(shared) if "LIST_DETAIL" in chunk else regions(chunk)
    return out


def test_the_page_presets_equal_the_typescript_twin():
    from acb_common.studio_manifest import LAYOUTS, PRESET_REGIONS

    ts = TS.read_text(encoding="utf-8")
    m = re.search(r"export const LAYOUTS = \[(.*?)\] as const", ts, re.S)
    assert m and re.findall(r'"([a-z_]+)"', m.group(1)) == list(LAYOUTS)
    assert _ts_presets(ts) == PRESET_REGIONS


def test_the_logic_form_types_and_caps_equal_the_ts_twin():
    """STU task 4848. The input types, the caps and the client key name of a form of a
    logic action are the same in `manifest.ts` and `studio_manifest.py`."""
    from acb_common import studio_manifest as sm

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert _union("FormInputType") == list(sm.FORM_INPUT_TYPES)
    assert schema["$defs"]["FormInputDef"]["properties"]["type"]["enum"] == list(sm.FORM_INPUT_TYPES)
    for name in ("MAX_FORM_INPUTS", "MAX_LINE_FIELDS", "MAX_FORM_LINES", "MAX_WHEN_VALUES"):
        m = re.search(rf"export const {name} = (\d+);", _ts())
        assert m and int(m.group(1)) == getattr(sm, name), name
    assert f'export const FORM_KEY = "{sm.FORM_KEY}";' in _ts()
    assert schema["$defs"]["LinesDef"]["properties"]["max"]["maximum"] == sm.MAX_FORM_LINES
    assert _interface_types("ViewDef")["lines"] == "LinesDef | null"
    assert _interface_types("ViewDef")["inputs"] == "FormInputDef[]"


def test_the_row_action_caps_equal_the_ts_twin():
    """STU task 4849. The caps of the row actions of a table view are the same in
    `manifest.ts`, `studio_manifest.py` and the schema file."""
    from acb_common import studio_manifest as sm

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for name in ("MAX_ROW_ACTIONS", "MAX_ROW_ARGS", "MAX_ROW_FIXED", "MAX_FIXED_CHARS"):
        m = re.search(rf"export const {name} = (\d+);", _ts())
        assert m and int(m.group(1)) == getattr(sm, name), name
    assert schema["$defs"]["ViewDef"]["properties"]["row_actions"]["maxItems"] == sm.MAX_ROW_ACTIONS
    assert schema["$defs"]["RowActionDef"]["properties"]["args"]["maxProperties"] == sm.MAX_ROW_ARGS
    assert _interface_types("ViewDef")["row_actions"] == "RowActionDef[]"
    assert schema["$defs"]["RowActionDef"]["properties"]["fixed"]["maxProperties"] == sm.MAX_ROW_FIXED
    m = re.search(r"export const ROW_RESERVED_NAMES = \[(.*?)\]", _ts(), re.S)
    assert m and set(re.findall(r'"([a-z_]+)"', m.group(1))) == set(sm.ROW_RESERVED_NAMES)


def test_the_row_action_words_equal_the_ts_twin():
    """OPM-1e-4. The question text cap and the two keys of the question are the same in
    `manifest.ts`, `studio_manifest.py` and the schema file."""
    from acb_common import studio_manifest as sm

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    m = re.search(r"export const MAX_CONFIRM_TEXT_CHARS = (\d+);", _ts())
    assert m and int(m.group(1)) == sm.MAX_CONFIRM_TEXT_CHARS
    props = schema["$defs"]["RowActionDef"]["properties"]
    assert props["confirm_text"]["anyOf"][0]["maxLength"] == sm.MAX_CONFIRM_TEXT_CHARS
    assert {"subject", "confirm_text"} <= _interface_keys("RowActionDef") == set(props)
    assert _interface_types("RowActionDef")["subject"] == "string | null"
    assert _interface_types("RowActionDef")["confirm_text"] == "string | null"


def test_the_form_step_caps_equal_the_ts_twin():
    """STU-LY-5a. The caps of the steps of a form view are the same in `manifest.ts`,
    `studio_manifest.py` and the schema file."""
    from acb_common import studio_manifest as sm

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    for name in ("MAX_FORM_STEPS", "MAX_STEP_TITLE"):
        m = re.search(rf"export const {name} = (\d+);", _ts())
        assert m and int(m.group(1)) == getattr(sm, name), name
    steps = schema["$defs"]["ViewDef"]["properties"]["steps"]["anyOf"][0]
    assert steps["maxItems"] == sm.MAX_FORM_STEPS and steps["minItems"] == 1
    assert schema["$defs"]["StepDef"]["properties"]["title"]["maxLength"] == sm.MAX_STEP_TITLE
    assert _interface_types("ViewDef")["steps"] == "StepDef[] | null"


def test_the_bulk_cap_equals_the_ts_twin():
    """STU-LY-2b. The most bulk actions of a page, in `manifest.ts`, `studio_manifest.py` and the
    schema file."""
    from acb_common.studio_manifest import MAX_BULK_ACTIONS

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$defs"]["PageDef"]["properties"]["bulk"]["maxItems"] == MAX_BULK_ACTIONS
    m = re.search(r"export const MAX_BULK_ACTIONS = (\d+);", _ts())
    assert m and int(m.group(1)) == MAX_BULK_ACTIONS
    assert _interface_types("PageDef")["bulk"] == "string[]"


def test_the_search_opt_in_equals_the_ts_twin():
    """BRAIN-10a. The keys, the most fields and the field types of `objects[].search`. The refusals of the
    two twins share `tests/fixtures/studio_search_meaning_cases.json`."""
    from acb_common.studio_manifest import MAX_SEARCH_FIELDS, SEARCH_FIELD_TYPES

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    fields = schema["$defs"]["SearchDef"]["properties"]["fields"]
    assert (fields["minItems"], fields["maxItems"]) == (1, MAX_SEARCH_FIELDS)
    m = re.search(r"export const MAX_SEARCH_FIELDS = (\d+);", _ts())
    assert m and int(m.group(1)) == MAX_SEARCH_FIELDS
    assert _interface_types("ObjectDef")["search"] == "SearchDef | null"
    twin = (TS.parent / "draftProblems.ts").read_text(encoding="utf-8")
    m = re.search(r"const SEARCH_FIELD_TYPES = \[(.*?)\]", twin)
    assert m and set(re.findall(r'"(\w+)"', m.group(1))) == SEARCH_FIELD_TYPES
