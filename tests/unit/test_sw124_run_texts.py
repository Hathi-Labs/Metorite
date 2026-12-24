"""WS-MCP SW-124 — the run texts match the SQL (§5.13.3 item 5, RC-E).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13, failure mode 12 and
slice SW-124. Metorite task 4827, FMEA task 4823.

* ``get_agent_run``: the derived state of an answered run reads ``stale``
  after five quiet minutes (``filters.AGENT_RUN_STATE_SQL``: the stale arm
  comes before the answered arm). The text says so.
* ``my_work``: ``run_answered`` is ``filters.AGENT_RUN_ANSWER_WAITS_SQL``.
  Any activity that no agent wrote, after the newest agent activity, sets it: a member's answer, a chat
  line, a review wake or a line of the server. The text says so, and no
  longer says only "a member answered a question".

No network, no database.
"""

from __future__ import annotations

import pytest

pytest.importorskip("agent_edge")

from agent_edge import tools


def _text(name: str) -> str:
    return " ".join(tools.TOOLS[name].description.split())


def test_get_agent_run_says_an_answered_run_reads_stale_after_five_minutes() -> None:
    text = _text("get_agent_run")
    assert "With no activity for five minutes, an answered run reads stale" in text
    assert "the answer still waits for you" in text


def test_my_work_says_any_activity_that_no_agent_wrote_sets_run_answered() -> None:
    text = _text("my_work")
    assert "a member answered a question, and the answer is" not in text
    assert "run_answered (an activity that no agent wrote came after the newest agent activity" in text
    for kind in ("a member's answer", "a chat line", "a review wake", "a line of the server"):
        assert kind in text, kind


def test_the_sql_still_says_what_the_texts_say() -> None:
    """If the SQL changes, the texts must change with it."""
    filters = pytest.importorskip("gateway.routes.projects.filters")
    state = filters.AGENT_RUN_STATE_SQL
    assert state.index("THEN 'stale'") < state.index("THEN 'answered'")
    assert filters.AGENT_RUN_ANSWER_WAITS_SQL == (
        "(r.last_agent_activity_at IS NULL"
        " OR r.last_activity_at > r.last_agent_activity_at)")
