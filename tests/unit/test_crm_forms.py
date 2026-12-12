"""CRM-FORMS S2 (task 4936): the form store and the member routes, with no database.

Spec: ``project-docs/specs/crm_conversational.md`` "CRM-M10. Forms" and its "S2
build notes". Code: ``gateway/routes/crm/forms.py``, ``gateway/form_targets.py``
and ``gateway/routes/crm/form_targets.py``. The real-database half is
``test_crm_forms_r8.py``.

This file pins the shapes that need no database:

* The router serves the eleven routes of S2, and not ``/preview``, ``/embed``
  or ``/qr.svg``. Each route carries the flag dependency, and each of the four
  admin acts checks the admin first. A PATCH or a delete of a form that is
  not a draft needs an admin, and a live edit and a resume run the checks of
  a publish. A door row that is gone is 409 ``door_missing``.
* ``CRM_FORMS_ORGS`` has one reader, needs the CRM switch, is owner-only, and
  ``GET /crm/mode`` names ``forms`` beside ``pipeline_create``.
* The checks of a save: the origin rule, the redirect rule, the field spec
  (``textarea`` as ``longText``, no ``placeholder`` and no ``maps_to``), the
  mapping rules (FX-2), the picklist rule (FX-6) and the required rule of
  publish (FX-1).
* The registry of form targets: ``lead`` and ``deal`` are ready to publish
  (``deal`` since S7, task 4940), a second target of one id raises, and a bad
  id raises.
* Migration 612 (found by content): FORCE RLS on both tables, ``lock_timeout``,
  the NOT VALID and VALIDATE steps, and no DROP of a table.
* ``core.SOURCES`` holds ``form``, and the start over keeps the two tables.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from gateway import form_targets
from gateway.form_targets import FormTarget, TargetField
from gateway.routes.crm import core, flags, forms
from gateway.routes.crm import form_targets as crm_targets

_ROOT = Path(__file__).resolve().parents[2]

S2_ROUTES = {
    ("GET", "/crm/forms"), ("GET", "/crm/forms/targets"), ("POST", "/crm/forms"),
    ("GET", "/crm/forms/{form_id}"), ("PATCH", "/crm/forms/{form_id}"),
    ("POST", "/crm/forms/{form_id}/publish"), ("POST", "/crm/forms/{form_id}/pause"),
    ("POST", "/crm/forms/{form_id}/close"), ("POST", "/crm/forms/{form_id}/rotate-token"),
    ("DELETE", "/crm/forms/{form_id}"), ("GET", "/crm/forms/{form_id}/submissions"),
}
#: S3 (task 4937) adds the preview page. S6 adds ``/embed`` and ``/qr.svg``.
S3_ROUTES = {("GET", "/crm/forms/{form_id}/preview")}
ADMIN_ACTS = ("publish_form", "pause_form", "close_form", "rotate_form_token",
              "approve_confirmation_mail")


def _form_routes() -> list[object]:
    from gateway.routes.crm import router

    return [r for r in router.routes if getattr(r, "path", "").startswith("/crm/forms")]


def _migration() -> str:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "CREATE TABLE IF NOT EXISTS crm_forms (" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0].read_text(encoding="utf-8")


# ── The routes ──────────────────────────────────────────────────────────────


#: CRM-FORMS S6 (task 4939): the codes and the QR image, in ``form_embed.py``.
S6_ROUTES = {("GET", "/crm/forms/{form_id}/embed"), ("GET", "/crm/forms/{form_id}/qr.svg")}
#: CRM-FORMS S13b (task 5349): the approval of the thank-you mail.
S13B_ROUTES = {("POST", "/crm/forms/{form_id}/confirmation-mail/approve")}
#: CRM-M10-UX-4 (task 5014): the test submit, in ``form_test.py``.
UX4_ROUTES = {("POST", "/crm/forms/{form_id}/test")}
#: CRM-M10-UX-7b (task 5017): the delete of one submission, in ``form_erase.py``.
UX7B_ROUTES = {("DELETE", "/crm/forms/{form_id}/submissions/{submission_id}")}
#: WF-1a (task 5891): the preview of edits that are not saved.
WF1A_ROUTES = {("POST", "/crm/forms/preview")}
#: WF-4 LP-3 (task 5900): the picture of a landing page, in ``form_pictures.py``.
LP3_ROUTES = {("POST", "/crm/forms/pictures"), ("GET", "/crm/forms/pictures")}


#: WF-2d (task 5897): a module from the questions of a form.
WF2D_ROUTES = {("POST", "/crm/forms/{form_id}/module")}


#: CRM-M10-UX-1b2 (task 5568): the try of a failed answer, in ``form_again.py``.
UX1B2_ROUTES = {("POST", "/crm/forms/{form_id}/submissions/{submission_id}/retry")}
#: WF-3c (task 6092): the draft and the old versions of a live form, in ``form_versions.py``.
WF3C_ROUTES = {("PUT", "/crm/forms/{form_id}/pending"), ("DELETE", "/crm/forms/{form_id}/pending"),
               ("POST", "/crm/forms/{form_id}/update"), ("GET", "/crm/forms/{form_id}/versions"),
               ("GET", "/crm/forms/{form_id}/versions/{number}"),
               ("POST", "/crm/forms/{form_id}/versions/{number}/restore")}


def test_the_router_serves_the_routes_of_each_slice_and_no_other() -> None:
    served = {(m, r.path) for r in _form_routes() for m in r.methods if m not in ("HEAD",)}
    assert served == (S2_ROUTES | S3_ROUTES | S6_ROUTES | S13B_ROUTES | UX4_ROUTES
                      | WF1A_ROUTES | LP3_ROUTES | WF2D_ROUTES | UX1B2_ROUTES | WF3C_ROUTES
                      | UX7B_ROUTES)


def test_the_submission_delete_checks_the_admin_before_any_session() -> None:
    """UX-7b (D5): only a CRM admin deletes a submission, and the check runs
    before the route opens a session."""
    from gateway.routes.crm import form_erase

    src = inspect.getsource(form_erase.delete_submission)
    assert src.index("forms._require_admin(user)") < src.index("_tenant_session()")


def test_the_targets_route_comes_before_the_form_id_route() -> None:
    """``/crm/forms/targets`` must not read as a form id."""
    paths = [r.path for r in _form_routes()]
    assert paths.index("/crm/forms/targets") < paths.index("/crm/forms/{form_id}")
    assert max(n for n, p in enumerate(paths) if p == "/crm/forms/pictures") < paths.index(
        "/crm/forms/{form_id}")


def test_each_route_carries_the_flag_dependency() -> None:
    for route in _form_routes():
        calls = [d.dependency for d in route.dependencies]
        assert flags.require_crm_forms in calls, route.path


@pytest.mark.parametrize("name", ADMIN_ACTS)
def test_each_admin_act_checks_the_admin_before_any_session(name: str) -> None:
    src = inspect.getsource(getattr(forms, name))
    assert src.index("_require_admin(user)") < src.index("_tenant_session()")


@pytest.mark.parametrize("name", ("patch_form", "delete_form"))
def test_a_patch_and_a_delete_need_an_admin_when_the_form_is_not_a_draft(name: str) -> None:
    """The status comes from the locked row, so the admin check follows the load."""
    src = inspect.getsource(getattr(forms, name))
    gate = 'if row.status != "draft":\n            _require_admin(user)'
    assert gate in src, name
    # WF-2d: the PATCH writes through ``save_change``.
    write = "save_change(db" if name == "patch_form" else "execute(text("
    assert src.index("_load(db") < src.index(gate) < src.index(write)


def test_a_live_edit_and_a_resume_run_the_checks_of_a_publish() -> None:
    # WF-2d: ``save_change`` is the one write of a change of a form.
    assert "await save_change(" in inspect.getsource(forms.patch_form)
    change = inspect.getsource(forms.save_change)
    assert 'if row.status in ("live", "paused"):\n        values = await check_publish(' in change
    publish = inspect.getsource(forms.publish_form)
    assert publish.index("check_publish(") < publish.index('if row.status == "paused"')


def test_a_door_that_is_gone_is_409_not_500() -> None:
    for name in ("save_change", "rotate_form_token", "delete_form"):
        src = inspect.getsource(getattr(forms, name))
        assert "except public_door.DoorMissing:" in src, name
    assert forms._door_missing().status_code == 409
    assert forms._door_missing().detail["code"] == "door_missing"


def test_each_write_reads_the_mode_first() -> None:
    for name in ("create_form", "patch_form", "publish_form", "pause_form", "close_form",
                 "rotate_form_token", "delete_form"):
        src = inspect.getsource(getattr(forms, name))
        assert "await _refuse_mirror(db)" in src, name
        if "_load(db" in src:
            assert src.index("await _refuse_mirror(db)") < src.index("_load(db"), name


def test_only_public_door_runs_sql_on_the_door_table() -> None:
    sql = re.compile(r"(FROM|JOIN|UPDATE|INTO)\s+public_doors\b", re.IGNORECASE)
    for module in (forms, crm_targets, form_targets):
        assert not sql.search(inspect.getsource(module)), module


# ── The flag ────────────────────────────────────────────────────────────────


def test_the_flag_needs_the_crm_switch_and_the_list(monkeypatch) -> None:
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "crm_enabled", True, raising=False)
    monkeypatch.setattr(settings, "crm_orgs", "acme", raising=False)
    monkeypatch.setattr(settings, "crm_forms_orgs", "", raising=False)
    assert not flags.forms_allowed("acme")
    monkeypatch.setattr(settings, "crm_forms_orgs", "ACME", raising=False)
    assert flags.forms_allowed("acme")
    assert not flags.forms_allowed("globex"), "globex is off the CRM list"
    monkeypatch.setattr(settings, "crm_forms_orgs", "*", raising=False)
    assert flags.forms_allowed("acme") and not flags.forms_allowed(None)
    monkeypatch.setattr(settings, "crm_enabled", False, raising=False)
    assert not flags.forms_allowed("acme")


def test_the_flag_is_owner_only_and_the_mode_names_forms() -> None:
    from acb_common import flag_registry
    from gateway.routes.crm import settings as crm_settings

    assert "crm_forms_orgs" in flag_registry.OWNER_ONLY_FLAGS
    assert "forms" in crm_settings.CrmModeModel.model_fields
    src = inspect.getsource(crm_settings.get_crm_mode)
    assert 'forms=True if mode == "native" and forms_allowed(org) else None' in src


def test_the_results_flag_has_one_reader() -> None:
    """WF-5a (task 6091). The reader needs the forms flag too. The route runs the
    deal query only behind that reader."""
    from gateway.routes.crm import flags

    assert "forms_allowed(organization_id)" in inspect.getsource(flags.form_results_allowed)
    route = inspect.getsource(forms.list_submissions)
    assert "flags.form_results_allowed(current_tenant())" in route
    assert "not (cursor and not counts_only)" in route
    assert route.index("if results:") > route.index("_SUBMISSION_COUNTS_SQL")


def test_the_deal_query_is_distinct_org_bound_and_drops_a_deleted_deal() -> None:
    sql = forms._SUBMISSION_DEALS_SQL
    assert "count(DISTINCT d.id)" in sql
    assert "JOIN crm_deals d ON d.id = k.deal_id AND d.organization_id = k.organization_id" in sql
    assert "converted_deal_id" in sql and "s.record_kind WHEN 'deal'" in sql
    assert "GROUPING SETS ((k.tag), ())" in sql


def test_put_deals_reads_a_missing_tag_as_zero() -> None:
    from types import SimpleNamespace as R

    counts = {"total": 3, "by_tag": [{"tag": "a", "count": 2}, {"tag": None, "count": 1}]}
    forms._put_deals(counts, [R(tag="a", whole=0, deals=1, won=1), R(tag=None, whole=1, deals=1, won=1)])
    assert counts == {"total": 3, "deals": 1, "won": 1, "by_tag": [
        {"tag": "a", "count": 2, "deals": 1, "won": 1}, {"tag": None, "count": 1, "deals": 0, "won": 0}]}


def test_the_studio_flag_needs_the_forms_flag_and_the_mode_names_it(monkeypatch) -> None:
    """WF-3a (task 6089): `form_studio` is dark, owner only, and it needs the forms flag."""
    from acb_common import flag_registry, get_settings
    from gateway.routes.crm import settings as crm_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "crm_enabled", True, raising=False)
    monkeypatch.setattr(settings, "crm_orgs", "acme,globex", raising=False)
    monkeypatch.setattr(settings, "crm_forms_orgs", "acme", raising=False)
    monkeypatch.setattr(settings, "crm_form_studio_orgs", "", raising=False)
    assert not flags.form_studio_allowed("acme"), "empty lets no org in"
    monkeypatch.setattr(settings, "crm_form_studio_orgs", "acme,globex", raising=False)
    assert flags.form_studio_allowed("acme")
    assert not flags.form_studio_allowed("globex"), "globex has no forms"
    assert not flags.form_studio_allowed(None)
    assert "crm_form_studio_orgs" in flag_registry.OWNER_ONLY_FLAGS
    assert "form_studio" in crm_settings.CrmModeModel.model_fields
    src = inspect.getsource(crm_settings.get_crm_mode)
    assert 'form_studio=True if mode == "native" and form_studio_allowed(org) else None' in src


def test_the_draft_flag_needs_the_forms_flag_and_the_mode_names_it(monkeypatch) -> None:
    """WF-3c (task 6092): `form_draft` is dark, owner only, and it needs the forms flag."""
    from acb_common import flag_registry, get_settings
    from gateway.routes.crm import settings as crm_settings

    settings = get_settings()
    for name, value in (("crm_enabled", True), ("crm_orgs", "acme,globex"),
                        ("crm_forms_orgs", "acme"), ("crm_form_draft_orgs", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    assert not flags.form_draft_allowed("acme"), "empty lets no org in"
    monkeypatch.setattr(settings, "crm_form_draft_orgs", "acme,globex", raising=False)
    assert flags.form_draft_allowed("acme")
    assert not flags.form_draft_allowed("globex"), "globex has no forms"
    assert not flags.form_draft_allowed(None)
    monkeypatch.setattr(settings, "crm_enabled", False, raising=False)
    assert not flags.form_draft_allowed("acme")
    assert "crm_form_draft_orgs" in flag_registry.OWNER_ONLY_FLAGS
    assert "form_draft" in crm_settings.CrmModeModel.model_fields


# ── The checks of a save ────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "want"), [
    ("https://www.shop.example", "https://www.shop.example"),
    ("https://WWW.Shop.Example/", "https://www.shop.example"),
    ("https://shop.example:8443", "https://shop.example:8443"),
    ("http://shop.example", None),
    ("https://*.shop.example", None),
    ("https://shop.example/path", None),
    ("https://shop.example?x=1", None),
    ("https://user@shop.example", None),
    ("shop.example", None),
    ("https://", None),
    ("https://shop.example:99999", None),
])
def test_the_origin_rule(raw: str, want: str | None) -> None:
    assert forms.norm_origin(raw) == want


@pytest.mark.parametrize(("url", "ok"), [
    ("https://shop.example/thanks?x=1", True),
    ("http://shop.example/thanks", False),
    ("javascript:alert(1)", False),
    ("https://user@shop.example/", False),
    ("https:///nohost", False),
])
def test_the_redirect_rule(url: str, ok: bool) -> None:
    assert forms.redirect_ok(url) is ok


def _field(**over: object) -> forms.FormFieldIn:
    base: dict[str, object] = {"key": "notes", "label": "Notes", "type": "textarea",
                               "placeholder": "Tell us more",
                               "maps_to": {"target_id": "lead", "field_key": "description"}}
    base.update(over)
    return forms.FormFieldIn.model_validate(base)


def test_a_field_spec_drops_the_form_keys_and_stores_textarea_as_long_text() -> None:
    spec = forms.field_spec(_field())
    assert spec == {"key": "notes", "type": "longText", "label": "Notes", "required": False}
    stored = forms.stored_field(_field())
    assert stored["type"] == "longText" and stored["placeholder"] == "Tell us more"
    assert stored["maps_to"] == {"target_id": "lead", "field_key": "description"}
    assert forms._field_out(stored)["type"] == "textarea"


def test_the_spec_problems_name_the_field() -> None:
    bad = [_field(key="Bad Key"), _field(key="plan", type="select"),
           _field(key="dup"), _field(key="dup")]
    problems = forms.spec_problems(bad)
    assert {p["field"] for p in problems} == {0, 1, 3}
    assert any(p["path"] == "key" and p["field"] == 3 for p in problems)
    assert forms.spec_problems([_field(key="plan", type="select", options=["A", "B"])]) == []


async def _lead_fields(_db: object) -> list[TargetField]:
    return [TargetField("email", "Email", ("email",), required=False),
            TargetField("last_name", "Last name", ("text", "select"), required=True)]


_TARGET = FormTarget(target_id="lead", label="Lead", fields=_lead_fields, dedupe_keys=("email",))


async def test_two_fields_to_one_crm_field_is_refused() -> None:
    from fastapi import HTTPException

    a = _field(key="a", type="email", maps_to={"target_id": "lead", "field_key": "email"})
    b = _field(key="b", type="email", maps_to={"target_id": "lead", "field_key": "email"})
    with pytest.raises(HTTPException) as err:
        await forms.check_mappings(None, _TARGET, [a, b])
    assert err.value.detail["code"] == "duplicate_mapping"
    assert err.value.detail["message"] == "Two fields save to Email. Pick one."


async def test_a_mapping_to_a_field_the_target_has_not_is_refused() -> None:
    from fastapi import HTTPException

    for maps_to in ({"target_id": "lead", "field_key": "custom.gone"},
                    {"target_id": "deal", "field_key": "email"}):
        with pytest.raises(HTTPException) as err:
            await forms.check_mappings(None, _TARGET, [_field(type="email", maps_to=maps_to)])
        assert err.value.detail["code"] == "unknown_field_key"


async def test_a_type_that_the_crm_field_does_not_take_is_refused() -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as err:
        await forms.check_mappings(None, _TARGET, [
            _field(type="number", maps_to={"target_id": "lead", "field_key": "email"})])
    assert err.value.detail["code"] == "invalid_field_spec"


#: Two active options and one retired option, as the field studio stores them.
_TIERS = [{"label": "Gold", "value": "gold"}, {"label": "Silver plan", "value": "silver-plan"},
          {"label": "Bronze", "value": "bronze", "retired": True}]


class _Defs:
    """A session that answers the field read with one picklist and one text field."""

    def __init__(self) -> None:
        from types import SimpleNamespace

        self._rows = [
            SimpleNamespace(key="tier", label="Tier", type="select", options=_TIERS,
                            required=False, is_system=False),
            SimpleNamespace(key="city", label="City", type="text", options=None,
                            required=False, is_system=False),
        ]

    async def execute(self, _sql: object) -> object:
        rows = self._rows

        class _Result:
            def fetchall(self) -> list[object]:
                return rows

        return _Result()


def _choice_field(field_key: str, *options: str, target: str = "lead") -> forms.FormFieldIn:
    return _field(key="tier", label="Tier", type="select", options=list(options),
                  maps_to={"target_id": target, "field_key": field_key})


@pytest.mark.parametrize(("target", "key"), [(crm_targets.LEAD, "custom.tier"),
                                              (crm_targets.DEAL, "deal.custom.tier")])
async def test_a_choice_that_the_crm_list_has_not_is_refused(target: FormTarget, key: str) -> None:
    """FX-6. Mutation: drop the picklist check of ``check_mappings`` -> red.
    A retired option is not in the list, and the match is exact."""
    from fastapi import HTTPException

    for bad in (["Platinum"], ["Bronze"], ["bronze"], ["GOLD"], ["Gold "]):
        field = _choice_field(key, "Gold", *bad, target=target.target_id)
        with pytest.raises(HTTPException) as err:
            await forms.check_mappings(_Defs(), target, [field])
        assert err.value.status_code == 422
        assert err.value.detail == {
            "code": "choice_not_in_list", "field": 0, "field_key": key, "choices": bad,
            "message": f"Choice '{bad[0]}' is not in the CRM list. Add it or remove it."}


async def test_a_choice_names_an_option_by_its_label_or_its_value() -> None:
    good = _choice_field("custom.tier", "Gold", "silver-plan", "Silver plan", "gold")
    by_key = await forms.check_mappings(_Defs(), crm_targets.LEAD, [good])
    tier = by_key["custom.tier"]
    assert [tier.stored(a) for a in good.options or []] == [
        "gold", "silver-plan", "silver-plan", "gold"]
    # An answer that names no option stays, so the record write refuses it.
    assert tier.stored("Bronze") == "Bronze" and tier.stored(None) is None
    assert "choices" not in tier.out()


async def test_a_field_with_no_picklist_is_not_checked() -> None:
    """A text custom field, a fixed column and a dropdown that saves nowhere."""
    fields = [_choice_field("custom.city", "Pune", "Anywhere"),
              _field(key="src", type="select", options=["Anything"],
                     maps_to={"target_id": "lead", "field_key": "lead_source"}),
              _field(key="free", type="select", options=["Whatever"], maps_to=None)]
    by_key = await forms.check_mappings(_Defs(), crm_targets.LEAD, fields)
    assert by_key["custom.city"].choices is None and by_key["lead_source"].choices is None


#: The two lists of the review: a renamed option whose value is the label of a
#: new option, and two options with one label.
_RENAMED = [{"label": "1-10", "value": "1-10"}, {"label": "11-100", "value": "11-50"},
            {"label": "11-50", "value": "11-50-2"}]
_TWINS = [{"label": "Gold", "value": "gold"}, {"label": "Gold", "value": "gold-2"}]


@pytest.mark.parametrize(("options", "choice", "fine"), [
    (_RENAMED, "11-50", {"1-10": "1-10", "11-100": "11-50", "11-50-2": "11-50-2"}),
    (_TWINS, "Gold", {"gold": "gold", "gold-2": "gold-2"}),
])
async def test_a_text_that_names_two_options_is_refused(
        options: list[dict[str, str]], choice: str, fine: dict[str, str]) -> None:
    """Mutation: let a value or the first label win in ``option_choices`` -> red."""
    from fastapi import HTTPException
    from gateway.routes.crm.field_studio import option_choices

    assert option_choices(options) == {**fine, choice: None}
    tier = TargetField("custom.tier", "Tier", ("select",), choices=option_choices(options))
    assert tier.ambiguous(choice) and tier.stored(choice) is None
    assert not any(tier.ambiguous(word) for word in fine)

    async def _fields(_db: object) -> list[TargetField]:
        return [tier]

    target = FormTarget(target_id="lead", label="Lead", fields=_fields, dedupe_keys=())
    with pytest.raises(HTTPException) as err:
        await forms.check_mappings(None, target, [_choice_field("custom.tier", choice, *fine)])
    assert err.value.detail == {
        "code": "choice_ambiguous", "field": 0, "field_key": "custom.tier", "choices": [choice],
        "message": f"Choice '{choice}' matches two options in the CRM list. "
                   "Rename an option in the CRM, or change the form choice."}


def test_one_option_by_its_value_and_its_label_is_not_ambiguous() -> None:
    from gateway.routes.crm.field_studio import option_choices

    assert option_choices([{"label": "Gold", "value": "Gold"}]) == {"Gold": "Gold"}
    # A retired option takes no part, so its label and value are free.
    assert option_choices([{"label": "Gold", "value": "gold"},
                           {"label": "Gold", "value": "old", "retired": True}]) \
        == {"Gold": "gold", "gold": "gold"}
    assert option_choices(None) == {}


async def test_a_required_crm_field_needs_a_required_form_field() -> None:
    by_key = {f.field_key: f for f in await _lead_fields(None)}
    loose = _field(key="ln", type="text", maps_to={"target_id": "lead", "field_key": "last_name"})
    assert [f.field_key for f in forms.required_unmapped(by_key, [loose])] == ["last_name"]
    tight = _field(key="ln", type="text", required=True,
                   maps_to={"target_id": "lead", "field_key": "last_name"})
    assert forms.required_unmapped(by_key, [tight]) == []


def test_the_cursor_round_trips_and_a_bad_one_is_422() -> None:
    from datetime import UTC, datetime

    from fastapi import HTTPException

    at = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    rid = "6f1c3f6e-3b7a-4a59-9c1f-6d0a0f4c2b11"
    assert forms.decode_cursor(forms.encode_cursor(at, rid)) == (at, rid)
    assert forms.decode_cursor(None) == (None, None)
    for bad in ("x", "bm90IGpzb24", forms.encode_cursor(at, rid)[:-3]):
        with pytest.raises(HTTPException) as err:
            forms.decode_cursor(bad)
        assert err.value.detail["code"] == "bad_cursor"


def test_the_body_refuses_a_server_key_and_a_bad_tag() -> None:
    from pydantic import ValidationError

    for extra in ({"status": "live"}, {"token": "x"}, {"version": 3},
                  {"source_tags": ["Bad Tag"]}, {"name": "   "}, {"daily_cap": 0},
                  {"daily_cap": 10001}, {"campaign_id": "not-an-id"}):
        with pytest.raises(ValidationError):
            forms.FormIn.model_validate({"name": "Form", **extra})
    body = forms.FormIn.model_validate({"name": " Form ", "source_tags": ["stall", "stall"]})
    assert body.name == "Form" and body.source_tags == ["stall"] and body.daily_cap == 500
    assert body.show_marketing_box is True


# ── The registry ────────────────────────────────────────────────────────────


def test_lead_and_deal_are_ready_to_publish() -> None:
    assert [t.target_id for t in form_targets.targets()][:2] == ["lead", "deal"]
    lead, deal = form_targets.target_for("lead"), form_targets.target_for("deal")
    assert lead.publish_ready and deal.publish_ready
    # S3 (task 4937) gives the lead its create. S7 (task 4940) gives the deal its create.
    assert lead.create is not None and deal.create is not None
    assert deal.name_keys == ("contact.email", "contact.phone", "contact.mobile")
    assert lead.dedupe_keys == ("email", "phone", "mobile")
    assert deal.dedupe_keys == ("contact.email", "contact.phone", "contact.mobile")


def test_a_second_target_of_one_id_and_a_bad_id_raise() -> None:
    with pytest.raises(ValueError):
        form_targets.register_target(form_targets.target_for("lead"))
    with pytest.raises(ValueError):
        form_targets.register_target(FormTarget(target_id="Bad Id", label="x",
                                                fields=_lead_fields, dedupe_keys=()))
    assert form_targets.target_for("ticket") is None


def test_each_form_type_is_a_studio_type() -> None:
    from acb_common.studio_fields import FIELD_TYPES

    for t in form_targets.FORM_TYPES:
        assert form_targets.studio_type(t) in FIELD_TYPES, t
        assert form_targets.form_type(form_targets.studio_type(t)) == t
    for types in crm_targets.CUSTOM_TYPES.values():
        assert set(types) <= set(form_targets.FORM_TYPES)


async def test_the_crm_fields_overlay_a_system_row_and_skip_a_lookup() -> None:
    class _Row:
        def __init__(self, **kw: object) -> None:
            self.__dict__.update(kw)

    class _Result:
        def __init__(self, rows: list[_Row]) -> None:
            self._rows = rows

        def fetchall(self) -> list[_Row]:
            return self._rows

    class _Db:
        def __init__(self) -> None:
            self.sql: list[str] = []

        async def execute(self, stmt: object) -> _Result:
            self.sql.append(str(stmt))
            return _Result([
                _Row(key="last_name", label="Surname", type="text", required=True, is_system=True),
                _Row(key="budget", label="Budget", type="currency", required=False, is_system=False),
                _Row(key="owner2", label="Other", type="lookup", required=False, is_system=False),
            ])

    db = _Db()
    fields = {f.field_key: f for f in await crm_targets.lead_fields(db)}
    assert fields["last_name"].label == "Surname" and fields["last_name"].required
    assert fields["custom.budget"].types == ("number",)
    assert "custom.owner2" not in fields
    assert "entity = 'lead'" in db.sql[-1]


# ── The migration and the vocabulary ────────────────────────────────────────


def test_the_migration_scopes_both_tables_and_widens_the_check_in_steps() -> None:
    sql = _migration()
    assert sql.index("SET lock_timeout") < sql.index("CREATE TABLE IF NOT EXISTS crm_forms (")
    for table in ("crm_forms", "crm_form_submissions"):
        assert f"ALTER TABLE {table} FORCE  ROW LEVEL SECURITY;" in sql
        assert f"CREATE POLICY {table}_tenant_isolation" in sql
    assert "NOT VALID" in sql and sql.index("NOT VALID") < sql.index("VALIDATE CONSTRAINT")
    assert "'manual'', ''import'', ''email'', ''agent'', ''form''" in sql
    assert not re.search(r"\bDROP\s+TABLE\b", sql, re.IGNORECASE)
    assert "REFERENCES crm_forms (organization_id, id) ON DELETE NO ACTION" in sql
    assert "CHECK (outcome IN ('created', 'linked', 'duplicate', 'failed', 'needs_fix'))" in sql


def test_the_source_vocabulary_holds_form_and_the_start_over_keeps_the_forms() -> None:
    assert core.SOURCES == ("manual", "import", "email", "agent", "form")
    assert {"crm_forms", "crm_form_submissions"} <= set(core.RESET_KEEPS)
    assert not {"crm_forms", "crm_form_submissions"} & set(core.RESET_TABLES)
