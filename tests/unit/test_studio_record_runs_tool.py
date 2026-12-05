"""The chat twin of the run lines of the Activity tab: the runs mode of ``studio_record_list``
(STU-D22c-2, task 2366).

It is a mode (``runs_of``), as ``history_of`` is (C4b), and not a tool of its own: a Studio turn
holds the cap of tools.

Hermetic. A fake gateway stands in for the package route and the action door. It checks each
path against the REAL router, and each runs body against the REAL key set of the door
(``invoke.RUNS_INPUT_KEYS``) and the REAL page cap (``record_runs.MAX_LIMIT``).

The fences (R7):

* the mode only reads: it posts to the declared ``object:NAME.runs`` action and to no other;
* the body holds ``id``, ``limit`` and, past the first page, ``after``, and no other key;
* the tool takes no org, member or action argument;
* the runs sit inside one frame, and a run keeps only the six keys of the door;
* a page keeps ``next`` of the door, as a run id.

Mutation runs (recorded in the PR):

1. Send the runs to the action whose ``uses`` is ``object:NAME.history`` ->
   ``test_a_runs_read_posts_to_the_declared_runs_action_and_nothing_else`` is red.
2. Drop ``next`` from the result -> ``test_next_comes_back_as_the_run_id_to_send_as_after_run`` is red.
3. Copy ``trigger_payload`` into a run -> ``test_a_run_keeps_only_the_keys_of_the_door`` is red.
"""
from __future__ import annotations

import inspect
import json
import uuid
from typing import Any

import httpx
import pytest
from acb_skills import studio_tools as st
from acb_skills.untrusted import MARKER_LINE_RE
from gateway.routes.studio import invoke
from gateway.routes.workflows import record_runs

from tests.unit.test_studio_builder_tools import MEMBER
from tests.unit.test_studio_record_tools import ACTIONS, PID, Gateway, _Client

RID = str(uuid.uuid4())
RUN_A = str(uuid.uuid4())
RUN_B = str(uuid.uuid4())
RUNS_ACTIONS = [*ACTIONS, {"id": "past", "uses": "object:visit.history"},
                {"id": "ran", "uses": "object:visit.runs"}]


class RunsGateway(Gateway):
    def __init__(self) -> None:
        super().__init__()
        self.actions = list(RUNS_ACTIONS)
        self.answer: dict[str, Any] = {"runs": [
            {"id": RUN_A, "workflow_name": "Notify the owner", "status": "succeeded",
             "trigger": "updated", "started_at": "2026-11-15T10:00:00+00:00",
             "finished_at": "2026-11-15T10:00:02+00:00"},
            {"id": RUN_B, "workflow_name": "Chase the visit", "status": "running",
             "trigger": "breach", "started_at": "2026-11-15T11:00:00+00:00", "finished_at": None},
        ], "next": None}

    def request(self, method: str, url: str, headers: dict[str, str], body: Any) -> httpx.Response:
        path = "/" + url.split("//", 1)[1].split("/", 1)[1]
        parts = path.strip("/").split("/")
        if method == "POST" and parts[:2] == ["studio", "apps"] and len(parts) == 5 and parts[4] == "ran":
            self.calls.append((method, path, body, dict(headers)))
            self.route(method, path)
            assert set(body) <= invoke.RUNS_INPUT_KEYS, body
            assert type(body["limit"]) is int and 1 <= body["limit"] <= record_runs.MAX_LIMIT
            assert "id" in body
            self.last_action = parts[4]
            return self._r(200, self.answer)
        return super().request(method, url, headers, body)


@pytest.fixture
def gw(monkeypatch):
    gateway = RunsGateway()
    monkeypatch.setattr(st, "_current_user_email", lambda: MEMBER)
    monkeypatch.setattr(st.httpx, "AsyncClient", lambda **kw: _Client(gateway))
    return gateway


def _runs(out: dict[str, Any]) -> list[dict[str, Any]]:
    text = out["runs"]
    body = [ln for ln in text.splitlines() if not MARKER_LINE_RE.match(ln) and ln.strip().startswith("[")]
    assert body, text
    return json.loads(body[0])


def test_the_mode_is_in_the_read_tool_and_adds_no_tool() -> None:
    hints = st.studio_record_list.__tool_risk__
    assert hints["read_only"] is True and hints["open_world"] is False
    params = set(inspect.signature(st.studio_record_list).parameters)
    assert {"runs_of", "after_run"} <= params
    assert not params & {"organization_id", "org_id", "member", "member_email", "email", "action",
                         "action_id", "actor", "visibility", "data", "request_id"}
    assert not hasattr(st, "studio_record_runs")
    assert len(st.STUDIO_RECORD_TOOLS) == 6


def test_the_helper_names_the_door_route_and_no_write() -> None:
    src = inspect.getsource(st._record_runs)
    assert "/studio/apps/{pid}/actions/" in src
    for verb in ("create", "update", "delete"):
        assert f".{verb}" not in src
    assert '"PATCH"' not in src and '"PUT"' not in src and '"DELETE"' not in src


def test_studio_describe_tells_a_builder_to_declare_runs() -> None:
    assert "runs" in st._OWN_DECLARED_OPS
    oa = st._describe_object_actions()
    assert "runs" in oa["declare_yourself"] and "object:<name>.runs" in oa["rule"]


def test_the_run_words_match_the_door() -> None:
    """The trigger words equal ``record_runs.TRIGGERS``, so a new trigger of the door fails here."""
    assert set(record_runs.TRIGGERS) == st._RUN_TRIGGERS


async def test_a_runs_read_posts_to_the_declared_runs_action_and_nothing_else(gw) -> None:
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    assert out["ok"] is True and out["order"] == "oldest first" and out["count"] == 2
    posts = gw.sent("POST")
    assert [c[1] for c in posts] == [f"/studio/apps/{PID}/actions/ran"]
    assert posts[0][2] == {"id": RID, "limit": st.MAX_RUN_ROWS}
    assert posts[0][3]["X-User-Email"] == MEMBER
    assert "history" not in out and "records" not in out


async def test_the_body_holds_after_only_past_the_first_page(gw) -> None:
    await st.studio_record_list(PID, "visit", runs_of=RID, after_run=RUN_A, limit=5)
    assert gw.sent("POST")[0][2] == {"id": RID, "limit": 5, "after": RUN_A}


def test_history_of_wins_when_both_are_sent() -> None:
    """One call reads one stream. ``history_of`` is the older mode, so the tool tests it first."""
    src = inspect.getsource(st.studio_record_list)
    assert src.index("return await _record_history(") < src.index("return await _record_runs(")


async def test_a_package_with_no_runs_action_gives_a_sentence_and_sends_no_post(gw) -> None:
    gw.actions = list(ACTIONS)
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    assert out["ok"] is False and "object:visit.runs" in out["errors"][0]["message"]
    assert not gw.sent("POST")


async def test_the_runs_sit_inside_one_frame(gw) -> None:
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    assert any(MARKER_LINE_RE.match(ln) for ln in out["runs"].splitlines())
    assert "Notify the owner" in out["runs"]
    assert "note" in out


async def test_a_run_keeps_only_the_keys_of_the_door(gw) -> None:
    gw.answer["runs"][0].update({"trigger_payload": {"secret": "x"}, "variables": {"v": 1},
                                 "started_by": "boss@acme.test", "status": "bogus",
                                 "trigger": "toString"})
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    first, second = _runs(out)
    assert set(first) == {"id", "workflow", "status", "trigger", "started_at", "finished_at"}
    assert first["status"] is None and first["trigger"] is None
    assert "secret" not in out["runs"] and "boss@acme.test" not in out["runs"]
    assert second == {"id": RUN_B, "workflow": "Chase the visit", "status": "running",
                      "trigger": "breach", "started_at": "2026-11-15T11:00:00+00:00",
                      "finished_at": None}


async def test_a_row_with_no_uuid_id_is_dropped(gw) -> None:
    gw.answer["runs"].append({"id": "not-a-run", "workflow_name": "x", "status": "running"})
    assert len(_runs(await st.studio_record_list(PID, "visit", runs_of=RID))) == 2


async def test_next_comes_back_as_the_run_id_to_send_as_after_run(gw) -> None:
    gw.answer["next"] = RUN_B
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    assert out["next"] == RUN_B
    gw.answer["next"] = None
    assert (await st.studio_record_list(PID, "visit", runs_of=RID))["next"] is None


@pytest.mark.parametrize("bad", ["x", "../etc", "12"])
async def test_a_bad_id_or_cursor_sends_nothing(gw, bad) -> None:
    assert (await st.studio_record_list(PID, "visit", runs_of=bad))["ok"] is False
    assert (await st.studio_record_list(PID, "visit", runs_of=RID, after_run=bad))["ok"] is False
    assert (await st.studio_record_list(PID, "Not A Name", runs_of=RID))["ok"] is False
    assert not gw.calls


async def test_a_404_of_the_door_gives_a_sentence(gw) -> None:
    orig = gw.request

    def gone(method, url, headers, body):
        if method == "POST":
            return httpx.Response(404, json={"detail": {"code": "not_found"}}, request=httpx.Request("POST", "http://x"))
        return orig(method, url, headers, body)

    gw.request = gone  # type: ignore[method-assign]
    out = await st.studio_record_list(PID, "visit", runs_of=RID)
    assert out["ok"] is False
