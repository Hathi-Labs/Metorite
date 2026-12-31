"""The import check of the screens of a folder (STU-STORE-3, task 5574). R7: this file is the fence.

``gateway.studio.screen_imports`` reads the imports of each file under
``screens/`` of a joined folder, and refuses each import that the Studio
compile (``screenCompile.ts``) refuses. The two check routes of a folder add
its problems. Database-free.

Mutations, each turns a named test red:

* M1. ``refusal`` drops the hint of ``lucide-react``:
  ``test_the_port_words_each_refusal_as_the_browser_does``.
* M2. ``load_policy`` adds a library of its own: ``test_the_policy_is_the_json_of_the_kit``.
* M3. ``import_sites`` reads an ``import type``: ``test_a_type_import_is_left_out``.
* M4. ``_compile_map`` gives a folder screen the whole draft:
  ``test_a_relative_import_resolves_in_the_folder_of_its_screen``.
* M5. ``_check_out`` drops the import problems: ``test_the_check_answer_holds_the_import_problems``.
* M6. ``import_sites`` reads a quote in the text of a JSX element as code:
  ``test_comments_text_and_jsx_hide_no_import_and_make_none``.

PR 4172 review P1-1, the time of the lexer:

* M7. ``_lex`` scans a failed regular expression again at each later ``/``,
  ``_static_spec`` looks for the ``}`` of each ``{`` again, or
  ``_starts_statement`` reads its line again for each word:
  ``test_the_lexer_takes_linear_time`` (each hostile input) turns red.
* M8. ``screen_import_problems`` reads a file map over the cap:
  ``test_a_file_map_over_the_cap_is_not_read``.
* M9. ``_check_out`` runs the check after a join that refused the folder, or
  on the loop: ``test_the_check_answer_holds_the_import_problems`` and
  ``test_both_check_routes_and_no_save_run_the_import_check``.

PR 4172 review P1-2, the contract of the org:

* M10. ``refusal`` allows a library off the code-first fact:
  ``test_off_the_code_first_fact_a_library_is_refused_with_mains_words``.
* M11. A check route passes ``code_first=True``, or the org of the request:
  ``test_both_check_routes_and_no_save_run_the_import_check``.

PR 4172 review P2-1, the parity with esbuild:

* M12. ``_lex`` reads the rest of the file after a stray backtick as a template:
  ``test_the_server_check_agrees_with_esbuild_on_each_parity_case`` (the stray
  backtick cases). ``screenCheck.test.ts`` holds esbuild to the same fixture.

STU-MAPS MAPS-4 (task 6252), the maps of the org:

* M13. ``load_policy`` reads the dark libraries into ``vendors``, or ``refusal`` opens
  them off the fact: ``test_the_check_takes_a_map_only_for_an_org_on_the_fact``.
* M14. A check route passes ``maps=True``, or the org of the request:
  ``test_both_check_routes_and_no_save_run_the_import_check``.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
import textwrap
import time
from pathlib import Path

import pytest
from acb_common.maps_flag import maps_on
from acb_common.studio_flags import code_first_on
from acb_common.studio_paths import MAX_FILES_BYTES
from acb_playbook.kit_zip import STUDIO_EXAMPLES_DIR, screen_imports
from gateway.studio import screen_imports as check
from gateway.studio.screen_imports import import_sites, load_policy, refusal, screen_import_problems

OK_IMPORTS = (
    'import { useState } from "react";\n'
    'import { jsx } from "react/jsx-runtime";\n'
    'import { createRoot } from "react-dom/client";\n'
    'import { Button } from "@cc/ui/blocks";\n'
    'import { format } from "date-fns";\n'
    'import { Canvas } from "@react-three/fiber";\n'
    'import * as THREE from "three";\n'
    "export default function Screen() { return null; }\n"
)


def _problems(files: dict[str, str], *, code_first: bool = True, maps: bool = False) -> list[tuple[str, int, str]]:
    return [(p["file"], p["line"], p["message"]) for p in screen_import_problems(files, code_first=code_first, maps=maps)]


def _why(spec: str) -> str:
    out = refusal(spec, "index.tsx", {"index.tsx": ""})
    assert out is not None
    return out


# ── the one list and the one wording ──────────────────────────────────────


def test_the_policy_is_the_json_of_the_kit():
    data = screen_imports()
    policy = load_policy()
    assert policy.runtime == tuple(data["runtime"])
    assert policy.vendors == tuple(v["spec"] for v in data["vendors"])
    assert policy.computed_text == data["computed_import_text"]
    assert "three" in policy.vendors and "react" in policy.runtime


def test_the_port_words_each_refusal_as_the_browser_does():
    """``refusals`` holds the text of ``resolveScreenImport`` for each case. The
    build script asks the TypeScript function itself, so a change of either
    wording turns this test red. A case with ``code_first`` false is an org off
    ``STUDIO_CODE_FIRST_ORGS`` (PR 4172 review P1-2)."""
    cases = screen_imports()["refusals"]
    assert len(cases) >= 9
    assert {c["spec"] for c in cases if c.get("code_first") is False} >= {"date-fns", "lucide-react"}
    # STU-MAPS MAPS-1a done-when 11 (task 6291): the two map imports are dark. A code-first org off the
    # ``studio_maps`` fact reads the same words in the browser and here, and no map import is in the list.
    assert {c["spec"] for c in cases if c.get("code_first", True)} >= {"maplibre-gl", "@cc/ui/maps"}
    assert not {"maplibre-gl", "@cc/ui/maps"} & set(load_policy().vendors)
    for case in cases:
        files = dict.fromkeys(case["files"], "")
        got = refusal(case["spec"], case["importer"], files, vendors=case.get("code_first", True),
                      maps=case.get("maps", False))
        assert got == case["text"], case["spec"]


def test_the_check_takes_a_map_only_for_an_org_on_the_fact():
    """MAPS-4 done-when 3. Off the fact, or off code first, a map import is refused,
    and the words name no map library but the one that the screen wrote. With the
    fact, a map script from a URL is refused still."""
    policy = load_policy()
    assert policy.map_vendors == ("maplibre-gl", "@cc/ui/maps")
    files = {"screens/sites/index.tsx": 'import { MapView } from "@cc/ui/maps";\n'
                                        'import * as ml from "maplibre-gl";\n'
                                        "export default () => <MapView label={String(ml)} markers={[]} />;\n"}
    assert _problems(files, maps=True) == []
    for facts in ({}, {"maps": False}, {"code_first": False, "maps": True}):
        found = _problems(files, **facts)
        assert [line for _, line, _ in found] == [1, 2], facts
        assert "maplibre-gl" not in found[0][2] and "@cc/ui/maps" not in found[1][2], facts
    for bad in ("https://unpkg.com/leaflet@1.9.4/dist/leaflet.js", "https://maps.googleapis.com/maps/api/js", "leaflet"):
        src = {"screens/sites/index.tsx": f'import "{bad}";\nexport default () => null;\n'}
        ((_, line, text),) = _problems(src, maps=True)
        assert line == 1 and text.startswith(f'A screen may not import "{bad}".'), bad
        assert "The map imports are maplibre-gl and @cc/ui/maps." in text


def test_an_allowed_import_resolves():
    assert _problems({"screens/visits/index.tsx": OK_IMPORTS}) == []
    for spec in (*load_policy().runtime, *load_policy().vendors):
        assert refusal(spec, "index.tsx", {}) is None, spec


def test_off_the_code_first_fact_a_library_is_refused_with_mains_words():
    """P1-2: the browser compile of an org off ``STUDIO_CODE_FIRST_ORGS``
    refuses each curated library, with the words of main."""
    off = [(f, line, m) for f, line, m in _problems({"screens/visits/index.tsx": OK_IMPORTS}, code_first=False)]
    assert [(f, line) for f, line, _ in off] == [("pages/visits/index.tsx", n) for n in (5, 6, 7)]
    assert off[0][2] == ('A screen may not import "date-fns". A screen imports a file of its own, react, '
                         "react/jsx-runtime, react-dom/client or @cc/ui/blocks.")
    for spec in load_policy().runtime:
        assert refusal(spec, "index.tsx", {}, vendors=False) is None, spec
    assert refusal("./part", "index.tsx", {"part.ts": ""}, vendors=False) is None
    lucide = refusal("lucide-react", "index.tsx", {}, vendors=False)
    assert lucide is not None and lucide.endswith("@cc/ui/blocks. Draw icons with Icon from @cc/ui/blocks.")


# ── the problems, with the file and the line ──────────────────────────────


def test_a_refused_import_names_the_folder_file_and_the_line():
    src = 'import { useState } from "react";\n\nimport pad from "left-pad";\nexport default () => pad;\n'
    assert _problems({"screens/visits/index.tsx": src}) == [
        ("pages/visits/index.tsx", 3, _why("left-pad"))]


def test_a_library_subpath_and_an_icon_package_are_refused():
    src = ('import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";\n'
           'import { Plus } from "lucide-react";\n'
           'export default () => null;\n')
    got = _problems({"screens/viewer/index.tsx": src})
    assert [(f, line) for f, line, _ in got] == [("pages/viewer/index.tsx", 1), ("pages/viewer/index.tsx", 2)]
    assert got[1][2].endswith("Draw icons with Icon from @cc/ui/blocks.")


def test_a_relative_import_resolves_in_the_folder_of_its_screen():
    files = {
        "screens/visits/index.tsx": 'import { statusOf } from "./status";\nimport x from "./parts/row";\n'
                                    'import y from "./gone";\nexport default () => null;\n',
        "screens/visits/status.ts": "export const statusOf = () => 1;\n",
        "screens/visits/parts/row.tsx": 'import { statusOf } from "../status";\nexport default 1;\n',
        "screens/shared.ts": "export const s = 1;\n",
    }
    assert _problems(files) == [
        ("pages/visits/index.tsx", 3, 'The file "./gone" is not a file of this screen.')]
    # A folder screen compiles only its own folder, so a file outside it is missing.
    files["screens/visits/status.ts"] = 'import { s } from "../shared";\nexport const statusOf = () => s;\n'
    assert _problems(files)[-1] == ("pages/visits/status.ts", 1,
                                    'The file "../shared" is not a file of this screen.')


def test_a_flat_screen_reads_the_map_of_the_draft_and_no_module():
    files = {
        "screens/Visits.tsx": 'import { s } from "./shared";\nimport t from "../modules/tax/main";\n'
                              "export default () => s;\n",
        "screens/shared.ts": "export const s = 1;\n",
        "modules/tax/main.py": "def main(): pass\n",
    }
    assert _problems(files) == [("pages/Visits.tsx", 2, refusal("../modules/tax/main", "screens/Visits.tsx", {}))]


def test_a_computed_import_is_refused_at_its_line():
    src = ('const name = "./part";\n'
           "export const a = () => import(name);\n"
           "export const b = () => require(\n  name);\n"
           "export const c = () => import(`./${name}`);\n"
           'export const d = () => import("./part");\n'
           "export const e = () => import(`./part`);\n"
           "export default () => null;\n")
    files = {"screens/v/index.tsx": src, "screens/v/part.ts": "export default 1;\n"}
    text = load_policy().computed_text
    assert _problems(files) == [("pages/v/index.tsx", 2, text), ("pages/v/index.tsx", 4, text),
                                ("pages/v/index.tsx", 5, text)]


def test_export_from_and_a_bare_import_are_read():
    src = ('import "left-pad";\n'
           'export * from "is-odd";\n'
           'export * as ns from "is-even";\n'
           'export { a, b as c } from "lodash";\n'
           "export { local };\n"
           "export const local = 1;\n"
           "export default function S() { return null; }\n")
    assert [line for _, line, _ in _problems({"screens/v/index.tsx": src})] == [1, 2, 3, 4]


def test_a_type_import_is_left_out():
    src = ('import type { Row } from "left-pad";\n'
           'import type * as T from "type-only";\n'
           'export type { X } from "types-x";\n'
           'import { type A, B } from "lodash";\n'
           'import type from "default-named-type";\n'
           "export default () => null;\n")
    assert [line for _, line, _ in _problems({"screens/v/index.tsx": src})] == [4, 5]


def test_comments_text_and_jsx_hide_no_import_and_make_none():
    src = textwrap.dedent('''\
        // import x from "commented";
        /* import y from "block";
           require("block") */
        import { useState } from "react";
        const help = "import z from 'string'";
        const re = /import\\("x"\\)/g;
        export default function S() {
          const [n] = useState(0);
          return (
            <div className="p-4">
              <p>Don't import from "Excel" by hand. It's slow.</p>
              <a href="https://example.test/x">Read: import the file</a>
              {n > 1 ? <b>{`${n} rows`}</b> : null}
            </div>
          );
        }
        const late = () => import("left-pad");
        ''')
    assert [(line, msg.split(".")[0]) for _, line, msg in _problems({"screens/v/index.tsx": src})] == [
        (17, 'A screen may not import "left-pad"')]


# ── the time of the lexer (PR 4172 review P1-1) ────────────────────────────

KIB = 1024
#: The longest time of one lexer run. Generous: on a quiet machine the longest run here takes about 0.3 s.
LIMIT_SECONDS = 1.0
#: The most that the time may grow when the text doubles, once a run takes 50 ms.
MAX_GROWTH = 2.5
#: Each text that took more than linear time before the review: a unit to repeat, and the largest size.
#: A hostile text goes to the cap of a draft and beyond. The review sizes are 16 KB, 72 KB and 1 MiB.
HOSTILE = {
    "a regular expression class that never closes": ("/[", 256 * KIB),  # "/[" * 8000 took 52 s
    "an import { that never closes": ("import {;", 256 * KIB),  # "import {;" * 8000 took 108 s
    "a run of ;": (";", 1024 * KIB),  # 1 MiB took 10 s
    "an import that is not first on one long line": ("a import ", 256 * KIB),
    "a TSX screen of 1 MiB": (None, 1024 * KIB),
}
EXAMPLE_SCREEN = STUDIO_EXAMPLES_DIR / "purchase-requests" / "screens" / "requests" / "index.tsx"


def _fill(unit: str, size: int) -> str:
    return (unit * (size // len(unit) + 1))[:size]


def _seconds(src: str) -> float:
    """The best of three runs of ``import_sites``, so one run that another
    process slows does not decide. A run over twice the limit ends the count,
    so a lexer that scans again fails in seconds."""
    best = float("inf")
    for _ in range(3):
        start = time.perf_counter()
        import_sites(src)
        took = time.perf_counter() - start
        best = min(best, took)
        if took > 2 * LIMIT_SECONDS:
            break
    return best


@pytest.mark.parametrize("name", HOSTILE)
def test_the_lexer_takes_linear_time(name):
    """Double the text from 4 KiB to its largest size. Each run ends in under
    a second, and the time grows at most 2.5 times when the text doubles. A
    lexer that scans again turns red at a few KiB, in seconds, not in hours.
    A growth over the bound is measured once again, because another process
    can slow one run."""
    unit, largest = HOSTILE[name]
    unit = unit or EXAMPLE_SCREEN.read_text(encoding="utf-8")
    size, before = 4 * KIB, None
    while size <= largest:
        took = _seconds(_fill(unit, size))
        assert took < LIMIT_SECONDS, f"{size // KIB} KiB took {took:.2f} s"
        if before is not None and before >= 0.05 and took > MAX_GROWTH * before:
            before, took = _seconds(_fill(unit, size // 2)), _seconds(_fill(unit, size))
            assert took <= MAX_GROWTH * before, f"{size // KIB} KiB took {took:.3f} s, half took {before:.3f} s"
        size, before = size * 2, took


def test_the_hostile_inputs_of_the_review_still_read_their_imports():
    assert import_sites("/[" * 8000 + '\nimport pad from "left-pad";\n') == [check.ImportSite("left-pad", 2)]
    assert import_sites("import {;" * 8000) == []
    assert import_sites(";" * 1000 + '\nimport a from "x";\nb import c from "y";\n') == [check.ImportSite("x", 2)]


def test_a_file_map_over_the_cap_is_not_read():
    """The join refuses a file map over the cap of a draft, so the check reads none of it."""
    bad = 'import pad from "left-pad";\n'
    files = {"screens/v/index.tsx": bad + "// " + "x" * MAX_FILES_BYTES + "\n"}
    assert not check.within_cap(files)
    assert screen_import_problems(files, code_first=True) == []
    assert check.within_cap({"screens/v/index.tsx": bad})
    assert len(screen_import_problems({"screens/v/index.tsx": bad}, code_first=True)) == 1


def test_only_code_files_under_screens_are_read():
    bad = 'import pad from "left-pad";\n'
    files = {"modules/tax/main.ts": bad, "screens/notes.md": bad, "AGENTS.md": bad, "types/x.ts": bad}
    assert _problems(files) == []
    assert [s.spec for s in import_sites(bad)] == ["left-pad"]


# ── the parity with esbuild (PR 4172 review P2-1) ──────────────────────────

PARITY = Path(__file__).resolve().parents[1] / "fixtures" / "studio_screen_import_parity.json"


def _spec_of(message: str) -> str | None:
    """The quoted name of a refusal, or None for a computed import."""
    return None if message == load_policy().computed_text else message.split('"')[1]


def _parity_cases() -> list[dict]:
    return json.loads(PARITY.read_text(encoding="utf-8"))["cases"]


@pytest.mark.parametrize("case", _parity_cases(), ids=lambda c: c["name"])
def test_the_server_check_agrees_with_esbuild_on_each_parity_case(case):
    """``refused`` is what esbuild refuses, and the vitest ``screenCheck.test.ts``
    holds esbuild to it. ``server`` replaces it only for a pinned gap, with ``gap``."""
    found = screen_import_problems(case["files"], code_first=case.get("code_first", True),
                                   maps=case.get("maps", False))
    got = [[p["file"], p["line"], _spec_of(p["message"])] for p in found]
    assert got == case.get("server", case["refused"])
    assert ("server" in case) == ("gap" in case), "a pinned gap says why"


def test_the_parity_fixture_pins_the_two_gaps_of_the_review():
    names = {c["name"]: c for c in _parity_cases()}
    fixed = names["a stray backtick in JSX text hides no later require (review P2-1, fixed)"]
    assert "server" not in fixed and fixed["refused"]
    pinned = names["a JSX text line that starts with an import (review P2-1, pinned)"]
    assert pinned["refused"] == [] and pinned["server"] and pinned["gap"]


# ── the routes ────────────────────────────────────────────────────────────


def test_the_check_answer_holds_the_import_problems():
    from gateway.routes.studio import packages

    files = {"screens/visits/index.tsx": 'import pad from "left-pad";\nexport default () => pad;\n'}
    folder = {"pages/visits/index.tsx": files["screens/visits/index.tsx"]}
    record = {"added": [], "skipped": []}
    out = asyncio.run(packages._check_out(folder, [], record, files, manifest={}, code_first=True))
    assert out["ok"] is False
    assert out["problems"] == [{"file": "pages/visits/index.tsx", "line": 1, "path": None,
                                "message": _why("left-pad")}]
    good = asyncio.run(packages._check_out({}, [], record, {}, manifest={}, code_first=True))
    assert good["ok"] is True and good["problems"] == []
    # P1-2: the arm of the org decides a library.
    lib = {"screens/v/index.tsx": 'import { format } from "date-fns";\nexport default () => format;\n'}
    assert asyncio.run(packages._check_out({}, [], record, lib, manifest={}, code_first=True))["ok"] is True
    off = asyncio.run(packages._check_out({}, [], record, lib, manifest={}, code_first=False))
    assert [p["message"] for p in off["problems"]] == [refusal("date-fns", "index.tsx", {}, vendors=False)]
    # MAPS-4: so does the maps fact, and it is off by default.
    site = {"screens/v/index.tsx": 'import { MapView } from "@cc/ui/maps";\nexport default () => MapView;\n'}
    on = asyncio.run(packages._check_out({}, [], record, site, manifest={}, code_first=True, maps=True))
    assert on["ok"] is True
    assert asyncio.run(packages._check_out({}, [], record, site, manifest={}, code_first=True))["ok"] is False
    # S3e (task 6739): a record view that names no object is a problem of the check.
    bare = {"views": [{"id": "list", "block": "table"}]}
    out = asyncio.run(packages._check_out({"app.json": json.dumps(bare)}, [], record, {}, manifest=bare, code_first=True))
    assert out["ok"] is False and [p["path"] for p in out["problems"]] == ["$.views[0].object"]
    # A join that refused the folder: its problems stand alone, and the check reads no file.
    refused = [{"file": "app.json", "line": 1, "path": "$", "message": "The join refused it."}]
    out = asyncio.run(packages._check_out(folder, refused, record, files, manifest=None, code_first=True))
    assert out["problems"] == refused


def test_both_check_routes_and_no_save_run_the_import_check():
    """Only the two check routes answer through ``_check_out``. A save keeps the
    rule of a save of the IDE, and the compile of the browser refuses the
    import at view time."""
    from gateway.routes.studio import packages

    tree = ast.parse(textwrap.dedent(inspect.getsource(packages)))
    tops = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}

    def calls(node: ast.AST, name: str) -> list[ast.Call]:
        return [c for c in ast.walk(node) if isinstance(c, ast.Call)
                and isinstance(c.func, ast.Name) and c.func.id == name]

    # STU-ISO-1: the part of each route that a large check runs again.
    for name in ("_checked_tree", "_checked_folder"):
        (call,) = calls(tops[name], "_check_out")
        assert [a.id for a in call.args if isinstance(a, ast.Name)][-1] == "files", name
        # P1-1: the check runs only on a folder that the join took.
        (joined,) = [k.value for k in call.keywords if k.arg == "manifest"]
        assert ast.unparse(joined) == "_manifest", name
        assert any(isinstance(a, ast.Await) and a.value is call for a in ast.walk(tops[name])), name
        # P1-2: the arm is the one reader of the flag, for the org of the session (R5).
        (code_first,) = [k.value for k in call.keywords if k.arg == "code_first"]
        assert ast.unparse(code_first) == "code_first_on(user.organization_id)", name
        # MAPS-4: the maps fact too.
        (maps,) = [k.value for k in call.keywords if k.arg == "maps"]
        assert ast.unparse(maps) == "maps_on(user.organization_id)", name
    for name in ("save_draft_tree", "_put_tree", "create_package_from_folder", "_made_tree"):
        assert not calls(tops[name], "_check_out"), name
    source = inspect.getsource(packages._check_out)
    # P1-1 and STU-ISO-1: the lexer runs through the gate, off the loop, and in a child for
    # a large app. The gate holds the slots.
    assert "await _import_problems(files, code_first=code_first, maps=maps)" in source
    gate = inspect.getsource(packages._import_problems)
    assert "studio_child.imports(files, screen_import_check.screen_import_problems" in gate
    assert "to_thread" not in gate
    assert "code_first=code_first" in source and "maps=maps" in source
    assert packages.maps_on is maps_on
    assert packages.code_first_on is code_first_on
    assert check.SCREENS_DIR == "screens"
