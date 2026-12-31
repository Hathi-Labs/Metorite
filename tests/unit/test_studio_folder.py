"""The one join and split of a Studio app folder (WS-STU ONE-3, ``ai_studio.md`` §6.5).

Code: ``packages/acb_common/acb_common/studio_folder.py``. The store half and the
routes are ``test_studio_folder_r8.py`` (R8, a real database).

1. A split and then a join keep ``manifest_hash`` and the file map, for random
   manifests: interleaved views and actions, a skill, absent keys, empty lists,
   and nested ``screens/`` and ``modules/`` paths. The repo has no hypothesis,
   so a seeded generator makes the cases, and a failure names its seed.
2. A JSON syntax error and a validator error name their file and their line.
3. A path that no round trip keeps raises ``FolderRefused`` (409 ``path_collision``).
4. No second join exists in the tree. The release checks of
   ``acb_common.app_release`` read this join (PUB-2a-3).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path
from typing import Any

import pytest
from acb_common import studio_folder as sf
from acb_common.studio_folder import (
    FolderRefused,
    folder_path,
    join_folder,
    place_errors,
    split_folder,
    stored_path,
    tree_sha,
)
from acb_common.studio_manifest import ManifestError, manifest_hash, validate_manifest

_ROOT = Path(__file__).resolve().parents[2]

_FIELD_TYPES = ("text", "number", "date", "checkbox", "email")
_OPS = ("list", "get", "create", "update", "delete")
_WORDS = ("alpha", "bravo", "visit", "site", "order", "item", "crew", "stock", "part", "lead")


# ── a seeded generator of manifests ────────────────────────────────────────


def _maybe(rng: random.Random, doc: dict[str, Any], key: str, value: Any) -> None:
    """Set *key* only half the time, so the cases hold absent keys."""
    if rng.random() < 0.5:
        doc[key] = value


def _text(rng: random.Random) -> str:
    """Text with the parts that a file format gets wrong: new lines, dashes,
    quotes, a colon and a character that is not ASCII."""
    parts = ["Track", "it.", "\n", "---", '"q"', "a: b", "ünï", "\r\n", "", "  "]
    return "".join(rng.choice(parts) for _ in range(rng.randint(0, 8)))


def _manifest(rng: random.Random) -> dict[str, Any]:
    m: dict[str, Any] = {"studio": 1, "id": f"app-{rng.randint(0, 999)}", "name": _text(rng),
                         "purpose": "Track things."}
    _maybe(rng, m, "team", "ops")
    _maybe(rng, m, "roles", ["clerk", "lead"])
    names = rng.sample(_WORDS, rng.randint(0, 4))
    objects, actions, views = [], [], []
    for name in names:
        o: dict[str, Any] = {"name": name}
        _maybe(rng, o, "label", name.title())
        o["fields"] = [{"key": f"f{k}", "type": rng.choice(_FIELD_TYPES)}
                       for k in range(rng.randint(0, 3))]
        _maybe(rng, o, "append_only", rng.random() < 0.5)
        objects.append(o)
        for op in rng.sample(_OPS, rng.randint(0, 3)):
            a: dict[str, Any] = {"id": f"{name}_{op}", "uses": f"object:{name}.{op}"}
            _maybe(rng, a, "title", f"{op} {name}")
            actions.append(a)
        views.append({"id": f"{name}-table", "block": "table",
                      "source": {"object": name, "action": f"{name}_list"}, "columns": []})
        if rng.random() < 0.5:
            views.append({"id": f"{name}-detail", "block": "detail", "object": name})
    # Views and actions that read no single object stay in app.json.
    views.append({"id": "about", "block": "markdown", "text": _text(rng) or "Hi"})
    if len(names) >= 2:
        views.append({"id": "mixed", "block": "table", "object": names[0],
                      "source": {"object": names[1]}})
        actions.append({"id": "mixed_list", "uses": f"object:{names[0]}x.list"})
    actions.append({"id": "send", "uses": "integration:mail.send"})
    rng.shuffle(views)
    rng.shuffle(actions)
    rng.shuffle(objects)
    for key, items in (("objects", objects), ("actions", actions), ("views", views)):
        if items or rng.random() < 0.3:  # an empty list that exists is a key too
            m[key] = items
    if rng.random() < 0.6:
        m["pages"] = [{"id": f"page-{k}", "title": _text(rng)} for k in range(rng.randint(0, 3))]
    if rng.random() < 0.5:
        m["workflows"] = [{"id": f"flow-{k}", "trigger": {"schedule": "daily"}}
                          for k in range(rng.randint(0, 2))]
    roll = rng.random()
    if roll < 0.15:
        m["skill"] = None
    elif roll < 0.8:
        skill: dict[str, Any] = {}
        _maybe(rng, skill, "description", _text(rng))
        _maybe(rng, skill, "instructions", _text(rng))
        _maybe(rng, skill, "actions", ["send"])
        _maybe(rng, skill, "examples", [{"prompt": "go", "action": "send"}])
        m["skill"] = skill
    return m


def _files(rng: random.Random) -> dict[str, str]:
    pool = {
        "screens/App.tsx": "export default function App() { return null }\n",
        "screens/board/Card.tsx": "export const x = 1\n",
        "screens/board/parts/deep/Row.ts": "export const y = 2\n",
        "modules/scan/main.py": "print('scan')\n",
        "modules/scan/SKILL.md": "---\nname: scan\n---\n",
        "lib/util.ts": "export const z = 3\n",
        "AGENTS.md": "# Rules\n\nPrebuilt first.\n",
    }
    return {k: v for k, v in pool.items() if rng.random() < 0.5}


@pytest.mark.parametrize("seed", range(300))
def test_a_split_and_a_join_keep_the_hash_and_the_files(seed: int) -> None:
    rng = random.Random(seed)
    manifest, files = _manifest(rng), _files(rng)
    folder = split_folder(manifest, files)
    joined, joined_files, problems = join_folder(folder)
    assert joined is not None, (seed, problems)
    assert manifest_hash(joined) == manifest_hash(manifest), seed
    assert joined == manifest, seed
    assert joined_files == files, seed
    # The problems are the validator's, one for one.
    assert [(p["path"], p["message"]) for p in problems] == [
        (e.path, e.message) for e in validate_manifest(manifest)], seed
    # A split of the joined draft gives the same folder: the text is stable.
    assert split_folder(joined, joined_files) == folder, seed


# ── the layout ─────────────────────────────────────────────────────────────


def _valid() -> dict[str, Any]:
    return {
        "studio": 1, "id": "visits", "name": "Visits", "purpose": "Track install visits.",
        "objects": [{"name": "visit", "fields": [{"key": "site", "type": "text"}]},
                    {"name": "crew", "fields": [{"key": "who", "type": "text"}]}],
        "actions": [{"id": "find", "uses": "object:visit.list"},
                    {"id": "crew_list", "uses": "object:crew.list"}],
        "views": [{"id": "all", "block": "table",
                   "source": {"object": "visit", "action": "find"}, "columns": ["site"]},
                  {"id": "about", "block": "markdown", "text": "Hello"},
                  {"id": "people", "block": "table",
                   "source": {"object": "crew", "action": "crew_list"}, "columns": ["who"]}],
        "skill": {"description": "Visits", "instructions": "Find visits.\n", "actions": ["find"]},
    }


def test_the_layout_of_a_valid_app() -> None:
    m = _valid()
    assert validate_manifest(m) == []
    folder = split_folder(m, {"screens/App.tsx": "x", "modules/scan/main.py": "y"})
    assert sorted(folder) == sorted([
        "app.json", "data/crew.json", "data/visit.json", "logic/scan/main.py",
        "pages/App.tsx", "skill/SKILL.md", "skill/skill.json"])
    app = json.loads(folder["app.json"])
    # Rule 1: the order of each list. Rule 2: only the view that reads no single object.
    assert app["order"] == {"objects": ["visit", "crew"], "views": ["all", "about", "people"],
                            "actions": ["find", "crew_list"]}
    assert [v["id"] for v in app["views"]] == ["about"]
    assert "actions" not in app and "skill" not in app
    visit = json.loads(folder["data/visit.json"])
    assert [v["id"] for v in visit["views"]] == ["all"]
    assert [a["id"] for a in visit["actions"]] == ["find"]
    # A fixed indent of two spaces, so a line locator works.
    assert folder["data/visit.json"].startswith('{\n  "name": "visit",\n')
    # Rule 3: the front matter holds JSON strings, and the name of the app.
    assert folder["skill/SKILL.md"] == (
        '---\nname: "Visits"\ndescription: "Visits"\n---\nFind visits.\n')
    assert json.loads(folder["skill/skill.json"]) == {"actions": ["find"]}
    joined, files, problems = join_folder(folder)
    assert problems == [] and joined == m
    assert files == {"screens/App.tsx": "x", "modules/scan/main.py": "y"}


def test_the_join_ignores_the_name_in_the_front_matter() -> None:
    folder = split_folder(_valid(), {})
    folder["skill/SKILL.md"] = folder["skill/SKILL.md"].replace('"Visits"\n', '"Other"\n', 1)
    joined, _, problems = join_folder(folder)
    assert problems == [] and manifest_hash(joined) == manifest_hash(_valid())


def test_an_absent_key_and_an_empty_value_stay_apart() -> None:
    """The split writes only the keys that exist, and the join adds no default."""
    bare = {"studio": 1, "id": "a", "name": "A", "purpose": "P.", "skill": {"description": "D"}}
    empty = {**bare, "views": [], "skill": {"description": "D", "instructions": ""}}
    for m in (bare, empty):
        joined, _, _ = join_folder(split_folder(m, {}))
        assert joined == m
    assert manifest_hash(bare) != manifest_hash(empty)
    assert split_folder(bare, {})["skill/SKILL.md"].endswith("---")
    assert split_folder(empty, {})["skill/SKILL.md"].endswith("---\n")


def test_an_unlisted_name_goes_after_the_listed_names_in_path_order() -> None:
    folder = split_folder(_valid(), {})
    folder["data/beta.json"] = json.dumps({"name": "beta", "fields": []})
    folder["data/alpha.json"] = json.dumps({"name": "alpha", "fields": []})
    joined, _, _ = join_folder(folder)
    assert [o["name"] for o in joined["objects"]] == ["visit", "crew", "alpha", "beta"]


def test_a_stored_path_maps_both_ways() -> None:
    assert folder_path("screens/a/b/C.tsx") == "pages/a/b/C.tsx"
    assert folder_path("modules/scan/main.py") == "logic/scan/main.py"
    assert folder_path("AGENTS.md") == "AGENTS.md" == stored_path("AGENTS.md")
    assert stored_path("pages/a/b/C.tsx") == "screens/a/b/C.tsx"
    assert stored_path("logic/scan/main.py") == "modules/scan/main.py"
    # The stored folders keep the names of the store (R6: no stored key is renamed).
    # PUB-2a: ``acb_common.studio_paths`` holds the one definition of each name,
    # and the folder and the store both import it.
    from acb_common import studio_paths
    from gateway.studio import packages_store as store

    assert (sf.SCREENS_DIR, sf.MODULES_DIR) == (store.SCREENS_DIR, store.MODULES_DIR)
    assert (sf.SCREENS_DIR, sf.MODULES_DIR) == ("screens", "modules")
    assert sf.AGENTS_FILE is store.AGENTS_FILE is studio_paths.AGENTS_FILE
    assert store.AGENTS_FILE == "AGENTS.md"


# ── the path collisions (rule 4) ───────────────────────────────────────────


@pytest.mark.parametrize("stored", ["pages/App.tsx", "logic/x.ts", "pages/x.page.json"])
def test_a_stored_path_under_pages_or_logic_refuses_the_split(stored: str) -> None:
    with pytest.raises(FolderRefused) as raised:
        split_folder(_valid(), {stored: "x"})
    assert raised.value.code == "path_collision" and raised.value.path == stored


@pytest.mark.parametrize("path", ["screens/App.tsx", "modules/scan/main.py"])
def test_a_folder_path_under_screens_or_modules_refuses_the_join(path: str) -> None:
    folder = split_folder(_valid(), {})
    folder[path] = "x"
    with pytest.raises(FolderRefused) as raised:
        join_folder(folder)
    assert raised.value.code == "path_collision" and raised.value.path == path


# ── the problems and their lines (rule 6) ──────────────────────────────────


def _line_of(text: str, needle: str) -> int:
    return text[: text.index(needle)].count("\n") + 1


def test_a_json_syntax_error_takes_its_line_from_the_parser() -> None:
    folder = split_folder(_valid(), {})
    text = folder["data/crew.json"]
    broken = text.replace('"who",', '"who"', 1)
    folder["data/crew.json"] = broken
    manifest, _, problems = join_folder(folder)
    assert manifest is None
    try:
        json.loads(broken)
    except json.JSONDecodeError as exc:
        expected = exc.lineno
    assert problems == [{"file": "data/crew.json", "line": expected, "path": "$",
                         "message": problems[0]["message"]}]
    assert problems[0]["message"].startswith("This file is not valid JSON")


def test_a_validator_error_names_the_file_and_the_line_of_the_item() -> None:
    folder = split_folder(_valid(), {})
    folder["data/crew.json"] = folder["data/crew.json"].replace('"type": "text"',
                                                                '"type": "nope"', 1)
    _, _, problems = join_folder(folder)
    assert len(problems) == 1
    p = problems[0]
    assert p["file"] == "data/crew.json" and p["path"] == "$.objects[1].fields[0].type"
    assert p["line"] == _line_of(folder["data/crew.json"], '"type": "nope"')


def test_a_validator_error_of_a_view_in_app_json_names_its_line() -> None:
    folder = split_folder(_valid(), {})
    folder["app.json"] = folder["app.json"].replace('"block": "markdown"', '"block": "nope"', 1)
    _, _, problems = join_folder(folder)
    assert [p["file"] for p in problems] == ["app.json"]
    assert problems[0]["path"].startswith("$.views[1]")
    assert problems[0]["line"] == _line_of(folder["app.json"], '"block": "nope"')


def test_a_listed_name_with_no_file_is_a_problem_at_its_order_line() -> None:
    folder = split_folder(_valid(), {})
    del folder["data/crew.json"]
    _, _, problems = join_folder(folder)
    paths = [(p["file"], p["path"]) for p in problems]
    assert ("app.json", "$.order.objects[1]") in paths
    p = next(p for p in problems if p["path"] == "$.order.objects[1]")
    assert p["line"] == _line_of(folder["app.json"], '"crew"\n')


def test_a_file_name_that_is_not_the_name_is_a_problem() -> None:
    folder = split_folder(_valid(), {})
    folder["data/crew.json"] = folder["data/crew.json"].replace('"name": "crew"', '"name": "x"')
    _, _, problems = join_folder(folder)
    assert any(p["file"] == "data/crew.json" and p["path"] == "$.name" for p in problems)


def test_a_skill_error_names_skill_md() -> None:
    folder = split_folder(_valid(), {})
    folder["skill/SKILL.md"] = '---\nname: "Visits"\ndescription: 7\n---\nFind.\n'
    _, _, problems = join_folder(folder)
    assert [(p["file"], p["line"]) for p in problems] == [("skill/SKILL.md", 3)]
    folder["skill/SKILL.md"] = "no front matter"
    _, _, problems = join_folder(folder)
    assert problems[0]["file"] == "skill/SKILL.md" and problems[0]["line"] == 1


def _views_folder(views: list[Any], app_views: list[Any] | None = None) -> dict[str, str]:
    visit = {"name": "visit", "fields": [{"key": "who", "type": "text"}], "views": views}
    app: dict[str, Any] = {"studio": 1, "id": "visits", "name": "Visits", "purpose": "Test."}
    if app_views is not None:
        app["views"] = app_views
    return {"app.json": json.dumps(app), "data/visit.json": json.dumps(visit)}


def test_a_view_in_a_data_file_shows_the_object_of_that_file() -> None:
    """S3e (task 6739). An outside agent put its views in ``data/visit.json`` with no object.
    The join dropped the file, so the live app showed no record."""
    views = [{"id": "list", "block": "table", "fields": ["who"]}, {"id": "add", "block": "form"},
             {"id": "one", "block": "detail", "source": {}}, {"id": "note", "block": "markdown", "text": "x"}]
    manifest, _, problems = join_folder(_views_folder(views))
    assert problems == [] and manifest is not None
    assert [v.get("object") for v in manifest["views"]] == ["visit", "visit", "visit", None]
    assert sf.unbound_views(manifest) == []
    # A view that names its object, its action or its submit stays as it is.
    own = [{"id": "a", "block": "table", "object": "other"}, {"id": "b", "block": "table", "source": {"object": "o"}},
           {"id": "c", "block": "table", "source": {"action": "x"}}, {"id": "d", "block": "form", "submit": "y"},
           {"id": "e", "block": "chart", "source": {"action": "x"}}, "not a view"]
    joined = sf._assemble(_views_folder(own)).manifest
    assert joined is not None and joined["views"] == own and sf.unbound_views(joined) == []


def test_a_record_view_of_app_json_with_no_object_is_named() -> None:
    folder = _views_folder([], [{"id": "list", "block": "table"}, {"id": "n", "block": "markdown", "text": "x"}])
    manifest, _, problems = join_folder(folder)
    # A save takes it, and only studio_check names it.
    assert problems == [] and manifest is not None
    (found,) = place_errors(folder, sf.unbound_views(manifest), manifest)
    assert found["file"] == "app.json" and found["path"] == "$.views[0].object"
    assert "names no object" in found["message"]


@pytest.mark.parametrize("view, path", [
    ({"block": "table", "source": {"action": "mail"}}, ".object"), ({"block": "form", "submit": "mail"}, ".object"),
    ({"block": "table", "submit": "run"}, ".object"), ({"block": "stat"}, ".source"),
    ({"block": "chart", "source": {"args": {}}}, ".source"),
    # These name an object, or A2 refuses them.
    ({"block": "table", "source": {"action": "mk"}}, None), ({"block": "table", "submit": "mk"}, None),
    ({"block": "form", "submit": "run"}, None), ({"block": "table", "source": {"action": "gone"}}, None),
    ({"block": "stat", "source": {"action": "mk"}}, None), ({"block": ["table"]}, None),
    # BRAIN-8b-2: a table of a core list has its records from the CRM. No other block shows one.
    ({"block": "table", "source": {"action": "deals"}}, None), ({"block": "board", "source": {"action": "deals"}}, ".object"),
    ({"block": "table", "source": {"action": "deal"}}, ".object"), ({"block": "table", "submit": "deals"}, ".object"),
    ({"block": "table", "source": "x"}, None), ({"block": "code", "screen": "Main"}, None),
])
def test_the_check_finds_an_object_where_the_page_finds_it(view: dict[str, Any], path: str | None) -> None:
    """The places of ``viewObjectName`` (``pageModel.ts``) and ``aggregateSourceOf``."""
    actions = [{"id": "mk", "uses": "object:visit.create"}, {"id": "run", "uses": "logic:total"},
               {"id": "mail", "uses": "integration:google.send"},
               {"id": "deals", "uses": "crm.list_deals"}, {"id": "deal", "uses": "crm.get_deal"}]
    found = [e.path for e in sf.unbound_views({"views": [view], "actions": actions})]
    assert found == ([] if path is None else [f"$.views[0]{path}"])


def test_a_store_refusal_is_placed_and_a_file_refusal_names_files() -> None:
    folder = split_folder(_valid(), {})
    placed = place_errors(folder, [
        ManifestError(path="$.objects[0].fields[0].to", message="m1"),
        ManifestError(path="$.files", message="m2"),
        ManifestError(path="$.id", message="m3")])
    assert placed[0]["file"] == "data/visit.json"
    assert placed[1] == {"file": None, "line": None, "path": "$.files", "message": "m2"}
    assert placed[2] == {"file": "app.json", "line": _line_of(folder["app.json"], '"id"'),
                         "path": "$.id", "message": "m3"}


def test_complete_runs_before_the_validator() -> None:
    folder = split_folder(_valid(), {})
    added = {"id": "crew_get", "uses": "object:crew.get"}

    def complete(m: dict[str, Any]) -> dict[str, Any]:
        return {**m, "actions": [*m["actions"], added]}

    joined, _, problems = join_folder(folder, finish=complete)
    assert problems == [] and joined["actions"][-1] == added


# ── the tokens ─────────────────────────────────────────────────────────────


def test_tree_sha_is_the_hash_of_the_two_hashes() -> None:
    mh, fs = "a" * 64, "b" * 64
    assert tree_sha(mh, fs) == hashlib.sha256(f"{mh}\n{fs}".encode()).hexdigest()
    assert tree_sha(mh, None) == hashlib.sha256(f"{mh}\n".encode()).hexdigest()
    assert sf.file_sha("é") == hashlib.sha256("é".encode()).hexdigest()


# ── the fence: one join ────────────────────────────────────────────────────

_ONE_JOIN = _ROOT / "packages" / "acb_common" / "acb_common" / "studio_folder.py"
_SOURCE_DIRS = ("apps", "packages", "scripts", "workbench/control_plane/src", "evals", "infra")
#: A definition of a join or a split of the folder, in Python or TypeScript.
_DEF = re.compile(r"\bdef\s+(join|split)_folder\b|\bfunction\s+(join|split)Folder\b"
                  r"|\b(const|let)\s+(join|split)Folder\s*=")
#: The layout names that only a reader of the folder needs. A Python module that
#: names one parses the folder itself, and that is a second join.
_LAYOUT = re.compile(r"""["'`](?:[^"'`\n]*\.page\.json|skill/SKILL\.md|skill/skill\.json)["'`]""")
#: The other keys of the layout. A TypeScript file that names a layout name of
#: :data:`_LAYOUT` and one of these reads the folder itself (review round 1, P3).
_LAYOUT_KEYS = re.compile(r"""["'`](?:app\.json|data/[^"'`\n]*)["'`]""")
#: TypeScript files that may name the layout, each with its reason. Empty on
#: 2026-12-05: no file of workbench/ names it. A new entry needs a reason here.
_TS_ALLOWED: dict[str, str] = {
    "workbench/control_plane/src/lib/studio/folderUpload.test.ts": (
        "STORE-2 (task 5573). The test of the zip upload builds zips whose entries "
        "are layout paths, and it stubs an answer of the server whose problem names "
        "a page file. The reader that it tests, folderUpload.ts, sends the whole "
        "folder to POST /studio/folder/check and joins nothing. This file reads no "
        "folder."
    ),
    "workbench/control_plane/e2e/visual/appstore.visual.ts": (
        "STORE-2 (task 5573). The capture of the upload panel builds one zip whose "
        "entries are layout paths, and it stubs the check answer of the server with "
        "two problem lines. It reads no folder and joins nothing."
    ),
    "workbench/control_plane/src/lib/studio/outsideKit/codeSize.ts": (
        "STU-CAP-4 (task 7368). The outside kit counts the code files on the disk of "
        "the author, where no Python runs, so it must know which files are parts of "
        "the manifest. It joins nothing. studio_code_size_cases.json holds its choice "
        "equal to join_folder, in test_studio_code_size.py and codeSize.test.ts."
    ),
    "workbench/control_plane/src/lib/studio/outsideKit/codeSize.test.ts": (
        "STU-CAP-4 (task 7368). The test of codeSize.ts writes files at layout paths."
    ),
}
#: Python modules that may name the layout, each with its reason. A new entry
#: needs a reason here.
_PY_ALLOWED: dict[str, str] = {
    "packages/acb_playbook/acb_playbook/kit_zip.py": (
        "ONE-6 (task 5278) writes the outside kit: it maps each JSON schema to "
        "the layout path that it describes, and it names skill/SKILL.md in a "
        "doc string. It reads no folder and joins nothing."
    ),
}


#: The skill file names, which only a reader of the folder needs. A file that
#: names one alone fails too (review round 2).
_SKILL_FILES = re.compile(r"""["'`](?:skill/SKILL\.md|skill/skill\.json)["'`]""")


def _ts_reads_the_layout(text: str) -> bool:
    return bool(_SKILL_FILES.search(text)
                or (_LAYOUT.search(text) and _LAYOUT_KEYS.search(text)))


def _workbench_sources() -> list[Path]:
    base = _ROOT / "workbench"
    skip = {"node_modules", ".next", "dist", "build", "coverage"}
    return [p for suffix in ("*.ts", "*.tsx", "*.mjs", "*.js") for p in base.rglob(suffix)
            if not skip & set(p.parts)]


def test_no_workbench_file_reads_the_folder_layout() -> None:
    """A TypeScript file outside ``studio_folder.py`` that names
    ``skill/SKILL.md`` (or ``skill.json``, or a ``.page.json`` path) and
    ``app.json`` or a ``data/`` path joins the folder itself."""
    # The POSIX form, so an allow-list key names one file on Windows and on Linux.
    found = sorted(p.relative_to(_ROOT).as_posix() for p in _workbench_sources()
                   if _ts_reads_the_layout(p.read_text(encoding="utf-8", errors="replace")))
    assert [f for f in found if f not in _TS_ALLOWED] == [], "the folder has ONE join"
    assert set(_TS_ALLOWED) <= set(found), "drop an allow-list entry that no file needs"


def test_the_workbench_fence_finds_a_layout_reader() -> None:
    assert _ts_reads_the_layout("const a = folder['skill/SKILL.md'] ?? folder['app.json'];")
    assert _ts_reads_the_layout("const p = `pages/${id}.page.json`; const d = `data/${o}.json`;")
    assert not _ts_reads_the_layout("const a = folder['app.json'];")
    assert _ts_reads_the_layout("const s = files['skill/SKILL.md'];")


def _sources() -> list[Path]:
    out = []
    for top in _SOURCE_DIRS:
        base = _ROOT / top
        if not base.is_dir():
            continue
        for suffix in ("*.py", "*.ts", "*.tsx", "*.mjs", "*.js"):
            out.extend(p for p in base.rglob(suffix) if "node_modules" not in p.parts
                       and ".next" not in p.parts)
    return out


def test_no_second_join_of_the_folder_exists() -> None:
    """``join_folder`` and ``split_folder`` live in ``studio_folder.py`` only,
    and no other Python module names a file of the folder layout. Mutation:
    add ``def join_folder`` to any module, or a string ``"skill/SKILL.md"`` to
    a Python module of ``apps/`` -> red."""
    found = []
    for path in _sources():
        if path == _ONE_JOIN:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        rel = path.relative_to(_ROOT).as_posix()
        if _DEF.search(text) or (
            path.suffix == ".py" and rel not in _PY_ALLOWED and _LAYOUT.search(text)
        ):
            found.append(str(path.relative_to(_ROOT)))
    assert found == [], "the folder has ONE join: acb_common/studio_folder.py"
    assert _DEF.search(_ONE_JOIN.read_text(encoding="utf-8"))
    assert all((_ROOT / p).is_file() for p in _PY_ALLOWED), "a stale _PY_ALLOWED entry"
    assert _LAYOUT.search(_ONE_JOIN.read_text(encoding="utf-8"))


def test_the_fence_finds_a_second_join() -> None:
    assert _DEF.search("def join_folder(folder):")
    assert _DEF.search("export function splitFolder(m) {")
    assert _LAYOUT.search('open(root / "skill/SKILL.md")')
    assert _LAYOUT.search("p = f'pages/{name}.page.json'")


def test_the_release_ingest_reads_the_one_join() -> None:
    """PUB-2a-3 (``app_store.md`` §9): the release checks of
    ``acb_common.app_release`` call this join, and not a copy of it.
    Mutation: give ``app_release`` its own join -> red."""
    from acb_common import app_release

    assert app_release.join_folder is join_folder
    assert app_release.stored_path is stored_path


# ── member input never gives a 500 (ONE-3 review round 1) ─────────────────


def test_a_name_of_the_order_that_is_not_text_is_a_problem() -> None:
    """Review P1: ``{"views": [{}]}`` crashed the join with a TypeError."""
    folder = split_folder(_valid(), {})
    app = json.loads(folder["app.json"])
    app["order"]["views"] = [{}, "all", ["x"]]
    folder["app.json"] = json.dumps(app, indent=2)
    manifest, _, problems = join_folder(folder)
    assert manifest is not None
    paths = [p["path"] for p in problems]
    assert "$.order.views[0]" in paths and "$.order.views[2]" in paths
    assert all(p["file"] == "app.json" for p in problems)


def test_an_id_that_is_not_text_is_never_listed_and_the_validator_names_it() -> None:
    """Review P1: a view ``{"id": ["a"]}`` with ``order`` ``["a"]`` crashed the join."""
    folder = split_folder(_valid(), {})
    app = json.loads(folder["app.json"])
    app["order"]["views"] = ["a", "all", "people"]
    app["views"] = [{"id": ["a"], "block": "markdown", "text": "x"}]
    folder["app.json"] = json.dumps(app, indent=2)
    _, _, problems = join_folder(folder)
    assert any(p["path"] == "$.order.views[0]" for p in problems)  # "a" has no item
    folder["app.json"] = json.dumps({**app, "order": {**app["order"], "views": ["all", "people"]}})
    manifest, _, problems = join_folder(folder)
    assert manifest is not None and manifest["views"][-1]["id"] == ["a"]
    assert any(p["path"].startswith("$.views[2].id") and p["file"] == "app.json"
               for p in problems)


def test_a_number_too_long_for_python_is_a_problem_at_line_1() -> None:
    """Review P1: an integer past 4300 digits raised a plain ValueError."""
    folder = split_folder(_valid(), {})
    folder["data/crew.json"] = '{"name": "crew", "n": ' + "1" * 5000 + "}"
    manifest, _, problems = join_folder(folder)
    assert manifest is None
    assert problems == [{"file": "data/crew.json", "line": 1, "path": "$",
                         "message": "This file holds a number that is too long. Shorten it."}]
    folder = split_folder(_valid(), {})
    folder["skill/SKILL.md"] = "---\ndescription: " + "9" * 5000 + "\n---\n"
    assert join_folder(folder)[2][0]["file"] == "skill/SKILL.md"


def _odd(rng: random.Random, depth: int = 0) -> Any:
    """A JSON value of a random type, sometimes deep or huge."""
    roll = rng.random()
    if depth > 3 or roll < 0.25:
        return rng.choice([None, True, 0, -1.5, "", "x", "a" * 30, {}, []])
    if roll < 0.45:
        return [_odd(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    if roll < 0.65:
        keys = ["id", "name", "views", "actions", "order", "fields", "object", "source",
                "uses", "skill", "objects", "pages", "description", "instructions"]
        return {rng.choice(keys): _odd(rng, depth + 1) for _ in range(rng.randint(0, 4))}
    return rng.choice([[{}], {"views": [{}]}, {"views": [1, None, ["a"]]}, {"x": []},
                       [{"id": ["a"]}], {"id": {"a": 1}}])


_RAW_ODD = ["1" * 5000, "[" * 3000 + "]" * 3000, '{"a": ' + "[" * 3000 + "]" * 3000 + "}",
            "", "nul", '"text"', "[]", "{", '{"a": 1} x', "﻿{}", '{"a": NaN}']


def _mutate(rng: random.Random, folder: dict[str, str]) -> dict[str, str]:
    out = dict(folder)
    for _ in range(rng.randint(1, 4)):
        roll = rng.random()
        if roll < 0.15:
            out[rng.choice(sorted(out))] = rng.choice(_RAW_ODD)
        elif roll < 0.35:
            path = rng.choice(["app.json", "data/visit.json", "data/new.json",
                               "pages/home.page.json", "workflows/run.json", "skill/skill.json"])
            out[path] = json.dumps(_odd(rng))
        elif roll < 0.55:
            try:
                app = json.loads(out.get("app.json", "{}"))
            except (ValueError, RecursionError):
                app = None
            if isinstance(app, dict):
                app[rng.choice(["order", "views", "actions", "skill", "objects", "id"])] = _odd(rng)
                out["app.json"] = json.dumps(app)
        elif roll < 0.7:
            doc = {"name": "visit", rng.choice(["views", "actions", "fields"]): _odd(rng)}
            out["data/visit.json"] = json.dumps(doc)
        elif roll < 0.85:
            out["skill/SKILL.md"] = rng.choice([
                "", "---", "---\n", "---\ndescription: " + json.dumps(_odd(rng)) + "\n---\nx",
                "---\nname: [[[[\n---\n", "---\nbad line\n---", "---\ndescription: " + "[" * 3000])
        elif roll < 0.93:
            _surrogate(rng, out)
        else:
            out.pop(rng.choice(sorted(out)), None)
    return out


#: A lone surrogate, as a JSON escape (in the text of a file) or raw (in a name).
_LONE = "\ud800"


def _surrogate(rng: random.Random, out: dict[str, str]) -> None:
    """Put a lone surrogate in a name of the order, an id, a path or a text."""
    roll = rng.random()
    if roll < 0.3:
        out["app.json"] = json.dumps({"studio": 1, "id": "a", "name": "A", "purpose": "P.",
                                      "order": {"views": [_LONE, "x" + _LONE]},
                                      "views": [{"id": _LONE, "block": "markdown"}]})
    elif roll < 0.5:
        out[f"data/{_LONE}.json"] = json.dumps({"name": _LONE, "fields": []})
    elif roll < 0.7:
        out[f"pages/{_LONE}.tsx"] = "x" + _LONE
    elif roll < 0.85:
        out[f"screens/{_LONE}.tsx"] = "x"
    else:
        out["skill/SKILL.md"] = '---\ndescription: "\\ud800"\n---\n' + _LONE


@pytest.mark.parametrize("seed", range(400))
def test_a_malformed_folder_gives_problems_and_never_raises(seed: int) -> None:
    """Each malformed folder joins to problems. Only ``FolderRefused`` may
    raise, and the route answers it with 409. Any other class is a 500."""
    from acb_skills.studio_tools import complete_record_actions
    from gateway.routes.studio.packages import _encodable

    rng = random.Random(seed)
    folder = _mutate(rng, split_folder(_manifest(rng), _files(rng)))
    for complete in (None, lambda m: complete_record_actions(m)[0]):
        try:
            manifest, _, problems = join_folder(folder, finish=complete)
        except FolderRefused as exc:
            # The 409 body of the route encodes too (review round 2).
            json.dumps(_encodable({"message": str(exc), "path": exc.path}),
                       ensure_ascii=False).encode("utf-8")
            continue
        assert manifest is not None or problems, seed
        for p in problems:
            assert set(p) == {"file", "line", "path", "message"}, seed
        # The 422 body of the route encodes: the default JSONResponse fails otherwise.
        json.dumps(_encodable(problems), ensure_ascii=False).encode("utf-8")


def test_a_lone_surrogate_never_reaches_an_answer() -> None:
    """Review round 2. A lone surrogate from a JSON escape in app.json, and a
    raw one in a path of the body. Each answer encodes as UTF-8 and holds no
    raw surrogate."""
    from fastapi import HTTPException
    from gateway.routes.studio import packages as routes

    folder = split_folder(_valid(), {})
    app = json.loads(folder["app.json"])
    app["order"]["views"] = [_LONE]
    folder["app.json"] = json.dumps(app)  # ensure_ascii: the file text holds the escape
    _, _, problems = join_folder(folder)
    assert any(_LONE in p["message"] for p in problems)  # the join echoes the name
    with pytest.raises(HTTPException) as raised:
        raise routes._folder_refused(problems)
    body = json.dumps(raised.value.detail, ensure_ascii=False)
    assert _LONE not in body and "\\ud800" in body
    body.encode("utf-8")
    for files in ({f"screens/{_LONE}.tsx": "x"}, {"AGENTS.md": "x" + _LONE}):
        with pytest.raises(HTTPException) as raised:
            routes._tree_body({"base": "a" * 64, "files": files})
        assert raised.value.status_code == 422
        assert raised.value.detail["errors"] == [{
            "file": None, "line": None, "path": "$.files", "message": routes.NOT_UTF8}]
