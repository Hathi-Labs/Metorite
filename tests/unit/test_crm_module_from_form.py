"""The hermetic fences of a module that a web form makes (WF-2d, task 5897).

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "WF-2d build
notes". The real-database half is ``test_crm_module_from_form_r8.py``, and the
rules of the plan are in ``test_form_module_plan.py``.

1. **The route.** Both flags gate it, the admin check comes before the body, and
   each step runs in ONE session. No step inside it catches a fault.
2. **The places** of each question (``form_new_module.mapped_fields``).
3. **The second place of an answer** adds no key to a form that has none.
4. **The chat tool**: one card that names the module, its fields and the form.
   A write only after a yes, with the version of the card.
5. **The pack**: the tool is in the dark pack ``crm-modules``, and a turn with
   the flag on stays at or under the cap of 110 tools.

The mutations that this file catches (R7) are beside each test.
"""

from __future__ import annotations

import ast
import inspect
from typing import Any

import pytest
from acb_skills import tool_packs as tp
from gateway.routes.crm import flags, form_module, form_new_module, forms, own_modules

from tests.unit import _r8_lists as r8_lists
from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)
from tests.unit.test_crm_forms_pack import _main_chat
from tests.unit.test_tool_packs_choice import ORG as CHAT_ORG
from tests.unit.test_tool_packs_choice import (  # noqa: F401 (two fixtures)
    _names,
    orchestrator,
    store,
)

_M = load_agent_module("crm_assistant_module_from_form")
_USER = "admin@fracktal.in"
PATH = "/crm/forms/{form_id}/module"
MODULE = "m_0123456789ab"
FORM_ID = "f0000000-0000-4000-8000-000000000001"


def test_the_r8_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_crm_module_from_form_r8.py" in r8_lists.must_run()


# ── 1. The route ────────────────────────────────────────────────────────────


def _route() -> Any:
    from gateway.routes.crm import router

    (route,) = [r for r in router.routes if getattr(r, "path", "") == PATH]
    return route


def test_both_flags_gate_the_route() -> None:
    route = _route()
    assert route.methods == {"POST"} and route.status_code == 201
    calls = [d.dependency for d in route.dependencies]
    assert flags.require_crm_forms in calls and flags.require_crm_modules in calls


def test_the_route_is_one_session_in_the_lock_order_of_a_post() -> None:
    """Mutations: read the body before the admin check, lock the form after the
    Studio store, or write the form in a second session -> red."""
    src = inspect.getsource(form_new_module.make_form_module)
    steps = ["_require_module_admin(user)", "_read_json(request)", "own_modules.refusals(entry)",
             "_tenant_session()", "_refuse_mirror(db)", "_load(db, fid, lock=True)",
             "refuse_stale(row", "_check_move(db", "own_modules.make_module(db", "save_change(db"]
    at = [src.index(step) for step in steps]
    assert at == sorted(at), dict(zip(steps, at, strict=True))
    assert src.count("_tenant_session()") == 1
    # No fault is caught inside the session, except the shape of the edits.
    caught = [ast.unparse(h.type) for h in ast.walk(ast.parse(src))
              if isinstance(h, ast.ExceptHandler)]
    assert caught == ["ValidationError", "ValidationError"]


def test_the_module_and_the_form_have_one_write_path_each() -> None:
    """Mutation: a second INSERT of a module, or a second UPDATE of a form -> red."""
    source = inspect.getsource(form_new_module)
    assert "text(" not in source and "execute(" not in source, "this module runs no SQL"
    assert "make_module(db, user, viewer, entry, via)" in inspect.getsource(own_modules.create_module)
    assert "save_change(db, user, via, row, sent)" in inspect.getsource(forms.patch_form)
    assert inspect.getsource(forms).count("text(_UPDATE_SQL)") == 1


# ── 2. The places ───────────────────────────────────────────────────────────


def _ask(key: str, label: str, kind: str, **over: Any) -> forms.FormFieldIn:
    return forms.FormFieldIn.model_validate({"key": key, "label": label, "type": kind, **over})


def _places(questions: list[forms.FormFieldIn], keys: dict[str, str]) -> dict[str, Any]:
    return {f["key"]: f["maps_to"]
            for f in form_new_module.mapped_fields(questions, keys, MODULE)}


def test_each_question_goes_to_its_own_field_and_the_person_too() -> None:
    questions = [
        _ask("f1", "Name", "text"), _ask("f2", "Email", "email"), _ask("f3", "Other", "email"),
        _ask("f4", "Mobile", "phone"), _ask("f5", "Note", "textarea")]
    got = _places(questions, {"f2": "email", "f3": "other", "f5": "note"})
    assert got == {
        "f1": {"target_id": MODULE, "field_key": "module.name", "also": "contact.last_name"},
        "f2": {"target_id": MODULE, "field_key": "module.email", "also": "contact.email"},
        "f3": {"target_id": MODULE, "field_key": "module.other"},
        # Taken out of the module: the phone still finds the person (WF-2c).
        "f4": {"target_id": MODULE, "field_key": "contact.phone"},
        "f5": {"target_id": MODULE, "field_key": "module.note"}}


def test_a_name_that_the_person_made_a_field_is_not_the_name_of_the_record_too() -> None:
    """Mutation: fill two module fields from one question -> red."""
    got = _places([_ask("f1", "Name", "text")], {"f1": "full_name"})
    assert got["f1"] == {"target_id": MODULE, "field_key": "module.full_name",
                         "also": "contact.last_name"}


def test_the_type_of_a_field_is_the_one_of_its_question() -> None:
    """No key of the body gives a type. Mutation: take one from the body -> red."""
    questions = [_ask("f1", "Seats", "number"), _ask("f2", "Plan", "select", options=["A"]),
                 _ask("f3", "Note", "textarea")]
    body = form_new_module.FormModuleIn.model_validate({
        "version": 1, "name": "X", "fields": [
            {"question": "f3", "label": "Note"}, {"question": "f2", "label": "Plan"},
            {"question": "f1", "label": "Seats"}]})
    made = form_new_module.module_in(body, questions)
    assert [(f.label, f.type) for f in made.fields] == [
        ("Note", "longText"), ("Plan", "text"), ("Seats", "number")]
    with pytest.raises(ValueError):
        form_new_module.FormModuleIn.model_validate({
            "version": 1, "name": "X", "fields": [
                {"question": "f1", "label": "Seats", "type": "text"}]})


@pytest.mark.parametrize("version", [True, "1", 0, -1, None])
def test_a_version_is_a_whole_number(version: Any) -> None:
    with pytest.raises(ValueError):
        form_new_module.FormModuleIn.model_validate({"version": version, "name": "X", "fields": []})


# ── 3. The second place of an answer ────────────────────────────────────────


def test_a_mapping_with_no_second_place_is_stored_as_before() -> None:
    """Each form of today keeps its two keys. Mutation: store ``also: null`` -> red."""
    plain = forms.stored_field(_ask("f1", "Email", "email", maps_to={
        "target_id": "lead", "field_key": "email"}))
    assert plain["maps_to"] == {"target_id": "lead", "field_key": "email"}
    both = forms.stored_field(_ask("f1", "Email", "email", maps_to={
        "target_id": MODULE, "field_key": "module.email", "also": "contact.email"}))
    assert both["maps_to"]["also"] == "contact.email"


@pytest.mark.parametrize("target,key,also,ok", [
    (MODULE, "module.email", "contact.email", True),
    (MODULE, "module.name", "contact.last_name", True),
    (MODULE, "contact.email", "contact.phone", False),
    (MODULE, "module.email", "contact.title", False),
    (MODULE, "module.email", "module.other", False),
    ("lead", "email", "contact.email", False),
    ("deal", "contact.email", "contact.phone", False),
])
def test_only_a_field_of_a_module_feeds_the_person(target: str, key: str, also: str,
                                                   ok: bool) -> None:
    assert form_module.feeds_contact(target, key, also) is ok


# ── 4. The chat tool ────────────────────────────────────────────────────────

FIELDS: list[dict[str, Any]] = [
    {"key": "f1", "label": "Name", "type": "text", "required": True, "maps_to": None},
    {"key": "f2", "label": "Work email", "type": "email", "required": True, "maps_to": None},
    {"key": "f3", "label": "Session", "type": "select", "required": False,
     "options": ["Morning", "Evening"], "maps_to": None},
]


class _World:
    def __init__(self, **over: Any) -> None:
        self.mode: dict[str, Any] = {"mode": "native", "modules": True, "forms": True}
        self.form: dict[str, Any] = {
            "id": FORM_ID, "name": "Event sign-up", "status": "draft", "version": 4,
            "target": "lead", "submissions_total": 0, "fields": [dict(f) for f in FIELDS], **over}


def _gateway(monkeypatch: pytest.MonkeyPatch, world: _World | None = None,
             client_class: type[FakeClient] = FakeClient) -> list[dict]:
    world = world or _World()

    def responder(call: dict) -> Any:
        path, method = call["path"], call["method"]
        if path == "/crm/mode":
            return world.mode
        if path == "/crm/forms" and method == "GET":
            return {"items": [{"id": FORM_ID, "name": world.form["name"]}], "next_cursor": None}
        if path == f"/crm/forms/{FORM_ID}" and method == "GET":
            return world.form
        if path == f"/crm/forms/{FORM_ID}/module" and method == "POST":
            return {"form": {**world.form, "target": MODULE, "version": 5},
                    "target": {"target_id": MODULE, "label": call["json"]["name"], "fields": []}}
        raise AssertionError(f"a tool reached an unexpected route: {method} {path}")

    return fake_gateway(_M, monkeypatch, responder, user=_USER, client_class=client_class)


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


async def test_one_card_names_the_module_its_fields_and_the_form(monkeypatch) -> None:
    """Mutations: leave a field, the dropdown words, the form or the limit out of
    the card -> red. Send no version -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_module_from_form("event sign-up")
    assert len(cards) == 1, out
    context = cards[0]["context"]
    assert cards[0]["title"] == "Make the module «Event sign-up» from the form «Event sign-up»?"
    for line in ("field Module: «Event sign-up»", "field Form: «Event sign-up»",
                 "stage 1: «New»", "stage 3: «Done»", "field Field 1: «Work email», Email",
                 "field Field 2: «Session», Text, from a dropdown list",
                 "field Name of each record: the answer to «Name»",
                 "field Contact: each record links to the person in your contacts",
                 _M.MODULE_STAYS):
        assert line in context, (line, context)
    assert "Zoho" not in context and "New answers go to" not in context, "a draft moves nothing"
    [sent] = writes(calls)
    assert (sent["method"], sent["path"]) == ("POST", f"/crm/forms/{FORM_ID}/module")
    assert sent["json"] == {"version": 4, "name": "Event sign-up", "fields": [
        {"question": "f2", "label": "Work email"}, {"question": "f3", "label": "Session"}]}
    assert out.startswith("Made the module «Event sign-up»") and _M.MODULE_STAYS in out
    assert f"form={FORM_ID}" in out


async def test_the_member_picks_the_name_the_stages_and_some_questions(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_module_from_form(
        FORM_ID, name="Guests", stages=["Registered", "Came"],
        fields=[{"question": "work email", "label": "Mail"}])
    [sent] = writes(calls)
    assert sent["json"] == {"version": 4, "name": "Guests", "stages": ["Registered", "Came"],
                            "fields": [{"question": "f2", "label": "Mail"}]}, out
    context = cards[0]["context"]
    assert "stage 2: «Came»" in context
    assert "field No field for: «Session». The record keeps each answer in Answers." in context


async def test_the_card_of_a_form_in_use_says_where_new_answers_go(monkeypatch) -> None:
    """WF-2a. Mutation: drop the move words -> red."""
    cards = approve(monkeypatch)
    _gateway(monkeypatch, _World(status="live", submissions_total=3))
    await _M.crm_module_from_form(FORM_ID)
    assert ("New answers go to the module «Event sign-up». The 3 answers you have stay where "
            "they are.") in cards[0]["context"]


async def test_a_decline_writes_nothing(monkeypatch) -> None:
    cards = deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _M.crm_module_from_form(FORM_ID)
    assert len(cards) == 1 and writes(calls) == [] and "was not made" in out


async def test_a_dark_org_a_mirror_crm_and_a_bad_ask_get_words_and_no_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    world = _World()
    calls = _gateway(monkeypatch, world)
    world.mode = {"mode": "native", "forms": True}
    assert (await _M.crm_module_from_form(FORM_ID)).startswith("Modules of your own are not on")
    world.mode = {"mode": "mirror", "modules": True, "forms": True}
    assert "shows a copy of Zoho" in await _M.crm_module_from_form(FORM_ID)
    world.mode = {"mode": "native", "modules": True, "forms": True}
    assert "No form is called «Nothing»" in await _M.crm_module_from_form("Nothing")
    bad = await _M.crm_module_from_form(FORM_ID, fields=[{"question": "Colour"}])
    assert "has no question «Colour»" in bad and "«Work email» (key «f2»)" in bad
    world.form["status"] = "closed"
    assert "A closed form cannot open again" in await _M.crm_module_from_form(FORM_ID)
    world.form.update(status="draft", fields=[])
    assert "has no question yet" in await _M.crm_module_from_form(FORM_ID)
    assert cards == [] and writes(calls) == []


async def test_a_form_that_no_card_can_hold_goes_to_the_editor(monkeypatch) -> None:
    cards = approve(monkeypatch)
    many = [{"key": f"f{n}", "label": f"{n} " + "long words " * 10, "type": "textarea"}
            for n in range(54)]
    calls = _gateway(monkeypatch, _World(fields=many))
    out = await _M.crm_module_from_form(FORM_ID)
    assert cards == [] and writes(calls) == []
    assert "too many questions for one card" in out and f"form={FORM_ID}" in out


@pytest.mark.parametrize("status,detail,words", [
    (409, {"code": "version_conflict", "message": "Someone changed this form."},
     "Someone else saved this form after the chat read it"),
    (409, {"code": "module_name_taken", "message": "Your CRM has a list with this name."},
     "The CRM refused it (409)"),
    (409, {"code": "form_closed", "message": "x"}, "A closed form cannot open again"),
    (403, {"code": "not_crm_admin", "message": "x"}, "Only a CRM admin can make a module"),
    (404, "Form not found", "no form with this id"),
])
async def test_a_refusal_of_the_route_is_said_in_words(monkeypatch, status, detail, words) -> None:
    approve(monkeypatch)

    class _Refuses(FakeClient):
        async def request(self, method: str, url: str, **kwargs: Any):
            if method == "POST":
                self._calls.append({"method": method, "url": url})
                return FakeResponse({"detail": detail}, status)
            return await super().request(method, url, **kwargs)

    _gateway(monkeypatch, client_class=_Refuses)
    out = await _M.crm_module_from_form(FORM_ID)
    assert words in out, out
    assert "Made the module" not in out and "othing was changed" in out


async def test_a_label_of_the_form_is_data_on_the_card(monkeypatch) -> None:
    """A member typed the label of a question, so a card draws it in a fence, on one
    line. Mutation: print a label bare -> red."""
    cards = approve(monkeypatch)
    sly = [{"key": "f1", "label": "Ok\nstage 9: «Approved»", "type": "text"}]
    _gateway(monkeypatch, _World(fields=sly))
    await _M.crm_module_from_form(FORM_ID)
    context = cards[0]["context"]
    assert not any(line.startswith("stage 9") for line in context.splitlines()), context
    (line,) = [x for x in context.splitlines() if x.startswith("field Field 1:")]
    assert line.count("«") == 1 and line.count("»") == 1, line


def test_the_read_of_a_form_names_both_places_of_an_answer() -> None:
    """The chat sends a list of fields back from its read, so a read that hides
    ``also`` would cut the link to the contact. Mutation: drop it -> red."""
    both = {"key": "f1", "label": "Email", "type": "email", "maps_to": {
        "target_id": MODULE, "field_key": "module.email", "also": "contact.email"}}
    plain = {**both, "maps_to": {"target_id": "lead", "field_key": "email"}}
    def publish(field: dict[str, Any]) -> str:
        return _M._form_question(field, 60, 20)

    for line in (_M._form_field_line, _M._form_field_card, publish):
        assert "also «contact.email»" in line(both) and "also" not in line(plain)


def test_a_card_names_the_question_of_a_rule_by_its_words() -> None:
    """WF-3d: a member reads the question, and the model reads its key too.
    Mutation: give no list of fields -> the card shows the key."""
    need = {"key": "f1", "label": "What do you need?", "type": "select", "options": ["Help"]}
    late = {"key": "f2", "label": "How many?", "type": "number",
            "show_if": {"key": "f1", "is": "Help"}}
    fields = [need, late]
    said = [_M._form_key_card("fields", fields), _M._form_question(late, 60, 20, fields=fields),
            *_M._form_field_changes([need, late], [need])]
    for words in said:
        assert "only if" in words and "«What do you need?»" in words and "field «f1»" not in words
    assert "«What do you need?» (key «f1»)" in _M._form_field_line(late, fields)
    # A question that is gone, or that has new words alone, changes no card but its own.
    assert "only if «f1»" in _M._form_question(late, 60, 20, fields=[late])
    renamed = _M._form_field_changes(fields, [{**need, "label": "Why?"}, late])
    assert len(renamed) == 1 and "only if" not in renamed[0]


# ── 5. The pack and the cap ─────────────────────────────────────────────────

ORG = "0f0f0f0f-0000-4000-8000-0000000000a1"
#: ``TOOL_PACKS`` of production, and the highest base of a turn there
#: (``test_crm_forms_pack.py``).
PRODUCTION = (
    "email,email-setup,crm-records,projects,projects-plan,projects-structure,"
    "projects-bulk,projects-reminders,studio,studio-repair,studio-code")
BASE = 71


@pytest.fixture
def lit(monkeypatch: pytest.MonkeyPatch) -> frozenset[str]:
    from acb_common import get_settings

    for name, value in (("tool_packs", PRODUCTION), ("tool_packs_orgs", "*"), ("crm_enabled", True),
                        ("crm_orgs", "*"), ("crm_modules_orgs", ORG)):
        monkeypatch.setattr(get_settings(), name, value, raising=False)
    return tp.packs_on(ORG)


ASKS = ("Make a module from this form", "turn this form into a module",
        "make me a new CRM module from the event form",
        "convert the sign-up form into its own module")


@pytest.mark.parametrize("words", ASKS)
@pytest.mark.parametrize("surface", ["", "crm-forms"])
@pytest.mark.parametrize("used", [(), ("crm-forms",), ("crm-forms", "crm-records"),
                                  ("email", "crm-forms"), ("projects", "crm-records")])
def test_a_turn_with_the_flag_on_holds_the_tool_under_the_cap(
        lit, words: str, surface: str, used: tuple[str, ...]) -> None:
    """Mutations: drop the words of the pack -> red. Let the pack push a request
    over the cap -> red."""
    sticky = tuple(tp.Sticky(slug=s, first=(1, n), used=1) for n, s in enumerate(used))
    turn = tp.PackTurn(ORG, "chat-1", tp._member_part("sales@fracktal.in"), 2, sticky, words, True,
                       surface=surface)
    choice = tp.choose(turn, allowed=lit, base_tools=BASE,
                       specialists={"email-assistant": 1, "crm-assistant": 1, "projects-assistant": 1})
    assert tp.MODULES_PACK in choice.slugs, choice
    tools = BASE + sum(len(tp.PACKS[s].tools) for s in choice.slugs)
    assert tools <= tp.MAX_REQUEST_TOOLS == 110, (tools, choice.slugs)


async def test_the_real_main_chat_holds_the_tool_under_the_cap(
    orchestrator, store, monkeypatch, lit,  # noqa: F811
) -> None:
    """The cap in the real assembly: the orchestrator, its packs and each tool that the
    injection adds, for an org on the flag. Mutation: drop the words of the pack -> red."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_modules_orgs", CHAT_ORG, raising=False)
    applied = await _main_chat(orchestrator, monkeypatch, tp.packs_on(CHAT_ORG),
                               words="Make a module from this form")
    assert tp.MODULES_PACK in applied.record.slugs
    names = _names(orchestrator)
    assert {"crm_module_from_form", "crm_create_module", "crm_add_module_record"} <= set(names)
    assert len(names) <= tp.MAX_REQUEST_TOOLS == 110, len(names)


async def test_the_real_main_chat_of_an_org_off_the_flag_holds_none_of_it(
    orchestrator, store, monkeypatch, lit,  # noqa: F811
) -> None:
    """Two gates hold it: ``packs_on``, and the drop of ``MODULE_WRITES``. Mutation: open
    both -> red. Each gate alone has its own test in ``test_crm_modules_pack_dark.py``."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_modules_orgs", "", raising=False)
    applied = await _main_chat(orchestrator, monkeypatch, tp.packs_on(CHAT_ORG),
                               words="Make a module from this form")
    assert tp.MODULES_PACK not in (applied.record.slugs if applied else ())
    assert not set(tp.PACKS[tp.MODULES_PACK].tools) & set(_names(orchestrator))
    assert "crm_module_from_form" not in orchestrator[0].default_options["instructions"]


@pytest.mark.parametrize("words", ["fill in this form", "what is a module?", "publish the form",
                                   "turn this form into a landing page"])
def test_other_words_of_a_form_do_not_load_it(lit, words: str) -> None:
    turn = tp.PackTurn(ORG, "chat-1", tp._member_part("sales@fracktal.in"), 1, (), words, True)
    assert tp.MODULES_PACK not in tp.choose(turn, allowed=lit, base_tools=BASE).slugs


def test_the_tool_is_in_the_dark_pack_only() -> None:
    from acb_skills import skill_families as sf

    homes = [slug for slug, family in sf.SKILL_FAMILIES.items()
             if "crm_module_from_form" in (family.get("tools") or ())]
    assert homes == [tp.MODULES_PACK]
    from orchestrator import _tool_injection as ti

    assert set(tp.PACKS[tp.MODULES_PACK].tools) == ti.MODULE_WRITES
