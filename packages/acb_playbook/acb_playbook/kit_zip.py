"""Build the agent kit of one client as a zip (KIT-4a, ``orchestration_playbook.md`` §6a).

The zip holds the core (``AGENTS.md``), the skill folder, the files of the pack
of the client, the MCP address, a ``KIT_VERSION`` file, a ``SHA256SUMS`` file
and a short ``README.md``. It holds no token and no organization data. The
build is deterministic: the same input gives the same bytes.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from acb_common import brand as _brand
from acb_common.studio_paths import MODULE_FILES

from acb_playbook.loader import CONTENT_DIR, parse_topic

CLIENTS = ("claude", "codex", "copilot", "gemini", "antigravity", "generic")

PACKS_DIR = CONTENT_DIR.parent / "packs"
#: The MCP address that the pack files hold. The build replaces this exact string.
DEFAULT_MCP_URL = "https://mcp.metorite.com/mcp"
#: The server name that the pack files and ``_STEP`` hold. AROH-3e: the build
#: puts the brand key in its place.
_DEFAULT_SERVER = re.compile(r"\bmetorite\b")
_VERSION_LINE = re.compile(r"^kit_version: (\d+)$", re.M)
#: A fixed time, so the same input gives the same bytes.
_STAMP = (1980, 1, 1, 0, 0, 0)

#: ``{client: {zip path: file name in packs/<client>/}}``. README.md never ships as is.
PACK_PATHS: dict[str, dict[str, str]] = {
    "claude": {".claude/settings.json.example": "settings.json.example"},
    "codex": {".codex/config.toml.example": "config.toml.example"},
    "copilot": {
        ".github/copilot-instructions.md": "copilot-instructions.md",
        ".vscode/mcp.json.example": "vscode-mcp.json.example",
        "coding-agent-mcp.json.example": "coding-agent-mcp.json.example",
    },
    "gemini": {"GEMINI.md": "GEMINI.md", ".gemini/settings.json.example": "settings.json.example"},
    "antigravity": {
        "GEMINI.md": "../gemini/GEMINI.md",
        ".agents/mcp_config.json.example": "mcp_config.json.example",
    },
}

#: The last step of the Claude Code README (task 5120). The UI says the same words.
_CLAUDE_OPTIONAL = "Optional: if you already connected another organization, turn its server off for this project in `/mcp`."

#: The third line of the README: the one step that is special to the client.
_STEP = {
    "claude": (
        "CLAUDE.md imports AGENTS.md. Then run this command: "
        "claude mcp add --scope project --transport http {claude_server} {url}\n"
        "The command writes .mcp.json in your repo. It holds only the server name and address, "
        "and no token, so it is safe to commit."
    ),
    "codex": "Add .codex/config.toml.example to .codex/config.toml, then run: codex mcp login {server}.",
    "copilot": "Rename .vscode/mcp.json.example to .vscode/mcp.json. For GitHub.com, use coding-agent-mcp.json.example.",
    "gemini": "Merge .gemini/settings.json.example into .gemini/settings.json, then run: /mcp auth {server}.",
    "antigravity": "Rename .agents/mcp_config.json.example to .agents/mcp_config.json, then restart Antigravity.",
    "generic": "Add mcp.json.example to the MCP settings of your client. The address is {url}.",
}


def org_slug(raw: str | None) -> str:
    """A short slug of an organization: lower case, ``[a-z0-9-]``. There is no cap, so two slugs never share a name.

    Runs of other characters become one ``-``. The ends are trimmed. Empty in, empty out.
    The master for the TypeScript twin ``mcpOrgSlug`` in ``workbench/control_plane/src/lib/brand.ts``.
    ``tests/unit/test_brand_mcp.py`` pins the two to the same cases.
    """
    return re.sub(r"[^a-z0-9]+", "-", str(raw or "").lower()).strip("-")


def claude_server_name(org: str | None = None) -> str:
    """The name of the server in ``.mcp.json``: ``<brand>-<org>``, or the brand when *org* has no slug.

    Task 5120: a repo that serves two organizations needs one name for each.
    """
    slug = org_slug(org)
    brand_name = _brand.mcp_server_name()
    return f"{brand_name}-{slug}" if slug else brand_name


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _body(path: Path, *, connections: bool = False, apis: bool = False) -> str:
    """A topic file without its playbook header block."""
    return parse_topic(_text(path), connections=connections, apis=apis).body.rstrip() + "\n"


def kit_version() -> int:
    """The ``kit_version`` of the core. The MCP reports the same value."""
    return int(_VERSION_LINE.findall(_text(CONTENT_DIR / "kit" / "agents-md.md"))[0])


def kit_versions() -> dict[str, int]:
    """``{client: kit_version}`` for every client. One core serves all of them,
    so the number is the same. The MCP shows this map (KIT-5)."""
    version = kit_version()
    return {client: version for client in CLIENTS}


def _branded(text: str) -> str:
    """*text* in the words of this brand. With the default brand, *text* itself.

    AROH-3e (task 4808): the word "Metorite" becomes the product name, and the
    server name ``metorite`` becomes the brand key. Call it before the MCP
    address goes in, so an address that holds the word stays as it is.
    """
    b = _brand.current_brand()
    if b.key == _brand.DEFAULT_BRAND:
        return text
    return _DEFAULT_SERVER.sub(b.key, _brand.branded(text))


def _with_url(text: str, url: str) -> str:
    """*text* in the words of this brand, with *url* for the default MCP address."""
    return url.join(_branded(part) for part in text.split(DEFAULT_MCP_URL))


def readme_name() -> str:
    """The file name of the README: ``METORITE_KIT.md`` for Metorite.

    AROH-3e: a member reads this name, so it follows the product name.
    """
    return f"{_brand.product_name().upper()}_KIT.md"


def _readme(client: str, mcp_url: str, version: int, org: str | None = None) -> str:
    lines = [
        f"{_brand.product_name()} agent kit for {client}, kit_version {version}.",
        "Unzip the files into your project. If AGENTS.md, CLAUDE.md or GEMINI.md exists, merge the two files.",
        _STEP[client].format(url=mcp_url, server=_brand.mcp_server_name(), claude_server=claude_server_name(org)),
        "Sign in with OAuth, or mint a box token. The kit holds no token.",
        *([_CLAUDE_OPTIONAL] if client == "claude" else []),
        "Then send the first message: Call my_work.",
    ]
    return "\n".join(lines) + "\n"


def build_files(client: str, mcp_url: str, org: str | None = None) -> dict[str, bytes]:
    """``{path: bytes}`` of the kit, with ``SHA256SUMS`` included.

    *org* is the slug of the member's organization. Only the Claude Code README line uses it.
    The caller reads it from the authenticated org record, never from the request.
    """
    if client not in CLIENTS:
        raise ValueError("unknown client")
    url = str(mcp_url or "").strip()
    if not url:
        raise ValueError("the MCP address is empty")
    version = kit_version()
    text: dict[str, str] = {"AGENTS.md": _body(CONTENT_DIR / "kit" / "agents-md.md")}
    for path in sorted((CONTENT_DIR / "kit" / "skill").glob("*.md")):
        text[f"kit/skill/{path.name}"] = _body(path)
    for dest, name in PACK_PATHS.get(client, {}).items():
        text[dest] = _text(PACKS_DIR / client / name)
    if client == "claude":
        text["CLAUDE.md"] = "@AGENTS.md\n"
    files = {p: _with_url(t, url).encode("utf-8") for p, t in text.items()}
    if client == "generic":
        server = {_brand.mcp_server_name(): {"url": url}}
        files["mcp.json.example"] = (json.dumps({"mcpServers": server}, indent=2) + chr(10)).encode("utf-8")
    # Not README.md: a project already has one, and an unzip would replace it.
    files[readme_name()] = _readme(client, url, version, org).encode("utf-8")
    files["KIT_VERSION"] = f"{version}\n".encode()
    sums = "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n" for p in sorted(files))
    files["SHA256SUMS"] = sums.encode("utf-8")
    return files


def build_kit_zip(client: str, mcp_url: str, org: str | None = None) -> bytes:
    """The zip of one client. Deterministic: fixed times, sorted entries."""
    return zip_files(build_files(client, mcp_url, org))


def zip_files(files: dict[str, bytes]) -> bytes:
    """The zip of *files*. Deterministic: fixed times, sorted entries. The ONE zip writer: the pull of a Studio
    app uses it too (STU-CAP-2 slice B2)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(files):
            info = zipfile.ZipInfo(path, _STAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            zf.writestr(info, files[path])
    return buf.getvalue()


# ── The outside kit of a Studio app (ONE-6, ``ai_studio.md`` §6.5) ────────────
#
# A coding agent outside Metorite builds a Studio app in a folder. The kit gives
# it the rules (``AGENTS.md``, from the playbook topic ``studio-app``), a
# ``CLAUDE.md`` and a ``GEMINI.md`` that point to them, a JSON Schema for each
# file of the folder, the types of ``window.cc`` and of the UI kit, and a mock
# door with sample rows. It holds no token, no MCP address and no org data.

#: The files that ``workbench/control_plane/scripts/build-studio-kit.mjs`` makes
#: from the source of the app (types, mock door), and the sample rows of the mock.
STUDIO_KIT_DIR = Path(__file__).resolve().parent / "studio_kit"
#: The topic that is the ``AGENTS.md`` of the kit. ``read_playbook`` serves it too.
STUDIO_APP_TOPIC = "studio-app"
#: ``{kit path: the folder path that it checks}``. The order of ``ai_studio.md`` §6.5.
STUDIO_SCHEMAS = {
    "schemas/app.schema.json": "app.json",
    "schemas/data.schema.json": "data/<object>.json",
    "schemas/page.schema.json": "pages/<name>.page.json",
    "schemas/workflow.schema.json": "workflows/<name>.json",
}
#: The keys of the manifest that live in their own files, so ``app.json`` holds none.
#: ``skill`` lives in ``skill/SKILL.md``.
APP_ELSEWHERE = ("objects", "pages", "workflows", "skill")
#: The keys of the manifest that a data file holds beside its object.
DATA_EXTRA = ("views", "actions")
_DIALECT = "https://json-schema.org/draft/2020-12/schema"
_REF = re.compile(r'"#/\$defs/([A-Za-z0-9_]+)"')

_STUDIO_GEMINI = (
    "# Rules for Antigravity and Gemini\n\n"
    "Read `AGENTS.md` in this folder. It holds every rule of this Studio app folder.\n"
    "This file holds no copy of the rules.\n"
)

#: STU-STORE-3: the screens of the folder are ``pages/<name>/index.tsx``, with the files beside it.
#: ``skipLibCheck`` keeps the check on the screens, not on the types of each library.
_STUDIO_TSCONFIG = {
    "compilerOptions": {
        "strict": True, "noEmit": True, "jsx": "react-jsx", "module": "esnext",
        "moduleResolution": "bundler", "target": "es2022", "lib": ["dom", "es2022"], "resolveJsonModule": True,
        "skipLibCheck": True,
        "paths": {"@cc/ui/blocks": ["./types/ui-kit.d.ts"], "@cc/ui/maps": ["./types/maps.d.ts"]},
    },
    "include": ["types/*.d.ts", "pages/**/*.ts", "pages/**/*.tsx", "mock/*.ts"],
}

#: The file of the imports of a screen (STU-STORE-3, task 5574). ``build-studio-kit.mjs`` writes it
#: from ``screenCompile.ts``. The kit ``package.json``, the libraries of ``AGENTS.md`` and the import
#: check of the gateway (``gateway/studio/screen_imports.py``) read it. No other list exists.
SCREEN_IMPORTS_FILE = STUDIO_KIT_DIR / "screen_imports.json"
#: The line of the topic ``studio-app`` that the build replaces with the libraries.
LIBRARIES_MARKER = "<!-- studio-kit:libraries -->"
#: The command of the kit: the types, then the compile of each screen, as Studio compiles it.
STUDIO_CHECK_SCRIPT = "node check/screen-compile.mjs && tsc -p ."
#: STU-ONE-6b: ``npm test`` of the kit. It runs each ``pages/<name>/tests/*.test.ts``. Studio runs no app test.
STUDIO_TEST_SCRIPT = "node check/run-tests.mjs"
#: The first example apps of the kit, each one a draft as the store keeps it: ``manifest.json`` and
#: ``screens/``. The build splits each one into a folder with ``split_folder``, as ``studio_pull`` does.
#: Task 5554 adds the reference apps of the template registry (``acb_common.studio_templates``,
#: ``CODE_TEMPLATE_IDS``) beside them, read in place, so the library holds no second copy of an app.
STUDIO_EXAMPLES_DIR = Path(__file__).resolve().parent / "studio_examples"
#: The suffixes of the made files of ``studio_kit/`` that the zip holds.
_KIT_SUFFIXES = {".ts", ".json", ".mjs"}
#: PR 4172 review P1-2: the stamp of the contract of the org that downloads the kit. The route writes
#: ``{"codeFirst": code_first_on(org)}``. ``npm run check`` (``outsideKit/screenCheck.ts``) reads it, and a
#: preview passes it to the mock door. Off, Studio refuses each curated library, and the real door takes
#: only ``{data}`` or ``{id, data}``. No stamp reads as off, as the server reader fails closed.
#: STU-MAPS MAPS-4 (task 6252): the stamp also holds ``maps`` and ``mapsRoute``, the map facts of the org. MAPS-3b
#: (task 6452) adds ``mapsPlace``. Each one is off without ``codeFirst``.
KIT_STAMP = "kit.json"


def live_manifest_schema() -> dict:
    """The live manifest schema: the body that ``studio_describe`` serves for the part ``manifest``."""
    from acb_common.studio_manifest import Manifest

    return Manifest.model_json_schema()


def _with_defs(root: dict, defs: dict) -> dict:
    """*root* with each ``$defs`` entry that it reaches, in name order."""
    need: set[str] = set()
    todo = [root]
    while todo:
        for name in _REF.findall(json.dumps(todo.pop())):
            if name not in need:
                need.add(name)
                todo.append(defs[name])
    return {**root, **({"$defs": {k: defs[k] for k in sorted(need)}} if need else {})}


def order_schema() -> dict:
    """The ``order`` key of ``app.json``: the names of each list in their stored order (``studio_folder``
    rule 1). It is a key of the folder, not of the manifest, so the live schema does not hold it.
    STU-STORE-3: without it, an ``app.json`` that ``studio_pull`` gives fails the kit schema."""
    from acb_common.studio_folder import ORDERED

    return {
        "type": "object",
        "description": "The names of each list in their stored order. studio_pull writes it, and the join reads it.",
        "properties": {k: {"type": "array", "items": {"type": "string"}} for k in ORDERED},
        "additionalProperties": False,
    }


def studio_file_schemas(live: dict | None = None) -> dict[str, dict]:
    """``{kit path: schema}`` for each JSON file of the folder, cut from the live schema.

    No part is written by hand. ``app.json`` is the root without :data:`APP_ELSEWHERE`, with the
    ``order`` key of the folder (:func:`order_schema`).
    A data file is ``ObjectDef`` with :data:`DATA_EXTRA` of the root. A page file is
    ``PageDef``, and a workflow file is ``WorkflowDef``.
    """
    src = json.loads(json.dumps(live if live is not None else live_manifest_schema()))
    defs = src.pop("$defs", {})
    root_props = src.get("properties", {})
    app = {**src, "properties": {**{k: v for k, v in root_props.items() if k not in APP_ELSEWHERE},
                                 "order": order_schema()}}
    app["required"] = [k for k in src.get("required", []) if k not in APP_ELSEWHERE]
    obj = defs["ObjectDef"]
    data = {**obj, "properties": {**obj.get("properties", {}), **{k: root_props[k] for k in DATA_EXTRA}}}
    parts = {
        "schemas/app.schema.json": app,
        "schemas/data.schema.json": data,
        "schemas/page.schema.json": defs["PageDef"],
        "schemas/workflow.schema.json": defs["WorkflowDef"],
    }
    out: dict[str, dict] = {}
    for path, part in parts.items():
        note = f"The file {STUDIO_SCHEMAS[path]} of a Studio app. Cut from the live manifest schema of studio_describe."
        out[path] = {"$schema": _DIALECT, "$comment": note, **_with_defs(part, defs)}
    return out


def studio_kit_version() -> int:
    """The version of the Studio app kit: the version of the topic ``studio-app``."""
    return parse_topic(_text(CONTENT_DIR / f"{STUDIO_APP_TOPIC}.md")).version


def screen_imports() -> dict:
    """The imports of a screen: ``screen_imports.json`` of the kit."""
    return json.loads(_text(SCREEN_IMPORTS_FILE))


def studio_package(imports: dict | None = None, *, maps: bool = False) -> dict:
    """The kit ``package.json``: each library at its pin, its types, React, TypeScript and esbuild.
    Studio does not take this file. *maps* adds the package of the map engine (MAPS-4)."""
    kit = (imports if imports is not None else screen_imports())["kit"]
    dev = {**kit["devDependencies"], **(kit["darkDevDependencies"]["maps"] if maps else {})}
    return {"private": True, "scripts": {"check": STUDIO_CHECK_SCRIPT, "test": STUDIO_TEST_SCRIPT},
            "devDependencies": {k: dev[k] for k in sorted(dev)}}


def maps_section(imports: dict, *, place: bool = False) -> str:
    """The map part of ``AGENTS.md``, for an org with maps on (MAPS-4). The rule is ``STUDIO_MAP_RULES``, never a copy.
    *place* adds ``STUDIO_PLACE_RULES`` and the lines of the place search (MAPS-3b)."""
    from acb_common.studio_map_rules import STUDIO_MAP_RULES, STUDIO_PLACE_RULES

    lines = ["### Maps", "", "Maps are on for your organization (`maps` in `kit.json`), so a screen may also import:", ""]
    for v in (v for v in imports["dark_vendors"] if v["dark"] == "maps"):
        what = ("the map of Studio. `types/maps.d.ts` holds its types, and `package.json` does not name it"
                if v.get("source") == "kit" else f"the map engine, version {v['version']}. `MapView` loads it for you")
        lines.append(f"- `{v['spec']}`: {what}.")
    lines += [
        "", STUDIO_MAP_RULES.strip(),
        "- The page around the screen gets each tile and each route, with the caps of Metorite. The screen gets no key.",
        "- `useRoute` gives an `error` when `mapsRoute` is `false` in `kit.json`. Show its words.",
        "- The mock gives a blank tile and a straight sample route. Look at the real map in the Studio preview.",
    ]
    if place:
        lines += [
            STUDIO_PLACE_RULES.strip(),
            "- `PlaceSearch` calls `cc.maps.place({q})`. The mock and the Studio preview give one sample place.",
        ]
    return "\n".join(lines)


def libraries_section(imports: dict | None = None, *, maps: bool = False, maps_place: bool = False) -> str:
    """The libraries of ``AGENTS.md``, made from ``screen_imports.json``. *maps* adds :func:`maps_section`, and
    *maps_place* its place rule."""
    data = imports if imports is not None else screen_imports()
    runtime = ", ".join(f"`{s}`" for s in data["runtime"])
    lines = [
        f"A screen imports only these modules. Each other import fails the compile. "
        f"The list comes from the compiler of Studio ({data['compiler']}).",
        "",
        f"- {runtime}: React and the UI kit, from the runtime of the frame.",
        "- A relative path, such as `./parts`, to a file in the folder of the same screen.",
        "- A library of this table, by its exact name. A subpath, such as `three/examples/jsm/...`, is not on the list.",
        "",
        "| Library | Version | Shares one copy of | Use |",
        "|---|---|---|---|",
    ]
    for v in data["vendors"]:
        shares = ", ".join(f"`{n}`" for n in v["needs"]) or "-"
        lines.append(f"| `{v['spec']}` | {v['version']} | {shares} | {v.get('use', '-')} |")
    lines += ["", "`package.json` pins each library at this version, so `tsc` reads the same types."]
    if maps:
        lines += ["", maps_section(data, place=maps_place)]
    return "\n".join(lines)


#: STU-CAP-2 slice B1 (task 7360). The top folders of the kit that no push sends. ``KIT_FOLDERS`` of
#: ``outsideKit/codeSize.ts`` is the same list, and ``test_mcp_edge_studio_app_upload.py`` holds the two equal.
KIT_FOLDERS = ("check", "examples", "mock", "samples", "schemas", "types")
#: The name of the zip that both commands make. Neither command puts a ``.zip`` file in the zip.
ZIP_NAME = "studio-app.zip"
#: What the zip of an app holds, beside each other ``.ts`` and ``.tsx`` file: the paths that the store takes. A
#: path below, a JSON file under one of three folders, and the files of a logic module (``MODULE_FILES``).
ZIP_FILES = ("app.json", "AGENTS.md", "listing.json", "skill/SKILL.md", "skill/skill.json")
ZIP_JSON_FOLDERS = ("data", "pages", "workflows")
#: The folders that the zip leaves out at each depth. A Python run writes ``__pycache__`` into a logic module.
ZIP_SKIP_FOLDERS = ("node_modules", "__pycache__")


def _re_any(names: tuple[str, ...]) -> str:
    return "(" + "|".join(name.replace(".", "\\.") for name in names) + ")"


#: The ONE rule of what the zip command holds and what it leaves out. The PowerShell command holds these two texts,
#: :func:`zip_takes` reads them, and the test runs the POSIX command against :func:`zip_takes`.
_TAKES = (f"^({_re_any(ZIP_FILES)}|{_re_any(ZIP_JSON_FOLDERS)}/.+\\.json|logic/.+/{_re_any(MODULE_FILES)}"
          "|.+\\.tsx?)$")
_SKIPS = f"(^|/)(\\.|{_re_any(ZIP_SKIP_FOLDERS)}/)|^{_re_any(KIT_FOLDERS)}/"


def zip_takes(path: str) -> bool:
    """True when the zip command puts the file *path* of an app folder in the zip. The upload door reads it: a
    stored file that is not in a zip, and that the command leaves out, stops the push (STU-CAP-2 slice B1)."""
    return re.search(_TAKES, path) is not None and re.search(_SKIPS, path) is None


#: The one command for each shell that makes the zip and prints its size and its SHA-256. Each one is an
#: allow-list, it opens no hidden folder, and a link of the app stops it (:data:`ZIP_LINK_STOP`). ``zip -D`` makes no folder entry, because each entry
#: counts. The PowerShell command names each entry itself: ``Compress-Archive`` of PowerShell 5.1 writes ``\\`` in a
#: path. It walks the folders itself, because ``-Recurse`` of 5.1 follows a junction. It reads ``LinkType``, because
#: a file of OneDrive is a reparse point too, and it is no link. A folder that does not open stops both commands. A
#: link with no file behind it stops the POSIX command, because it can be a folder of the app.
#: ``unset`` ends an exported name, because an exported long list is too long for the next program.
_FIND = ("find . \\( -name '.?*'"
         + "".join(f" -o -name {name}" for name in ZIP_SKIP_FOLDERS)
         + "".join(f" -o -path ./{name}" for name in KIT_FOLDERS)
         + " \\) -prune -o -type ")
_FIND_NAMES = " -o ".join([
    *(f"-path ./{name}" for name in ZIP_FILES), *(f"-path './{name}/*.json'" for name in ZIP_JSON_FOLDERS),
    *(f"-path './logic/*/{name}'" for name in MODULE_FILES), "-name '*.ts'", "-name '*.tsx'"])
#: What each command prints after the links that stop it. No zip is there then. A link is no file of the app, and
#: the door cannot see it, so a push without its file would delete the stored one.
ZIP_LINK_STOP = "No zip was made. Each path above is a link. Put the real file or folder in its place, then run this again."
ZIP_POSIX = (
    f"rm -f {ZIP_NAME}; unset l f; l=$({_FIND}l \\( {_FIND_NAMES} -o ! -exec test -f {{}} \\; \\) -print) &&"
    f" f=$({_FIND}f \\( {_FIND_NAMES} \\) -print) &&"
    f" if [ -n \"$l\" ]; then printf '%s\\n' \"$l\" '{ZIP_LINK_STOP}'; false;"
    f" else printf '%s\\n' \"$f\" | zip -q -X -D {ZIP_NAME} -@"
    f" && wc -c < {ZIP_NAME} && (sha256sum {ZIP_NAME} 2>/dev/null || shasum -a 256 {ZIP_NAME}); fi")
ZIP_POWERSHELL = (
    f"& {{ $ErrorActionPreference = 'Stop'; $d = (Get-Location).ProviderPath; $z = Join-Path $d '{ZIP_NAME}'; Remove-Item $z -ErrorAction Ignore;"
    " Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem;"
    " $a = [IO.Compression.ZipFile]::Open($z, 'Create'); $l = @();"
    " $q = New-Object System.Collections.Queue; $q.Enqueue($d);"
    " try { while ($q.Count) { Get-ChildItem -Force -LiteralPath $q.Dequeue() | ForEach-Object {"
    " $n = $_.FullName.Substring($d.Length).TrimStart('\\', '/') -replace '\\\\', '/';"
    f" $s = $n; if ($_.PSIsContainer) {{ $s = $n + '/' }}; if ($s -cnotmatch '{_SKIPS}') {{"
    " if ('SymbolicLink', 'Junction' -contains $_.LinkType)"
    f" {{ if ($_.PSIsContainer -or $n -cmatch '{_TAKES}') {{ $l += $n }} }}"
    " elseif ($_.PSIsContainer) { $q.Enqueue($_.FullName) }"
    f" elseif ($n -cmatch '{_TAKES}')"
    " { [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($a, $_.FullName, $n) } } } } }"
    f" finally {{ $a.Dispose() }}; if ($l) {{ Remove-Item $z; $l; '{ZIP_LINK_STOP}' }}"
    " else { (Get-Item $z).Length; (Get-FileHash $z).Hash } }")
#: The start of the paragraph of the topic that :func:`with_zip_push` replaces.
LARGE_FOLDER = "For a larger folder, first call `studio_push`"


def zip_pull_section() -> str:
    """How an agent gets a whole app as one zip (STU-CAP-2 slice B2). The answer of ``studio_pull`` carries the
    command, because it holds the link."""
    return "\n".join([
        "To change an app that is a draft already, get the whole draft as one zip.",
        "",
        "1. Call `studio_pull` with `package_id` and `as_zip` as `true`. The answer holds `tree_sha`, `download` and"
        " `zip_leaves_out`, and no file.",
        "2. Read `zip_leaves_out` before you edit. It names the stored files that the zip command below leaves out, and a"
        " push of a zip without them saves nothing. Its `next_step` says how to keep each file, or delete it. After a"
        " change of the draft, move the folder of step 3 away, and call `studio_pull` again.",
        "3. Run the `curl` or the `powershell` of `download`. It makes a new folder, `studio-app-` with the first 8"
        " characters of `package_id`, and unpacks the app there. It stops when that folder exists. The link works for 10"
        " minutes.",
        "4. Edit the files in that folder, and make the next zip there. An older folder can hold a file that the draft no"
        " longer has. Send the `tree_sha` of this answer as `base`.",
    ])


def zip_push_section() -> str:
    """How an agent sends a whole app as one zip (STU-CAP-2 slice B1)."""
    from acb_common.app_release import MAX_ZIP_BYTES
    from acb_common.studio_limits import MIB

    return "\n".join([
        f"For a larger folder, send the app as one zip of at most {MAX_ZIP_BYTES // MIB} MiB. One push saves it all.",
        "",
        f"1. In the app folder, run the command for your shell. It makes `{ZIP_NAME}` from the paths of the folder table"
        " and the `.ts` and `.tsx` files. Then it prints the size in bytes and the SHA-256. When a path of the app is a link,"
        " it prints the path and makes no zip.",
        "",
        "   It leaves out each file under " + ", ".join(f"`{name}/`" for name in KIT_FOLDERS) + ", because this kit has"
        " those folders. It also leaves out "
        + ", ".join(f"`{name}/`" for name in ZIP_SKIP_FOLDERS) + " and each name that starts with a dot. So keep your own"
        " code in another folder, such as `lib/`.",
        "",
        "   In a POSIX shell:",
        "",
        "   ```sh",
        f"   {ZIP_POSIX}",
        "   ```",
        "",
        "   In PowerShell 5.1 or 7:",
        "",
        "   ```powershell",
        f"   {ZIP_POWERSHELL}",
        "   ```",
        "",
        "2. Call `studio_check` with `zip` (`size_bytes` and `sha256`) in place of `files`. To check a draft, also send"
        " `package_id` and `replace` as `true`. Then run the command of `upload` in the answer. It sends the zip and prints"
        " each problem.",
        "3. Call `studio_push` with the same `zip` and a new `idempotency_key`. Send `new_name` for a new draft. For a draft,"
        " send `package_id`, `base` and `replace` as `true`. Then run the command of `upload`. It prints `package_id` and"
        " `tree_sha`.",
        "4. A push with `replace` deletes each stored file that the zip does not hold, but it keeps the logic files. When"
        " the draft holds a file that the command leaves out, the push saves nothing, and the answer names the file. The answer"
        " to a check or a push lists the deleted files in `removed`.",
        "5. A link works one time, for 10 minutes. To try again, call the tool again and send the same zip file. A new zip has"
        " another SHA-256, so it needs a new `idempotency_key`.",
    ])


def with_zip_push(body: str) -> str:
    """*body* of the topic ``studio-app`` for an organization of ``STUDIO_LARGE_PUSH_ORGS``: the zip push
    and the zip pull in place of the paragraph that sends a large folder in parts. Each other organization reads the topic as it is."""
    parts = body.split("\n\n")
    found = [i for i, part in enumerate(parts) if part.startswith(LARGE_FOLDER)]
    if len(found) != 1:
        raise ValueError(f"the topic {STUDIO_APP_TOPIC} must hold one paragraph that starts with {LARGE_FOLDER!r}")
    parts[found[0]] = zip_pull_section() + "\n\n" + zip_push_section()
    return "\n\n".join(parts)


def studio_agents_md(imports: dict | None = None, *, maps: bool = False, maps_place: bool = False,
                     connections: bool = False, apis: bool = False, large_push: bool = False) -> str:
    """The ``AGENTS.md`` of the kit: the topic ``studio-app`` with the libraries in place of the marker.
    *connections* adds the part "Read from a connected server" (CONN-1). *apis* adds the part
    on an API connection (CONN-3). *large_push* is ``studio_large_push_allowed`` of the org
    (:func:`with_zip_push`)."""
    body = _body(CONTENT_DIR / f"{STUDIO_APP_TOPIC}.md", connections=connections, apis=apis)
    if large_push:
        body = with_zip_push(body)
    if body.count(LIBRARIES_MARKER) != 1:
        raise ValueError(f"the topic {STUDIO_APP_TOPIC} must hold the line {LIBRARIES_MARKER} once")
    return body.replace(LIBRARIES_MARKER, libraries_section(imports, maps=maps, maps_place=maps_place))


def _needs_maps(files: dict[str, str]) -> bool:
    """True when a file of an example names a map library, so only an org with maps on gets the example."""
    specs = [f'"{v["spec"]}"' for v in screen_imports()["dark_vendors"] if v["dark"] == "maps"]
    return any(spec in text for text in files.values() for spec in specs)


def studio_examples(*, maps: bool = False) -> dict[str, str]:
    """``{kit path: text}`` of each example app, under ``examples/<slug>/``.

    An example with a map is in the kit only with *maps* (MAPS-4), because the check of an org with
    maps off refuses its imports.

    Each example is a stored draft: ``manifest.json`` and the files under ``screens/``.
    ``split_folder`` makes its folder, the one split of ``studio_pull``. So each JSON file has
    the shape that the join reads, and the screens show under ``pages/``.

    Task 5554: each reference app of the template registry is an example too, under its template
    id. Its draft is the template manifest and ``get_template_files``, the files that the install
    route saves, so Mira reads the same app that a member installs.
    """
    from acb_common import studio_templates
    from acb_common.studio_folder import split_folder

    out: dict[str, str] = {}
    for root in sorted(p for p in STUDIO_EXAMPLES_DIR.iterdir() if p.is_dir() and (p / "manifest.json").is_file()):
        manifest = json.loads(_text(root / "manifest.json"))
        files = {p.relative_to(root).as_posix(): _text(p)
                 for p in sorted((root / "screens").rglob("*")) if p.is_file()}
        if not maps and _needs_maps(files):
            continue
        for path, text in split_folder(manifest, files).items():
            out[f"examples/{root.name}/{path}"] = text
    for tid in sorted(studio_templates.CODE_TEMPLATE_IDS):
        manifest = studio_templates.get_template(tid)
        files = studio_templates.get_template_files(tid)
        if manifest is None or not files:  # pragma: no cover - test_studio_templates holds each one
            continue
        if not maps and _needs_maps(files):
            continue
        for path, text in split_folder(manifest, files).items():
            out[f"examples/{tid}/{path}"] = text
    return out


def _studio_readme(version: int) -> str:
    lines = [
        f"{_brand.product_name()} Studio app kit, version {version}.",
        "Unzip the files into an empty folder. The folder is one Studio app.",
        "Your coding agent reads AGENTS.md. CLAUDE.md and GEMINI.md point to it.",
        "The schemas folder checks each JSON file. The types folder holds the types of window.cc and of the UI kit.",
        "Run npm install, then npm run check. It compiles each screen as Studio does, then checks the types of your screens.",
        "Run npm test to run the test files of your screens. Studio does not run them.",
        f"{KIT_STAMP} holds the contract of your organization. When codeFirst is false, Studio refuses each library "
        "import, and a write sends {data} or {id, data}. npm run check reads it. Do not edit it.",
        "examples/ holds full apps. Copy one to the root of the folder to start from it.",
        "mock/door.ts and samples/ serve a local preview and the tests. Pass kit.json to the mock door: "
        "installMockDoor(rows, globalThis, kit). Studio does not take package.json.",
        "The kit holds no token. Studio makes the sample rows of the real app.",
    ]
    return "\n".join(lines) + "\n"


def studio_readme_name() -> str:
    """The file name of the README: ``METORITE_STUDIO_KIT.md`` for Metorite."""
    return f"{_brand.product_name().upper()}_STUDIO_KIT.md"


def studio_stamp(code_first: bool, *, maps: bool = False, maps_route: bool = False,
                 maps_place: bool = False) -> str:
    """The text of :data:`KIT_STAMP`: the contract of the org that downloads the kit."""
    body = {"$comment": "The contract of the organization that downloaded this kit. npm run check reads it. "
                        "Pass it to the mock door. Do not edit it.",
            "codeFirst": bool(code_first), "maps": bool(maps), "mapsRoute": bool(maps_route),
            "mapsPlace": bool(maps_place)}
    return json.dumps(body, indent=2) + "\n"


def build_studio_files(live: dict | None = None, *, code_first: bool, maps: bool = False,
                       maps_route: bool = False, maps_place: bool = False,
                       connections: bool = False, apis: bool = False, large_push: bool = False) -> dict[str, bytes]:
    """``{path: bytes}`` of the Studio app kit, with ``SHA256SUMS`` included.

    *live* replaces the live manifest schema, for a test only. *code_first* is
    ``code_first_on`` of the org that downloads the kit, and :data:`KIT_STAMP`
    holds it (PR 4172 review P1-2). It has no default, so each caller picks.

    *maps* and *maps_route* are ``maps_on`` and ``route_on`` of the same org (MAPS-4). They do nothing
    without *code_first*, and the routes need the maps, as in the shell facts. With maps, ``AGENTS.md``,
    ``package.json`` and the examples hold the map parts too. Off, those files name no map. *maps_place* is
    ``place_on`` of the org (MAPS-3b). It needs the maps and not the routes, and it adds the place rule.
    *large_push* puts the zip push in ``AGENTS.md`` (STU-CAP-2 slice B1).

    *connections* is ``studio_flags.connection_reads_on`` of the same org (CONN-1). Off, no file of the kit
    names the read of a connected server. *apis* is ``studio_flags.api_reads_on`` of it (CONN-3).
    """
    maps = bool(code_first and maps)
    maps_route = bool(maps and maps_route)
    maps_place = bool(maps and maps_place)
    imports = screen_imports()
    text: dict[str, str] = {
        "AGENTS.md": studio_agents_md(imports, maps=maps, maps_place=maps_place, connections=connections,
                                      apis=apis, large_push=large_push),
        "CLAUDE.md": "@AGENTS.md\n",
        "GEMINI.md": _STUDIO_GEMINI,
        "tsconfig.json": json.dumps(_STUDIO_TSCONFIG, indent=2) + "\n",
        "package.json": json.dumps(studio_package(imports, maps=maps), indent=2) + "\n",
        KIT_STAMP: studio_stamp(code_first, maps=maps, maps_route=maps_route, maps_place=maps_place),
    }
    for path, schema in studio_file_schemas(live).items():
        text[path] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    for path in sorted(p for p in STUDIO_KIT_DIR.rglob("*") if p.is_file() and p.suffix in _KIT_SUFFIXES):
        text[path.relative_to(STUDIO_KIT_DIR).as_posix()] = _text(path)
    text.update(studio_examples(maps=maps))
    version = studio_kit_version()
    text[studio_readme_name()] = _studio_readme(version)
    # Only the prose of the kit takes the words of the brand. A schema, a type file and an example stay as made.
    files = {p: (_branded(t) if p.endswith(".md") and not p.startswith("examples/") else t).encode("utf-8")
             for p, t in text.items()}
    sums = "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n" for p in sorted(files))
    files["SHA256SUMS"] = sums.encode("utf-8")
    return files


def build_studio_kit_zip(live: dict | None = None, *, code_first: bool, maps: bool = False,
                         maps_route: bool = False, maps_place: bool = False,
                         connections: bool = False, apis: bool = False, large_push: bool = False) -> bytes:
    """The zip of the Studio app kit, with the stamp of the facts of the org. Deterministic: fixed times, sorted entries."""
    return zip_files(build_studio_files(live, code_first=code_first, maps=maps, maps_route=maps_route, maps_place=maps_place,
                                        connections=connections, apis=apis, large_push=large_push))
