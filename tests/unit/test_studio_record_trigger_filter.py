"""STU-E3: the record filter of a Studio event trigger (pure, no database).

STU-E3-2a adds the form trigger (source ``studio.form``) at the end of the file.

Fence for ``triggers.event_trigger_matches`` and the 422 rules of
``crud._validate_event_filter``. The R8 cases are in
``test_workflows_triggers_r8.py``.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from gateway.routes.workflows.crud import TriggerSpec, _validate_event_filter, _validate_trigger_specs
from gateway.routes.workflows.triggers import event_trigger_matches

_PAYLOAD = {"package_id": "p1", "object": "claim", "op": "create", "record_id": "r1"}
_T = "studio.record.created"


def _cfg(**flt) -> dict:
    return {"source": "studio", "event_type": _T, "filter": flt}


def test_no_filter_matches_every_record_event() -> None:
    assert event_trigger_matches({"source": "studio", "event_type": _T}, "studio", _T, _PAYLOAD)


def test_filter_matches_the_package_and_the_object() -> None:
    assert event_trigger_matches(_cfg(package_id="p1", object="claim"), "studio", _T, _PAYLOAD)


@pytest.mark.parametrize("flt", [{"package_id": "p2"}, {"object": "invoice"}, {"op": "update"}])
def test_filter_refuses_another_value(flt) -> None:
    assert not event_trigger_matches(_cfg(**flt), "studio", _T, _PAYLOAD)


def test_filter_fails_closed_without_a_payload_or_with_a_missing_key() -> None:
    assert not event_trigger_matches(_cfg(object="claim"), "studio", _T, None)
    assert not event_trigger_matches(_cfg(object="claim"), "studio", _T, {"package_id": "p1"})


def test_filter_refuses_an_unknown_key_and_an_empty_value() -> None:
    assert not event_trigger_matches(_cfg(record_id="r1"), "studio", _T, _PAYLOAD)
    assert not event_trigger_matches(_cfg(object=""), "studio", _T, {"object": ""})


def test_validate_accepts_a_good_filter() -> None:
    _validate_event_filter(_cfg(package_id="p1", object="claim", op="create"))


@pytest.mark.parametrize("config", [
    {"source": "zoho", "filter": {"object": "x"}},
    {"source": "studio", "filter": {}},
    {"source": "studio", "filter": {"record_id": "r"}},
    {"source": "studio", "filter": {"object": 5}},
    {"source": "studio", "filter": "claim"},
    {"source": "studio", "filter": {"op": "created"}},
    {"source": "studio", "filter": {"op": "Create"}},
    {"source": "studio", "filter": {"object": "claim "}},
])
def test_validate_refuses_a_bad_filter(config) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_event_filter(config)
    assert exc.value.status_code == 422


@pytest.mark.parametrize("flt", [{}, {"object": " "}, {"op": "created"}])
def test_the_save_path_refuses_a_bad_filter(flt) -> None:
    """The route calls ``_validate_trigger_specs``, so a bad filter is a 422
    there. An empty filter would otherwise read as no filter."""
    with pytest.raises(HTTPException) as exc:
        _validate_trigger_specs(
            [TriggerSpec(kind="event", config={"source": "studio", "filter": flt})])
    assert exc.value.status_code == 422


# ── STU-E3-2a: the form trigger (source ``studio.form``) ────────────────────

_FORM = "studio.form"
_FT = "studio.form.submitted"
_FORM_PAYLOAD = {"package_id": "p1", "view": "new_order", "action": "add", "actor": "a@x.test",
                 "record_id": "r1"}


def _form_cfg(event_type: str = _FT, **flt) -> dict:
    cfg: dict = {"source": _FORM, "event_type": event_type}
    if flt:
        cfg["filter"] = flt
    return cfg


def test_a_form_trigger_matches_a_form_event_with_and_without_a_filter() -> None:
    assert event_trigger_matches(_form_cfg(), _FORM, _FT, _FORM_PAYLOAD)
    assert event_trigger_matches(_form_cfg(""), _FORM, _FT, _FORM_PAYLOAD)
    assert event_trigger_matches(_form_cfg(package_id="p1", view="new_order"), _FORM, _FT,
                                 _FORM_PAYLOAD)


@pytest.mark.parametrize("flt", [{"package_id": "p2"}, {"view": "other"},
                                 {"view": "new_order", "package_id": "p2"}])
def test_a_form_filter_refuses_another_value(flt) -> None:
    assert not event_trigger_matches(_form_cfg(**flt), _FORM, _FT, _FORM_PAYLOAD)


def test_a_form_filter_fails_closed() -> None:
    assert not event_trigger_matches(_form_cfg(view="new_order"), _FORM, _FT, None)
    assert not event_trigger_matches(_form_cfg(view="new_order"), _FORM, _FT, {"package_id": "p1"})
    # A key of the record filter is no key of a form filter, also when the payload holds it.
    for key in ("object", "op", "record_id", "action"):
        assert not event_trigger_matches(_form_cfg(**{key: "x"}), _FORM, _FT, {key: "x"})


def test_the_two_sources_never_hear_each_other() -> None:
    """The double-fire rule: a ``studio`` trigger with an empty event type never
    matches a form event, and a form trigger never matches a record event."""
    assert not event_trigger_matches({"source": "studio"}, _FORM, _FT, _FORM_PAYLOAD)
    assert not event_trigger_matches({"source": "studio", "event_type": ""}, _FORM, _FT,
                                     _FORM_PAYLOAD)
    assert not event_trigger_matches(_form_cfg(""), "studio", _T, _PAYLOAD)


def test_validate_accepts_a_good_form_filter() -> None:
    _validate_event_filter(_form_cfg(package_id="p1"))
    _validate_event_filter(_form_cfg(view="new_order"))
    _validate_event_filter(_form_cfg(package_id="p1", view="new_order"))


@pytest.mark.parametrize("flt", [
    {"op": "create"}, {"op": "breach"}, {"timer": "due"},
    {"package_id": "p1", "op": "create"}, {"object": "claim"}, {"record_id": "r"},
    {"view": ""}, {"view": " a"}, {"view": 5}, {},
])
def test_validate_refuses_a_bad_form_filter(flt) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_event_filter({"source": _FORM, "event_type": _FT, "filter": flt})
    assert exc.value.status_code == 422


@pytest.mark.parametrize("flt", [{"op": "create"}, {"timer": "due"}, {"view": " "}])
def test_the_save_path_refuses_op_and_timer_on_a_form_filter(flt) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_trigger_specs([TriggerSpec(kind="event", config=_form_cfg(**flt))])
    assert exc.value.status_code == 422
