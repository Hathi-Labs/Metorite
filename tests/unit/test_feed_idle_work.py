"""IDLE-6d: the idle work of the machines on the My Day card (``idle_work``).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.21, the row IDLE-6d.

Hermetic. The provider reads the machine record through its one read,
``box_health.list_agent_machines`` (SW-77b), and writes no SQL of its own.
These cases hold the card kind, its source, its group, its weight, the sum M,
the gates and the rule "no count, no card". The R8 case through the real read
is in ``test_feed_idle_work_r8.py``.

**Mutations this suite catches.** Commit first, restore with ``git checkout``.

* M1. ``feed._idle_work``: drop the ``box_health_allowed`` check.
  ``test_the_flag_off_reads_absent_and_runs_no_read``.
* M2. ``box_health.idle_would``: count an offline row.
  ``test_m_sums_would_over_the_rows_that_are_not_offline``.
* M3. ``box_health.idle_would``: add ``did`` to M. The same test.
* M4. ``feed._idle_work``: give the signal for M = 0.
  ``test_no_count_gives_no_card``.
* M5. ``reach.classes.REACH_CLASS``: ``idle_work`` reads ``interrupt``.
  ``test_the_kind_is_brief``.
"""

from __future__ import annotations

import inspect
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("gateway.routes.shell", reason="gateway not installed")

from acb_common import get_settings
from gateway.routes import box_health
from gateway.routes.shell import feed, feed_rank, needs
from gateway.routes.shell import prefs as shell_prefs

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
TZ = ZoneInfo("UTC")
TODAY = date(2026, 12, 2)
_REPO = Path(__file__).resolve().parents[2]


def _user(*grants: str):
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email="me@x.test", role=UserRole.EMPLOYEE,
                       access=build_access(["feature:projects", *grants]),
                       organization_id="00000000-0000-0000-0000-0000000000a1")


def _box(idle: dict[str, Any], *, offline: bool = False,
         at: str = "2026-12-02T09:58:00+00:00") -> dict[str, Any]:
    return {"connection_id": "c", "member_email": "me@x.test", "reported_at": at,
            "offline": offline, "idle_counts": idle}


@pytest.fixture
def world(monkeypatch):
    """The read of the machine record, faked. The provider's glue is real."""
    w = SimpleNamespace(machines=[], truncated=False, reads=0, users=[])

    async def read(user):
        w.reads += 1
        w.users.append(user)
        return {"machines": list(w.machines), "offline_after_s": 180,
                "truncated": w.truncated}

    monkeypatch.setattr(box_health, "list_agent_machines", read)
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "*")
    return w


def test_the_provider_is_feed_only_gated_and_belongs_to_projects(monkeypatch) -> None:
    p = needs.REGISTRY["idle_work"]
    assert p.needs is False and p.gated is True
    assert p.kinds == frozenset({"idle_work"}) and p.features == ("projects",)
    assert p not in needs.needs_providers()
    # The read widens for `data:org:read`, so the cache key holds that grant.
    assert p.hash_permission == "data:org:read" and p.permission is None
    # Gated: it runs only while MY_DAY_PROVIDERS lists it (the feed is byte-equal before).
    monkeypatch.setattr(get_settings(), "my_day_providers", "")
    assert p not in needs.feed_only_providers()
    monkeypatch.setattr(get_settings(), "my_day_providers", "idle_work")
    assert p in needs.feed_only_providers()
    assert needs.source_app("idle_work") == "projects"
    assert "idle_work" not in needs.KIND_ORDER


def test_the_kind_is_in_each_place_a_feed_kind_must_be() -> None:
    assert feed_rank.BASE["idle_work"] < feed_rank.BASE["agent_questions"]
    assert feed_rank.BASE["idle_work"] == 42
    assert "idle_work" in shell_prefs.feed_kinds()
    # 34 since WS-STU I8b-1b also added `connection_ask`, 35 since STU-E9c-1 added `timer_soon`.
    # 36 since WS-STU I10a-2b added `connection_broken`, 37 since CRM-FORMS S8 added `form_record`.
    # 38 since LCJ-5 added `connection_attention`, 39 since PW-1 added `followup_offer`.
    # 40 since CRM-M7 added `deals_waiting`, 41 since CSY-12 added `server_down`.
    # 42 since ORG-USAGE-4a added `usage_week`, 43 since BRAIN-11 added `record_late`.
    # 44 since WN-5 added `email_notify`, 45 since NDG-2 added `agent_ask_expired`,
    # 46 since WN-6 added `whatsapp_invite`.
    assert shell_prefs.MAX_KINDS == 46 == len(shell_prefs.feed_kinds())
    assert feed_rank.group("idle_work", {}, NOW, TODAY) == "needs_you"
    ts = (_REPO / "workbench/control_plane/src/lib/shell/feed.ts").read_text(encoding="utf-8")
    assert 'idle_work: "Idle work"' in ts
    spec = (_REPO / "project-docs/specs/my_day_feed.md").read_text(encoding="utf-8")
    assert "| `idle_work` | Needs you |" in spec


def test_the_kind_is_brief() -> None:
    from gateway.reach import classes

    assert classes.REACH_CLASS["idle_work"] == "brief"
    assert classes.reach_class({"kind": "idle_work"}, frozenset()) == "brief"


def test_the_provider_reads_the_one_read_and_writes_no_sql() -> None:
    """SW-77: one module holds the machine record. The feed names no table."""
    source = inspect.getsource(feed._idle_work)
    assert "box_health.list_agent_machines(" in source
    assert "box_health.idle_would(" in source
    assert "text(" not in source and "SELECT" not in source
    feed_src = (_REPO / "apps/services/gateway/gateway/routes/shell/feed.py").read_text(
        encoding="utf-8")
    assert "agent_box_health" not in feed_src
    keys = inspect.getsource(box_health.idle_would)
    assert "agent_oauth.BOX_IDLE_KEYS" in keys and '"did"' not in keys


async def test_the_flag_off_reads_absent_and_runs_no_read(world, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs", "")
    world.machines = [_box({"S1": {"did": 0, "would": 3}})]
    with pytest.raises(needs.SourceAbsent):
        await needs.REGISTRY["idle_work"].run(_user())
    assert world.reads == 0
    # Another org on the list does not open this one.
    monkeypatch.setattr(get_settings(), "agent_box_health_orgs",
                        "00000000-0000-0000-0000-0000000000b2")
    with pytest.raises(needs.SourceAbsent):
        await needs.REGISTRY["idle_work"].run(_user())
    assert world.reads == 0


async def test_m_sums_would_over_the_rows_that_are_not_offline(world) -> None:
    world.machines = [
        _box({"S1": {"did": 9, "would": 2}, "S7": {"did": 0, "would": 1},
              "UNKNOWN": {"did": 4, "would": 3}}, at="2026-12-02T09:59:00+00:00"),
        # Offline: its idle work does not count.
        _box({"S2": {"did": 0, "would": 50}}, offline=True, at="2026-12-02T11:00:00+00:00"),
        # Work that is done only: the machine holds no idle work.
        _box({"S3": {"did": 7, "would": 0}}),
        # A second machine with idle work, and a key outside BOX_IDLE_KEYS.
        _box({"S4": {"did": 0, "would": 4}, "RESCUE": {"did": 0, "would": 99}}),
    ]
    found = await needs.REGISTRY["idle_work"].run(_user())
    [signal] = found.signals()
    assert found.total == 10 and found.capped is False
    assert signal.facts == {"total": 10, "machines": 2,
                            "reported_at": "2026-12-02T09:59:00+00:00"}
    assert signal.title == "Idle work (10)"
    assert signal.signal_id == "machines:idle:2026-12-02"
    [card] = feed.build_cards([signal], NOW, TZ, TODAY)
    assert card["kind"] == "idle_work" and card["group"] == "needs_you"
    assert card["app"] == "projects" and card["why_key"] == "idle_work"
    assert card["why"] == ("2 machines hold 10 items of idle work. "
                           "The report on each machine lists them.")
    assert [(a["id"], a["way"], a["href"]) for a in card["acts"]] == [
        ("open-agents-map", "open", "/projects")]
    assert card["score"] == feed_rank.BASE["idle_work"]


async def test_one_item_on_one_machine_reads_in_the_singular(world) -> None:
    world.machines = [_box({"S5": {"did": 0, "would": 1}})]
    [signal] = (await needs.REGISTRY["idle_work"].run(_user())).signals()
    [card] = feed.build_cards([signal], NOW, TZ, TODAY)
    assert card["title"] == "Idle work (1)"
    assert card["why"] == "1 machine holds 1 item of idle work. The report on each machine lists them."


@pytest.mark.parametrize("machines", [
    [],
    [_box({}), _box({"S1": {"did": 5, "would": 0}})],
    [_box({"S1": {"did": 0, "would": 8}}, offline=True)],
])
async def test_no_count_gives_no_card(world, machines) -> None:
    """Decision 3: an empty read, a read of zeros and an all-offline read give
    no card. The card never says "0"."""
    world.machines = machines
    found = await needs.REGISTRY["idle_work"].run(_user())
    assert found.total == 0 and found.signals() == []


async def test_the_provider_passes_the_session_member_to_the_read(world) -> None:
    """The read takes the member and the grant from the session (R5)."""
    user = _user("data:org:read")
    await needs.REGISTRY["idle_work"].run(user)
    assert world.users == [user]


async def test_a_cut_read_marks_the_count_a_floor(world) -> None:
    world.machines = [_box({"S1": {"did": 0, "would": 2}})]
    world.truncated = True
    found = await needs.REGISTRY["idle_work"].run(_user())
    assert found.capped is True


async def test_the_count_of_each_minute_keeps_the_state_fingerprint(world) -> None:
    """The signal id is the day, and the card carries no state fact. So a new
    count in the same day does not bring a dismissed card back."""
    from gateway.routes.shell import state

    world.machines = [_box({"S1": {"did": 0, "would": 2}})]
    [one] = (await needs.REGISTRY["idle_work"].run(_user())).signals()
    world.machines = [_box({"S1": {"did": 0, "would": 7}}, at="2026-12-02T10:30:00+00:00")]
    [two] = (await needs.REGISTRY["idle_work"].run(_user())).signals()
    assert one.signal_id == two.signal_id
    assert state.state_fp(one.signal_id, one.facts) == state.state_fp(two.signal_id, two.facts)
    assert not set(one.facts) & set(state.STATE_FACTS)
