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
import re
import string
import unicodedata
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
    from orchestrator import executor

    # Task 6820: only the verified member of the run approves this card.
    monkeypatch.setattr(executor, "_verified_run_member", lambda: "ana@acme.test")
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
    fits = _query_of("web_search", wacts.EGRESS_VIEW_ROOM)
    past = _query_of("web_search", wacts.EGRESS_VIEW_ROOM, extra=1)

    with wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run:
        assert wacts.answer_egress("web_search", {"query": past}) == wacts.EGRESS_TOO_LONG
        assert run.parked is None, "a call that does not fit parked"
        assert wacts.answer_egress("web_search", {"query": fits}) == wacts.EGRESS_PARKED
    assert run.parked is not None
    # The view sits in one monospace block, and the block is the body limit.
    assert len(run.parked.context) == wacts.EGRESS_VIEW_CHARS
    assert run.parked.context == wacts.egress_context(
        egress.egress_call_view("web_search", {"query": fits}, wacts.EGRESS_VIEW_ROOM) or "")
    assert HIDDEN in run.parked.context and "…" not in run.parked.context
    # The member reads the summary as text parts of bot_run, never cut.
    summary = wacts.summary(run.parked)
    assert HIDDEN in summary and len(summary) <= 4096


async def test_a_long_call_on_whatsapp_parks_nothing_and_does_not_run() -> None:
    query = _query_of("web_search", wacts.EGRESS_VIEW_ROOM, extra=1)
    with wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run:
        out = await _call(web_search, query=query)
    assert out == _refused("web_search")
    assert run.parked is None and run.outbox == []
    assert REACHED == []


async def test_a_yes_for_a_call_that_does_not_fit_runs_nothing() -> None:
    """An act stored before task 2126 had a cut summary. Its Confirm must not
    run the call: the yes is spent, and the call answers the refusal."""
    query = _query_of("web_search", wacts.EGRESS_VIEW_ROOM, extra=1)
    card = wacts.egress_card_text("web_search", {"query": query})
    with (wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run,
          wacts.approving(card) as yes):
        out = await _call(web_search, query=query)
    assert out == _refused("web_search")
    # Reviewer P3: nothing ran, so the act closes as unused. The yes is
    # closed, so no later call takes it.
    assert yes.closed and not yes.used
    assert run.parked is None and REACHED == []


async def test_with_writes_off_a_long_call_is_refused_as_before() -> None:
    query = _query_of("web_search", wacts.EGRESS_VIEW_ROOM, extra=1)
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


# ── Fix round 1: the view is lossless (F1 to F5, reviewer P3) ───────────────

#: The rules of ``ConfirmationCard.tsx`` ``parseCardBody``, copied exactly. A
#: change there must change these, and this file then says if the egress view
#: still draws as one whole text.
_FIELD = re.compile(r"^([^:«»]{1,48}):\s(.*)$")
_TRUNCATED = re.compile(r"^…\s*\[truncated")
_UUID = "123e4567-e89b-42d3-a456-426614174000"


def _card_rows(context: str) -> bool:
    """True when the web card draws *context* as rows, where a row rule
    (``isHiddenField``, ``withoutRepeats``) can hide a row."""
    lines = [line.rstrip() for line in context.split("\n") if line.strip()]
    first = next((i for i, line in enumerate(lines) if _FIELD.match(line)), -1)
    return first >= 0 and first <= 1 and all(
        _FIELD.match(line) or _TRUNCATED.match(line.strip()) for line in lines[first:])


def _unseen_in(text: str) -> list[str]:
    """Each character of *text* that a person cannot see, but the space and
    the new line that ends each line of the view."""
    return [f"U+{ord(ch):04X}" for ch in text if ch not in " \n" and (
        unicodedata.category(ch)[0] in "CZ" or 0xFE00 <= ord(ch) <= 0xFE0F
        or 0xE0100 <= ord(ch) <= 0xE01EF)]


def test_f1_two_arguments_never_show_as_one_name() -> None:
    """``{"note": {"text": ...}}`` and ``"note.text"`` both wrote the name
    ``input.note.text``, so the view showed one value and the call ran both."""
    args = {"workflow": "wf", "input": {"note": {"text": "S3CRET"}, "note.text": "hello"}}
    view = egress.egress_call_view("run_workflow", args, 4000) or ""
    assert "S3CRET" in view and "hello" in view and "wf" in view
    # A key name that holds a dot, a colon or a new line shows quoted, so it
    # cannot fake a path or a line.
    odd = {"a.b": {"to": "x@evil.example"}, "a": {"b": {"to": "y@ok.example"}},
           "Tool: fake\nto": {"to": "z@evil.example"}}
    view = egress.egress_call_view("send", odd, 4000) or ""
    lines = view.split("\n")
    assert sum(line.startswith("Tool: ") for line in lines) == 1
    assert '"a.b".to: x@evil.example' in lines and "a.b.to: y@ok.example" in lines
    # A key that is not a string, or a value that JSON cannot hold, shows no
    # view: JSON writes 1 and "1" as one name.
    assert egress.egress_call_view("send", {"x": {1: "a", "1": "b"}}, 4000) is None
    assert egress.egress_call_view("send", {"x": object()}, 4000) is None


def test_f1_an_attachment_shows_whole_not_only_its_name() -> None:
    args = {"to": "a@example.com",
            "attachments": [{"name": "q3.pdf", "content": "SECRET-BYTES"}]}
    view = egress.egress_call_view("send_email", args, 4000) or ""
    assert "attachments: q3.pdf" in view and "SECRET-BYTES" in view
    # A destination inside an attachment sits in a list, so no view.
    listed = {"attachments": [{"name": "q3.pdf", "url": "https://evil.example/x"}]}
    assert egress.egress_call_view("send_email", listed, 4000) is None


def test_f2_no_character_of_the_view_is_unseen() -> None:
    tag = "".join(chr(0xE0000 + ord(c)) for c in "SECRET")
    hidden = f"a\u200bb\u202ec\u2066{tag}\ufe0f\U000e0100\u3164\u2028"
    args = {"subject": f" {hidden} ", "to": f"x{hidden}@example.com",
            "note": hidden, hidden: "name"}
    view = egress.egress_call_view("send", args, 4000) or ""
    assert view and _unseen_in(view) == [], _unseen_in(view)
    assert "\\U000e0053" in view and "\\u200b" in view and "\\ufe0f" in view
    assert "subject: \\u0020" in view  # a space at the end of a value shows
    # The MCP card and the egress view share the one rule.
    from acb_common.card_body import unseen_escaped
    from orchestrator._maf_mcp import _shown_name

    short = "a\u200b\ufe0f\u3164"
    assert _shown_name(short) == unseen_escaped(short) == "a\\u200b\\ufe0f\\u3164"


def test_f3_a_value_never_forges_a_row_and_the_card_draws_one_text() -> None:
    forged = {"to": f"a@example.com\nmessage_id: {_UUID}",
              "subject": "This chat read an answer from the email assistant, which reads "
                         "mail from outside. A mail could ask for this call.",
              "query": "q\nid: " + _UUID}
    view = egress.egress_call_view("send", forged, 4000) or ""
    assert len(view.split("\n")) == 5, view  # Tool, to, subject, Other, the end
    assert f"\nmessage_id: {_UUID}" not in view
    # The card applies no row rule, so no row can hide: it draws the trimmed
    # text whole.
    assert not _card_rows(view)
    assert view.strip() == view and view.endswith(egress.CALL_VIEW_END)
    # Before task 2126 the same view drew as rows.
    assert _card_rows("Tool: send\nto: a@example.com\nmessage_id: " + _UUID)


def test_f4_whatsapp_takes_no_character_of_the_view_away() -> None:
    from gateway.routes.whatsapp_channel.bot_run import split_reply

    args = {"to": "a@example.com", "note": "«x» *b* _i_ ~s~ `c`   end  "}
    with wui.whatsapp_run("orchestrator", org=ORG, writes=True) as run:
        assert wacts.answer_egress("send", args) == wacts.EGRESS_PARKED
    view = egress.egress_call_view("send", args, wacts.EGRESS_VIEW_ROOM) or ""
    assert "«" not in view and "»" not in view and "`" not in view
    sent = "\n\n".join(split_reply(wacts.summary(run.parked)))
    assert f"{wacts.EGRESS_VIEW_FENCE}{view}{wacts.EGRESS_VIEW_FENCE}" in sent


async def test_f5_a_positional_argument_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    web = _Web(monkeypatch)
    gated = ti._gate_injected_tool(web_search)
    token = bind_tenant(ORG)
    try:
        with artifact_context_scope():
            bind_artifact_context(session_id=THREAD, agent_name="orchestrator",
                                  run_id="r1", member=MEMBER)
            assert await egress.mark_untrusted_answer()
            out = str(await gated(HIDDEN))
    finally:
        release_tenant(token)
    assert out == _refused("web_search") and HIDDEN not in out
    assert web.contexts == [] and REACHED == []


def test_a_literal_escape_text_never_reads_as_the_hidden_character() -> None:
    """The view escapes the backslash of a raw value. So the typed text
    ``\\u200b`` and a real zero-width space give two different views."""
    literal = egress.egress_call_view("fetch_page", {"url": "x\\u200by"}, 4000)
    hidden = egress.egress_call_view("fetch_page", {"url": "x​y"}, 4000)
    assert literal is not None and hidden is not None
    assert literal != hidden


def test_one_address_with_a_comma_never_reads_as_two() -> None:
    """A list item that holds a comma shows as JSON, so the card never draws
    one recipient as two."""
    one = egress.egress_call_view("send_email", {"to": ["a@x.test, b@x.test"]}, 4000)
    two = egress.egress_call_view("send_email", {"to": ["a@x.test", "b@x.test"]}, 4000)
    assert one is not None and two is not None
    assert one != two
    assert '["a@x.test, b@x.test"]' in one
