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


def _body(path: Path) -> str:
    """A topic file without its playbook header block."""
    return parse_topic(_text(path)).body.rstrip() + "\n"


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
    return _zip(build_files(client, mcp_url, org))


def _zip(files: dict[str, bytes]) -> bytes:
    """The zip of *files*. Deterministic: fixed times, sorted entries."""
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

_STUDIO_TSCONFIG = {
    "compilerOptions": {
        "strict": True, "noEmit": True, "jsx": "react-jsx", "module": "esnext",
        "moduleResolution": "bundler", "target": "es2022", "lib": ["dom", "es2022"], "resolveJsonModule": True,
        "paths": {"@cc/ui/blocks": ["./types/ui-kit.d.ts"]},
    },
    "include": ["types/*.d.ts", "pages/*.tsx", "mock/*.ts"],
}


#: The packages that ``tsconfig.json`` needs to check a screen: TypeScript and the types of React.
#: The versions follow ``workbench/control_plane/package.json``. Studio does not take this file.
_STUDIO_PACKAGE = {
    "private": True,
    "scripts": {"check": "tsc -p ."},
    "devDependencies": {"@types/react": "^19", "typescript": "^5"},
}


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


def studio_file_schemas(live: dict | None = None) -> dict[str, dict]:
    """``{kit path: schema}`` for each JSON file of the folder, cut from the live schema.

    No part is written by hand. ``app.json`` is the root without :data:`APP_ELSEWHERE`.
    A data file is ``ObjectDef`` with :data:`DATA_EXTRA` of the root. A page file is
    ``PageDef``, and a workflow file is ``WorkflowDef``.
    """
    src = json.loads(json.dumps(live if live is not None else live_manifest_schema()))
    defs = src.pop("$defs", {})
    root_props = src.get("properties", {})
    app = {**src, "properties": {k: v for k, v in root_props.items() if k not in APP_ELSEWHERE}}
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


def _studio_readme(version: int) -> str:
    lines = [
        f"{_brand.product_name()} Studio app kit, version {version}.",
        "Unzip the files into an empty folder. The folder is one Studio app.",
        "Your coding agent reads AGENTS.md. CLAUDE.md and GEMINI.md point to it.",
        "The schemas folder checks each JSON file. The types folder holds the types of window.cc and of the UI kit.",
        "Run npm install, then npm run check. tsconfig.json checks your screens against the types.",
        "mock/door.ts and samples/ serve a local preview and the tests. Studio does not take package.json.",
        "The kit holds no token. Studio makes the sample rows of the real app.",
    ]
    return "\n".join(lines) + "\n"


def studio_readme_name() -> str:
    """The file name of the README: ``METORITE_STUDIO_KIT.md`` for Metorite."""
    return f"{_brand.product_name().upper()}_STUDIO_KIT.md"


def build_studio_files(live: dict | None = None) -> dict[str, bytes]:
    """``{path: bytes}`` of the Studio app kit, with ``SHA256SUMS`` included.

    *live* replaces the live manifest schema, for a test only.
    """
    text: dict[str, str] = {
        "AGENTS.md": _body(CONTENT_DIR / f"{STUDIO_APP_TOPIC}.md"),
        "CLAUDE.md": "@AGENTS.md\n",
        "GEMINI.md": _STUDIO_GEMINI,
        "tsconfig.json": json.dumps(_STUDIO_TSCONFIG, indent=2) + "\n",
        "package.json": json.dumps(_STUDIO_PACKAGE, indent=2) + "\n",
    }
    for path, schema in studio_file_schemas(live).items():
        text[path] = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    for path in sorted(p for p in STUDIO_KIT_DIR.rglob("*") if p.is_file() and p.suffix in {".ts", ".json"}):
        text[path.relative_to(STUDIO_KIT_DIR).as_posix()] = _text(path)
    version = studio_kit_version()
    text[studio_readme_name()] = _studio_readme(version)
    # Only the prose takes the words of the brand. A schema or a type file stays as it is made.
    files = {p: (_branded(t) if p.endswith(".md") else t).encode("utf-8") for p, t in text.items()}
    sums = "".join(f"{hashlib.sha256(files[p]).hexdigest()}  {p}\n" for p in sorted(files))
    files["SHA256SUMS"] = sums.encode("utf-8")
    return files


def build_studio_kit_zip(live: dict | None = None) -> bytes:
    """The zip of the Studio app kit. Deterministic: fixed times, sorted entries."""
    return _zip(build_studio_files(live))
