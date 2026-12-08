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
"""

from __future__ import annotations

import ast
import inspect
import textwrap

from acb_playbook.kit_zip import screen_imports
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


def _problems(files: dict[str, str]) -> list[tuple[str, int, str]]:
    return [(p["file"], p["line"], p["message"]) for p in screen_import_problems(files)]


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
    """``refusals`` holds the text of ``resolveScreenImport`` for six specs. The
    build script asks the TypeScript function itself, so a change of either
    wording turns this test red."""
    cases = screen_imports()["refusals"]
    assert len(cases) >= 6
    for case in cases:
        files = dict.fromkeys(case["files"], "")
        assert refusal(case["spec"], case["importer"], files) == case["text"], case["spec"]


def test_an_allowed_import_resolves():
    assert _problems({"screens/visits/index.tsx": OK_IMPORTS}) == []
    for spec in (*load_policy().runtime, *load_policy().vendors):
        assert refusal(spec, "index.tsx", {}) is None, spec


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


def test_only_code_files_under_screens_are_read():
    bad = 'import pad from "left-pad";\n'
    files = {"modules/tax/main.ts": bad, "screens/notes.md": bad, "AGENTS.md": bad, "types/x.ts": bad}
    assert _problems(files) == []
    assert [s.spec for s in import_sites(bad)] == ["left-pad"]


# ── the routes ────────────────────────────────────────────────────────────


def test_the_check_answer_holds_the_import_problems():
    from gateway.routes.studio import packages

    files = {"screens/visits/index.tsx": 'import pad from "left-pad";\nexport default () => pad;\n'}
    out = packages._check_out({"pages/visits/index.tsx": files["screens/visits/index.tsx"]}, [],
                              {"added": [], "skipped": []}, files)
    assert out["ok"] is False
    assert out["problems"] == [{"file": "pages/visits/index.tsx", "line": 1, "path": None,
                                "message": _why("left-pad")}]
    good = packages._check_out({}, [], {"added": [], "skipped": []}, {})
    assert good["ok"] is True and good["problems"] == []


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

    for name in ("check_draft_tree", "check_folder"):
        (call,) = calls(tops[name], "_check_out")
        assert [a.id for a in call.args if isinstance(a, ast.Name)][-1] == "files", name
    for name in ("save_draft_tree", "create_package_from_folder"):
        assert not calls(tops[name], "_check_out"), name
    assert "screen_import_problems" in inspect.getsource(packages._check_out)
    assert check.SCREENS_DIR == "screens"
