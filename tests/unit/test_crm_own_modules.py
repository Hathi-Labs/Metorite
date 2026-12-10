"""The hermetic fences of the modules that a company makes (CRX-1a, task 2734).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "CRX-1a build
notes". The real-database half is ``test_crm_own_modules_r8.py``.

1. **The prefix.** No object of a system manifest starts with ``m_``, so the
   name alone tells an object of the code from an object of an org.
2. **The code hash** leaves out the objects of the org, and it is the plain
   hash of the manifest for an org with none. So no org gets a write.
3. **The body of a new module** gets a plain 422 before any statement.
4. **The field types** are types of ``studio_fields`` that need only a label.
5. **The mirrored modules never hold a module of the org**, because their
   readers run SQL on ``crm_module_records``.
6. **Dark**: 404 before the admin check and before the body is read.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import uuid
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.app_manifests import crm_objects
from acb_common.studio_fields import FIELD_TYPES, MAX_FIELDS_PER_OBJECT, validate_field_spec
from acb_common.studio_manifest import manifest_hash, validate_manifest
from fastapi import HTTPException
from gateway.routes.crm import flags, modules, own_modules
from gateway.studio import packages_store as store

from tests.unit import _r8_lists as r8_lists

CRM = Path(own_modules.__file__).parent


# ── 1 and 2. The prefix and the hash ────────────────────────────────────────


def test_no_code_object_takes_the_prefix_of_an_org() -> None:
    bad = [f"{package}.{o['name']}" for package, doc in store.SYSTEM_MANIFESTS.items()
           for o in doc["objects"] if store.is_org_object(o["name"])]
    assert not bad, f"an object of the code starts with {store.ORG_OBJECT_PREFIX!r}: {bad}"


def test_the_code_hash_of_an_org_with_no_module_is_the_hash_of_today() -> None:
    assert store._code_hash(crm_objects.MANIFEST) == manifest_hash(crm_objects.MANIFEST)


def test_the_code_hash_leaves_out_the_objects_of_the_org() -> None:
    made = {"name": "m_0123456789ab", "label": "X", "fields": []}
    doc = {**crm_objects.MANIFEST, "objects": [*crm_objects.MANIFEST["objects"], made]}
    assert store._code_hash(doc) == store._code_hash(crm_objects.MANIFEST)
    assert manifest_hash(doc) != manifest_hash(crm_objects.MANIFEST)
    assert store._org_objects(doc) == [made]
    gone = {**crm_objects.MANIFEST, "objects": [made]}
    assert store._code_hash(gone) != store._code_hash(crm_objects.MANIFEST), (
        "an object of the code that is gone is still a change")


class _NoSql:
    """A session that fails on any statement."""

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("the refusal comes before any statement")


@pytest.mark.parametrize("call", [
    lambda: store.add_org_object(_NoSql(), "a@b.test", "tasks", {"label": "X", "fields": []}),
    lambda: store.read_system_package(_NoSql(), "tasks"),
    lambda: store.add_org_object(_NoSql(), "a@b.test", "crm", {
        "label": "X", "fields": [{"key": "a", "type": "nonsense"}]}),
])
def test_a_bad_package_or_entry_is_refused_before_any_statement(call: Any) -> None:
    with pytest.raises(store.PackageStoreError):
        asyncio.run(call())


# ── 3. The body ─────────────────────────────────────────────────────────────


def _refusal(**body: Any) -> dict[str, Any]:
    with pytest.raises(HTTPException) as exc:
        own_modules.module_entry(own_modules.ModuleIn(**body))
    assert exc.value.status_code == 422
    return exc.value.detail


@pytest.mark.parametrize("name", ["", "   ", "x" * 41, "---", "a\x00b", "😀",
                                  "a\u200bb", "a\u202eb", "a\u00adb", "a\ufeffb", "a\u2060b"])
def test_a_bad_module_name_is_refused(name: str) -> None:
    assert _refusal(name=name)["code"] == "name_invalid"
    assert _refusal(name="Ok", stages=[name])["code"] == "stage_invalid"
    assert _refusal(name="Ok", fields=[{"label": name + "!" * 90, "type": "text"}])[
        "code"] == "field_invalid"


@pytest.mark.parametrize("name", [
    "Family \U0001f468\u200d\U0001f469\u200d\U0001f467", "क्\u200dष forms", "न\u200cहीं",
    "Wales \U0001f3f4\U000e0067\U000e0062\U000e0077\U000e006c\U000e0073\U000e007f", "Love \u2764\ufe0f"])
def test_a_name_with_an_emoji_or_a_joiner_is_one(name: str) -> None:
    assert own_modules.module_entry(own_modules.ModuleIn(name=name))["label"] == name


@pytest.mark.parametrize("other", [
    "event sign-up", "Event  sign-up", "Event\u200d sign-up", "Event \u200c sign-up",
    "Event sign-up\ufe0f", "\uff25vent sign-up"])
def test_a_name_that_reads_the_same_is_the_same_name(other: str) -> None:
    assert store.org_label_key(other) == store.org_label_key("Event sign-up")
    with pytest.raises(store.OrgObjectTaken):
        store._check_org_room([{"label": "Event sign-up"}], {"label": other})
    assert store.org_label_key("Event sign-ups") != store.org_label_key("Event sign-up")


@pytest.mark.parametrize("stages", [[], ["x" * 41], ["  "], ["New", " new "],
                                    [f"s{i}" for i in range(21)]])
def test_bad_stages_are_refused(stages: list[str]) -> None:
    assert _refusal(name="Ok", stages=stages)["code"] == "stage_invalid"


@pytest.mark.parametrize("fields", [
    [{"label": "", "type": "text"}],
    [{"label": "x" * 121, "type": "text"}],
    [{"label": "Size", "type": "nonsense"}],
    [{"label": "Size", "type": "select"}],
    [{"label": "Size", "type": "relation"}],
    [{"label": "Size", "type": "text"}, {"label": " SIZE", "type": "number"}],
    [{"label": "owner", "type": "text"}],
    [{"label": f"f{i}", "type": "text"} for i in range(own_modules.FIELDS_MAX + 1)],
])
def test_bad_fields_are_refused(fields: list[dict[str, str]]) -> None:
    assert _refusal(name="Ok", fields=fields)["code"] == "field_invalid"


def test_the_largest_module_is_one_valid_studio_object() -> None:
    entry = own_modules.module_entry(own_modules.ModuleIn(
        name="x" * 40, stages=[f"stage {i}" for i in range(20)],
        fields=[{"label": f"{i} " + "y" * 100, "type": "text"}
                for i in range(own_modules.FIELDS_MAX)]))
    assert len(entry["fields"]) == MAX_FIELDS_PER_OBJECT
    keys = [f["key"] for f in entry["fields"]]
    assert len(set(keys)) == len(keys)
    assert validate_manifest({**crm_objects.MANIFEST,
                              "objects": [{**entry, "name": "m_0123456789ab"}]}) == []
    assert sum(1 for f in entry["fields"] if f.get("hot")) == 3


@pytest.mark.parametrize(("label", "key"), [
    ("Company size", "company_size"), ("Name!", "name_2"), ("2nd choice", "field_2nd_choice"),
    ("आकार", "field"), ("Prénom", "prenom"), ("x" * 90, "x" * 36),
])
def test_the_server_makes_each_field_key(label: str, key: str) -> None:
    entry = own_modules.module_entry(own_modules.ModuleIn(
        name="Ok", fields=[{"label": label, "type": "text"}]))
    assert entry["fields"][-1] == {"key": key, "type": "text", "label": label}


# ── 4. The field types ──────────────────────────────────────────────────────


def test_each_type_of_a_module_is_a_studio_type_that_needs_only_a_label() -> None:
    assert set(own_modules.FIELD_TYPES) <= set(FIELD_TYPES)
    for kind in own_modules.FIELD_TYPES:
        assert validate_field_spec({"key": "a", "type": kind, "label": "A"}) == [], kind
    assert not {"select", "multiSelect", "file", "relation"} & set(own_modules.FIELD_TYPES)


def test_each_type_has_a_word_for_the_screen() -> None:
    used = {*own_modules.FIELD_TYPES, *(f["type"] for f in own_modules.base_fields(["New"]))}
    assert used <= set(own_modules.CRM_TYPE)


# ── 5. The seams ────────────────────────────────────────────────────────────


def test_the_mirrored_set_never_holds_a_module_of_the_org() -> None:
    for fn in (modules.mirrored_modules, modules.mirrored_of):
        assert "own_modules" not in inspect.getsource(fn)


def test_the_module_runs_no_sql_of_the_studio_tables() -> None:
    tree = ast.parse((CRM / "own_modules.py").read_text(encoding="utf-8"))
    strings = [n.value for n in ast.walk(tree)
               if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    assert not [s for s in strings if "FROM studio_" in s or "FROM apps" in s]


def test_the_public_path_of_a_module_takes_no_org() -> None:
    """R5: no function of the module names an org as an argument."""
    for name, fn in inspect.getmembers(own_modules, inspect.iscoroutinefunction):
        if fn.__module__ == own_modules.__name__:
            args = set(inspect.signature(fn).parameters)
            assert not args & {"org", "organization_id", "tenant"}, name


def test_the_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_own_modules_r8.py" in r8_lists.must_run()


# ── 6. Dark ─────────────────────────────────────────────────────────────────


def test_the_flag_ships_empty_and_needs_the_crm_list(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common.settings import Settings

    from tests.unit._crm_fakes import crm_switch_on

    assert Settings.model_fields["crm_modules_orgs"].default == ""
    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "acme", raising=False)
    assert flags.modules_allowed("acme")
    assert not flags.modules_allowed("globex") and not flags.modules_allowed(None)
    monkeypatch.setattr(get_settings(), "crm_enabled", False, raising=False)
    assert not flags.modules_allowed("acme"), "the CRM switch off is off"


def _client(monkeypatch: pytest.MonkeyPatch, orgs: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from gateway.routes import crm as crm_package

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_modules_orgs", orgs, raising=False)
    user = UserContext(email="admin@crx1a.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:crm", *perms]),
                       organization_id=str(uuid.uuid4()))

    async def _caller() -> Any:
        return user

    app = FastAPI()
    app.include_router(crm_package.router)
    app.dependency_overrides[get_current_user] = _caller
    return TestClient(app)


POSTS = ("/crm/modules", "/crm/modules/m_0123456789ab/records")


@pytest.mark.parametrize("path", POSTS)
@pytest.mark.parametrize("content", [
    b"{not json", b'{"name":"\xc3"}', b'{"bogus": 1}', b"null",
    b'{"name": "x", "fields": ' + b"9" * 5_000 + b"}", b"[" * 100_000], ids=[
    "not-json", "not-utf8", "unknown-key", "null", "long-number", "deep"])
def test_a_dark_org_answers_404_for_any_body_and_a_lit_org_422(
        monkeypatch: pytest.MonkeyPatch, path: str, content: bytes) -> None:
    for orgs, status in (("", 404), ("*", 422)):
        client = _client(monkeypatch, orgs, "admin:access:manage")
        r = client.post(path, content=content, headers={"content-type": "application/json"})
        assert r.status_code == status, (orgs, r.text)


def test_a_body_past_the_cap_is_413(monkeypatch: pytest.MonkeyPatch) -> None:
    big = b'{"name": "' + b"x" * own_modules.MAX_BODY_BYTES + b'"}'
    for path in POSTS:
        client = _client(monkeypatch, "*", "admin:access:manage")
        assert client.post(path, content=big).status_code == 413


def test_a_dark_org_gets_404_and_never_403(monkeypatch: pytest.MonkeyPatch) -> None:
    """The flag runs before the admin check, so a dark org tells nothing."""

    async def in_crm() -> None:
        return None

    from gateway.routes.crm.access import require_crm_access

    for orgs, status in (("", 404), ("*", 403)):
        client = _client(monkeypatch, orgs)
        client.app.dependency_overrides[require_crm_access] = in_crm
        assert client.post("/crm/modules", json={"name": "X"}).status_code == status
