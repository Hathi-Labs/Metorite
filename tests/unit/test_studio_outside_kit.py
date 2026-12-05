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
from acb_common.studio_manifest import Manifest
from acb_playbook import build_studio_kit_zip, load_topic
from acb_playbook.kit_zip import (
    APP_ELSEWHERE,
    DATA_EXTRA,
    STUDIO_KIT_DIR,
    STUDIO_SCHEMAS,
    build_studio_files,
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
    files = files if files is not None else build_studio_files()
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
    assert app["properties"] == want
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
    files = build_studio_files()
    for path in sorted(p for p in STUDIO_KIT_DIR.rglob("*") if p.is_file() and p.suffix in {".ts", ".json"}):
        rel = path.relative_to(STUDIO_KIT_DIR).as_posix()
        assert files[rel] == path.read_text(encoding="utf-8").replace("\r\n", "\n").encode("utf-8"), rel
    for rel in ("types/cc.d.ts", "types/ui-kit.d.ts", "mock/door.ts"):
        assert files[rel].startswith(b"// Made by workbench/control_plane/scripts/build-studio-kit.mjs"), rel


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
    agents = build_studio_files()["AGENTS.md"].decode("utf-8").replace("**", "")
    words = GUARDRAILS[number]
    assert words in _spec_rule(number), f"rule {number} changed in the spec. Update the kit and this test."
    assert f"Rule {number}." in agents
    assert words in agents


def test_agents_md_points_to_the_table_and_holds_the_folder_and_the_rules():
    agents = build_studio_files()["AGENTS.md"].decode("utf-8")
    assert "section 19.10" in agents
    for path in ("app.json", "data/<object>.json", "pages/<name>.page.json", "pages/<name>.tsx",
                 "logic/*", "workflows/<name>.json", "skill/SKILL.md", "AGENTS.md"):
        assert f"`{path}`" in agents, path
    for words in ("Prebuilt first", "window.cc", "fetch", "@cc/ui/blocks", "Icon", "light mode",
                  "compact density", "changed accent", "beside its neighbour", "Build outside Studio"):
        assert words in agents, words


def test_claude_md_and_gemini_md_point_to_agents_md():
    files = build_studio_files()
    assert files["CLAUDE.md"] == b"@AGENTS.md\n"
    gemini = files["GEMINI.md"].decode("utf-8")
    assert "AGENTS.md" in gemini and "Rule 8" not in gemini


# ── (iii) the zip is deterministic and holds no secret ────────────────────


def test_the_zip_is_deterministic():
    one, two = build_studio_kit_zip(), build_studio_kit_zip()
    assert one == two
    with zipfile.ZipFile(BytesIO(one)) as zf:
        assert zf.namelist() == sorted(zf.namelist())
        assert {i.date_time for i in zf.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_the_sums_match_the_files():
    import hashlib
    files = build_studio_files()
    for line in files["SHA256SUMS"].decode("utf-8").splitlines():
        digest, path = line.split("  ", 1)
        assert hashlib.sha256(files[path]).hexdigest() == digest, path


_SECRET = re.compile(
    r"(?i)(bearer\s+[a-z0-9._-]{12,}|sk-[a-z0-9]{12,}|api[_-]?key\s*[:=]\s*['\"][^'\"]+|"
    r"password\s*[:=]\s*['\"][^'\"]+|postgres(ql)?://|redis://|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


def test_the_zip_holds_no_token_no_address_and_no_org_data():
    with zipfile.ZipFile(BytesIO(build_studio_kit_zip())) as zf:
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
    assert build_studio_files()["AGENTS.md"].decode("utf-8") == topic.body.rstrip() + "\n"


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
    assert res.content == build_studio_kit_zip()


def test_a_member_without_the_studio_feature_gets_403(client, monkeypatch):
    c, who = client
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    who["grants"] = ["feature:projects"]
    assert c.get("/agent-kit/studio/app.zip").status_code == 403


def test_the_tenant_comes_from_the_session(client, monkeypatch):
    c, _ = client
    monkeypatch.setattr(get_settings(), "studio_orgs", "22222222-2222-4222-8222-222222222222")
    assert c.get("/agent-kit/studio/app.zip?organization_id=22222222-2222-4222-8222-222222222222").status_code == 404
