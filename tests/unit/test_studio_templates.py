"""The Studio app templates (STU-K1a): the registry holds only valid, plain manifests.

Spec: ``project-docs/specs/ai_studio.md`` section 14 row K1. Code:
``acb_common/studio_templates/``. The R8 half is ``test_studio_templates_r8.py``.
``studio_manifest.validate_manifest`` is the fence's owner (R7), and this file
holds the registry to it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from acb_common import studio_templates as reg
from acb_common.studio_manifest import validate_manifest

DIR = Path(reg.__file__).resolve().parent
CATALOG: dict[str, str] = {}
IDS = list(reg.TEMPLATE_IDS)
#: WS-OPS OPM-1. The `operations` listing runs one logic action, `logic:ops_post_stock`.
#: A publish checks WITH the catalog, and the catalog serves the row once OPM-1c registers
#: the module. So this listing is checked with the catalog of an org on `STUDIO_LOGIC_ORGS`.
#: Each other template keeps the empty catalog: an action of any other kind fails it.
LOGIC_ACTIONS: dict[str, dict[str, str]] = {"operations": {"logic:ops_post_stock": "B"}}


def _doc(tid: str) -> dict:
    doc = reg.get_template(tid)
    assert doc is not None
    return doc


@pytest.mark.parametrize("tid", IDS)
def test_each_template_passes_validate_manifest_with_the_catalog(tid: str) -> None:
    assert validate_manifest(_doc(tid), catalog={**CATALOG, **LOGIC_ACTIONS.get(tid, {})}) == []


@pytest.mark.parametrize("tid", IDS)
def test_each_template_names_only_declared_blocks_and_fields(tid: str) -> None:
    doc = _doc(tid)
    objects = {o["name"]: {f["key"] for f in o["fields"]} for o in doc["objects"]}
    actions = {a["id"] for a in doc["actions"]}
    views = {v["id"] for v in doc["views"]}
    for v in doc["views"]:
        if v["block"] == "code":
            # A code view (task 5554) names its screen, and the screen reads its own objects.
            assert v["screen"], v["id"]
            continue
        if (v.get("source") or {}).get("action") and "object" not in (
            v.get("source") or {}
        ):  # a stat or chart reads an action
            assert v["source"]["action"] in actions, v["id"]
            continue
        if v["block"] == "form" and ("inputs" in v or "lines" in v):
            # OPM-1e-2: a form of a logic action reads no object. It declares its own
            # inputs (D32), and validate_manifest checks them above.
            assert v["submit"] in actions, v["id"]
            continue
        obj = (v.get("source") or {}).get("object") or v.get("object")
        assert obj in objects, v["id"]
        used = [*v.get("fields", []), *v.get("columns", [])]
        used += [x for x in (v.get("group_by"), v.get("sort")) if x]
        card = v.get("card") or {}
        used += [x for x in [card.get("title"), *card.get("meta", [])] if x]
        assert set(used) <= objects[obj], v["id"]
        if v.get("submit"):
            assert v["submit"] in actions
    for a in doc["actions"]:
        if a["uses"].startswith("object:"):
            assert a["uses"].split(":")[1].split(".")[0] in objects
        assert set(a.get("set", {})) <= objects["visit"] if "visit" in objects else True
    if tid in reg.CODE_TEMPLATE_IDS:
        # A reference app draws its own screen, so it names no card and no job (task 5554).
        assert "cards" not in doc["skill"] and "shell" not in doc, tid
        return
    assert set(doc["skill"]["cards"]) <= views
    assert {j["view"] for j in doc["shell"]["jobs"]} <= views


def test_ids_are_unique_and_name_and_purpose_are_set() -> None:
    assert len(IDS) == len(set(IDS))
    for tid in IDS:
        doc = _doc(tid)
        assert doc["id"] == tid
        assert doc["name"].strip() and doc["purpose"].strip()


def test_the_files_equal_the_registry() -> None:
    files = {p.stem.replace("_", "-") for p in DIR.glob("*.json")}
    assert files == set(IDS)


#: The views that each template holds. Only built blocks: no calendar (D5), no map (D10).
#: A reference app of task 5554 holds one code view, and its screen draws the rest.
EXPECTED_BLOCKS: dict[str, set[str]] = {
    "quote-builder": {"code"},
    "leave-planner": {"code"},
    "purchasing": {"code"},
    "expenses": {"code"},
    "helpdesk": {"code"},
    "recruiting": {"code"},
    "spare-parts": {"code"},
    "shipments": {"code"},
    "visits": {"code"},
    "surveys": {"code"},
    "field-visits": {"board", "form", "table", "detail", "stat", "chart"},
    "support-desk": {"board", "form", "table", "detail", "stat", "chart"},
    "purchase-requests": {"board", "form", "table", "detail", "stat", "chart"},
    "expense-claims": {"board", "form", "table", "detail"},
    "hiring": {"board", "form", "table", "detail"},
    "spares": {"board", "form", "table", "detail"},
    "shipment-tracker": {"board", "form", "table", "detail", "stat"},
    "site-survey": {"board", "form", "table", "detail", "stat"},
    "operations": {"form", "table", "detail"},
}


def test_every_template_has_an_expected_block_row() -> None:
    assert set(EXPECTED_BLOCKS) == set(IDS)


@pytest.mark.parametrize("tid", IDS)
def test_each_template_holds_its_blocks_and_nothing_unbuilt(tid: str) -> None:
    doc = _doc(tid)
    blocks = {v["block"] for v in doc["views"]}
    assert blocks == EXPECTED_BLOCKS[tid]
    # What is not built stays out: D5 calendar, D10 map, workflows, connections. Only a
    # reference app (task 5554) holds a code view.
    unbuilt = {"calendar", "map", "timeline", "mindMap", "processFlow", "custom"}
    assert not blocks & (unbuilt if tid in reg.CODE_TEMPLATE_IDS else unbuilt | {"code"})
    assert "workflows" not in doc and "connections" not in doc
    assert "tell_customer" not in {a["id"] for a in doc["actions"]}
    # A template uses object actions only. The one exception is the logic action of the
    # `operations` listing (OPM-1), which no view and no button names until OPM-1c.
    logic = set(LOGIC_ACTIONS.get(tid, {}))
    assert all(a["uses"].startswith("object:") or a["uses"] in logic for a in doc["actions"])


def test_every_registered_template_is_listed_and_served_fresh() -> None:
    assert [t["id"] for t in reg.list_templates()] == IDS
    for tid in IDS:
        a = _doc(tid)
        a["name"] = "changed"
        assert _doc(tid)["name"] != "changed"


@pytest.mark.parametrize("tid", IDS)
def test_no_colour_px_or_credential(tid: str) -> None:
    text = (DIR / f"{tid.replace('-', '_')}.json").read_text(encoding="utf-8")
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\d\s*px\b|rgb\(|hsl\(", text)
    assert not re.search(r"\b(color|colour|font|password|secret|token|api_?key)\b", text, re.I)


@pytest.mark.parametrize("tid", list(reg.TEMPLATE_IDS))
def test_the_chat_skill_of_each_template_builds_its_pack(tid: str) -> None:
    """An action that no pack tool serves drops the whole skill (task 6419)."""
    from acb_skills import skill_packs as sp

    doc = reg.get_template(tid)
    if not doc.get("skill"):
        return
    objects = [[o["name"], [f["key"] for f in o["fields"]]] for o in doc.get("objects", [])]
    declared = [[a["id"], a["uses"], bool(a.get("set"))] for a in doc.get("actions", [])]
    built = sp.build_app(
        "00000000-0000-0000-0000-000000000001", doc["name"], 1, "e" * 64,
        doc["skill"], objects, max_tools=20, declared_actions=declared,
    )
    assert not isinstance(built, str), f"{tid}: {built}"


def test_an_unknown_template_answers_none_and_a_copy_is_fresh() -> None:
    assert reg.get_template("nope") is None
    assert reg.get_template(None) is None
    assert reg.get_template(["field-visits"]) is None
    a = _doc("field-visits")
    a["name"] = "changed"
    assert _doc("field-visits")["name"] == "Field visits"


def test_the_template_route_list_is_the_registry() -> None:
    listed = reg.list_templates()
    assert [t["id"] for t in listed] == IDS
    for t in listed:
        assert set(t) == {"id", "name", "purpose"}
    json.dumps(listed)  # the answer is plain JSON
    # OPM-1: the route serves the registry, less each listing that `OPS_APPS_ORGS` gates
    # for an org off the flag. `test_ops_listings.py` holds the route. The gated ids are
    # ids of the registry.
    assert set(IDS) >= reg.OPS_TEMPLATE_IDS


# --- STU-AF9: three templates declare a rail (D219) ----------------------------
# Fence (R7): the three templates keep a `nav` that names their pages. `validate_manifest`
# already refuses a row that names a missing page. This test holds that the rail exists
# and that each row opens a page that shows a view of the template.
FRAMED = ("field-visits", "support-desk", "purchase-requests")


@pytest.mark.parametrize("tid", FRAMED)
def test_a_framed_template_declares_a_rail_over_its_pages(tid: str) -> None:
    doc = _doc(tid)
    pages = {p["id"]: p for p in doc["pages"]}
    views = {v["id"] for v in doc["views"]}
    rows = [r for s in doc["nav"] for r in s["rows"]]
    assert [r["page"] for r in rows] == ["dashboard", "all", "mine", "open", "board"]
    for row in rows:
        shown = [c["view"] for c in pages[row["page"]]["cells"]]
        assert shown and set(shown) <= views
    assert validate_manifest(doc) == []


#: Templates that declare their own rail (K7 and K8, PR 2305, on purpose). AF-9 does not touch them.
OWN_RAIL = ("shipment-tracker", "site-survey")
#: The templates that still have no `nav`: the client draws the default rail for them (§5.5 rule 3).
#: A reference app (task 5554) has no `nav` either: the `AppShell` of its screen is its rail.
NO_RAIL = ("expense-claims", "hiring", "spares", "operations", "quote-builder", "leave-planner", "purchasing", "expenses", "helpdesk", "recruiting",
           "spare-parts", "shipments", "visits", "surveys")


def test_a_template_has_a_rail_from_af9_or_k7_k8_or_none_on_purpose() -> None:
    """Each template is in exactly one list: framed by AF-9, a rail of its own (K7 and K8), or
    no rail. A new template must pick one, so a rail never appears by accident. The test says
    which of the lists a template with a `nav` belongs to, and it holds the ones that stay
    unframed free of a `nav`."""
    assert set(FRAMED) | set(OWN_RAIL) | set(NO_RAIL) == set(IDS), set(IDS) ^ (
        set(FRAMED) | set(OWN_RAIL) | set(NO_RAIL))
    assert not (set(FRAMED) & set(OWN_RAIL)) and not (set(NO_RAIL) & (set(FRAMED) | set(OWN_RAIL)))
    for tid in NO_RAIL:
        assert "nav" not in _doc(tid), tid
    for tid in (*FRAMED, *OWN_RAIL):
        assert _doc(tid)["nav"], tid


# --- STU-AF9b: Dashboard, My and Open, with counts on My and Open (D219) ---------
# Fence (R7): the order of the rail, the rows that count, the filters (parsed by the real
# door parser), the `me` token only on a person field, and the dashboard source.
from acb_common import studio_fields as sf  # noqa: E402
from acb_common import studio_query as sq  # noqa: E402
from acb_common.studio_manifest import MAX_NAV_COUNTS  # noqa: E402

#: The person field of each framed template. A template with none gets no My page.
PERSON = {"field-visits": "engineer", "support-desk": "assignee", "purchase-requests": "requester"}
ORDER = ["dashboard", "all", "mine", "open", "board"]


def _rows(doc: dict) -> list[dict]:
    return [r for s in doc["nav"] for r in s["rows"]]


def _object_specs(doc: dict) -> dict[str, list[sf.FieldSpec]]:
    names = {o["name"] for o in doc["objects"]}
    return {o["name"]: [sf.parse_field_spec(f, objects=names) for f in o["fields"]] for o in doc["objects"]}


def _page_views(doc: dict, page_id: str) -> list[dict]:
    page = next(p for p in doc["pages"] if p["id"] == page_id)
    by_id = {v["id"]: v for v in doc["views"]}
    return [by_id[c["view"]] for c in page["cells"]]


def _resolved(args: dict) -> dict:
    """The args as the door sees them: the `me` token replaced by an address."""
    out = json.loads(json.dumps(args))
    for cond in out.get("filter", []):
        if cond["value"] == "me":
            cond["value"] = "a.person@example.com"
    return out


@pytest.mark.parametrize("tid", FRAMED)
def test_af9b_the_rail_order_and_the_counted_rows(tid: str) -> None:
    doc = _doc(tid)
    rows = _rows(doc)
    expect = ORDER if tid in PERSON else [p for p in ORDER if p != "mine"]
    assert [r["page"] for r in rows] == expect
    assert {r["page"] for r in rows if r.get("count")} == {"mine", "open"} & set(expect)
    assert sum(1 for r in rows if r.get("count")) <= MAX_NAV_COUNTS
    for row in rows:
        if row.get("count"):
            # The count reads the first table or board of the page.
            assert _page_views(doc, row["page"])[0]["block"] in {"table", "board"}


@pytest.mark.parametrize("tid", FRAMED)
def test_af9b_the_filters_parse_with_the_door_parser(tid: str) -> None:
    doc = _doc(tid)
    specs = _object_specs(doc)
    me_seen = 0
    for v in doc["views"]:
        args = (v.get("source") or {}).get("args") or {}
        if "filter" not in args:
            continue
        obj = v["source"]["object"]
        fields = {f.key: f for f in specs[obj]}
        for cond in args["filter"]:
            if cond["value"] == "me":
                me_seen += 1
                assert fields[cond["field"]].type == "person" and cond["field"] == PERSON[tid]
        sq.parse_query(specs[obj], _resolved(args)["filter"])
    assert me_seen == 1  # only the My view holds the token


@pytest.mark.parametrize("tid", FRAMED)
def test_af9b_my_reads_the_person_field_and_open_hides_the_closed_value(tid: str) -> None:
    doc = _doc(tid)
    by_id = {v["id"]: v for v in doc["views"]}
    assert by_id["mine"]["source"]["args"]["filter"] == [{"field": PERSON[tid], "op": "eq", "value": "me"}]
    cond = by_id["open"]["source"]["args"]["filter"][0]
    obj = by_id["open"]["source"]["object"]
    options = next(f for o in doc["objects"] if o["name"] == obj for f in o["fields"] if f["key"] == "status")["options"]
    assert cond["field"] == "status" and cond["op"] in {"ne", "in"}
    named = cond["value"] if isinstance(cond["value"], list) else [cond["value"]]
    assert named and set(named) <= set(options)
    if cond["op"] == "ne":
        assert named == [options[-1]]  # the closed value is the last stage
    else:
        assert set(options) - set(named) == {options[-1], "rejected"}


@pytest.mark.parametrize("tid", FRAMED)
def test_af9b_the_dashboard_reads_an_aggregate_of_its_own_object(tid: str) -> None:
    doc = _doc(tid)
    specs = _object_specs(doc)
    actions = {a["id"]: a["uses"] for a in doc["actions"]}
    shown = _page_views(doc, "dashboard")
    assert {v["block"] for v in shown} == {"stat", "chart"}
    for v in shown:
        src = v["source"]
        assert actions[src["action"]] == f"object:{src['object']}.aggregate"
        args = src["args"]
        sq.parse_aggregate(specs[src["object"]], args.get("filter"), args.get("group_by"), args.get("measures"))
        group = args.get("group_by")
        if group:  # the store groups by a hot field only
            assert next(f for f in specs[src["object"]] if f.key == group["field"]).hot


def test_af9b_each_framed_template_holds_a_person_field() -> None:
    # A template with no person field would get no My page. All three hold one today.
    for tid, key in PERSON.items():
        fields = {f["key"]: f["type"] for o in _doc(tid)["objects"] for f in o["fields"]}
        assert fields[key] == "person"


# --- Task 5554 (STU-CF-EX): the reference apps carry their draft files ------------
# Fence (R7): each reference app is a code view over screen files that a member save
# takes (the path rules, the limits, the key shapes and the hidden characters of
# `check_draft_files`), that the Studio import check takes on a code-first org, and
# that hold no colour value, no raw palette class and no icon package. Each screen
# folder holds tests of its logic. The set of reference apps equals the folders on disk.

CODE_IDS = sorted(reg.CODE_TEMPLATE_IDS)
#: A quoted text with a class-like word (`left-1`, `bg-muted/60`) inside the `${...}` of a template text.
_CLASS_IN_TEMPLATE = re.compile(r"`[^`]*\$\{[^`}]*[\"'][^\"'`]*\b[a-z]+-[a-z0-9/.\[\]-]+[^\"'`]*[\"'][^`}]*\}")
#: A colour value, a raw Tailwind palette class, a white or black class, or an icon package.
_NO_LOOK = re.compile(
    r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|\brgba?\(|\bhsla?\(|\boklch\(|"
    r"\b(?:bg|text|border|ring|fill|stroke|from|via|to|shadow|outline|divide)-"
    r"(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|"
    r"blue|indigo|violet|purple|fuchsia|pink|rose)-\d{2,3}\b|"
    r"\b(?:bg|text|border)-(?:white|black)\b|lucide-react|@phosphor-icons|\bstyle=\{\{[^}]*color")


def test_the_reference_apps_are_the_folders_and_come_first() -> None:
    folders = {p.name.replace("_", "-") for p in DIR.iterdir()
               if p.is_dir() and p.name not in ("store", "_checks", "__pycache__")}
    assert folders == reg.CODE_TEMPLATE_IDS
    # `_checks/<id>/` holds the tests that would take the room of an app. No install takes them.
    checks = {p.name.replace("_", "-") for p in (DIR / "_checks").iterdir() if p.is_dir()}
    assert checks and checks <= reg.CODE_TEMPLATE_IDS
    assert set(IDS) >= reg.CODE_TEMPLATE_IDS
    # The gallery shows the reference apps before the block templates.
    assert set(IDS[:len(CODE_IDS)]) == reg.CODE_TEMPLATE_IDS


def test_a_block_template_has_no_files_and_a_copy_is_fresh() -> None:
    assert reg.get_template_files("field-visits") is None
    assert reg.get_template_files(None) is None
    assert reg.get_template_files(["quote-builder"]) is None
    files = reg.get_template_files("quote-builder")
    assert files
    files["screens/quotes/index.tsx"] = "changed"
    assert reg.get_template_files("quote-builder")["screens/quotes/index.tsx"] != "changed"


@pytest.mark.parametrize("tid", CODE_IDS)
def test_each_code_view_has_its_screen_and_tests(tid: str) -> None:
    doc, files = _doc(tid), reg.get_template_files(tid)
    screens = [v["screen"] for v in doc["views"] if v["block"] == "code"]
    assert screens, tid
    for name in screens:
        assert f"screens/{name}/index.tsx" in files, name
        tests = [p for p in files if p.startswith(f"screens/{name}/tests/") and p.endswith(".test.ts")]
        assert tests, f"{tid}: the screen {name} has no tests"
    # Each file belongs to a screen folder, so the folder of the kit shows it under pages/.
    assert all(p.startswith("screens/") for p in files), sorted(files)


@pytest.mark.parametrize("tid", CODE_IDS)
def test_each_reference_app_passes_the_draft_checks(tid: str) -> None:
    pytest.importorskip("sqlalchemy")
    from gateway.studio.packages_store import check_draft_files
    from gateway.studio.screen_imports import screen_import_problems

    files = reg.get_template_files(tid)
    check_draft_files(files)  # raises on a path, a size, a key shape or a hidden character
    assert screen_import_problems(files, code_first=True) == [], tid


@pytest.mark.parametrize("tid", CODE_IDS)
def test_each_reference_app_file_holds_no_look_of_its_own(tid: str) -> None:
    for path, text in reg.get_template_files(tid).items():
        found = _NO_LOOK.findall(text)
        assert not found, f"{tid}/{path}: {found}"
        assert not re.search(r"\b(password|secret|api_?key)\b", text, re.I), path
        # The frame of a screen maps each `--cat-*` slot to the muted ink (`frameRuntime.ts`), so a fill of the
        # category ramp draws one grey in a reference app. Fill by a status hue instead.
        assert not re.search(r"\b(?:bg|text|border|ring|fill|stroke)-cat-\d", text), f"{tid}/{path}: a category hue"
        # Studio finds the classes of a screen in its quoted texts (`tailwindCandidates`), and a class inside the
        # `${...}` of a template text is not found, so it gets no CSS. Join plain texts instead.
        found = _CLASS_IN_TEMPLATE.findall(text)
        assert not found, f"{tid}/{path}: a class inside a template expression: {found}"


@pytest.mark.parametrize("tid", CODE_IDS)
def test_no_reference_app_counts_the_changes_of_its_page(tid: str) -> None:
    """Task 6459. The page holds the count, because a clicked save and an approval card have two limits. An app asks."""
    files = reg.get_template_files(tid)
    for path, text in files.items():
        assert "CHANGES_PER_PAGE" not in text, f"{tid}/{path}: use useChangesLeft of the kit"
        assert not re.search(r"sent its \d+ changes|sends \d+ at most", text), f"{tid}/{path}: a limit in words"
    screens = [t for p, t in files.items() if re.fullmatch(r"screens/[^/]+/index\.tsx", p)]
    assert all("useChangesLeft(door, " in t for t in screens), tid


def test_no_form_opens_while_a_change_is_on_its_way() -> None:
    """Task 6459. The end of a save closes or replaces the open form, so a form that opens then loses its text."""
    quotes = reg.get_template_files("quote-builder")
    buys = reg.get_template_files("purchasing")
    leave = reg.get_template_files("leave-planner")["screens/leave/index.tsx"]
    for text in (quotes["screens/quotes/editor.tsx"], buys["screens/purchases/editor.tsx"]):
        assert "<fieldset disabled={busy}" in text
    assert re.search(r'icon="Pencil" disabled=\{saving\}', quotes["screens/quotes/index.tsx"])
    assert re.search(r'icon="Pencil" disabled=\{busy\}', buys["screens/purchases/index.tsx"])
    # The PO goes to the vendor of the first press, so the page may not show another choice while the card waits.
    view = buys["screens/purchases/view.tsx"]
    assert "<fieldset disabled={props.busy}" in view and "disabled={busy} onClick={() => onChoose(q.key)}" in view
    forms = reg.get_template_files("leave-planner")["screens/leave/forms.tsx"]
    assert "<fieldset disabled={sending}" in forms and "<fieldset disabled={saving}" in forms
    # A button that sends nothing at none left must not look ready.
    assert forms.count("disabled={!canWrite}") == 2 and leave.count("canWrite={left > 0}") == 1
    # A sample request saves nothing, so it needs no change.
    assert "canWrite={showSamples || left > 0}" in leave
    for text in (quotes["screens/quotes/index.tsx"], buys["screens/purchases/index.tsx"]):
        assert text.index("if (at !== formRun.current) return;") < text.index("const startNew")
    opens = [line for line in leave.splitlines() if "setEditing(p)" in line]
    assert len(opens) == 3, opens
    assert "disabled={busy} aria-label={`Edit ${row.name}`}" in leave and "p && !busy &&" in leave
    assert "disabled={busy || isSample(row.id)}" in leave


def test_the_back_field_of_each_lines_relation_is_hot() -> None:
    """A screen reads the lines of one record by this field. The store refuses a cold filter above SMALL_OBJECT."""
    seen = set()
    for tid in CODE_IDS:
        objects = {o["name"]: {f["key"]: f for f in o["fields"]} for o in reg.get_template(tid)["objects"]}
        for name, fields in objects.items():
            for field in fields.values():
                if field.get("lines"):
                    seen.add(tid)
                    assert objects[field["to"]][field["lines"]].get("hot") is True, (tid, name, field["key"])
    assert seen >= {"expenses", "helpdesk", "purchasing", "quote-builder", "recruiting", "shipments", "spare-parts", "surveys", "visits"}


def test_a_reference_app_is_served_only_to_a_code_first_org(monkeypatch) -> None:
    """The list and the install ask `_template_served`. An org off `STUDIO_CODE_FIRST_ORGS`
    gets no reference app, and each block template stays served. The publish asks
    `_publish_served`: the id of an own app is free, and only an Operations listing stays closed (task 6770)."""
    pytest.importorskip("sqlalchemy")
    from acb_common import get_settings
    from gateway.routes.studio import packages

    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "acme")
    for tid in CODE_IDS:
        assert packages._template_served(tid, "acme"), tid
        assert not packages._template_served(tid, "globex"), tid
        assert not packages._template_served(tid, None), tid
        assert packages._publish_served(tid, "globex"), tid
    assert packages._template_served("field-visits", "globex")
    for tid in reg.OPS_TEMPLATE_IDS:
        assert not packages._publish_served(tid, "globex"), tid


def test_a_reference_app_with_no_files_is_refused_before_any_read(monkeypatch) -> None:
    """A build that lost the folder of a reference app would publish a code view with no screen.
    The install route refuses it with 503 `template_files_missing`, before the catalog read."""
    pytest.importorskip("sqlalchemy")
    import asyncio
    import json as _json
    from types import SimpleNamespace

    from acb_auth import UserContext, UserRole, build_access
    from acb_common import get_settings
    from fastapi import HTTPException
    from gateway.routes.studio import packages

    class _Request:
        def __init__(self, payload: object) -> None:
            self._raw = _json.dumps(payload).encode("utf-8")
            self.method, self.headers = "POST", {}
            self.url = SimpleNamespace(path="/studio/packages/from-template")

        async def stream(self):  # the shape of a Starlette request
            yield self._raw

    async def no_catalog(*_a: object, **_k: object) -> dict[str, str]:
        raise AssertionError("the route read the catalog")

    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "acme")
    monkeypatch.setattr(packages, "_catalog", no_catalog)
    monkeypatch.setattr(packages.templates, "get_template_files", lambda _tid: {})
    user = UserContext(email="ana@cfex.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:studio"]), organization_id="acme")
    with pytest.raises(HTTPException) as caught:
        asyncio.run(packages.create_from_template(request=_Request({"template": CODE_IDS[0]}), user=user))
    assert caught.value.status_code == 503
    assert caught.value.detail["code"] == packages.TEMPLATE_FILES_MISSING


# --- Task 6415 (STU-CF-EX-3): a reference app replaces a block template ------------
# Fence (R7): `REPLACED_BY` names a block template and a reference app of the registry.
# An org on `STUDIO_CODE_FIRST_ORGS` gets the reference app in the list and the install,
# and not the block template. Each other org keeps the block template. The publish asks
# `_publish_served` only, so a package made from the block template still publishes.
# Mutation: drop the `code_first_on` test of `_template_listed`, and the flag-off case
# goes red. Ask `_template_listed` in the publish, and the publish case goes red.


def test_each_replaced_template_is_a_block_template_and_its_heir_a_reference_app() -> None:
    assert reg.REPLACED_BY == {"purchase-requests": "purchasing", "expense-claims": "expenses", "support-desk": "helpdesk",
                               "hiring": "recruiting", "spares": "spare-parts", "shipment-tracker": "shipments",
                               "field-visits": "visits", "site-survey": "surveys"}
    for old, new in reg.REPLACED_BY.items():
        assert old in IDS and old not in reg.CODE_TEMPLATE_IDS, old
        assert new in reg.CODE_TEMPLATE_IDS, new
        # The two serve the same need, so they share the gallery name.
        assert _doc(old)["name"] == _doc(new)["name"]
        # The block template stays as it was for the orgs off the flag.
        assert reg.get_template_files(old) is None


def test_a_code_first_org_gets_the_reference_app_in_place_of_the_block_template(monkeypatch) -> None:
    pytest.importorskip("sqlalchemy")
    from acb_common import get_settings
    from gateway.routes.studio import packages

    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "acme")
    for old, new in reg.REPLACED_BY.items():
        assert packages._template_listed(new, "acme") and not packages._template_listed(old, "acme")
        assert packages._template_listed(old, "globex") and not packages._template_listed(new, "globex")
        assert not packages._template_listed(new, None) and packages._template_listed(old, None)
        # The publish of a package made from the block template stays open for both orgs.
        assert packages._template_served(old, "acme") and packages._template_served(old, "globex")
    # Each block template has its reference app now. Only the listing of the Operations apps has none.
    assert set(reg.REPLACED_BY) | set(reg.CODE_TEMPLATE_IDS) | set(reg.OPS_TEMPLATE_IDS) == set(IDS)
