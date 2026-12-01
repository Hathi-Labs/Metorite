"""CRM-UI-1 (task 3705): the layout says whether the core list takes the words.

Spec: ``project-docs/specs/crm_platform.md`` §21.3, the row CRM-UI-1.

The filter panel cannot read ``CRM_CORE_FILTER_WORDS_ORGS``. So both layout
answers carry ``words_on: true`` for an org that the flag allows:
``GET /crm/fields/{entity}?layout=1`` (``fields.list_fields``) and
``PUT /crm/field-layout/{entity}`` (``field_studio.put_layout``). Each other
org gets no ``words_on`` key, so its body is the body of before, to the byte.
The plain read and a module read do not change.

Hermetic. The route functions run with a fake session, and the body is
serialised with the response model of the route, as FastAPI does it. The R8
half runs the same two routes over HTTP and a real database
(``test_crm_field_studio_r8.py``).

R7: this file is the fence of ``fields.studio_flags``.
"""

from __future__ import annotations

import inspect
import json
from contextlib import asynccontextmanager
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access
from gateway.routes.crm import field_studio, fields
from gateway.routes.crm.core import SYSTEM_FIELDS
from pydantic import TypeAdapter

from tests.unit._crm_fakes import CRM_TEST_ORG, crm_switch_on

ORG_A = CRM_TEST_ORG
ORG_B = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de0002"

#: How FastAPI serialises the answer of ``GET /crm/fields/{entity}``.
_GET_BODY = TypeAdapter(list[fields.FieldDef] | fields.FieldLayout)
#: How FastAPI serialises the answer of ``PUT /crm/field-layout/{entity}``.
_PUT_BODY = TypeAdapter(fields.FieldLayout)

#: The body of the layout as main serialised it, before ``words_on``: the
#: keys of ``FieldLayout`` and of ``FieldDef`` in order.
_MAIN_LAYOUT_KEYS = ["entity", "sections", "fields", "studio", "studio_admin", "empty_columns"]


def _user(org: str, *perms: str) -> UserContext:
    return UserContext(
        email="admin@example.com", role=UserRole.EMPLOYEE,
        access=build_access(["feature:crm", *perms]), organization_id=org,
    )


def _layout(slug: str = "deals") -> fields.FieldLayout:
    region = fields.FieldDef(
        key="region", label="Region", type="select", options=["North"],
        position=0, visible=True, source="native",
    )
    return fields.FieldLayout(
        entity=slug,
        sections=[fields.FieldSection(id="s1", label="Main", position=0)],
        fields=[region],
    )


class _Result:
    def fetchall(self) -> list[Any]:
        return []

    def first(self) -> Any:
        return None

    def scalar(self) -> Any:
        return None


class _FakeDB:
    """Answers each statement with no row. The layout read is patched."""

    async def execute(self, *_: Any, **__: Any) -> _Result:
        return _Result()


@pytest.fixture
def routes(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common import get_settings

    @asynccontextmanager
    async def _session(*_: Any) -> Any:
        yield _FakeDB()

    async def _read_layout(_db: Any, slug: str) -> fields.FieldLayout:
        return _layout(slug)

    async def _no_fills(*_: Any) -> None:
        return None

    async def _custom_defs(*_: Any) -> list[fields.FieldDef]:
        return [_layout().fields[0]]

    async def _writable(*_: Any, **__: Any) -> None:
        return None

    crm_switch_on(monkeypatch, "*")
    monkeypatch.setattr(get_settings(), "crm_field_studio_orgs", "", raising=False)
    for module in (fields, field_studio):
        monkeypatch.setattr(module, "_tenant_session", _session)
        monkeypatch.setattr(module, "read_layout", _read_layout)
    monkeypatch.setattr(fields, "fills_for", _no_fills)
    monkeypatch.setattr(fields, "custom_defs", _custom_defs)
    monkeypatch.setattr(field_studio, "assert_writable", _writable)


def _words(monkeypatch: pytest.MonkeyPatch, orgs: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_core_filter_words_orgs", orgs, raising=False)


async def _get_body(org: str, entity: str = "deals", layout: bool = True) -> bytes:
    got = await fields.list_fields(entity, layout=layout, user=_user(org))
    return _GET_BODY.dump_json(got)


async def _put_body(org: str, entity: str = "deals") -> bytes:
    payload = field_studio.LayoutIn(
        sections=[],
        fields=[field_studio.LayoutField(key=f.key) for f in SYSTEM_FIELDS[entity]],
    )
    got = await field_studio.put_layout(
        entity, payload, user=_user(org, "admin:access:manage"),
    )
    return _PUT_BODY.dump_json(got)


def _main_body(entity: str = "deals") -> bytes:
    """The layout body that main gave: the same model with no ``words_on``."""
    body = _layout(entity).model_dump(mode="json")
    body.update(studio=False, studio_admin=False, empty_columns=None)
    return json.dumps({k: body[k] for k in _MAIN_LAYOUT_KEYS}, separators=(",", ":")).encode()


@pytest.mark.parametrize("read", ["get", "put"])
async def test_both_layout_answers_say_words_on_for_an_org_on_the_flag(
    routes: None, monkeypatch: pytest.MonkeyPatch, read: str,
) -> None:
    _words(monkeypatch, ORG_A)
    body = json.loads(await (_get_body if read == "get" else _put_body)(ORG_A))
    assert body["words_on"] is True
    # The flag names org A only, so org B gets no key.
    body_b = json.loads(await (_get_body if read == "get" else _put_body)(ORG_B))
    assert "words_on" not in body_b


@pytest.mark.parametrize("read", ["get", "put"])
@pytest.mark.parametrize("orgs", ["", ORG_B])
async def test_off_the_flag_both_bodies_are_the_bodies_of_main(
    routes: None, monkeypatch: pytest.MonkeyPatch, read: str, orgs: str,
) -> None:
    _words(monkeypatch, orgs)
    body = await (_get_body if read == "get" else _put_body)(ORG_A)
    assert b"words_on" not in body
    assert body == _main_body(), "byte for byte the body of before"


async def test_the_star_allows_each_org_with_the_crm(routes: None, monkeypatch) -> None:
    _words(monkeypatch, "*")
    assert json.loads(await _get_body(ORG_B))["words_on"] is True


async def test_the_flag_needs_the_crm_switch_too(routes: None, monkeypatch) -> None:
    from acb_common import get_settings

    _words(monkeypatch, ORG_A)
    monkeypatch.setattr(get_settings(), "crm_orgs", ORG_B, raising=False)
    assert b"words_on" not in await _get_body(ORG_A)


@pytest.mark.parametrize("orgs", ["", "*"])
async def test_the_plain_read_and_a_module_read_do_not_change(
    routes: None, monkeypatch: pytest.MonkeyPatch, orgs: str,
) -> None:
    _words(monkeypatch, orgs)
    plain = json.loads(await _get_body(ORG_A, layout=False))
    assert isinstance(plain, list) and all("words_on" not in row for row in plain)

    async def _module_defs(*_: Any) -> list[fields.FieldDef]:
        return [_layout().fields[0]]

    monkeypatch.setattr(fields, "module_field_defs", _module_defs)
    module = json.loads(await _get_body(ORG_A, entity="module:Products", layout=False))
    assert isinstance(module, list) and all("words_on" not in row for row in module)


def test_the_flag_has_one_reader_and_both_routes_call_it() -> None:
    """The org comes from the session, never from the request (R5). Both
    answers go through ``studio_flags``, and it reads the one flag reader."""
    flags_src = inspect.getsource(fields.studio_flags)
    assert "core_filter_words_allowed(org)" in flags_src
    assert "org = user.organization_id" in flags_src
    assert "studio_flags(db, user)" in inspect.getsource(fields.list_fields)
    assert "studio_flags(db, user)" in inspect.getsource(field_studio.put_layout)
    # The import cycle rule of the verdict: fields.py never imports views.py.
    assert "routes.crm.views" not in inspect.getsource(fields)
