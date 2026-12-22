"""CH-TEAM-3b — the computed post and the working-day gate (task 6435). Hermetic.

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-3,
the CH-TEAM-3b block, and the owner answer 5bdbbf8a (2026-12-22,
``report_group``). Code: ``engine/graph.py`` (``CHANNEL_POST_DIGESTS`` and
the validator), ``routes/workflows/channel_post.py`` (``pinned_post``,
``park_post``, ``run_post``, ``_claim_text``), ``routes/workflows/park.py``
(``POST_TEXT`` and ``POST_DAY``), ``routes/workflows/service._park_channel_post`` and
``team_channels/digest.py`` (``standup_post`` and ``standup_text``).

This file needs no database. The R8 half, with real rows, the real park, the
real answer and a fake mail provider, is
``tests/unit/test_workflow_channel_post_digest_r8.py``.

Done-when → test:

| # | Here | R8 file |
|---|---|---|
| 1. A team of 3 gets one post with 3 lines | ``test_dw1_three_people_give_three_lines`` | ``test_dw1_a_team_of_three_gets_one_post_with_three_lines`` |
| 2. No post on a day off | ``test_dw2_a_day_off_skips_before_any_read`` | ``test_dw2_no_post_on_a_day_off`` |
| 3. The park shows the exact text, and the yes sends it | ``test_dw3_the_card_binds_the_exact_text``, ``test_dw3_the_yes_sends_the_approved_text_and_computes_nothing`` | ``test_dw3_the_card_shows_the_text_and_the_yes_sends_it`` |
| withheld | ``test_a_withheld_body_is_a_skip`` | ``test_a_withheld_body_posts_nothing`` |
| line off | — | ``test_a_member_with_the_line_off_is_not_in_the_post`` |
| no line | ``test_a_body_with_no_line_is_a_skip`` | ``test_a_post_with_no_line_posts_nothing`` |
| a scope that reads nothing fails | ``test_act_and_report_fails_on_a_scope_that_reads_nothing`` | ``test_a_scope_that_reads_nothing_fails_the_run_with_no_park`` |
| Act and report | ``test_act_and_report_computes_sends_and_reports_the_exact_text`` | ``test_act_and_report_posts_at_once_and_reports_the_exact_text`` |
| a lost report at Act and report holds the text (CH-TEAM-3d) | ``test_act_and_report_gives_the_claim_the_text_that_goes``, ``test_the_swept_report_of_a_computed_post_holds_the_stored_text`` | ``test_act_and_report_a_lost_report_comes_from_the_sweep_with_the_text`` |
| text and digest | ``test_text_and_digest_together_are_refused`` | — |
| unknown digest | ``test_an_unknown_digest_is_refused`` | — |
| outside the group | ``test_the_people_are_the_bound_group`` | ``test_dw1_a_team_of_three_gets_one_post_with_three_lines`` (Carl) |
| a scope with no project fails (review P1) | ``test_a_scope_with_no_project_fails_and_reads_no_task`` | ``test_a_scope_with_no_project_fails_the_run_with_no_park`` |
| a yes on another day sends nothing (review P2) | ``test_a_yes_on_another_day_sends_nothing``, ``test_the_day_of_the_yes_is_the_local_date_of_the_org`` | ``test_a_yes_on_a_later_day_sends_nothing`` |
| the 2d offer of a computed post (review F2) | — | ``test_the_offer_counts_five_standups_with_new_texts_and_an_edit_resets_it`` |

**Mutations.** Each was run, and each turned the named test red. Then it was
reverted exactly.

| # | Mutant | Red |
|---|---|---|
| D1 | ``standup_post`` drops the ``works_on`` check | ``test_dw2_a_day_off_skips_before_any_read``, ``test_the_day_is_the_local_date_of_the_org``, R8 ``test_dw2_no_post_on_a_day_off`` |
| D2 | ``local_day`` uses the UTC date | ``test_the_day_is_the_local_date_of_the_org``, R8 ``test_dw2_no_post_on_a_day_off[local_weekend]`` |
| D3 | ``_claim_for`` computes the text again at Ask each run | ``test_dw3_the_yes_sends_the_approved_text_and_computes_nothing``, R8 ``test_dw3_the_card_shows_the_text_and_the_yes_sends_it`` |
| D4 | ``standup_post`` drops the ``withheld`` check | ``test_a_withheld_body_is_a_skip``, R8 ``test_a_withheld_body_posts_nothing`` |
| D5 | ``bound_group_people`` returns the reader | ``test_the_people_are_the_bound_group``, R8 ``test_dw1_*``, ``test_act_and_report_*``, ``test_a_member_with_the_line_off_*``, ``test_org_b_*`` |
| D6 | ``_park_channel_post`` fails the run on a skip | ``test_a_skip_at_the_park_ends_the_run_with_no_park``, R8 ``test_dw2_*``, ``test_a_withheld_body_posts_nothing``, ``test_a_post_with_no_line_posts_nothing`` |
| D7 | ``standup_post`` drops the ``not scope.projects`` check | ``test_a_scope_with_no_project_fails_and_reads_no_task``, R8 ``test_a_scope_with_no_project_fails_the_run_with_no_park[no_feature]`` and ``[unreadable_project]`` |
| D8 | ``_claim_text`` drops the check of ``approved_post_day`` | ``test_a_yes_on_another_day_sends_nothing`` (3 cases), R8 ``test_a_yes_on_a_later_day_sends_nothing`` |
| D9 | ``_claim_for`` sends a new computation at the yes | R8 ``test_dw3_the_card_shows_the_text_and_the_yes_sends_it`` |
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.workflows", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes.workflows import channel_post, park, service, unattended
from gateway.routes.workflows.engine.graph import (
    CHANNEL_POST_DIGESTS,
    GraphValidationError,
    compile_graph,
)
from gateway.routes.workflows.engine.handlers import NodeExecutionError
from gateway.team_channels import digest, post_levels, posts
from gateway.team_channels.read_scope import ChannelReadScope

from tests.unit import _r8_lists as r8_lists

ORG = "0d4b8f5e-0000-4000-8000-0000000000d1"
CHANNEL = "6b2f1c3a-0000-4000-8000-0000000000d2"
WID = "8d4f3e5c-0000-4000-8000-0000000000d4"
OWNER = "asha@digest.test"
#: Tuesday, a working day of the default week.
TUESDAY = datetime(2026, 12, 22, 9, 0, tzinfo=UTC)
#: Saturday.
SATURDAY = datetime(2026, 12, 26, 9, 0, tzinfo=UTC)


def _node(nid: str, ntype: str, config: dict | None = None) -> dict:
    return {"id": nid, "type": ntype, "position": {"x": 0, "y": 0},
            "data": {"label": nid, "config": config or {}}}


def _serialized(config: dict | None = None) -> dict:
    nodes = [_node("start", "trigger", {"kind": "schedule"}), _node("gate", "approval"),
             _node("post", "channel_post",
                   config if config is not None else {"channel_id": CHANNEL,
                                                      "digest": "standup"}),
             _node("done", "output", {"value": "end"})]
    edges = [{"id": f"{a}->{b}", "source": a, "target": b}
             for a, b in (("start", "gate"), ("gate", "post"), ("post", "done"))]
    return compile_graph({"nodes": nodes, "edges": edges})


def _flags(monkeypatch: pytest.MonkeyPatch, org: str = ORG) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "team_channels_orgs", org, raising=False)
    monkeypatch.setattr(settings, "decisions_orgs", org, raising=False)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=org))


def _line(name: str, done: list[str], focus: list[str], blocked: list[str]) -> dict:
    def section(titles: list[str]) -> dict:
        return {"count": len(titles), "items": [{"title": t} for t in titles][:5]}

    return {"person": f"{name.lower()}@digest.test", "name": name, "done": section(done),
            "focus": section(focus), "blocked": section(blocked)}


def _body(lines: list[dict], **kw: Any) -> dict:
    return {"day": "2026-12-22", "since": "2026-12-21", "lines": lines, "partial": False,
            "withheld": False, **kw}


def _config_digest() -> str:
    post = channel_post.pinned_post(_serialized(), "post")
    assert post is not None
    return channel_post.post_digest(post.channel_id, post.text, post.refs, OWNER)


def test_the_r8_half_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_workflow_channel_post_digest_r8.py" in r8_lists.must_run()


# ── The config: one literal kind, and no text ──────────────────────────────

def test_the_kinds_and_the_labels_are_one_set() -> None:
    assert set(channel_post.DIGEST_LABELS) == set(CHANNEL_POST_DIGESTS) == {digest.STANDUP}


def test_a_digest_config_publishes_and_pins_its_label() -> None:
    post = channel_post.pinned_post(_serialized(), "post")
    assert post is not None
    assert (post.digest, post.text) == ("standup", channel_post.DIGEST_LABELS["standup"])
    assert post.channel_id == CHANNEL and post.refs == ()


def test_text_and_digest_together_are_refused() -> None:
    config = {"channel_id": CHANNEL, "digest": "standup", "text": "Hello"}
    with pytest.raises(GraphValidationError) as err:
        _serialized(config)
    assert "not both" in str(err.value.issues)
    # The run reads the same rule (a graph that a fake publish let through).
    bad = _serialized()
    for block in bad["blocks"]:
        if block["id"] == "post":
            block["config"]["text"] = "Hello"
    assert channel_post.pinned_post(bad, "post") is None


@pytest.mark.parametrize("kind", ["weekly", "", "Standup", ["standup"], {"k": 1}, None])
def test_an_unknown_digest_is_refused(kind: Any) -> None:
    with pytest.raises(GraphValidationError) as err:
        _serialized({"channel_id": CHANNEL, "digest": kind})
    assert "digest must be one of" in str(err.value.issues)
    bad = _serialized()
    for block in bad["blocks"]:
        if block["id"] == "post":
            block["config"]["digest"] = kind
    assert channel_post.pinned_post(bad, "post") is None


def test_a_templated_digest_is_refused() -> None:
    with pytest.raises(GraphValidationError):
        _serialized({"channel_id": CHANNEL, "digest": "{{start.kind}}"})


def test_the_config_digest_binds_the_config_and_not_a_text() -> None:
    """The stored level and Mira's offer bind the config of a computed post,
    so two runs with two texts keep one digest."""
    one = _config_digest()
    assert one == _config_digest()
    literal = channel_post.post_digest(CHANNEL, "Standup for 2026-12-22", [], OWNER)
    assert one != literal


# ── The text of the post ───────────────────────────────────────────────────

def test_dw1_three_people_give_three_lines() -> None:
    body = _body([_line("Asha", ["Ship the brochure"], ["Plan the week"], []),
                  _line("Ben", [], ["Call the bank"], ["Wait for legal"]),
                  _line("Dora", [], [], [])])
    out = digest.standup_text(body)
    assert out is not None
    lines = out.split("\n")
    assert lines[0] == "Standup for 2026-12-22"
    assert lines[1:] == [
        "Asha — done: 1 (Ship the brochure), focus: 1 (Plan the week), blocked: none",
        "Ben — done: none, focus: 1 (Call the bank), blocked: 1 (Wait for legal)",
        "Dora — done: none, focus: none, blocked: none",
    ]


def test_a_line_caps_its_titles_and_holds_no_label() -> None:
    many = [f"Task number {i} with a very long title that goes on and on" for i in range(5)]
    line = _line("Ben", many, [], [])
    line["done"]["count"] = 9
    line.update({"pill": "behind", "needs_help": True, "score": 3})
    text = digest.standup_line(line)
    assert text.startswith("Ben — done: 9 (")
    assert text.count(";") == digest.TITLES_SHOWN  # three titles, then "; …"
    assert "…" in text
    for word in ("behind", "needs_help", "score", "pill"):
        assert word not in text


def test_an_address_shows_only_its_name_part_and_a_title_keeps_one_line() -> None:
    line = _line("x", ["Fix\nthe\tlogin"], [], [])
    line["name"] = "carl.k@digest.test"
    text = digest.standup_line(line)
    assert text.startswith("carl.k — done: 1 (Fix the login)")
    assert "@" not in text and "\n" not in text


def test_no_line_gives_no_text_and_a_long_body_stays_in_the_limit() -> None:
    assert digest.standup_text(_body([])) is None
    lines = [_line(f"Person{i}", ["A task with a title of some length"] * 3, [], [])
             for i in range(50)]
    out = digest.standup_text(_body(lines, partial=True))
    assert out is not None and len(out) <= digest.TEXT_MAX
    assert out.endswith("Some tasks are not shown.")
    assert "more people are not shown." in out


# ── The computation: the day, the gate and the people ──────────────────────

class _Reads:
    """Fakes of each read of ``standup_post``. Each call is recorded."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, policy: dict | None = None,
                 body: dict | None = None, scope_reason: str | None = None,
                 projects: frozenset[str] | None = None) -> None:
        from gateway import work_schedule
        from gateway.routes.admin import groups
        from gateway.team_channels import read_scope

        self.calls: list[str] = []
        self.people: list[Any] = []
        self.slug: Any = None
        policy = work_schedule.normalise_policy(policy)
        scope = ChannelReadScope(channel_id=CHANNEL, reader=OWNER, participants_version=1,
                                 reason=scope_reason, group_subject="group:sales",
                                 projects=frozenset({str(uuid.uuid4())})
                                 if projects is None else projects)

        async def _policy(_db: Any) -> dict:
            self.calls.append("policy")
            return policy

        async def _scope(_db: Any, cid: Any, reader: str) -> ChannelReadScope:
            self.calls.append("scope")
            assert (cid, reader) == (CHANNEL, OWNER)
            return scope

        async def _members(_db: Any, org: Any, *, slug: str | None = None) -> list:
            self.calls.append("members")
            self.slug = slug
            return [("sales", "asha@digest.test", "member"), ("sales", "ben@digest.test", "member"),
                    ("sales", "dora@digest.test", "member")]

        async def _body_of(_db: Any, _scope: Any, people: Any, day: date) -> dict:
            self.calls.append("body")
            self.people = list(people)
            self.day = day
            return body if body is not None else _body(
                [_line("Asha", ["One"], [], []), _line("Ben", [], ["Two"], []),
                 _line("Dora", [], [], ["Three"])])

        monkeypatch.setattr(work_schedule, "load_policy", _policy)
        monkeypatch.setattr(read_scope, "channel_read_scope", _scope)
        monkeypatch.setattr(groups, "active_memberships", _members)
        monkeypatch.setattr(digest, "team_digest_body", _body_of)

    async def run(self, now: datetime) -> digest.DigestPost:
        class _Db:
            async def execute(self, *_a: Any, **_k: Any) -> Any:
                return SimpleNamespace(scalar=lambda: ORG)

        return await digest.standup_post(_Db(), CHANNEL, OWNER, now=now)


def test_dw1_a_working_day_gives_the_text(monkeypatch) -> None:
    reads = _Reads(monkeypatch)
    out = asyncio.run(reads.run(TUESDAY))
    assert out.skip is None and out.day == date(2026, 12, 22)
    assert out.text is not None and len(out.text.split("\n")) == 4
    assert reads.day == date(2026, 12, 22)


def test_the_people_are_the_bound_group(monkeypatch) -> None:
    """Owner answer 5bdbbf8a: the lines are the active members of the bound
    ``group:<slug>``, read through ``active_memberships``. The reader is not
    added, and nobody outside the group is."""
    reads = _Reads(monkeypatch)
    asyncio.run(reads.run(TUESDAY))
    assert reads.slug == "sales"
    assert reads.people == ["asha@digest.test", "ben@digest.test", "dora@digest.test"]


@pytest.mark.parametrize("now,policy", [
    (SATURDAY, None),
    (TUESDAY, {"holidays": ["2026-12-22"]}),
    (TUESDAY, {"working_days": [3, 4, 5]}),
])
def test_dw2_a_day_off_skips_before_any_read(monkeypatch, now: datetime,
                                             policy: dict | None) -> None:
    reads = _Reads(monkeypatch, policy=policy)
    out = asyncio.run(reads.run(now))
    assert (out.text, out.skip) == (None, digest.NOT_A_WORKING_DAY)
    assert reads.calls == ["policy"]


def test_the_day_is_the_local_date_of_the_org(monkeypatch) -> None:
    """Friday 19:00 UTC is Saturday 00:30 in Kolkata, so the gate reads a
    day off. Monday 20:00 UTC in New York is still Monday."""
    reads = _Reads(monkeypatch, policy={"default_timezone": "Asia/Kolkata"})
    friday = datetime(2026, 12, 25, 19, 0, tzinfo=UTC)
    out = asyncio.run(reads.run(friday))
    assert (out.day, out.skip) == (date(2026, 12, 26), digest.NOT_A_WORKING_DAY)
    reads = _Reads(monkeypatch, policy={"default_timezone": "America/New_York"})
    tuesday_utc = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)  # Monday 22:00 in New York
    out = asyncio.run(reads.run(tuesday_utc))
    assert out.day == date(2026, 12, 21) and out.skip is None
    assert reads.day == date(2026, 12, 21)


def test_a_withheld_body_is_a_skip(monkeypatch) -> None:
    reads = _Reads(monkeypatch, body=_body([], withheld=True))
    out = asyncio.run(reads.run(TUESDAY))
    assert (out.text, out.skip) == (None, digest.DIGEST_WITHHELD)


def test_a_body_with_no_line_is_a_skip(monkeypatch) -> None:
    reads = _Reads(monkeypatch, body=_body([]))
    out = asyncio.run(reads.run(TUESDAY))
    assert (out.text, out.skip) == (None, digest.DIGEST_EMPTY)


def test_a_scope_that_reads_nothing_names_its_reason(monkeypatch) -> None:
    reads = _Reads(monkeypatch, scope_reason="no_policy")
    out = asyncio.run(reads.run(TUESDAY))
    assert (out.skip, out.detail) == (digest.DIGEST_NO_SCOPE, "no_policy")
    assert "members" not in reads.calls and "body" not in reads.calls
    assert digest.DIGEST_NO_SCOPE in channel_post.DIGEST_REFUSALS


def test_a_scope_with_no_project_fails_and_reads_no_task(monkeypatch) -> None:
    """P1 of the review. ``channel_read_scope`` gives no reason and no
    project when the owner has no ``feature:projects``, when the policy names
    only projects that nobody here can read, or when it names only CRM kinds.
    The standup reads only tasks, so that scope fails the run, and no
    empty body ends it as a success."""
    reads = _Reads(monkeypatch, projects=frozenset())
    out = asyncio.run(reads.run(TUESDAY))
    assert (out.text, out.skip, out.detail) == (None, digest.DIGEST_NO_SCOPE,
                                                digest.NO_PROJECTS)
    assert "members" not in reads.calls and "body" not in reads.calls


# ── The park binds the exact text ──────────────────────────────────────────

def _fake_channel(monkeypatch: pytest.MonkeyPatch) -> None:
    from gateway.team_channels import store

    async def _resolve(_db: Any, _cid: Any) -> Any:
        return SimpleNamespace(title="Sales floor", state="active")

    monkeypatch.setattr(store, "resolve_channel", _resolve)


def _fake_compute(monkeypatch: pytest.MonkeyPatch, outcome: Any) -> list[Any]:
    calls: list[Any] = []

    async def _compute(_db: Any, post: Any, reader: str) -> Any:
        calls.append((post.digest, reader))
        return outcome

    monkeypatch.setattr(channel_post, "compute_digest", _compute)
    return calls


TODAY_TEXT = ("Standup for 2026-12-22\nAsha — done: 1 (One), focus: none, blocked: none\n"
              "Ben — done: none, focus: 1 (Two), blocked: none")


def test_dw3_the_card_binds_the_exact_text(monkeypatch) -> None:
    _fake_channel(monkeypatch)
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 22), text=TODAY_TEXT))
    card = asyncio.run(channel_post.park_post(None, serialized=_serialized(), gate="gate",
                                              reader=OWNER))
    assert card.text == TODAY_TEXT
    assert TODAY_TEXT in card.description
    assert card.question.startswith('Post to "Sales floor": "Standup for 2026-12-22')
    assert card.digest == _config_digest()
    assert card.day == "2026-12-22"


def test_a_skip_at_the_park_raises_and_a_refusal_refuses(monkeypatch) -> None:
    _fake_channel(monkeypatch)
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 26),
                                                 skip=digest.NOT_A_WORKING_DAY))
    with pytest.raises(channel_post.DigestSkipped) as err:
        asyncio.run(channel_post.park_post(None, serialized=_serialized(), gate="gate",
                                           reader=OWNER))
    assert (err.value.reason, err.value.day) == (digest.NOT_A_WORKING_DAY, "2026-12-26")
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 22),
                                                 skip=digest.DIGEST_NO_SCOPE))
    with pytest.raises(park.ParkRefused) as refused:
        asyncio.run(channel_post.park_post(None, serialized=_serialized(), gate="gate",
                                           reader=OWNER))
    assert refused.value.reason == digest.DIGEST_NO_SCOPE


def test_a_skip_at_the_park_ends_the_run_with_no_park(monkeypatch) -> None:
    """``_park_channel_post`` ends the run ``succeeded``, parks nothing, and
    writes the reason into the node results."""
    _flags(monkeypatch)
    ended: list[Any] = []
    parks: list[Any] = []

    async def _owner(*_a: Any) -> tuple[str, str]:
        return "Standup", OWNER

    @contextlib.asynccontextmanager
    async def _session(_org: Any) -> Any:
        yield None

    async def _skip(*_a: Any, **_k: Any) -> Any:
        raise channel_post.DigestSkipped(digest.NOT_A_WORKING_DAY, "2026-12-26")

    async def _park(*_a: Any, **_k: Any) -> Any:
        parks.append(_k)
        return {"decision_id": "x"}

    async def _end(run_id: str, org: Any, **kw: Any) -> None:
        ended.append((run_id, org, kw))

    async def _fail(*_a: Any) -> None:
        raise AssertionError("a skip never fails the run")

    monkeypatch.setattr(service, "_workflow_owner", _owner)
    monkeypatch.setattr(service, "_run_session", _session)
    monkeypatch.setattr(channel_post, "park_post", _skip)
    monkeypatch.setattr(park, "park_with_decision", _park)
    monkeypatch.setattr(service, "_end_skipped_run", _end)
    monkeypatch.setattr(service, "_fail_paused_run", _fail)
    held = asyncio.run(service._park_channel_post(
        run_id="run-1", workflow_id=WID, workflow_name="Standup", node_id="gate",
        serialized=_serialized(), snapshot={}, organization_id=ORG, test_run=False))
    assert held == ("succeeded", None)
    assert parks == []
    assert ended == [("run-1", ORG, {"gate": "gate", "post_node": "post",
                                     "reason": digest.NOT_A_WORKING_DAY,
                                     "day": "2026-12-26"})]


def test_the_skip_result_holds_no_member_data() -> None:
    out = channel_post.skip_result(digest.NOT_A_WORKING_DAY, "2026-12-26")
    assert out == {"sent": False, "skipped": "not_a_working_day", "day": "2026-12-26",
                   "reason": channel_post.skip_words("not_a_working_day")}
    assert "not a working day" in out["reason"]


# ── The run: Ask each run sends the approved text, Act and report computes ─

class _Send:
    """The fakes of the claim and the send. ``sent`` holds each post that
    went, and ``reports`` each post of a report."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, approved_text: str | None,
                 approved_day: str | None = "2026-12-22", now: datetime = TUESDAY,
                 policy: dict | None = None) -> None:
        from gateway import work_schedule

        self.sent: list[Any] = []
        self.reports: list[Any] = []
        self.refused: list[str] = []
        self.facts: list[Any] = []

        @contextlib.asynccontextmanager
        async def _session(_org: Any) -> Any:
            yield None

        async def _member(*_a: Any) -> bool:
            return True

        async def _digest_of(_db: Any, **_k: Any) -> str:
            return _config_digest()

        async def _text_of(_db: Any, **_k: Any) -> str | None:
            return approved_text

        async def _day_of(_db: Any, **_k: Any) -> str | None:
            return approved_day

        async def _policy(_db: Any) -> dict:
            return work_schedule.normalise_policy(policy)

        async def _claim_post(_db: Any, facts: Any) -> Any:
            self.facts.append(facts)
            return posts.Claim("post-1", posts.SENDING, "")

        async def _refused(_db: Any, facts: Any, reason: str) -> Any:
            self.refused.append(reason)
            return posts.Claim("post-r", posts.REFUSED, reason)

        async def _claim_level(facts: Any, *_a: Any, **_k: Any) -> Any:
            self.facts.append(facts)
            return posts.Claim("post-1", posts.SENDING, "")

        async def _send(facts: Any, post: Any, claim: Any, _posts: Any) -> Any:
            self.sent.append(post)
            return SimpleNamespace(sent=True, reason="", verdict=None)

        def _spawn(facts: Any, post: Any, *, unsure: bool) -> None:
            self.reports.append(post)

        async def _offer(**_k: Any) -> bool:
            return False

        from gateway.routes.workflows import channel_post_offer

        monkeypatch.setattr(channel_post, "_tenant_session", _session)
        monkeypatch.setattr(park, "_owner_in_org", _member)
        monkeypatch.setattr(park, "approved_post_digest", _digest_of)
        monkeypatch.setattr(park, "approved_post_text", _text_of)
        monkeypatch.setattr(park, "approved_post_day", _day_of)
        monkeypatch.setattr(work_schedule, "load_policy", _policy)
        monkeypatch.setattr(channel_post, "_now", lambda: now)
        monkeypatch.setattr(posts, "claim_post", _claim_post)
        monkeypatch.setattr(posts, "record_refused", _refused)
        monkeypatch.setattr(channel_post, "_claim_level", _claim_level)
        monkeypatch.setattr(channel_post, "_send", _send)
        monkeypatch.setattr(channel_post, "_spawn_report", _spawn)
        monkeypatch.setattr(channel_post_offer, "offer_next_level", _offer)


async def _owner_of(*_a: Any) -> tuple[str, str]:
    return "Standup", OWNER


def _run(*, by_level: bool) -> dict[str, Any]:
    grant = channel_post.LevelGrant(node_id="post", gate="gate", channel_id=CHANNEL,
                                    digest=_config_digest())
    parked = None if by_level else service.ParkedApproval(
        decision_id=str(uuid.uuid4()), pause_id=str(uuid.uuid4()), gate="gate")
    return asyncio.run(channel_post.run_post(
        organization_id=ORG, run_id=str(uuid.uuid4()), workflow_id=WID, node_id="post",
        serialized=_serialized(), parked=parked, test_run=False, owner_of=_owner_of,
        spent=set(), levels={"post": grant} if by_level else None))


def test_dw3_the_yes_sends_the_approved_text_and_computes_nothing(monkeypatch) -> None:
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=TODAY_TEXT)

    async def _never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the text is never computed again after the park")

    monkeypatch.setattr(channel_post, "compute_digest", _never)
    done = _run(by_level=False)
    assert done["sent"] is True and done["digest"] == "standup"
    assert "text" not in done and TODAY_TEXT not in str(done)
    [post] = send.sent
    assert post.text == TODAY_TEXT
    assert channel_post.post_text(post) == TODAY_TEXT


def test_a_decision_with_no_text_sends_nothing(monkeypatch) -> None:
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=None)
    with pytest.raises(NodeExecutionError, match="not_approved"):
        _run(by_level=False)
    assert send.sent == [] and send.refused == [channel_post.NOT_APPROVED]


@pytest.mark.parametrize("approved_day", ["2026-12-18", "2026-12-23", None])
def test_a_yes_on_another_day_sends_nothing(monkeypatch, approved_day: str | None) -> None:
    """P2 of the review. The park was on Friday, and the yes comes on Monday.
    The text tells of Friday, so nothing goes, and the run fails with
    ``digest_stale``. A decision with no day is stale too."""
    _flags(monkeypatch)
    monday = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
    send = _Send(monkeypatch, approved_text=TODAY_TEXT, approved_day=approved_day,
                 now=monday if approved_day != "2026-12-23" else TUESDAY)
    with pytest.raises(NodeExecutionError, match="digest_stale"):
        _run(by_level=False)
    assert send.sent == [] and send.refused == [channel_post.DIGEST_STALE]
    assert "(digest_stale)" in channel_post.refusal_words(channel_post.DIGEST_STALE)


def test_the_day_of_the_yes_is_the_local_date_of_the_org(monkeypatch) -> None:
    """Tuesday 20:00 UTC is Wednesday 01:30 in Kolkata. A park on that
    Wednesday and a yes at that time are on one day, so the exact text
    goes."""
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=TODAY_TEXT, approved_day="2026-12-23",
                 now=datetime(2026, 12, 22, 20, 0, tzinfo=UTC),
                 policy={"default_timezone": "Asia/Kolkata"})
    assert _run(by_level=False)["sent"] is True
    assert [p.text for p in send.sent] == [TODAY_TEXT] and send.refused == []


def test_act_and_report_computes_sends_and_reports_the_exact_text(monkeypatch) -> None:
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=None)
    calls = _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 22),
                                                         text=TODAY_TEXT))
    done = _run(by_level=True)
    assert done["sent"] is True and done["level"] == post_levels.ACT_AND_REPORT
    assert calls == [("standup", OWNER)]
    assert [p.text for p in send.sent] == [TODAY_TEXT]
    assert [p.text for p in send.reports] == [TODAY_TEXT]
    assert "text" not in done


def test_act_and_report_gives_the_claim_the_text_that_goes(monkeypatch) -> None:
    """CH-TEAM-3d (task 6437). The claim at Act and report gets the exact
    computed text, so the ledger row holds it before the send. Mutant F9
    of ``test_workflow_channel_post_report_sweep.py`` goes red here."""
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=None)
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 22), text=TODAY_TEXT))
    _run(by_level=True)
    [facts] = send.facts
    assert (facts.level, facts.digest_text) == (post_levels.ACT_AND_REPORT, TODAY_TEXT)
    assert [p.text for p in send.sent] == [facts.digest_text]


def test_ask_each_run_gives_the_claim_no_text(monkeypatch) -> None:
    """CH-TEAM-3d. At Ask each run the decision holds the text, so the
    ledger row keeps none."""
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=TODAY_TEXT)
    _run(by_level=False)
    [facts] = send.facts
    assert (facts.level, facts.digest_text) == (post_levels.ASK_EACH_RUN, None)
    assert [p.text for p in send.sent] == [TODAY_TEXT]


@pytest.mark.parametrize("skip", [digest.NOT_A_WORKING_DAY, digest.DIGEST_WITHHELD,
                                  digest.DIGEST_EMPTY])
def test_act_and_report_skips_with_no_claim_and_no_send(monkeypatch, skip: str) -> None:
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=None)
    claims: list[Any] = []

    async def _claim_level(*_a: Any, **_k: Any) -> Any:
        claims.append(1)
        raise AssertionError("a skip claims nothing")

    monkeypatch.setattr(channel_post, "_claim_level", _claim_level)
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 26), skip=skip))
    done = _run(by_level=True)
    assert done == channel_post.skip_result(skip, "2026-12-26")
    assert send.sent == [] and send.reports == [] and claims == []


def test_act_and_report_fails_on_a_scope_that_reads_nothing(monkeypatch) -> None:
    _flags(monkeypatch)
    send = _Send(monkeypatch, approved_text=None)
    _fake_compute(monkeypatch, digest.DigestPost(day=date(2026, 12, 22),
                                                 skip=digest.DIGEST_NO_SCOPE, detail="no_policy"))
    with pytest.raises(NodeExecutionError, match="digest_no_scope"):
        _run(by_level=True)
    assert send.sent == []


# ── The sweep of CH-TEAM-2f: the stored text, or no text ────────────────────

def test_the_swept_report_of_a_computed_post_has_no_text(monkeypatch) -> None:
    """A row with no ``digest_text``, such as a row from before migration
    795, gets the report with no text."""
    from gateway.routes.workflows import runs

    async def _pinned(_db: Any, _run: Any) -> dict:
        return _serialized()

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(id="r", workflow_id=WID,
                                                                    version=1))

    monkeypatch.setattr(runs, "_pinned_graph", _pinned)
    row = SimpleNamespace(run_id=str(uuid.uuid4()), node_id="post", reader=OWNER,
                          post_digest=_config_digest())
    assert asyncio.run(channel_post.swept_post(_Db(), row)) is None
    assert asyncio.run(channel_post._computed_row(_Db(), row)) is True
    words = channel_post.report_run_detail("Sales floor", "r", unsure=False, computed=True)
    assert channel_post.REPORT_NO_DIGEST_TEXT in words
    assert channel_post.DIGEST_LABELS["standup"] not in words


@pytest.mark.parametrize("stored", [None, ""])
def test_a_row_with_no_stored_text_gives_no_post(monkeypatch, stored: Any) -> None:
    from gateway.routes.workflows import runs

    async def _pinned(_db: Any, _run: Any) -> dict:
        return _serialized()

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(id="r", workflow_id=WID,
                                                                    version=1))

    monkeypatch.setattr(runs, "_pinned_graph", _pinned)
    row = SimpleNamespace(run_id=str(uuid.uuid4()), node_id="post", reader=OWNER,
                          post_digest=_config_digest(), digest_text=stored)
    assert asyncio.run(channel_post.swept_post(_Db(), row)) is None


def test_the_swept_report_of_a_computed_post_holds_the_stored_text(monkeypatch) -> None:
    """CH-TEAM-3d (task 6437). The row holds the text that the claim stored
    before the send, so the sweep gives the post with that exact text, and
    never the label of the config. Mutant F10 of
    ``test_workflow_channel_post_report_sweep.py`` goes red here."""
    from gateway.routes.workflows import runs

    async def _pinned(_db: Any, _run: Any) -> dict:
        return _serialized()

    class _Db:
        async def execute(self, *_a: Any, **_k: Any) -> Any:
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(id="r", workflow_id=WID,
                                                                    version=1))

    monkeypatch.setattr(runs, "_pinned_graph", _pinned)
    row = SimpleNamespace(run_id=str(uuid.uuid4()), node_id="post", reader=OWNER,
                          post_digest=_config_digest(), digest_text=TODAY_TEXT)
    post = asyncio.run(channel_post.swept_post(_Db(), row))
    assert post is not None and post.text == TODAY_TEXT and post.digest == "standup"
    detail = channel_post.report_sent_detail("Sales floor", post)
    assert TODAY_TEXT in detail
    assert channel_post.REPORT_NO_DIGEST_TEXT not in detail
    assert channel_post.DIGEST_LABELS["standup"] not in detail
