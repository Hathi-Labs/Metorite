"""STU-E3-2a: the view check of a form submit, and the form event.

Spec: ``project-docs/specs/ai_studio_rows/E3.md`` E3-2a, rules 4 and 5, and
"Done when" item 3. Code: ``gateway/studio/form_view.py``,
``gateway/routes/studio/invoke.py`` (``_bound_view``, ``_view_refused`` and
``_emit_form_event``) and ``gateway/studio/preview.py``
(``emit_form_event``).

Hermetic: the fake world of the door suite (``test_studio_action_door.py``).
The R8 half is in ``test_studio_action_door_r8.py``. This file proves:

- each failed case of the view check answers 422 ``view_mismatch``, writes
  nothing and emits nothing;
- a good submit emits ONE ``studio.form.submitted`` with the payload keys of
  rule 5 and no other key, and no field value and no client key;
- each no-emit case of rule 5 emits nothing: a refusal, a fault, a preview,
  a viewer, a call with no view id and a logic answer with ``replayed: true``;
- with ``STUDIO_PRESS_ORGS`` off, a ``v2`` call writes as before and emits no
  form event.

**The mutations (R7).** Each was applied alone, and a named test went red.

* F1. Drop the second view check in ``_run_executor``.
  ``test_a_body_that_does_not_fit_the_view_is_422_and_writes_nothing``.
* F2. Drop the first view check in ``invoke_action``.
  ``test_an_action_that_is_not_the_submit_is_refused_before_the_body``.
* F3. Emit the form event for a replay (drop the ``replayed`` test of
  ``_submitted``). ``test_a_replayed_logic_answer_emits_no_form_event``.
* F4. Read the view with no flag check in ``_bound_view``.
  ``test_with_the_flag_off_a_v2_call_writes_as_before_and_emits_no_form_event``.
* F5. Put ``data`` in the payload. ``test_a_good_record_submit_emits_one_form_event``.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, direct_proof
from acb_common import get_settings
from gateway.routes.studio import invoke
from gateway.studio import form_view, preview
from gateway.studio import logic as _logic
from gateway.studio.logic import apply as logic_apply
from ingestion import event_hooks
from pydantic import BaseModel

from tests.unit.test_studio_action_door import (  # noqa: F401
    ANA,
    DIRECT_KEY,
    MANIFEST,
    ORG,
    _batch,
    _client,
    _client_as,
    _object,
    _package,
    dw,
    world,
)

FORM_KEYS = {"package_id", "view", "action", "actor", "record_id"}
LOGIC_KEYS = {"package_id", "view", "action", "actor"}
CLIENT_KEY = "k-7f3a91c2"

#: The manifest of the door suite, with a logic action and four views: a record
#: form with a submit and a field list, a record form with no submit and no
#: field list, a logic form with inputs and lines, and a table.
FORM_MANIFEST: dict[str, Any] = {
    **MANIFEST,
    "actions": [*MANIFEST["actions"], {"id": "post", "uses": "logic:echo_form"}],
    "views": [
        {"id": "new_visit", "block": "form", "object": "visit", "fields": ["site"],
         "submit": "add"},
        {"id": "quick_visit", "block": "form", "object": "visit"},
        {"id": "post_form", "block": "form", "submit": "post",
         "inputs": [{"key": "site", "type": "text"}],
         "lines": {"key": "lines", "fields": [{"key": "qty", "type": "number"}], "max": 5}},
        {"id": "all_visits", "block": "table", "source": {"action": "find"}},
    ],
}


class _Input(BaseModel):
    site: str | None = None


@pytest.fixture
def pw(dw, monkeypatch):  # noqa: F811
    """The world of the direct writes, with the press flag open, the logic
    flag open, one fake logic module and a sink that records each event."""
    monkeypatch.setattr(get_settings(), "studio_press_orgs", "*")
    monkeypatch.setattr(get_settings(), "studio_logic_orgs", "*")
    dw.events, dw.logic_result = [], None

    module = _logic.LogicModule(
        name="echo_form", input_model=_Input, reads=frozenset(),
        writes=frozenset({("visit", "create")}), run=None,  # type: ignore[arg-type]
        reply_keys=frozenset({"replayed"}))
    monkeypatch.setitem(_logic.MODULES, "echo_form", module)

    async def _run_module(db: Any, **kw: Any) -> Any:
        dw.log.append("module")
        return dw.logic_result if dw.logic_result is not None else [
            _logic.ProposedWrite(object="visit", op="create", data={"site": "x"})]

    async def _apply(db: Any, *, proposed: Any, audit: Any, preview: bool, **kw: Any) -> Any:
        dw.log.append("logic_write")
        done = [logic_apply.AppliedWrite(str(uuid.uuid4()), "visit", w.op, str(uuid.uuid4()),
                                         ("site",)) for w in proposed]
        for _ in done:
            await audit({"outcome": "ran"})
        return done

    monkeypatch.setattr(logic_apply, "run_module", _run_module)
    monkeypatch.setattr(logic_apply, "apply_proposed_writes", _apply)

    async def _sink(source: str, event_type: str, payload: dict[str, Any]) -> None:
        dw.events.append((source, event_type, payload))

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    yield dw
    event_hooks.clear_event_sinks()


def _setup(w: Any) -> str:
    pid = _package(w, manifest=FORM_MANIFEST)
    _object(w, pid)
    return pid


def _headers(pid: str, action: str, view: str | None, *, signed: str | None = "same",
             now: float | None = None) -> dict[str, str]:
    """The headers of the BFF. *signed* is the view that the proof signs:
    ``same`` signs *view*, None signs a v1 proof."""
    where = f"/studio/apps/{pid}/actions/{action}"
    bound = view if signed == "same" else signed
    out = {direct_proof.HEADER: direct_proof.sign(DIRECT_KEY, ANA, "POST", where, view=bound,
                                                  now=now)}
    if view is not None:
        out[direct_proof.VIEW_HEADER] = view
    return out


def _press(w: Any, pid: str, action: str, body: Any, view: str | None, *,
           client: Any = None, params: dict[str, str] | None = None, **kw: Any) -> Any:
    c = client or _client(w)
    return c.post(f"/studio/apps/{pid}/actions/{action}", json=body, params=params or {},
                  headers=_headers(pid, action, view, **kw))


def _forms(w: Any) -> list[dict[str, Any]]:
    return [p for s, t, p in w.events if (s, t) == ("studio.form", "studio.form.submitted")]


def _records(w: Any) -> list[dict[str, Any]]:
    return [p for s, _, p in w.events if s == "studio"]


# ── A good submit ──────────────────────────────────────────────────────────


def test_a_good_record_submit_emits_one_form_event(pw):
    pid = _setup(pw)
    r = _press(pw, pid, "add", {"data": {"site": "Plant 9, Hosur"}}, "new_visit")
    assert r.status_code == 200, r.text
    (payload,) = _forms(pw)
    assert set(payload) == FORM_KEYS
    assert payload == {"package_id": pid, "view": "new_visit", "action": "add", "actor": ANA,
                       "record_id": r.json()["record"]["id"]}
    assert "Plant 9" not in repr(payload)
    # The double-fire rule: the record event goes out too, as before.
    assert len(_records(pw)) == 1


def test_a_form_with_no_submit_takes_the_create_of_its_object(pw):
    pid = _setup(pw)
    r = _press(pw, pid, "add", {"data": {"site": "a", "notes": "b"}}, "quick_visit")
    assert r.status_code == 200, r.text
    (payload,) = _forms(pw)
    assert payload["view"] == "quick_visit" and payload["action"] == "add"


def test_a_good_logic_submit_emits_one_form_event_with_no_client_key(pw):
    pid = _setup(pw)
    body = {"site": "Hosur", "lines": [{"qty": 2}], "key": CLIENT_KEY}
    r = _press(pw, pid, "post", body, "post_form")
    assert r.status_code == 200, r.text
    (payload,) = _forms(pw)
    assert set(payload) == LOGIC_KEYS
    assert payload == {"package_id": pid, "view": "post_form", "action": "post", "actor": ANA}
    assert CLIENT_KEY not in repr(payload) and "Hosur" not in repr(payload)
    assert len(_records(pw)) == 1


def test_the_form_event_goes_out_after_the_session_closes(pw, monkeypatch):
    at: list[list[str]] = []

    async def _emit(payload: dict[str, Any]) -> bool:
        at.append(list(pw.log))
        return True

    monkeypatch.setattr(invoke, "emit_form_event", _emit)
    pid = _setup(pw)
    _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit")
    assert len(at) == 1 and at[0][-1] == "close" and "write" in at[0]


def test_a_failing_sink_does_not_fail_the_submit(pw):
    async def _boom(*_a: Any) -> None:
        raise RuntimeError("sink down")

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_boom)
    pid = _setup(pw)
    assert _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit").status_code == 200


# ── The view check ─────────────────────────────────────────────────────────


@pytest.mark.parametrize("view,action,body", [
    ("no_such_view", "add", {"data": {"site": "a"}}),
    ("all_visits", "add", {"data": {"site": "a"}}),
    ("new_visit", "change", {"id": str(uuid.uuid4()), "data": {"site": "a"}}),
    ("quick_visit", "change", {"id": str(uuid.uuid4()), "data": {"site": "a"}}),
    ("quick_visit", "remove", {"id": str(uuid.uuid4())}),
    ("new_visit", "post", {"site": "a", "key": CLIENT_KEY}),
    ("post_form", "add", {"data": {"site": "a"}}),
    ("new_visit", "peek", {"id": str(uuid.uuid4())}),
])
def test_an_action_that_is_not_the_submit_is_refused_before_the_body(pw, view, action, body):
    pid = _setup(pw)
    r = _press(pw, pid, action, body, view)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "view_mismatch"
    assert pw.writes == [] and "module" not in pw.log
    assert pw.events == []
    # The first check refused it, so no second session opened.
    assert pw.log.count("open") == 1
    assert pw.audits[-1]["detail"]["reason"] == "view_mismatch"


@pytest.mark.parametrize("view,action,body", [
    ("new_visit", "add", {"data": {"site": "a", "notes": "not in fields"}}),
    ("new_visit", "add", {"data": "not an object"}),
    ("new_visit", "add", ["not", "an", "object"]),
    ("post_form", "post", {"site": "a", "key": CLIENT_KEY, "extra": 1}),
    ("post_form", "post", {"site": "a", "lines": [{"qty": 1, "price": 9}]}),
    ("post_form", "post", {"site": "a", "lines": {"qty": 1}}),
    ("post_form", "post", {"site": "a", "lines": [3]}),
])
def test_a_body_that_does_not_fit_the_view_is_422_and_writes_nothing(pw, view, action, body):
    pid = _setup(pw)
    r = _press(pw, pid, action, body, view)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "view_mismatch"
    assert pw.writes == [] and "module" not in pw.log and "logic_write" not in pw.log
    assert pw.events == []


def test_the_second_check_reads_the_manifest_of_its_own_session(pw):
    """A publish between the two checks that drops the view refuses the call."""
    pid = _setup(pw)
    first = True

    def _swap(*_a: Any) -> None:
        nonlocal first
        if first:
            first = False
            return
        pw.packages[pid]["manifest"] = {**FORM_MANIFEST, "views": []}

    real = form_view.press_refused
    calls: list[bool] = []

    def _spy(manifest: Any, view: str, action: str, body: Any = None, *,
             check_body: bool = True) -> bool:
        calls.append(check_body)
        _swap()
        return real(pw.packages[pid]["manifest"], view, action, body, check_body=check_body)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(invoke, "press_refused", _spy)
        r = _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit")
    assert calls == [False, True]
    assert r.status_code == 422 and r.json()["detail"]["code"] == "view_mismatch"
    assert pw.writes == [] and pw.events == []


# ── No form event ──────────────────────────────────────────────────────────


def test_a_refused_write_emits_no_event(pw):
    from acb_common.studio_fields import FieldError

    pid = _setup(pw)
    pw.write_raises = _batch(FieldError("site", "Field `site` is too long."))
    r = _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "field_invalid"
    assert pw.events == []


def test_a_fault_emits_no_event(pw):
    pid = _setup(pw)
    pw.audit_in_raises = RuntimeError("the audit failed")
    user = UserContext(email=ANA, role=UserRole.EMPLOYEE, access=build_access(["feature:studio"]),
                       organization_id=ORG)
    c = _client_as(pw, user, raise_server_exceptions=False)
    r = _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit", client=c)
    assert r.status_code == 500
    assert pw.events == []


@pytest.mark.parametrize("action,view,body", [
    ("add", "new_visit", {"data": {"site": "a"}}),
    ("post", "post_form", {"site": "a", "key": CLIENT_KEY}),
])
def test_a_preview_emits_nothing(pw, action, view, body):
    pid = _setup(pw)
    r = _press(pw, pid, action, body, view, params={"preview": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["preview"] is True
    assert pw.events == []


def test_a_viewer_emits_no_form_event():
    """A viewer with no write emits nothing: the outcome holds no write class.
    SHARE-1a: a role can write, so the class B outcome of a viewer emits, as the
    outcome of the owner does."""
    got: list[Any] = []

    async def _sink(*a: Any) -> None:
        got.append(a)

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    try:
        out = invoke._Outcome(action="add", form_view="new_visit", viewer=True,
                              record=SimpleNamespace(id="r1"), record_id="r1")  # type: ignore[arg-type]
        asyncio.run(invoke._emit_form_event(out, "p1", ANA))
        out.cls = "A"
        asyncio.run(invoke._emit_form_event(out, "p1", ANA))
        assert got == []
        out.cls = "B"
        asyncio.run(invoke._emit_form_event(out, "p1", ANA))
        out.viewer = False
        asyncio.run(invoke._emit_form_event(out, "p1", ANA))
    finally:
        event_hooks.clear_event_sinks()
    assert len(got) == 2 and got[0][:2] == ("studio.form", "studio.form.submitted")


def test_a_call_with_no_view_id_emits_no_form_event(pw):
    pid = _setup(pw)
    # A v1 proof and no view header: the record form of a dialog.
    r = _press(pw, pid, "add", {"data": {"site": "a", "notes": "b"}}, None, signed=None)
    assert r.status_code == 200, r.text
    assert _forms(pw) == [] and len(_records(pw)) == 1


def test_a_v1_proof_with_a_view_header_binds_no_view(pw):
    pid = _setup(pw)
    r = _press(pw, pid, "add", {"data": {"site": "a", "notes": "b"}}, "new_visit", signed=None)
    assert r.status_code == 200, r.text
    assert _forms(pw) == []


def test_a_v2_proof_of_another_view_is_no_direct_call(pw):
    pid = _setup(pw)
    r = _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit", signed="quick_visit")
    assert r.status_code == 403 and r.json()["detail"]["code"] == "approval_required"
    assert pw.writes == [] and pw.events == []


def test_a_replayed_logic_answer_emits_no_form_event(pw):
    pid = _setup(pw)
    pw.logic_result = _logic.ModuleResult([], {"replayed": True})
    r = _press(pw, pid, "post", {"site": "a", "key": CLIENT_KEY}, "post_form")
    assert r.status_code == 200, r.text
    assert r.json() == {"writes": [], "replayed": True}
    assert pw.events == []


def test_a_logic_resend_that_commits_again_is_a_second_submit(pw):
    pid = _setup(pw)
    body = {"site": "a", "key": CLIENT_KEY}
    assert _press(pw, pid, "post", body, "post_form").status_code == 200
    assert _press(pw, pid, "post", body, "post_form").status_code == 200
    assert len(_forms(pw)) == 2


# ── The flag ───────────────────────────────────────────────────────────────


def test_with_the_flag_off_a_v2_call_writes_as_before_and_emits_no_form_event(pw, monkeypatch):
    monkeypatch.setattr(get_settings(), "studio_press_orgs", "")
    pid = _setup(pw)
    r = _press(pw, pid, "add", {"data": {"site": "a"}}, "new_visit")
    assert r.status_code == 200, r.text
    assert len(pw.writes) == 1 and len(_records(pw)) == 1
    assert _forms(pw) == []
    # The view is ignored: a body that would not fit the view still writes.
    r = _press(pw, pid, "add", {"data": {"site": "a", "notes": "b"}}, "all_visits")
    assert r.status_code == 200, r.text
    assert len(pw.writes) == 2 and _forms(pw) == []


def test_the_flag_needs_studio_orgs_too(monkeypatch):
    from gateway.routes.studio import flags

    monkeypatch.setattr(get_settings(), "studio_press_orgs", "acme")
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert not flags.press_allowed("acme")
    monkeypatch.setattr(get_settings(), "studio_orgs", "acme")
    assert flags.press_allowed("acme") and flags.press_allowed("ACME")
    assert not flags.press_allowed("globex") and not flags.press_allowed(None)


# ── The one emit path ──────────────────────────────────────────────────────


def test_the_form_event_holds_its_own_source_and_waits_in_a_preview():
    got: list[tuple[str, str]] = []

    async def _sink(source: str, event_type: str, payload: dict[str, Any]) -> None:
        got.append((source, event_type))

    event_hooks.clear_event_sinks()
    event_hooks.register_event_sink(_sink)
    try:
        async def go() -> tuple[bool, bool]:
            with preview.preview_scope():
                held = await preview.emit_form_event({})
            return held, await preview.emit_form_event({})

        held, sent = asyncio.run(go())
    finally:
        event_hooks.clear_event_sinks()
    assert (held, sent) == (False, True)
    assert got == [("studio.form", "studio.form.submitted")]
    assert preview.STUDIO_EVENT_SOURCES == ("studio", "studio.form")
