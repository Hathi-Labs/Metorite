"""The hermetic fences of a module as the place of a form's answers (WF-2c, task 5896).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2c build
notes". The real-database half is ``test_crm_form_module_r8.py``.

1. **The registry.** A registered target runs no statement. An org off the flag,
   and a session with no org, find no module and run no statement.
2. **The post target** never raises. A failed read gives a target whose write
   fails, so the retry job runs, and a module that is gone keeps the person.
3. **The values.** Each one passes the one check of the Studio store, and one
   that does not fit is left out.
4. **The record fits the store**, also with the longest answers.
5. **No hook reads the request.** The door and the retry take the target id of
   the form row only.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
from pathlib import Path
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.studio_fields import MAX_RECORD_BYTES, FieldSpec, parse_field_spec
from gateway import form_targets
from gateway.routes.crm import form_module, own_modules

from tests.unit import _r8_lists as r8_lists

CRM = Path(form_module.__file__).parent
MODULE = "m_0123456789ab"


class _NoSql:
    """A session that fails on any statement."""

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise AssertionError("no statement in this test")

    def begin_nested(self) -> Any:
        @contextlib.asynccontextmanager
        async def one() -> Any:
            yield self

        return one()


def _own(*extra: dict[str, Any], stages: list[str] | None = None) -> own_modules.OwnModule:
    specs = [*own_modules.base_fields(stages or ["New", "Done"]), *extra]
    obj = type("Obj", (), {"id": "x", "name": MODULE, "label": "Event sign-up",
                           "fields": tuple(parse_field_spec(s) for s in specs)})()
    return own_modules.OwnModule("pid", obj)


# ── 1. The registry ─────────────────────────────────────────────────────────


def test_the_modules_are_one_source_of_the_registry() -> None:
    assert form_targets._SOURCES == [form_module.SOURCE]
    form_module.register()
    assert form_targets._SOURCES == [form_module.SOURCE], "a second call adds none"


@pytest.mark.parametrize("target_id", ["lead", "deal", "unknown", "", "M_X", "../m_x"])
def test_an_id_of_no_module_runs_no_statement(target_id: str) -> None:
    found = asyncio.run(form_targets.resolve_target(_NoSql(), target_id))
    posted = asyncio.run(form_targets.post_target(_NoSql(), target_id))
    assert found is posted is form_targets.target_for(target_id)


def test_the_flag_off_or_no_org_finds_no_module_with_no_statement(
        monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common.db import bind_tenant, release_tenant

    from tests.unit._crm_fakes import crm_switch_on

    crm_switch_on(monkeypatch, "*")
    for orgs, org in (("", "acme"), ("globex", "acme"), ("*", None)):
        monkeypatch.setattr(get_settings(), "crm_modules_orgs", orgs, raising=False)
        token = bind_tenant(org) if org else None
        try:
            assert asyncio.run(form_targets.resolve_target(_NoSql(), MODULE)) is None
            assert [t.target_id for t in asyncio.run(form_targets.org_targets(_NoSql()))] == [
                "lead", "deal"]
            lost = asyncio.run(form_targets.post_target(_NoSql(), MODULE))
            assert lost.create is form_module.keep_the_person
        finally:
            if token is not None:
                release_tenant(token)


# ── 2. The post target ──────────────────────────────────────────────────────


def test_a_failed_read_gives_a_target_that_the_retry_runs_again(
        monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(_db: Any, _id: str) -> Any:
        raise RuntimeError("down")

    source = form_targets.TargetSource(
        owns=form_module.SOURCE.owns, find=broken, every=form_module.every, lost=form_module.lost)
    monkeypatch.setattr(form_targets, "_SOURCES", [source])
    target = asyncio.run(form_targets.post_target(_NoSql(), MODULE))
    assert target.target_id == MODULE and target.create is not None
    for call in (target.fields, target.create):
        with pytest.raises(RuntimeError):
            asyncio.run(call(_NoSql()))
    with pytest.raises(RuntimeError):  # a save says so, and does not guess
        asyncio.run(form_targets.resolve_target(_NoSql(), MODULE))


def test_the_lost_target_takes_the_contact_fields_only() -> None:
    target = form_module.lost(MODULE)
    fields = asyncio.run(target.fields(_NoSql()))
    assert {f.field_key for f in fields} == {
        f"contact.{k}" for k in ("first_name", "last_name", "email", "phone", "mobile", "title")}
    assert not any(f.required for f in fields)
    assert target.target_id == MODULE, "so its mappings count"
    assert not target.publish_ready


# ── 3. The fields and the values ────────────────────────────────────────────


def test_the_fields_that_a_question_may_fill() -> None:
    own = _own(*({"key": f"f_{i}", "type": kind, "label": kind}
                 for i, kind in enumerate(own_modules.FIELD_TYPES)))
    target = form_module.target_of(own)
    fields = {f.field_key: f for f in asyncio.run(target.fields(_NoSql()))}
    assert target.publish_ready and target.name_keys == () and target.label == "Event sign-up"
    assert not {"module.owner", "module.added_at", "module.contact", "module.answers"} & set(fields)
    assert fields["module.stage"].choices == {"New": "New", "Done": "Done"}
    shown = {f.label for k, f in fields.items() if k.startswith("module.f_")}
    assert shown == set(own_modules.FIELD_TYPES) - {"money", "datetime", "person"}
    for key, field in fields.items():
        assert set(field.types) <= set(form_targets.FORM_TYPES), key
        assert not field.required, "no field of a module is required"


@pytest.mark.parametrize(("kind", "answer", "kept"), [
    ("text", "a", "a"), ("number", 12, 12), ("number", 1.5, 1.5), ("checkbox", False, False),
    ("rating", 4.0, 4), ("rating", 9, None), ("rating", 2.5, None),
    ("phone", "+91 98450-12345", "+919845012345"), ("phone", "0091 98450 12345", "+919845012345"),
    ("phone", "98450 12345", None), ("url", "shop.test/a", "https://shop.test/a"),
    ("url", "http://shop.test", "http://shop.test"), ("url", "javascript:alert(1)", None),
    ("url", "two words", None), ("email", "A@B.test", "a@b.test"), ("date", "2026-12-10", "2026-12-10"),
    ("date", "soon", None), ("select", "New", "New"), ("select", "Never", None),
])
def test_a_value_is_kept_only_when_the_store_takes_it(kind: str, answer: Any, kept: Any) -> None:
    options = ("New",) if kind == "select" else None
    got = form_module._value(FieldSpec(key="a", type=kind, options=options), answer)
    assert got == kept and type(got) is type(kept)


def test_the_answers_fill_no_field_that_the_server_fills() -> None:
    own = _own({"key": "size", "type": "number", "label": "Size"})
    sent = {f"module.{k}": "x" for k in ("owner", "added_at", "contact", "answers", "nothing")}
    assert form_module.module_values(own, {
        **sent, "module.size": 4, "module.stage": "Done", "contact.email": "a@b.test",
        "size": 9}) == {"size": 4, "stage": "Done"}


@pytest.mark.parametrize(("given", "contact", "name"), [
    (" Big\n day ", {"first_name": "A"}, "Big day"),
    (None, {"first_name": "A", "last_name": "B"}, "A B"),
    ("", {"email": "a@b.test", "phone": "+911"}, "a@b.test"),
    (None, {"phone": "+911"}, "+911"), (None, {}, "My form"),
])
def test_a_record_always_has_a_name(given: Any, contact: dict[str, Any], name: str) -> None:
    assert form_module.record_name(given, contact, "My form") == name
    assert form_module.record_name("x" * 900, {}, "f") == "x" * 500


# ── 4. The record fits the store ────────────────────────────────────────────


@pytest.mark.parametrize("letter", ["x", "क", "\n", '"', "😀"])
def test_the_longest_answers_still_fit_one_record(letter: str) -> None:
    data = {"name": letter * 500, **{f"f{i}": letter * 500 for i in range(10)}}
    answers = form_module._answers(letter * 200_000, data, 20_000)
    assert 0 < len(answers) <= 20_000
    whole = json.dumps({**data, "answers": answers}, ensure_ascii=False).encode()
    assert len(whole) <= MAX_RECORD_BYTES


# ── 5. The hooks ────────────────────────────────────────────────────────────


def _calls(path: Path, name: str) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == name]


def test_a_post_takes_the_target_of_the_form_row_only() -> None:
    assert sorted(_calls(CRM / "public_form.py", "post_target")) == [
        "form_targets.post_target(db, str(form.target))",
        "form_targets.post_target(db, str(locked.target))"]
    assert _calls(CRM / "form_test.py", "post_target") == [
        "form_targets.post_target(db, str(locked.target))"]
    for name in ("public_form.py", "form_test.py", "forms.py"):
        assert _calls(CRM / name, "target_for") == [], f"{name} misses the modules"


def test_the_record_of_a_post_is_by_no_member() -> None:
    assert form_module.ACTOR == "system:form" and "@" not in form_module.ACTOR
    assert form_module.VIEWER.email.endswith(".invalid") and not form_module.VIEWER.roles
    (call,) = _calls(CRM / "form_module.py", "write_record")
    assert "actor=ACTOR" in call and "viewer=VIEWER" in call


def test_the_module_holds_no_sql_of_the_studio() -> None:
    source = (CRM / "form_module.py").read_text(encoding="utf-8")
    assert "FROM studio_" not in source and "FROM apps" not in source
    assert "ensure_system_package(" not in source and "FOR UPDATE" not in source


def test_the_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_form_module_r8.py" in r8_lists.must_run()
