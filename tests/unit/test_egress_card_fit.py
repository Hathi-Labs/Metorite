"""Task 2126, item 5: the egress card shows the whole call, or there is no card.

Spec ``project-docs/specs/email_app_master_plan.md`` §12.3.13.8.2, "Item 5".
Owner decision of 2026-11-30: "Refuse a step that does not fit on the card".

Before, ``egress.egress_call_view`` cut the other arguments of an egress call
at 600 characters with "…", and the member's yes ran the whole call. A long
web search query carried text that the member never saw. A long workflow
payload hid which workflow ran, because ``workflow`` sorts after
``payload_json``. Now the view is whole or None. A call that does not fit
asks no card, parks nothing, stores no yes and does not run. The model reads
``egress.EGRESS_CALL_TOO_LONG_TEXT``, which holds no argument text.

The REAL gated wrapper (``_tool_injection._gate_injected_tool``), the REAL
permission policy, the REAL mark reader and the REAL WhatsApp profile run
here. Only the web card (``ask_tools.request_confirmation``) is a recorder.
The late approve and the resume of a stored call live inside that card, so
a call that never reaches it can take neither.

R7 fences named here:

* ``cardfit-web``: a web card is whole, to the exact limit, or not asked.
* ``cardfit-whatsapp``: a WhatsApp park is whole, to the exact limit, or
  nothing parks. A yes for a call that does not fit runs nothing.
* ``cardfit-refusal``: the refusal names the tool and no argument text.
"""
from __future__ import annotations

import json
import string
from typing import Any

import orchestrator._tool_injection as ti
import pytest
from acb_common.db import bind_tenant, release_tenant
from acb_skills import ask_tools, egress
from acb_skills import whatsapp_acts as wacts
from acb_skills import whatsapp_ui as wui
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context

ORG = "11111111-1111-1111-1111-111111111111"
MEMBER = "member@example.com"
THREAD = "thread-cardfit"
#: A word that only the hidden part of an argument holds.
HIDDEN = "HIDDEN-PART-7Q"

#: Each call that reached an egress tool, in order.
REACHED: list[tuple[str, dict[str, Any]]] = []


async def web_search(query: str) -> str:
    """Search the web. An egress tool: it reaches outside Metorite."""
    REACHED.append(("web_search", {"query": query}))
    return "results"


async def run_workflow(payload_json: str, workflow: str) -> str:
    """Run a workflow. An egress tool: it reaches outside Metorite."""
    REACHED.append(("run_workflow", {"payload_json": payload_json, "workflow": workflow}))
    return "ran"


@pytest.fixture(autouse=True)
def _reached() -> Any:
    REACHED.clear()
    yield
    REACHED.clear()


def _overhead(tool: str, name: str, rest: dict[str, Any] | None = None) -> int:
    """The length of the view of *tool* with an empty *name* argument."""
    view = egress.egress_call_view(tool, {**(rest or {}), name: ""}, 10**6)
    assert view is not None
    return len(view)


def _query_of(tool: str, limit: int, extra: int = 0) -> str:
    """A query whose view is exactly *limit* characters, plus *extra*. The
    hidden word sits at the END, where a cut view would drop it."""
    size = limit - _overhead(tool, "query") + extra
    return "q" * (size - len(HIDDEN)) + HIDDEN


class _Web:
    """The web card as a recorder. It approves each card it shows."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.contexts: list[str] = []

        async def _confirm(title: str, detail: str = "", context: str = "", **_kw: Any) -> bool:
            self.contexts.append(context)
            return True

        monkeypatch.setattr(ti, "_untrusted_answer_card_refusal", lambda: None)
        monkeypatch.setattr(ask_tools, "request_confirmation", _confirm)


async def _call(fn: Any, **kwargs: Any) -> str:
    """Call the REAL gated *fn* in a marked chat of a member, on the web."""
    gated = ti._gate_injected_tool(fn)
    token = bind_tenant(ORG)
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id=THREAD, agent_name="orchestrator",
                                  run_id="r1", member=MEMBER)
            assert await egress.mark_untrusted_answer()
            return str(await gated(**kwargs))
    finally:
        release_tenant(token)


def _refused(tool: str) -> str:
    return egress.EGRESS_CALL_TOO_LONG_TEXT.format(tool=tool)


# ── cardfit-web ─────────────────────────────────────────────────────────────


async def test_a_long_query_is_refused_on_the_web_and_asks_no_card(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web = _Web(monkeypatch)
    query = _query_of("web_search", ti.WEB_CALL_VIEW_CHARS, extra=1)

    out = await _call(web_search, query=query)

    assert out == _refused("web_search")
    assert web.contexts == [], "a card was asked for a call it cannot show whole"
    assert REACHED == []


async def test_a_query_at_the_exact_web_limit_shows_whole_and_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web = _Web(monkeypatch)
    query = _query_of("web_search", ti.WEB_CALL_VIEW_CHARS)

    out = await _call(web_search, query=query)

    assert out == "results"
    (context,) = web.contexts
    assert len(context) == ti.WEB_CALL_VIEW_CHARS
    assert json.dumps(query) in context and HIDDEN in context
    assert "…" not in context
    reached = list(REACHED)
    assert reached == [("web_search", {"query": query})]


async def test_a_long_payload_never_hides_which_workflow_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """``workflow`` sorts after ``payload_json``. The old view cut the JSON
    at 600 characters, so the card did not name the workflow."""
    web = _Web(monkeypatch)
    payload = json.dumps({"note": "p" * 900})

    assert await _call(run_workflow, payload_json=payload, workflow="evil_wf") == "ran"
    (context,) = web.contexts
    assert "evil_wf" in context, "the card hid which workflow runs"
    assert json.dumps(payload) in context and "…" not in context

    web.contexts.clear()
    REACHED.clear()
    room = ti.WEB_CALL_VIEW_CHARS - _overhead("run_workflow", "payload_json",
                                               {"workflow": "evil_wf"})
    huge = json.dumps({"note": "p" * room})
    out = await _call(run_workflow, payload_json=huge, workflow="evil_wf")
    assert out == _refused("run_workflow")
    assert web.contexts == [] and REACHED == []


def test_the_view_is_whole_or_none_at_every_size() -> None:
    """No size gives a cut view: each view holds the whole JSON of the other
    arguments, and one character past the limit gives None."""
    assert not hasattr(egress, "CALL_OTHER_CHARS")
    for limit in (200, 1024, 4000):
        for size in range(0, limit + 50, 37):
            args = {"query": "x" * size, "to": "a@example.com"}
            view = egress.egress_call_view("web_search", args, limit)
            whole = egress.egress_call_view("web_search", args, 10**6)
            assert whole is not None
            if len(whole) <= limit:
                assert view == whole
                assert json.dumps({"query": args["query"]}) in view
            else:
                assert view is None


# ── cardfit-whatsapp ────────────────────────────────────────────────────────


def test_whatsapp_parks_a_call_at_the_exact_limit_and_nothing_past_it() -> None:
    fits = _query_of("web_search", wacts.EGRESS_VIEW_CHARS)
    past = _query_of("web_search", wacts.EGRESS_VIEW_CHARS, extra=1)

    with wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run:
        assert wacts.answer_egress("web_search", {"query": past}) == wacts.EGRESS_TOO_LONG
        assert run.parked is None, "a call that does not fit parked"
        assert wacts.answer_egress("web_search", {"query": fits}) == wacts.EGRESS_PARKED
    assert run.parked is not None
    assert len(run.parked.context) == wacts.EGRESS_VIEW_CHARS
    assert HIDDEN in run.parked.context and "…" not in run.parked.context
    # The member reads the summary as text parts of bot_run, never cut.
    summary = wacts.summary(run.parked)
    assert HIDDEN in summary and len(summary) <= 4096


async def test_a_long_call_on_whatsapp_parks_nothing_and_does_not_run() -> None:
    query = _query_of("web_search", wacts.EGRESS_VIEW_CHARS, extra=1)
    with wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run:
        out = await _call(web_search, query=query)
    assert out == _refused("web_search")
    assert run.parked is None and run.outbox == []
    assert REACHED == []


async def test_a_yes_for_a_call_that_does_not_fit_runs_nothing() -> None:
    """An act stored before task 2126 had a cut summary. Its Confirm must not
    run the call: the yes is spent, and the call answers the refusal."""
    query = _query_of("web_search", wacts.EGRESS_VIEW_CHARS, extra=1)
    card = wacts.egress_card_text("web_search", {"query": query})
    with (wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run,
          wacts.approving(card) as yes):
        out = await _call(web_search, query=query)
    assert out == _refused("web_search")
    assert yes.used, "the yes stayed open for a later call"
    assert run.parked is None and REACHED == []


async def test_with_writes_off_a_long_call_is_refused_as_before() -> None:
    query = _query_of("web_search", wacts.EGRESS_VIEW_CHARS, extra=1)
    with wui.whatsapp_run("orchestrator", org=ORG, writes=False) as run:
        out = await _call(web_search, query=query)
    assert out == ti.UNTRUSTED_ANSWER_REFUSED.format(tool="web_search")
    assert run.parked is None and REACHED == []


# ── cardfit-refusal ─────────────────────────────────────────────────────────


async def test_the_refusal_holds_no_argument_text(monkeypatch: pytest.MonkeyPatch) -> None:
    fields = {f for _, f, _, _ in string.Formatter().parse(egress.EGRESS_CALL_TOO_LONG_TEXT)
              if f is not None}
    assert fields == {"tool"}
    _Web(monkeypatch)
    out = await _call(web_search, query=_query_of("web_search", ti.WEB_CALL_VIEW_CHARS,
                                                  extra=500))
    assert HIDDEN not in out and "qqqq" not in out
    assert "shorter" in out and "did not run" in out
