"""The outside kit of a Studio app (ONE-6, task 5278, ``ai_studio.md`` §6.5). R7: this file is the fence.

The kit is a zip that ``acb_playbook.kit_zip.build_studio_kit_zip`` builds. Its
schemas are cut from the live manifest schema that ``studio_describe`` serves.
Its ``AGENTS.md`` is the playbook topic ``studio-app``, which ``read_playbook``
serves too. Database-free: nothing here reads a table.

Mutations, each turns a named test red:

* O1. ``studio_file_schemas`` copies ``PageDef`` from a file and not from the live
  schema: ``test_a_change_of_the_live_schema_changes_the_kit``.
* O2. A hand edit of ``studio_kit/types/ui-kit.d.ts``:
  ``test_the_static_files_ship_as_committed`` keeps the zip honest, and the vitest
  ``kitFiles.test.ts`` fails on the stale file.
* O3. ``AGENTS.md`` drops the words of rule 14: ``test_agents_md_names_the_guardrails``.
* O4. ``_zip`` stamps the time of the build: ``test_the_zip_is_deterministic``.
* O5. ``require_studio_kit`` returns at once: ``test_the_route_is_dark_by_default``.
* O6. The topic file moves out of ``content/``: ``test_read_playbook_serves_the_topic``.

STU-STORE-3 (task 5574) adds the runtime of a code-first screen:

* O7. A library joins ``SCREEN_VENDOR_IMPORTS`` and nobody runs the script: the vitest
  ``kitFiles.test.ts`` fails on ``screen_imports.json``, and
  ``test_the_libraries_of_agents_md_equal_screen_imports_json`` holds AGENTS.md to the file.
* O8. ``studio_package`` drops a type package: ``test_the_kit_package_pins_each_library``.
* O9. ``studio_examples`` copies a folder by hand, or drops a reference app: ``test_each_example_is_the_split_of_its_draft``.
* O10. An example screen imports ``lodash``: ``test_each_example_passes_the_import_check``.
* O11. The topic says "Prebuilt first" again: ``test_agents_md_teaches_code_first_and_no_stale_rule``.

PR 4172 review P1-2, the kit follows the contract of the org that downloads it:

* O12. ``build_studio_files`` stamps one fact for each org: ``test_the_kit_holds_the_stamp_of_the_org``.
* O13. The route stamps the zip from the request, or not at all:
  ``test_the_route_stamps_the_contract_of_the_session_org``.

STU-MAPS MAPS-4 (task 6252), the maps of the org:

* O14. ``build_studio_files`` drops ``maps = bool(code_first and maps)``, or a map part goes to each org:
  ``test_the_map_parts_follow_the_facts_of_the_org``.
* O15. ``maps_section`` writes its own rule: ``test_agents_md_holds_the_one_map_rule``.
* O16. The route drops ``maps_on``: ``test_the_route_stamps_the_map_facts_of_the_session_org``.
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant
from acb_common.studio_folder import join_folder, split_folder
from acb_common.studio_manifest import Manifest
from acb_playbook import build_studio_kit_zip, load_topic
from acb_playbook.kit_zip import (
    APP_ELSEWHERE,
    DATA_EXTRA,
    KIT_STAMP,
    LIBRARIES_MARKER,
    STUDIO_CHECK_SCRIPT,
    STUDIO_EXAMPLES_DIR,
    STUDIO_KIT_DIR,
    STUDIO_SCHEMAS,
    STUDIO_TEST_SCRIPT,
    build_studio_files,
    libraries_section,
    order_schema,
    screen_imports,
    studio_readme_name,
)
from acb_skills.studio_tools import studio_describe

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "project-docs/specs/ai_studio.md"
ORG = "11111111-1111-4111-8111-111111111111"


def _describe() -> dict:
    """The live schema, as ``studio_describe`` serves it."""
    out = asyncio.run(studio_describe("manifest"))
    assert out["ok"] is True, out
    return out["schema"]


def _kit_schemas(files: dict[str, bytes] | None = None) -> dict[str, dict]:
    files = files if files is not None else build_studio_files(code_first=True)
    return {p: json.loads(files[p]) for p in STUDIO_SCHEMAS}


# ── (i) the schemas are the live schema ───────────────────────────────────


def test_the_kit_holds_one_schema_for_each_json_file_of_the_folder():
    assert set(STUDIO_SCHEMAS.values()) == {
        "app.json", "data/<object>.json", "pages/<name>.page.json", "workflows/<name>.json",
    }
    assert set(_kit_schemas()) == set(STUDIO_SCHEMAS)


def test_each_def_of_each_schema_equals_the_live_def():
    live = _describe()
    for path, schema in _kit_schemas().items():
        for name, part in schema.get("$defs", {}).items():
            assert part == live["$defs"][name], f"{path}: $defs/{name} is not the live def"


def test_the_page_and_workflow_schemas_are_the_live_defs():
    live = _describe()
    kit = _kit_schemas()
    for path, name in (("schemas/page.schema.json", "PageDef"), ("schemas/workflow.schema.json", "WorkflowDef")):
        body = {k: v for k, v in kit[path].items() if k not in {"$schema", "$comment", "$defs"}}
        assert body == live["$defs"][name], path


def test_the_app_schema_is_the_live_root_without_the_file_keys():
    live = _describe()
    app = _kit_schemas()["schemas/app.schema.json"]
    want = {k: v for k, v in live["properties"].items() if k not in APP_ELSEWHERE}
    # STU-STORE-3: the folder key ``order`` (studio_folder rule 1) is the one key that the live root lacks.
    assert app["properties"] == {**want, "order": order_schema()}
    assert app["additionalProperties"] == live["additionalProperties"]
    assert app["required"] == [k for k in live["required"] if k not in APP_ELSEWHERE]
    assert "studio" in app["properties"], "app.json pins the version of the Studio contract"


def test_the_data_schema_is_the_live_object_with_its_views_and_actions():
    live = _describe()
    data = _kit_schemas()["schemas/data.schema.json"]
    obj = live["$defs"]["ObjectDef"]
    assert data["properties"] == {**obj["properties"], **{k: live["properties"][k] for k in DATA_EXTRA}}
    assert data["required"] == obj["required"]


def test_each_ref_of_a_schema_resolves_inside_it():
    for path, schema in _kit_schemas().items():
        refs = set(re.findall(r'"#/\$defs/([A-Za-z0-9_]+)"', json.dumps(schema)))
        assert refs <= set(schema.get("$defs", {})), f"{path} names a def that it does not hold"


def test_a_change_of_the_live_schema_changes_the_kit(monkeypatch):
    before = _kit_schemas()
    live = Manifest.model_json_schema()
    changed = copy.deepcopy(live)
    changed["$defs"]["PageDef"]["properties"]["drift_probe"] = {"type": "string"}
    monkeypatch.setattr(Manifest, "model_json_schema", classmethod(lambda cls, *a, **k: copy.deepcopy(changed)))
    assert "drift_probe" in _describe()["$defs"]["PageDef"]["properties"]
    after = _kit_schemas()
    assert "drift_probe" in after["schemas/page.schema.json"]["properties"]
    assert after["schemas/page.schema.json"] != before["schemas/page.schema.json"]


def test_the_schemas_accept_the_parts_of_each_template():
    jsonschema = pytest.importorskip("jsonschema")
    schemas = _kit_schemas()
    seen = 0
    for path in sorted((ROOT / "packages/acb_common/acb_common/studio_templates").rglob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or doc.get("studio") != 1:
            continue
        seen += 1
        jsonschema.validate({k: v for k, v in doc.items() if k not in APP_ELSEWHERE}, schemas["schemas/app.schema.json"])
        for part, key in (("data", "objects"), ("page", "pages"), ("workflow", "workflows")):
            for item in doc.get(key, []):
                jsonschema.validate(item, schemas[f"schemas/{part}.schema.json"])
    assert seen, "no template was checked"


def test_the_schemas_are_not_files_of_the_repo():
    # A schema made at build time cannot drift by a hand edit, because no copy exists.
    assert not list(STUDIO_KIT_DIR.rglob("*.schema.json"))


def test_the_static_files_ship_as_committed():
    files = build_studio_files(code_first=True)
    for path in sorted(p for p in STUDIO_KIT_DIR.rglob("*") if p.is_file() and p.suffix in {".ts", ".json", ".mjs"}):
        rel = path.relative_to(STUDIO_KIT_DIR).as_posix()
        assert files[rel] == path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8"), rel
    for rel in ("types/cc.d.ts", "types/ui-kit.d.ts", "mock/door.ts", "check/screen-compile.mjs"):
        assert files[rel].startswith(b"// Made by workbench/control_plane/scripts/build-studio-kit.mjs"), rel
    assert json.loads(files["screen_imports.json"])["$comment"].startswith(
        "Made by workbench/control_plane/scripts/build-studio-kit.mjs")


def test_the_mock_door_is_the_copy_of_the_app_source():
    src = ROOT / "workbench/control_plane/src/lib/studio/outsideKit/mockDoor.ts"
    kit = (STUDIO_KIT_DIR / "mock/door.ts").read_text(encoding="utf-8")
    assert kit.endswith(src.read_text(encoding="utf-8").replace("\r\n", "\n"))


# ── (ii) AGENTS.md names the guardrails ───────────────────────────────────

#: Rule number -> the words of the rule in the table of §19.10.
GUARDRAILS = {
    8: "Code reads and writes with the rights of the viewer, never of the author",
    11: "AI output on a restricted field is always a suggestion that a person accepts",
    14: "Host functions are the only way out",
    15: "never a bundle that a browser sent",
    18: "Member code runs only in the off-box sandbox (server code) or in the viewer's browser (screens)",
}


def _spec_rule(number: int) -> str:
    text = SPEC.read_text(encoding="utf-8")
    table = text[text.index("### 19.10"):]
    row = re.search(rf"^\| {number} \| (.+?) \|", table, re.M)
    assert row, f"§19.10 has no rule {number}"
    return row.group(1).replace("**", "")


@pytest.mark.parametrize("number", sorted(GUARDRAILS))
def test_agents_md_names_the_guardrails(number):
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8").replace("**", "")
    words = GUARDRAILS[number]
    assert words in _spec_rule(number), f"rule {number} changed in the spec. Update the kit and this test."
    assert f"Rule {number}." in agents
    assert words in agents


def test_agents_md_points_to_the_table_and_holds_the_folder_and_the_rules():
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8")
    assert "section 19.10" in agents
    for path in ("app.json", "data/<object>.json", "pages/<name>.page.json", "pages/<name>/index.tsx",
                 "logic/*", "workflows/<name>.json", "skill/SKILL.md", "AGENTS.md"):
        assert f"`{path}`" in agents, path
    for words in ("Code first", "window.cc", "fetch", "@cc/ui/blocks", "Icon", "light mode",
                  "compact density", "changed accent", "beside its neighbour", "Build outside Studio"):
        assert words in agents, words


def test_agents_md_teaches_code_first_and_no_stale_rule():
    """STU-STORE-3: the kit teaches the runtime of Mira's code-first rules (``_STUDIO_CODE_FIRST_RULES``)."""
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8")
    for heading in ("## Code first", "## No ceiling", "## The folder", "## The libraries", "## The UI kit",
                    "## The house pattern", "## The design bar", "## The door", "## The examples",
                    "## Plug it in"):
        assert heading in agents, heading
    for words in ('"block": "code"', "KanbanBoard", "RecordPanel", "ViewSwitcher", "FilterBar", "CalendarMonth",
                  "chartTheme", "Timeline", "Stepper", "AppShell", "bg-primary/10", "npm run check",
                  "studio_check", "studio_push", "studio_pull", "studio_url", "Upload an app folder",
                  "{data: {...}}"):
        assert words in agents, words
    for stale in ("Prebuilt first", "three.js", "`pages/<name>.tsx`", "Import no other package",
                  "only where no ready block fits", LIBRARIES_MARKER):
        assert stale not in agents, stale


def _kit_exports() -> set[str]:
    text = (STUDIO_KIT_DIR / "types/ui-kit.d.ts").read_text(encoding="utf-8")
    return set(re.findall(r"^export declare (?:function|const) ([A-Za-z]+)", text, re.M))


def test_each_kit_part_that_agents_md_names_is_an_export_of_the_kit():
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8")
    section = agents[agents.index("## The UI kit"):agents.index("## The house pattern")]
    names = set(re.findall(r"`([A-Za-z]+)`", section))
    assert {"KanbanBoard", "DataTable", "useToast", "chartTheme"} <= names
    assert names <= _kit_exports(), sorted(names - _kit_exports())


def test_the_kit_parts_of_agents_md_name_each_part_of_mira():
    """Mira's rules and the kit name the same parts, so the two never teach two kits."""
    from acb_skills.tool_packs import _STUDIO_CODE_FIRST_RULES

    rules = _STUDIO_CODE_FIRST_RULES[_STUDIO_CODE_FIRST_RULES.index("- THE KIT"):_STUDIO_CODE_FIRST_RULES.index("- HOUSE PATTERN")]
    # The rules are the code-first rules, so the kit is the kit of a code-first org (PR 4172 review P1-2).
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8")
    roots = {n for n in re.findall(r"\b([A-Z][A-Za-z]+|useToast|chartTheme)\b", rules) if n in _kit_exports()}
    # A part such as CardHeader belongs to Card, so AGENTS.md names its root.
    missing = {n for n in roots if f"`{n}`" not in agents and not any(
        n.startswith(r) and f"`{r}`" in agents for r in ("Card", "Table", "Dialog", "Sheet", "Select", "Tabs",
                                                        "Alert", "Avatar", "DropdownMenu", "Tooltip"))}
    assert not missing, sorted(missing)


# ── (v) the libraries and the package (STU-STORE-3) ───────────────────────


def test_the_libraries_of_agents_md_equal_screen_imports_json():
    agents = build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8")
    imports = screen_imports()
    assert libraries_section(imports) in agents
    rows = re.findall(r"^\| `([^`]+)` \| ([0-9][^ |]*) \| ([^|]*) \| (.*) \|$", agents, re.M)
    got = [{"spec": spec, "version": version, "needs": re.findall(r"`([^`]+)`", needs), "use": use}
           for spec, version, needs, use in rows]
    assert got == imports["vendors"]
    for spec in imports["runtime"]:
        assert f"`{spec}`" in agents, spec
    assert imports["compiler"] in agents


def test_the_kit_package_pins_each_library():
    files = build_studio_files(code_first=True)
    package = json.loads(files["package.json"])
    imports = screen_imports()
    dev = package["devDependencies"]
    # STU-LIB-2: `motion/react` is a subpath, so the kit pins its package.
    vendors = {"/".join(v["spec"].split("/")[: 2 if v["spec"].startswith("@") else 1]): v["version"]
               for v in imports["vendors"]}
    for spec, version in vendors.items():
        assert dev[spec] == version, spec
        assert re.fullmatch(r"\d+\.\d+\.\d+", version), f"{spec} is not pinned"
    types = {k for k in dev if k.startswith("@types/")}
    assert {"@types/three", "@types/papaparse", "@types/qrcode", "@types/react",
            "@types/react-dom"} == types
    tools = {"react", "react-dom", "typescript", "esbuild"}
    assert set(dev) == set(vendors) | types | tools
    assert dev["esbuild"] == imports["compiler"].split("@")[-1]
    assert package["scripts"] == {"check": STUDIO_CHECK_SCRIPT, "test": STUDIO_TEST_SCRIPT}
    assert "check/screen-compile.mjs" in files
    assert STUDIO_TEST_SCRIPT.split()[-1] in files


def test_the_tsconfig_checks_each_screen_of_pages():
    tsconfig = json.loads(build_studio_files(code_first=True)["tsconfig.json"])
    assert {"pages/**/*.ts", "pages/**/*.tsx"} <= set(tsconfig["include"])
    assert not any(p.startswith(("screens/", "examples/")) for p in tsconfig["include"])


# ── (vi) the examples (STU-STORE-3) ───────────────────────────────────────


def _examples() -> dict[str, dict[str, str]]:
    files = build_studio_files(code_first=True, maps=True)  # with maps, so the kit holds every example
    out: dict[str, dict[str, str]] = {}
    for path, body in files.items():
        if path.startswith("examples/"):
            _, slug, rest = path.split("/", 2)
            out.setdefault(slug, {})[rest] = body.decode("utf-8")
    return out


def test_the_zip_holds_the_examples_with_a_code_screen():
    """The three first examples (one with a map), and each reference app of task 5554 (thirteen in all at most)."""
    from acb_common import studio_templates

    examples = _examples()
    assert 2 <= len(examples) <= 13, sorted(examples)
    assert set(studio_templates.CODE_TEMPLATE_IDS) <= set(examples), sorted(examples)
    with zipfile.ZipFile(BytesIO(build_studio_kit_zip(code_first=True, maps=True))) as zf:
        names = set(zf.namelist())
    for slug, folder in examples.items():
        assert {"app.json", "skill/SKILL.md"} <= set(folder), slug
        assert any(p.startswith("data/") for p in folder), slug
        screens = [p for p in folder if re.fullmatch(r"pages/[a-z][a-z0-9_-]*/index\.tsx", p)]
        assert screens, slug
        app = json.loads(folder["app.json"])
        code = [v["screen"] for v in app.get("views", []) if v.get("block") == "code"]
        assert sorted(f"pages/{n}/index.tsx" for n in code) == sorted(screens), slug
        assert {f"examples/{slug}/{p}" for p in folder} <= names


def test_each_example_is_the_split_of_its_draft():
    from acb_common import studio_templates

    examples = _examples()
    drafts: dict[str, tuple[dict, dict[str, str]]] = {}
    for root in sorted(p for p in STUDIO_EXAMPLES_DIR.iterdir() if p.is_dir()):
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        files = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
                 for p in (root / "screens").rglob("*") if p.is_file()}
        drafts[root.name] = (manifest, files)
    # Task 5554: a reference app is the draft that the template install saves, with no copy in the kit folder.
    for tid in sorted(studio_templates.CODE_TEMPLATE_IDS):
        drafts[tid] = (studio_templates.get_template(tid), studio_templates.get_template_files(tid))
    assert set(drafts) == set(examples)
    for name, (manifest, files) in drafts.items():
        assert examples[name] == split_folder(manifest, files), name
        joined, stored, problems = join_folder(examples[name])
        assert problems == [], (name, problems)
        assert stored == files and joined == manifest, name


def test_each_example_validates_against_the_kit_schemas():
    jsonschema = pytest.importorskip("jsonschema")
    schemas = _kit_schemas()
    for slug, folder in _examples().items():
        jsonschema.validate(json.loads(folder["app.json"]), schemas["schemas/app.schema.json"])
        checked = 0
        for path, body in folder.items():
            for prefix, schema in (("data/", "data"), ("workflows/", "workflow")):
                if path.startswith(prefix) and path.endswith(".json"):
                    jsonschema.validate(json.loads(body), schemas[f"schemas/{schema}.schema.json"])
                    checked += 1
            if path.endswith(".page.json"):
                jsonschema.validate(json.loads(body), schemas["schemas/page.schema.json"])
                checked += 1
        assert checked, slug


def test_each_example_passes_the_import_check():
    from gateway.studio.screen_imports import import_sites, screen_import_problems

    for slug, folder in _examples().items():
        _, stored, _ = join_folder(folder)
        assert screen_import_problems(stored, code_first=True, maps=True) == [], slug
        specs = {site.spec for text in stored.values() for site in import_sites(text)}
        assert "@cc/ui/blocks" in specs, slug
        # P1-2: off the code-first fact, the check refuses each library, as the topic says.
        off = screen_import_problems(stored, code_first=False)
        every_library = screen_imports()["vendors"] + screen_imports()["dark_vendors"]
        libraries = sorted(specs & {v["spec"] for v in every_library})
        assert [p["message"].split('"')[1] for p in off] == libraries, slug
    # One example shows a library of the list, and a second file of its screen.
    every = {site.spec for f in _examples().values() for p, t in f.items() if p.endswith((".ts", ".tsx"))
             for site in import_sites(t)}
    assert every & {v["spec"] for v in screen_imports()["vendors"]}
    assert "./status" in every


def test_the_kit_holds_the_stamp_of_the_org():
    """P1-2: ``kit.json`` holds ``codeFirst`` of the org. It is the one file of
    the kit that differs between the two orgs, with the sums."""
    on, off = build_studio_files(code_first=True), build_studio_files(code_first=False)
    assert json.loads(on[KIT_STAMP])["codeFirst"] is True
    assert json.loads(off[KIT_STAMP])["codeFirst"] is False
    assert {p for p in on if on[p] != off.get(p)} == {KIT_STAMP, "SHA256SUMS"}
    assert set(on) == set(off)
    for files in (on, off):
        readme = files[studio_readme_name()].decode("utf-8")
        assert KIT_STAMP in readme and "installMockDoor(rows, globalThis, kit)" in readme
        agents = files["AGENTS.md"].decode("utf-8")
        assert "`kit.json`" in agents and "`codeFirst` is `false`" in agents
    with pytest.raises(TypeError):
        build_studio_files()  # each caller picks the contract


def test_the_map_parts_follow_the_facts_of_the_org():
    """MAPS-4. The map facts are off without ``codeFirst``, and the routes need the maps. Off, the prose, the package
    and the examples name no map. The made files (types, mock, check) are the same for each org."""
    off, on = build_studio_files(code_first=True), build_studio_files(code_first=True, maps=True)
    assert {"types/maps.d.ts", "types/cc.d.ts", "mock/mapMock.ts"} <= set(on)
    example = {p for p in on if p.startswith("examples/site-routes/")}
    assert "examples/site-routes/pages/routes/index.tsx" in example
    assert set(on) - set(off) == example
    assert {p for p in off if off[p] != on[p]} == {KIT_STAMP, "AGENTS.md", "package.json", "SHA256SUMS"}
    for path in ("AGENTS.md", "package.json"):
        assert b"maplibre" not in off[path] and b"@cc/ui/maps" not in off[path] and b"MapView" not in off[path], path
    package = json.loads(on["package.json"])["devDependencies"]
    engine = {v["spec"]: v["version"] for v in screen_imports()["dark_vendors"] if v.get("source") != "kit"}
    assert {k: v for k, v in package.items() if k not in json.loads(off["package.json"])["devDependencies"]} == engine
    assert "@cc/ui/maps" not in package, "the map part is no npm package"
    assert json.loads(on["tsconfig.json"])["compilerOptions"]["paths"]["@cc/ui/maps"] == ["./types/maps.d.ts"]
    # The off twins: each one is the kit of an org with no map.
    assert build_studio_files(code_first=True, maps_route=True) == off
    assert build_studio_files(code_first=False, maps=True, maps_route=True) == build_studio_files(code_first=False)

    # MAPS-3b (task 6452): the place fact needs the maps, and it does not need the routes.
    assert build_studio_files(code_first=True, maps_place=True) == off
    placed = build_studio_files(code_first=True, maps=True, maps_place=True)
    assert set(placed) == set(on)
    assert {p for p in on if on[p] != placed[p]} == {KIT_STAMP, "AGENTS.md", "SHA256SUMS"}
    for files, want in ((off, False), (on, False), (placed, True)):
        assert json.loads(files[KIT_STAMP])["mapsPlace"] is want
        assert (b"PlaceSearch" in files["AGENTS.md"]) is want

    def facts(**kw) -> tuple[bool, bool, bool]:
        stamp = json.loads(build_studio_files(**kw)[KIT_STAMP])
        return stamp["codeFirst"], stamp["maps"], stamp["mapsRoute"]

    assert facts(code_first=True) == (True, False, False)
    assert facts(code_first=True, maps=True) == (True, True, False)
    assert facts(code_first=True, maps=True, maps_route=True) == (True, True, True)


def test_agents_md_holds_the_one_map_rule():
    """MAPS-4: the text of the rule, from the one constant that MAPS-1b-iii gives to Mira too."""
    from acb_common.studio_map_rules import STUDIO_MAP_RULES

    agents = build_studio_files(code_first=True, maps=True)["AGENTS.md"].decode("utf-8")
    assert agents.count(STUDIO_MAP_RULES.strip()) == 1
    assert len(STUDIO_MAP_RULES.split()) <= 80, "MAPS-1b D4: the rule holds at most 80 words"
    types = (STUDIO_KIT_DIR / "types/maps.d.ts").read_text(encoding="utf-8")
    for name in ("MapView", "useRoute", "RouteSummary"):
        assert f"`{name}" in STUDIO_MAP_RULES and f"export declare function {name}(" in types, name
    for prop in ("label", "height", "markers", "fit", "onMarkerClick", "routes"):
        assert f"`{prop}" in STUDIO_MAP_RULES and re.search(rf"^    {prop}\??: ", types, re.M), prop


def test_agents_md_holds_the_one_place_rule_for_an_org_with_places():
    """MAPS-3b D9: the second text, with its own cap. Each name of it is an export of the kit types."""
    from acb_common.studio_map_rules import STUDIO_MAP_RULES, STUDIO_PLACE_RULES

    agents = build_studio_files(code_first=True, maps=True, maps_place=True)["AGENTS.md"].decode("utf-8")
    assert agents.count(STUDIO_PLACE_RULES.strip()) == 1 and agents.count(STUDIO_MAP_RULES.strip()) == 1
    assert len(STUDIO_PLACE_RULES.split()) <= 70
    types = (STUDIO_KIT_DIR / "types/maps.d.ts").read_text(encoding="utf-8")
    for name in ("PlaceSearch", "placeMarker", "placeView"):
        assert name in STUDIO_PLACE_RULES and f"export declare function {name}(" in types, name
    assert re.search(r"^    onPick: ", types, re.M)
    lane = (STUDIO_KIT_DIR / "types/cc.d.ts").read_text(encoding="utf-8")
    assert "place?(request: PlaceRequest): Promise<PlaceAnswer>;" in lane


def test_claude_md_and_gemini_md_point_to_agents_md():
    files = build_studio_files(code_first=True)
    assert files["CLAUDE.md"] == b"@AGENTS.md\n"
    gemini = files["GEMINI.md"].decode("utf-8")
    assert "AGENTS.md" in gemini and "Rule 8" not in gemini


# ── (iii) the zip is deterministic and holds no secret ────────────────────


def test_the_zip_is_deterministic():
    one, two = build_studio_kit_zip(code_first=True), build_studio_kit_zip(code_first=True)
    assert one == two
    with zipfile.ZipFile(BytesIO(one)) as zf:
        assert zf.namelist() == sorted(zf.namelist())
        assert {i.date_time for i in zf.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_the_sums_match_the_files():
    import hashlib
    files = build_studio_files(code_first=True)
    for line in files["SHA256SUMS"].decode("utf-8").splitlines():
        digest, path = line.split("  ", 1)
        assert hashlib.sha256(files[path]).hexdigest() == digest, path


_SECRET = re.compile(
    r"(?i)(bearer\s+[a-z0-9._-]{12,}|sk-[a-z0-9]{12,}|api[_-]?key\s*[:=]\s*['\"][^'\"]+|"
    r"password\s*[:=]\s*['\"][^'\"]+|postgres(ql)?://|redis://|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


def test_the_zip_holds_no_token_no_address_and_no_org_data():
    with zipfile.ZipFile(BytesIO(build_studio_kit_zip(code_first=True, maps=True, maps_route=True, maps_place=True))) as zf:
        for name in zf.namelist():
            text = zf.read(name).decode("utf-8")
            assert not _SECRET.search(text), f"{name} holds a secret or an id"
            assert "mcp.metorite.com" not in text, name
            assert "HathiLabs" not in text and "Fracktal" not in text, name


# ── (iv) read_playbook serves the topic ───────────────────────────────────


def test_read_playbook_serves_the_topic():
    from agent_edge import tools

    topic = load_topic("studio-app")
    assert topic is not None and topic.audience == "agent"
    ctx = SimpleNamespace(caller=SimpleNamespace(lookup=SimpleNamespace(organization_id=ORG)))
    out = asyncio.run(tools._read_playbook(ctx, {"topic": "studio-app"}))
    body = out["topic"]["body"]
    text = body["untrusted_text"] if isinstance(body, dict) else body
    assert "Build outside Studio" in text
    # STU-STORE-3: the kit puts the libraries of screen_imports.json in place of the marker line.
    assert topic.body.count(LIBRARIES_MARKER) == 1
    want = topic.body.rstrip().replace(LIBRARIES_MARKER, libraries_section()) + "\n"
    assert build_studio_files(code_first=True)["AGENTS.md"].decode("utf-8") == want


# ── (v) The read of a connected server is dark for each org (CONN-1) ───────

_CONN_HEAD = "### Read from a connected server"
_OTHER_ORG = "22222222-2222-4222-8222-222222222222"


def _names_connections(text: str) -> bool:
    return "connected server" in text or "mcp:erp" in text or "studio-kit:connection-reads" in text


def test_each_reader_of_the_topic_drops_the_connection_part_by_default():
    """Mutation: make ``connections`` True by default, or keep the marker. Red.
    The text with the part taken out is the text of before CONN-1."""
    from acb_common.studio_connection_rules import CONNECTION_MARKER, connection_section
    from acb_playbook import load_all

    on = next(t for t in load_all(connections=True) if t.slug == "studio-app")
    off = load_topic("studio-app")
    assert not _names_connections(off.body)
    assert not any(_names_connections(t.body) for t in load_all())
    assert on.body.count(_CONN_HEAD) == 1 and CONNECTION_MARKER not in on.body
    assert on.body.replace(connection_section() + "\n\n", "") == off.body
    assert on.version == off.version


def test_the_kit_holds_the_connection_part_only_when_its_caller_says_so():
    off, on = build_studio_files(code_first=True), build_studio_files(code_first=True, connections=True)
    assert not any(_names_connections(b.decode("utf-8")) for b in off.values())
    assert _CONN_HEAD in on["AGENTS.md"].decode("utf-8")
    assert {p for p in on if on[p] != off.get(p)} == {"AGENTS.md", "SHA256SUMS"} and set(on) == set(off)


@pytest.mark.parametrize("listed", [ORG, "*", _OTHER_ORG, ""])
def test_read_playbook_serves_the_connection_part_to_a_listed_org_only(monkeypatch, listed):
    """Mutation: ``playbook_gate.topics`` drops ``connections=``, or gives True. Red."""
    from agent_edge import tools

    monkeypatch.setattr(get_settings(), "studio_connection_reads_orgs", listed)
    ctx = SimpleNamespace(caller=SimpleNamespace(lookup=SimpleNamespace(organization_id=ORG)))
    body = asyncio.run(tools._read_playbook(ctx, {"topic": "studio-app"}))["topic"]["body"]
    text = body["untrusted_text"] if isinstance(body, dict) else body
    assert "Build outside Studio" in text
    assert (_CONN_HEAD in text) is (listed in (ORG, "*"))
    assert _names_connections(text) is (listed in (ORG, "*"))


def test_a_flip_of_the_flag_reaches_the_edge():
    """The edge reads only its own env file. ``flag_flip.py`` writes that file for each name of
    ``EDGE_FLAGS``. Mutation: take the name out. Red."""
    import importlib.util
    import inspect
    from pathlib import Path

    from agent_edge import playbook_gate

    assert "connection_reads_on(organization_id)" in inspect.getsource(playbook_gate.topics)
    path = Path(__file__).resolve().parents[2] / "scripts" / "flag_flip.py"
    spec = importlib.util.spec_from_file_location("flag_flip_conn1", path)
    flip = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(flip)
    assert "STUDIO_CONNECTION_READS_ORGS" in flip.EDGE_FLAGS


# ── The route ─────────────────────────────────────────────────────────────


@pytest.fixture
def client(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes.agent_kit import studio_router

    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    app = FastAPI()
    app.include_router(studio_router)
    who = {"grants": ["feature:*"]}

    async def _session():
        user = UserContext(email="m@x", role=UserRole.EMPLOYEE, access=build_access(who["grants"]), organization_id=ORG)
        bind_tenant(ORG)
        return user

    app.dependency_overrides[get_current_user] = _session
    yield TestClient(app), who
    clear_tenant()


def test_the_route_is_dark_by_default(client):
    c, _ = client
    assert c.get("/agent-kit/studio/app.zip").status_code == 404


def test_a_studio_org_gets_the_zip(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    res = c.get("/agent-kit/studio/app.zip")
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/zip"
    assert res.headers["content-disposition"] == 'attachment; filename="metorite-studio-app-kit.zip"'
    assert res.headers["cache-control"] == "no-store"
    assert res.content == build_studio_kit_zip(code_first=False)


@pytest.mark.parametrize("listed", ["", "*", ORG, "22222222-2222-4222-8222-222222222222"])
def test_the_route_stamps_the_contract_of_the_session_org(client, monkeypatch, listed):
    """P1-2: ``kit.json`` holds ``code_first_on`` of the bound tenant."""
    c, _ = client
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", listed)
    want = listed in ("*", ORG)
    res = c.get("/agent-kit/studio/app.zip?organization_id=*&code_first=true")
    assert res.status_code == 200
    with zipfile.ZipFile(BytesIO(res.content)) as zf:
        assert json.loads(zf.read(KIT_STAMP))["codeFirst"] is want
    assert res.content == build_studio_kit_zip(code_first=want)


def test_a_member_without_the_studio_feature_gets_403(client, monkeypatch):
    c, who = client
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    who["grants"] = ["feature:projects"]
    assert c.get("/agent-kit/studio/app.zip").status_code == 403


def test_the_tenant_comes_from_the_session(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(get_settings(), "studio_orgs", "22222222-2222-4222-8222-222222222222")
    assert c.get("/agent-kit/studio/app.zip?organization_id=22222222-2222-4222-8222-222222222222").status_code == 404


@pytest.mark.parametrize(("maps", "route", "place"), [
    (False, False, False), (True, False, False), (True, True, False), (True, False, True), (True, True, True)])
def test_the_route_stamps_the_map_facts_of_the_session_org(client, monkeypatch, maps, route, place):
    """MAPS-4 and MAPS-3b: ``maps_on``, ``route_on`` and ``place_on`` of the bound tenant, never a value of the request (R5)."""
    c, _ = client
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", ORG)
    monkeypatch.setattr(settings, "studio_code_first_orgs", ORG)
    monkeypatch.setattr(settings, "maps_orgs", ORG if maps else "22222222-2222-4222-8222-222222222222")
    monkeypatch.setattr(settings, "maps_route_orgs", ORG if route else "")
    monkeypatch.setattr(settings, "maps_place_orgs", ORG if place else "22222222-2222-4222-8222-222222222222")
    res = c.get("/agent-kit/studio/app.zip?maps=true&mapsRoute=true&mapsPlace=true")
    with zipfile.ZipFile(BytesIO(res.content)) as zf:
        stamp = json.loads(zf.read(KIT_STAMP))
    assert (stamp["maps"], stamp["mapsRoute"], stamp["mapsPlace"]) == (maps, route, place)
    assert res.content == build_studio_kit_zip(code_first=True, maps=maps, maps_route=route, maps_place=place)


@pytest.mark.parametrize("listed", [ORG, _OTHER_ORG, ""])
def test_the_route_gives_the_connection_part_to_a_listed_org_only(client, monkeypatch, listed):
    """CONN-1: ``connection_reads_on`` of the bound tenant (R5). Mutation: pass True. Red."""
    c, _ = client
    settings = get_settings()
    monkeypatch.setattr(settings, "studio_orgs", ORG)
    monkeypatch.setattr(settings, "studio_code_first_orgs", ORG)
    monkeypatch.setattr(settings, "studio_connection_reads_orgs", listed)
    res = c.get("/agent-kit/studio/app.zip?connections=true")
    with zipfile.ZipFile(BytesIO(res.content)) as zf:
        agents = zf.read("AGENTS.md").decode("utf-8")
    assert (_CONN_HEAD in agents) is (listed == ORG)
    assert res.content == build_studio_kit_zip(code_first=True, connections=listed == ORG)
