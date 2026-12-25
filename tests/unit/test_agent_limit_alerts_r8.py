"""LIMIT-1b — a machine that ran out of Claude capacity (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §3.12.20 (task 4703), and
the §3.7 amendment of 2026-12-01.

**Hermetic half** (no database). The migration is found by CONTENT (R1) and
is expand only (R6). The route model and the edge schema refuse each bad
value of ``limits`` (rule 3, the LIMIT-1b bounds). The flag is per org. The
edge keeps each value of a stored limit in its shape.

**R8 half.** The real gateway app on a private, phase-4-promoted catalog, as
a NON-privileged role, with two organizations. The "Done when" items of
LIMIT-1b, each with its tests:

1. The bounds refuse bad input (``BAD_LIMITS``, ``TestTheWrite``).
2. The paused field is right for two organizations and two members, on the
   runs wire, the map and the helper (``TestThePausedField``).
3. One bell for each incident, also on the owner's own box and under two
   concurrent first reports (``TestOneBell``).
4. FORGE-W10b (task 6154, ``metorite_forge.md`` §14.2). With
   ``AGENT_ACCOUNT_PRIVACY_ORGS`` on, the bell of each recipient who is not
   the person of the machine holds no account name. Off, each bell is the
   same as before (``TestTheBellPrivacy``).

Mutations (R7), each turns the named test red. ``B`` is
``gateway/routes/box_health.py``, ``L`` is
``gateway/routes/projects/limit_pause.py``.

* N1. ``L`` ``paused_limit_sql``: drop the member test.
  ``test_the_paused_field_for_two_orgs_and_two_members``.
* N2. ``L`` ``limit_match_sql``: drop the lane test (the ``EXISTS``).
  ``test_the_paused_field_for_two_orgs_and_two_members``.
* N3. ``B`` ``_store_limits``: compare with ``limits_notified`` as a read
  before the upsert gave it, not as the locked row holds it.
  ``test_two_concurrent_first_reports_send_one_bell`` (a race, so the test
  runs the pair five times). The upsert itself locks the row, so a drop of
  ``FOR UPDATE`` alone stays green: the ``SELECT ... FOR UPDATE`` states the
  lock and re-reads the row after it.
* N4. ``B`` ``_store_limits``: compare nothing (each report is due).
  ``test_one_bell_for_each_incident``.
* N5. ``B`` ``report_box_health``: no clear with the flag off.
  ``test_the_flag_off_clears_the_three_columns``.
* N6. ``B`` ``_store_limits``: drop the privacy rule (pass no ``unnamed``
  text to ``_bell``). ``test_the_flag_on_bell_of_an_admin_names_no_account``.
* N7. ``B`` ``_bell``: give *unnamed* to each recipient, also the person of
  the machine. ``test_the_flag_on_bell_of_an_admin_names_no_account``.
* N8. ``B`` ``_bell``: drop ``.lower()`` on the recipient (``who``), or
  ``box_health._is_mine``: drop ``.lower()`` of the stored address.
  ``test_the_bell_matches_the_person_in_any_case``.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_limit_alerts_r8.py -v -rs
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest

from tests.unit.r8_roles import alter_role

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import access as access_module
from acb_auth import agent_oauth
from acb_auth.access import invalidate as invalidate_access
from acb_common import get_settings, tenant_redis
from acb_common.tenant_redis import TenantRedis
from agent_edge import gateway_client, tools
from gateway.routes import box_health
from gateway.routes.projects import limit_pause
from pydantic import ValidationError
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from tests.unit import test_agent_box_health_r8 as bh
from tests.unit import test_mcp_edge_writes as w
from tests.unit._warm_gateway import warm
from tests.unit.test_h3_rls_promotion_rehearsal import _clone_promoted_database
from tests.unit.test_mcp_edge_task_writes import _FakeRedis

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"
_PAIRS = _REPO / "tests" / "fixtures" / "agent_label_pairs.json"

DOMAIN = bh.DOMAIN
OWNER_A = bh.OWNER_A
MEMBER_A2 = bh.MEMBER_A2
ADMIN_A = bh.ADMIN_A
MEMBER_B = bh.MEMBER_B
#: An admin of org A who sees no task: the bell never reaches this one.
BLIND_A = f"blind-a@{DOMAIN}"
#: The permission of ``provider_alerts.recipients``.
ADMIN_PERMISSION = "admin:members:read"
MACHINES = agent_oauth.BOX_MACHINES_ROUTE

_APP_ROLE = "acb_app_limitalerts"
_APP_PW = "limitalerts_scratch_pw"

#: The label of the box of OWNER_A, and a lane of it.
HOST = "VJ PC"
LANE = "lane-1"
SINCE = "2026-12-01T05:55:00Z"


def _limit(
    kind: str = "subscription",
    *,
    since: str = SINCE,
    lanes: list[str] | None = None,
    resets_at: str | None = "2026-12-01T09:30:00Z",
    account_masked: str | None = "a***@example.com",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "since": since,
        "resets_at": resets_at,
        "account_masked": account_masked,
        "lanes": [LANE] if lanes is None else lanes,
    }


# ── Hermetic: the migration (R1, R6) ────────────────────────────────────────


def _migration_path() -> Path:
    return bh._limits_migration_path()


def test_the_migration_adds_three_nullable_columns_and_one_guarded_check() -> None:
    sql = bh._sql_only(_migration_path().read_text(encoding="utf-8"))
    added = re.findall(r"ADD COLUMN IF NOT EXISTS (\w+)\s+(\w+)", sql)
    assert added == [
        ("limits", "JSONB"),
        ("limits_at", "TIMESTAMPTZ"),
        ("limits_notified", "JSONB"),
    ]
    upper = sql.upper()
    for word in (
        "DROP ",
        "RENAME",
        "TRUNCATE",
        "DELETE FROM",
        "UPDATE ",
        "ALTER COLUMN",
        "CREATE TABLE",
        "NOT NULL",
        "DEFAULT",
        "INSERT ",
        "POLICY",
        "GRANT",
        "ROW LEVEL SECURITY",
    ):
        assert word not in upper, word
    assert re.findall(r"ADD COLUMN (?!IF NOT EXISTS)", sql) == []
    assert re.findall(r"ALTER TABLE\s+(\w+)", sql) == ["agent_box_health"] * 3
    assert "AND conname = 'agent_box_health_limits'" in sql
    assert sql.count(") NOT VALID;") == 1
    assert "VALIDATE CONSTRAINT agent_box_health_limits;" in sql
    assert "SET LOCAL lock_timeout" in sql
    # 580 keeps its first bound. FLEET-3 raises it in its own file (below).
    assert "jsonb_array_length(limits) <= 2" in sql


def test_the_fleet3_migration_only_raises_the_bound() -> None:
    """FLEET-3 (task 5083). Expand only (R6): the file drops the CHECK by
    name, adds it with the bound of ``BOX_LIMITS_MAX`` NOT VALID, then
    validates it. No column, table, row or policy changes."""
    sql = bh._sql_only(bh._limits_three_migration_path().read_text(encoding="utf-8"))
    assert agent_oauth.BOX_LIMITS_MAX == 3
    upper = sql.upper()
    for word in ("RENAME", "TRUNCATE", "DELETE FROM", "UPDATE ", "ADD COLUMN",
                 "ALTER COLUMN", "DROP COLUMN", "CREATE TABLE", "INSERT ", "POLICY",
                 "GRANT", "ROW LEVEL SECURITY"):
        assert word not in upper, word
    assert re.findall(r"ALTER TABLE\s+(\w+)", sql) == ["agent_box_health"] * 3
    assert "DROP CONSTRAINT IF EXISTS agent_box_health_limits;" in sql
    assert upper.count("DROP ") == 1
    assert sql.count(") NOT VALID;") == 1
    assert "VALIDATE CONSTRAINT agent_box_health_limits;" in sql
    assert "SET LOCAL lock_timeout" in sql
    assert f"jsonb_array_length(limits) <= {agent_oauth.BOX_LIMITS_MAX}" in sql
    assert "jsonb_typeof(limits_notified) = 'object'" in sql


# ── Hermetic: the bounds (rule 3) ───────────────────────────────────────────

#: Each ``limits`` that the route refuses with 422. The edge refuses each one
#: first, with its schema or with ``tools.box_limits_ok``.
BAD_LIMITS: list[Any] = [
    "subscription",
    {"kind": "subscription"},
    [_limit(), _limit()],
    [_limit(), _limit("api_credits"), _limit("subscription", since="2026-12-01T06:00:00Z")],
    [{**_limit(), "kind": "weekly"}],
    [{**_limit(), "kind": "Subscription"}],
    [{**_limit(), "kind": 1}],
    [{**_limit(), "since": "yesterday"}],
    [{**_limit(), "since": "2026-12-01T05:55:00"}],
    [{**_limit(), "since": "2026-13-01T05:55:00Z"}],
    [{**_limit(), "since": None}],
    [{**_limit(), "since": 1764568500}],
    [{**_limit(), "resets_at": "soon"}],
    [{**_limit(), "account_masked": "alice@example.com"}],
    [{**_limit(), "account_masked": "a***@"}],
    [{**_limit(), "account_masked": "***@x.com"}],
    [{**_limit(), "account_masked": "a***@exa mple.com"}],
    [{**_limit(), "account_masked": "a***@example.com\n"}],
    [{**_limit(), "lanes": [""]}],
    [{**_limit(), "lanes": ["x" * 41]}],
    [{**_limit(), "lanes": ["lane\n1"]}],
    [{**_limit(), "lanes": ["lane\u202e1"]}],
    [{**_limit(), "lanes": ["lane\U000e00011"]}],
    [{**_limit(), "lanes": [7]}],
    [{**_limit(), "lanes": ["bob@example.com"]}],
    [{**_limit(), "lanes": ["lane@1"]}],
    [{**_limit(), "lanes": [f"l{i}" for i in range(agent_oauth.BOX_LIMIT_LANES_MAX + 1)]}],
    [{**_limit(), "lanes": "lane-1"}],
    [{k: v for k, v in _limit().items() if k != "lanes"}],
    [{**_limit(), "error": "Your credit balance is too low"}],
    [{**_limit(), "account": "alice@example.com"}],
    # Review P2 c: a time near the edge of the calendar has no UTC time.
    [{**_limit(), "since": "0001-01-01T00:00:00+01:00"}],
    [{**_limit(), "resets_at": "9999-12-31T23:59:59-01:00"}],
]
#: Review P2 c. The two times that the calendar takes and UTC does not.
EDGE_TIMES: list[Any] = BAD_LIMITS[-2:]
#: FLEET-3 (task 5083). The bad values of the third kind and its ``sign_in``.
SIGNED_OUT = {**_limit("signed_out", resets_at=None), "sign_in": ["claude"]}
BAD_LIMITS += [
    # A fourth item, and the third kind twice.
    [_limit(), _limit("api_credits"), SIGNED_OUT, {**_limit(), "kind": "weekly"}],
    [SIGNED_OUT, {**SIGNED_OUT, "since": "2026-12-01T06:00:00Z"}],
    # sign_in only on signed_out, from the closed list, each word once.
    [{**_limit(), "sign_in": ["claude"]}],
    [{**_limit("api_credits"), "sign_in": ["metorite"]}],
    [{**SIGNED_OUT, "sign_in": ["github"]}],
    [{**SIGNED_OUT, "sign_in": ["Claude"]}],
    [{**SIGNED_OUT, "sign_in": ["claude", "claude"]}],
    [{**SIGNED_OUT, "sign_in": []}],
    [{**SIGNED_OUT, "sign_in": "claude"}],
    [{**SIGNED_OUT, "sign_in": [1]}],
]


@pytest.mark.parametrize("bad", BAD_LIMITS)
def test_the_route_refuses_each_bad_limit(bad: Any) -> None:
    with pytest.raises(ValidationError):
        box_health.BoxHealthIn.model_validate({"limits": bad})


@pytest.mark.parametrize("bad", BAD_LIMITS)
def test_the_edge_refuses_each_bad_limit_first(bad: Any) -> None:
    with pytest.raises(tools.ToolError):
        args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"limits": bad})
        if not tools.box_limits_ok(args.get("limits")):
            raise tools.ToolError(tools.TEXT_BOX_LIMITS_REFUSED)


@pytest.mark.parametrize(
    "good",
    [
        [],
        [_limit()],
        [_limit(), _limit("api_credits", lanes=[])],
        [_limit(resets_at=None, account_masked=None)],
        [_limit(since="2026-12-01T05:55:00.123+05:30")],
        [_limit(lanes=[f"lane-{i}" for i in range(agent_oauth.BOX_LIMIT_LANES_MAX)])],
        # FLEET-3: three kinds, a signed_out with no sign_in, and both sign-ins.
        [_limit(), _limit("api_credits"), SIGNED_OUT],
        [_limit("signed_out", resets_at=None)],
        [{**SIGNED_OUT, "sign_in": ["metorite", "claude"]}],
    ],
)
def test_a_good_limit_passes_the_edge_and_the_route(good: list[dict[str, Any]]) -> None:
    args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"limits": good})
    assert tools.box_limits_ok(args.get("limits"))
    body = box_health.BoxHealthIn.model_validate({"limits": good})
    assert body.limits is not None and len(body.limits) == len(good)


def test_the_route_stores_sign_in_sorted_and_only_on_signed_out() -> None:
    """FLEET-3 (D1). ``sign_in`` goes in sorted, and only a signed_out item
    holds the key in the store."""
    body = box_health.BoxHealthIn.model_validate(
        {"limits": [_limit(), {**SIGNED_OUT, "sign_in": ["metorite", "claude"]}]})
    stored = box_health._limits_of(body)
    assert stored is not None
    by_kind = {item["kind"]: item for item in stored}
    assert by_kind["signed_out"]["sign_in"] == ["claude", "metorite"]
    assert "sign_in" not in by_kind["subscription"]


def test_the_signed_out_bells_name_the_sign_in_and_no_reset() -> None:
    """FLEET-3 (D5). Its own bell and "back" texts. No reset time."""
    text = box_health._bell_text({**SIGNED_OUT, "sign_in": ["claude", "metorite"]}, HOST)
    assert "Claude login of a***@example.com expired on VJ PC" in text
    assert "Metorite sign-in" in text and "sign in again" in text
    assert "resets" not in text
    assert box_health._back_text("signed_out", HOST) == (
        "VJ PC is signed in again. The agents of its lanes can go on.")
    assert "Claude capacity" in box_health._back_text("subscription", HOST)


@pytest.mark.asyncio
@pytest.mark.parametrize("member", ["member@x.example", " Member@X.Example "])
@pytest.mark.parametrize("recipient", ["Member@X.Example", "member@x.example"])
async def test_the_bell_matches_the_person_in_any_case(
    monkeypatch: pytest.MonkeyPatch, member: str, recipient: str
) -> None:
    """The person of the box gets the NAMED text exactly once, whatever the
    case of the address in the recipient list or on the box. A different
    admin gets the unnamed text. An empty person matches nobody."""
    sent: list[tuple[str, str]] = []

    async def fake_deliverable(db: Any, who: list[str], task_id: str) -> bool:
        return True

    async def fake_notify(db: Any, *, recipients: list[str], excerpt: str, **kw: Any):
        sent.append((recipients[0], excerpt))
        return {"notified": list(recipients)}

    monkeypatch.setattr(box_health, "deliverable", fake_deliverable)
    monkeypatch.setattr(box_health, "notify", fake_notify)
    named, unnamed = "NAMED a***@example.com", "UNNAMED"
    got = await box_health._bell(
        None, [recipient, "Admin@X.Example"], ["t1"], named,
        member=member.strip().lower(), unnamed=unnamed)
    assert got == 2
    assert [t for who, t in sent if who == recipient] == [named]
    assert [t for who, t in sent if who == "Admin@X.Example"] == [unnamed]
    sent.clear()
    await box_health._bell(None, [recipient], ["t1"], named, member="", unnamed=unnamed)
    assert [t for _, t in sent] == [unnamed]


def test_the_unnamed_bell_texts_hold_no_account_name() -> None:
    """FORGE-W10b. The text for an admin under the privacy flag: the machine,
    the kind, the reset time and the stop words, and no account name."""
    texts = [box_health._bell_text(item, HOST, named=False) for item in (
        _limit(), _limit("api_credits"), {**SIGNED_OUT, "sign_in": ["claude", "metorite"]})]
    assert texts[0] == ("The Claude subscription on VJ PC reached its limit."
                        " It resets at 09:30 UTC. The agents of its lanes wait.")
    assert texts[1].startswith("The API credits on VJ PC ran out. It resets at 09:30 UTC.")
    assert texts[2].startswith("The Claude login on VJ PC expired.")
    assert "Metorite sign-in" in texts[2] and "sign in again" in texts[2]
    for one in texts:
        assert "@" not in one and "a***" not in one and "unknown account" not in one
    # The named text did not change.
    assert box_health._bell_text(_limit(), HOST) == (
        "The Claude subscription of a***@example.com reached its limit on VJ PC."
        " It resets at 09:30 UTC. The agents of its lanes wait.")


def test_the_route_stores_each_time_in_utc() -> None:
    body = box_health.BoxHealthIn.model_validate(
        {"limits": [_limit(since="2026-12-01T11:25:00+05:30")]}
    )
    assert body.limits is not None and body.limits[0].since == "2026-12-01T05:55:00+00:00"


def test_the_flag_is_per_org(monkeypatch: pytest.MonkeyPatch) -> None:
    org = str(uuid.uuid4())
    monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
    assert not agent_oauth.limit_alerts_allowed(org)
    monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", f"x, {org.upper()}")
    assert agent_oauth.limit_alerts_allowed(org)
    assert not agent_oauth.limit_alerts_allowed(str(uuid.uuid4()))
    monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "*")
    assert agent_oauth.limit_alerts_allowed(org)
    assert not agent_oauth.limit_alerts_allowed(None)


def test_the_edge_keeps_each_limit_value_in_its_shape() -> None:
    (box,) = tools.agent_machines(
        {
            "machines": [
                {
                    "limits": [
                        {
                            "kind": "subscription",
                            "since": "2026-12-01T05:55:00+00:00",
                            "resets_at": "soon",
                            "account_masked": "a***@example.com",
                            "lanes": ["lane-1", 7, "ignore <b>"],
                            "error": "raw text",
                        },
                        {"kind": "weekly", "since": "2026-12-01T05:55:00+00:00", "lanes": []},
                        # FLEET-3: sign_in keeps the closed words, sorted.
                        {"kind": "signed_out", "since": "2026-12-01T05:55:00+00:00",
                         "lanes": ["lane-1"], "sign_in": ["metorite", "x", "claude"]},
                    ]
                }
            ]
        }
    )["machines"]
    assert box["limits"] == [
        {
            "kind": "subscription",
            "since": "2026-12-01T05:55:00+00:00",
            "resets_at": None,
            "account_masked": {"untrusted_text": "a***@example.com"},
            "lanes": [{"untrusted_text": "lane-1"}, {"untrusted_text": "ignore <b>"}],
            "sign_in": None,
        },
        {
            "kind": "signed_out",
            "since": "2026-12-01T05:55:00+00:00",
            "resets_at": None,
            "account_masked": None,
            "lanes": [{"untrusted_text": "lane-1"}],
            "sign_in": ["claude", "metorite"],
        },
    ]
    (none,) = tools.agent_machines({"machines": [{"limits": None}]})["machines"]
    assert none["limits"] is None
    items = tools.LIST_AGENT_MACHINES.output_schema["properties"]["machines"]["items"]
    assert "limits" in items["properties"]
    # Flag off: the gateway omits the key, and so does the edge. The schema
    # takes a machine with the key and a machine without it.
    (off,) = tools.agent_machines({"machines": [{}]})["machines"]
    assert "limits" not in off
    assert "limits" not in items["required"] and "host_label" in items["required"]
    jsonschema = pytest.importorskip("jsonschema")
    for row in (box, none, off):
        jsonschema.validate(row, items)


def test_the_wire_words_are_one_list() -> None:
    assert dict(agent_oauth.BOX_LIMIT_PAUSE_WORDS) == {
        "subscription": "usage_limit",
        "api_credits": "credits_out",
        "signed_out": "signed_out",
    }
    assert set(agent_oauth.BOX_LIMIT_PAUSE_WORDS) == set(agent_oauth.BOX_LIMIT_KINDS)
    # FLEET-3 (D5): the order of the words, each kind with its own WHEN, and
    # no ELSE, so an unknown kind never reads as usage_limit.
    assert agent_oauth.BOX_LIMIT_PAUSE_ORDER == ("credits_out", "signed_out", "usage_limit")
    assert set(agent_oauth.BOX_LIMIT_PAUSE_ORDER) == set(
        agent_oauth.BOX_LIMIT_PAUSE_WORDS.values())
    sql = limit_pause.paused_limit_sql("r")
    assert "ELSE" not in sql.upper()
    for kind, word in agent_oauth.BOX_LIMIT_PAUSE_WORDS.items():
        assert f"WHEN '{kind}' THEN '{word}'" in sql, word
        assert kind in agent_oauth.BOX_LIMIT_KINDS


# ── R8: the world ───────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def world():
    """A private promoted catalog, two tenants, members, box connections and
    a project of each member."""
    if not w._URL:
        pytest.skip("TENANT_LADDER_DATABASE_URL unset")
    admin_url = make_url(w._URL)
    dedicated = f"{admin_url.database}_limitalerts"
    _clone_promoted_database(admin_url, dedicated)
    ded_admin_url = admin_url.set(database=dedicated)
    eng = create_engine(ded_admin_url, future=True)
    with create_engine(ded_admin_url, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(
            text(
                f"DO $$ BEGIN IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='{_APP_ROLE}')"
                f" THEN CREATE ROLE {_APP_ROLE} LOGIN; END IF; END $$;"
            )
        )
        alter_role(c, f"ALTER ROLE {_APP_ROLE} WITH LOGIN PASSWORD '{_APP_PW}' "
                "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS INHERIT")
        c.execute(text(f'GRANT CONNECT ON DATABASE "{dedicated}" TO {_APP_ROLE}'))
        c.execute(text(f"GRANT USAGE ON SCHEMA public TO {_APP_ROLE}"))
        c.execute(
            text(
                "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
                f"IN SCHEMA public TO {_APP_ROLE}"
            )
        )
        c.execute(text(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {_APP_ROLE}"))
        c.execute(text(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO {_APP_ROLE}"))

    org_a, org_b = str(uuid.uuid4()), str(uuid.uuid4())
    with eng.begin() as c:
        for oid, slug in ((org_a, "limits-a"), (org_b, "limits-b")):
            c.execute(
                text("INSERT INTO organization (id, slug, display_name) VALUES (:id, :s, :s)"),
                {"id": oid, "s": slug},
            )
    a, b = w._Seeder(eng, org_a), w._Seeder(eng, org_b)
    # OWNER_A is an admin too: the bell of the owner's own box goes once.
    a.member(OWNER_A, ["feature:projects", ADMIN_PERMISSION])
    a.member(MEMBER_A2, ["feature:projects"])
    a.member(ADMIN_A, ["feature:projects", ADMIN_PERMISSION, "data:org:read"])
    a.member(BLIND_A, ["feature:projects", ADMIN_PERMISSION])
    b.member(MEMBER_B, ["feature:projects", ADMIN_PERMISSION])
    runner = (agent_oauth.BOX_RUNNER,)
    read = ("projects:read",)
    ws = SimpleNamespace(
        admin=eng,
        org_a=org_a,
        org_b=org_b,
        c={},
        tok={},
        org={},
        seed={org_a: a, org_b: b},
        project={},
        open={},
    )
    for name, seeder, member, scopes, box in (
        ("box_a", a, OWNER_A, runner, "metorite-home"),
        ("box_a_projects", a, OWNER_A, ("projects:read", "projects:write"), "a-projects"),
        ("box_a2", a, MEMBER_A2, runner, "a2-box"),
        ("box_b", b, MEMBER_B, runner, "b-box"),
        ("read_owner_a", a, OWNER_A, read, None),
        ("oauth_a", a, OWNER_A, ("projects:read", "projects:write"), None),
    ):
        ws.c[name], ws.tok[name] = bh._connection(seeder, member, scopes, box=box, live="1 day")
        ws.org[name] = seeder.org
    for seeder, member in ((a, OWNER_A), (a, MEMBER_A2), (b, MEMBER_B)):
        pid = str(
            seeder.one(
                "INSERT INTO pm_projects (name, status, source, created_by, organization_id,"
                " timezone, owns_statuses) VALUES (:n, 'active', 'manual', :m, CAST(:o AS uuid),"
                " 'UTC', true) RETURNING id",
                n=f"Lane work of {member}",
                m=member,
                o=seeder.org,
            )
        )
        seeder.one(
            "INSERT INTO pm_project_grants (project_id, subject, created_by,"
            " organization_id) VALUES (CAST(:p AS uuid), :s, :s, CAST(:o AS uuid))"
            " RETURNING project_id",
            p=pid,
            s=member,
            o=seeder.org,
        )
        ws.project[member] = pid
        ws.open[member] = seeder.status(pid, "Doing", "in_progress", 0)
    ws.app_dsn = admin_url.set(
        database=dedicated,
        username=_APP_ROLE,
        password=_APP_PW,
    ).render_as_string(hide_password=False)
    yield ws

    eng.dispose()
    w._drop_database(admin_url, dedicated)


@pytest.fixture
def live_app(monkeypatch, world):
    """The real gateway app, with the heartbeat, the runs, the map and the
    limit alerts on, and no machine row, run or bell at the start."""
    from gateway.main import app as gateway_app

    settings = get_settings()
    for name, value in (
        ("agent_access_enabled", True),
        ("agent_access_writes_enabled", True),
        ("agent_access_orgs", "*"),
        ("agent_edge_signing_key", bh.KEY),
        ("agent_edge_signing_key_previous", ""),
        ("agent_issuer", bh.ISSUER),
        ("agent_resource", bh.RESOURCE),
        ("agent_edge_gateway_url", "http://gateway.test"),
        ("agent_box_tokens_enabled", True),
        ("agent_box_health_orgs", "*"),
        ("agent_limit_alerts_orgs", "*"),
        ("agent_account_privacy_orgs", ""),
        ("agent_runs_enabled", True),
        ("agents_view_orgs", "*"),
        ("agent_map_orgs", "*"),
        ("agent_door_apps", ""),
    ):
        monkeypatch.setattr(settings, name, value, raising=False)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", bh.INTERNAL)
    monkeypatch.setenv("IDENTITY_CUTOVER", "1")
    monkeypatch.setenv("ALLOWED_EMAIL_DOMAIN", DOMAIN)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)
    monkeypatch.setattr(access_module, "_tables_missing", False)
    fake = _FakeRedis()
    monkeypatch.setattr(tenant_redis, "get_tenant_redis", lambda **_: TenantRedis(fake))
    invalidate_access()
    with world.admin.begin() as c:
        c.execute(text("DELETE FROM agent_box_health"))
        c.execute(text("DELETE FROM pm_agent_runs"))
        c.execute(text("DELETE FROM pm_notifications"))
    with gateway_client.use_transport(httpx.ASGITransport(app=warm(gateway_app))):
        try:
            yield world
        finally:
            invalidate_access()


@pytest.fixture
async def live(live_app):
    """:func:`live_app`, after one warm-up request to the gateway app."""
    if not getattr(live_app, "warmed", False):
        r = await bh._signed(live_app, "box_a_projects", "GET", "/projects/tree")
        assert r.status_code == 200, r.text
        live_app.warmed = True
    return live_app


def _task(world, member: str) -> str:
    """A task in the project of *member*, which *member* can see."""
    org = world.org_b if member == MEMBER_B else world.org_a
    seeder = world.seed[org]
    return seeder.task(world.project[member], world.open[member], f"Task of {member}")


def _run(
    world,
    member: str,
    *,
    host: str | None = HOST,
    label: str | None = LANE,
    status: str = "in_progress",
    ended_ago_h: float | None = None,
    age_s: int = 0,
    task: str | None = None,
) -> tuple[str, str]:
    """An agent run of *member* on a new task: ``(run_id, task_id)``."""
    org = world.org_b if member == MEMBER_B else world.org_a
    task = task or _task(world, member)
    rid = str(uuid.uuid4())
    via = bh._via(world, "oauth_a")
    with world.admin.begin() as c:
        c.execute(
            text(
                "INSERT INTO pm_agent_runs (id, organization_id, task_id, member_email,"
                " client_via, status, started_by, started_at, last_activity_at, created_at,"
                " ended_at, agent_host, agent_label)"
                " VALUES (CAST(:id AS uuid), CAST(:o AS uuid), CAST(:t AS uuid), :m, :via, :s,"
                " :via, now(), now(), now() - make_interval(secs => :age),"
                " CASE WHEN CAST(:ended AS float) IS NULL THEN NULL"
                "      ELSE now() - make_interval(secs => CAST(:ended AS float) * 3600) END,"
                " :host, :label)"
            ),
            {
                "id": rid,
                "o": org,
                "t": task,
                "m": member,
                "via": via,
                "s": status,
                "age": age_s,
                "ended": ended_ago_h,
                "host": host,
                "label": label,
            },
        )
    return rid, task


async def _report(
    world, name: str, limits: Any = None, *, host_label: str | None = HOST
) -> httpx.Response:
    body: dict[str, Any] = {"sessions": 1}
    if host_label is not None:
        body["host_label"] = host_label
    if limits is not None:
        body["limits"] = limits
    return await bh._post(world, name, body)


def _box(world, name: str) -> Any:
    with world.admin.connect() as c:
        return c.execute(
            text(
                "SELECT limits, limits_at, limits_notified, quota_state FROM agent_box_health"
                " WHERE connection_id = CAST(:c AS uuid)"
            ),
            {"c": world.c[name]},
        ).one()


def _bells(world) -> list[Any]:
    with world.admin.connect() as c:
        return list(
            c.execute(
                text(
                    "SELECT recipient, kind, actor, CAST(task_id AS text) AS task_id, excerpt"
                    " FROM pm_notifications ORDER BY recipient, created_at"
                )
            )
        )


async def _person(world, email: str, path: str) -> httpx.Response:
    return await bh._person_get(world, email, path)


async def _paused(world, run_ids: list[str], org: str) -> dict[str, str]:
    """:func:`limit_pause.paused_of` in a session of *org*, as the app role."""
    from gateway.db import tenant_session

    async def go() -> dict[str, str]:
        async with tenant_session(org) as db:
            return await limit_pause.paused_of(db, run_ids)

    return await bh._in_scope(world, go)


# ── R8: the write and the read ──────────────────────────────────────────────


class TestTheWrite:
    async def test_a_report_stores_the_limits_and_the_read_returns_them(self, live):
        r = await _report(live, "box_a", [_limit(), _limit("api_credits", lanes=["lane-2"])])
        assert r.status_code == 200, r.text
        row = _box(live, "box_a")
        assert [i["kind"] for i in row.limits] == ["api_credits", "subscription"]
        read = {
            "kind": "subscription",
            "since": "2026-12-01T05:55:00+00:00",
            "resets_at": "2026-12-01T09:30:00+00:00",
            "account_masked": "a***@example.com",
            "lanes": [LANE],
        }
        seen = row.limits[1].pop(box_health.LIMIT_SEEN_KEY)
        assert row.limits[1] == read and seen == row.limits[0][box_health.LIMIT_SEEN_KEY]
        assert row.limits_at is not None
        boxes = bh._boxes(await _person(live, OWNER_A, MACHINES))
        # The read never shows the server key `seen_at`. FLEET-3: it sends
        # `sign_in`, null for a kind that is not signed_out.
        assert boxes[live.c["box_a"]]["limits"][1] == {**read, "sign_in": None}
        # MCP read: the same limits, each text of the box as untrusted text.
        out = bh._ok(await bh._call(live, "read_owner_a", "list_agent_machines"))
        (mine,) = [m for m in out["machines"] if m["connection_id"] == live.c["box_a"]]
        assert mine["limits"][1]["lanes"] == [{"untrusted_text": LANE}]

    @pytest.mark.parametrize("bad", BAD_LIMITS[:6])
    async def test_the_route_answers_422_and_writes_nothing(self, live, bad):
        r = await bh._post(live, "box_a", {"limits": bad})
        assert r.status_code == 422, r.text
        with live.admin.connect() as c:
            assert c.execute(text("SELECT count(*) FROM agent_box_health")).scalar() == 0

    @pytest.mark.parametrize("bad", EDGE_TIMES)
    async def test_a_time_at_the_calendar_edge_is_422_never_500(self, live, bad):
        """Review P2 c. The route answers 422 and writes nothing, and the
        real edge refuses the same time with its tool error."""
        r = await bh._post(live, "box_a", {"limits": bad})
        assert r.status_code == 422, r.text
        with live.admin.connect() as c:
            assert c.execute(text("SELECT count(*) FROM agent_box_health")).scalar() == 0
        msg = bh._error(await bh._call(live, "box_a", limits=bad))
        assert msg == tools.TEXT_BOX_LIMITS_REFUSED

    async def test_a_report_through_the_real_edge_stores_the_limits(self, live):
        bh._ok(await bh._call(live, "box_a", host_label=HOST, limits=[_limit()]))
        assert [i["kind"] for i in _box(live, "box_a").limits] == ["subscription"]
        msg = bh._error(
            await bh._call(live, "box_a", limits=[{**_limit(), "lanes": ["a\U000e0001b"]}])
        )
        assert msg == tools.TEXT_BOX_LIMITS_REFUSED

    async def test_a_report_without_limits_keeps_all_three(self, live):
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        before = _box(live, "box_a")
        assert before.limits_notified == {"subscription": "2026-12-01T05:55:00+00:00"}
        await _report(live, "box_a")
        after = _box(live, "box_a")
        assert (after.limits, after.limits_at, after.limits_notified) == (
            before.limits,
            before.limits_at,
            before.limits_notified,
        )

    async def test_the_flag_off_clears_the_three_columns(self, live, monkeypatch):
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert _box(live, "box_a").limits_notified
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", live.org_b)
        await _report(live, "box_a", [_limit()])
        row = _box(live, "box_a")
        assert (row.limits, row.limits_at, row.limits_notified) == (None, None, None)
        # Flag off: the read and the MCP read omit the key on each machine.
        boxes = bh._boxes(await _person(live, OWNER_A, MACHINES))
        assert "limits" not in boxes[live.c["box_a"]]
        out = bh._ok(await bh._call(live, "read_owner_a", "list_agent_machines"))
        assert out["machines"] and all("limits" not in m for m in out["machines"])

    async def test_the_flag_on_read_sends_a_list_or_null(self, live):
        await _report(live, "box_a", [_limit()])
        await _report(live, "box_a2", host_label="a2")
        boxes = bh._boxes(await _person(live, ADMIN_A, MACHINES))
        assert boxes[live.c["box_a"]]["limits"][0]["kind"] == "subscription"
        assert "limits" in boxes[live.c["box_a2"]] and boxes[live.c["box_a2"]]["limits"] is None
        out = bh._ok(await bh._call(live, "read_owner_a", "list_agent_machines"))
        assert out["machines"] and all("limits" in m for m in out["machines"])

    async def test_the_server_keeps_the_first_time_it_saw_a_kind(self, live):
        """F1. ``seen_at`` is the clock of the server when it first stored a
        kind. A box that moves ``since``, also into the future, keeps it."""
        await _report(live, "box_a", [_limit()])
        first = _box(live, "box_a").limits[0][box_health.LIMIT_SEEN_KEY]
        await _report(live, "box_a", [_limit(since="2030-01-01T00:00:00Z")])
        again = _box(live, "box_a").limits[0]
        assert again["since"] == "2030-01-01T00:00:00+00:00"
        assert again[box_health.LIMIT_SEEN_KEY] == first
        # A kind that leaves and comes back is a new incident, with a new time.
        await _report(live, "box_a", [])
        with live.admin.begin() as c:
            c.execute(
                text("UPDATE agent_box_health SET limits = CAST(:l AS jsonb)"),
                {"l": json.dumps([{**_limit(), box_health.LIMIT_SEEN_KEY: "bad"}])},
            )
        await _report(live, "box_a", [_limit()])
        fixed = _box(live, "box_a").limits[0][box_health.LIMIT_SEEN_KEY]
        assert fixed != "bad" and box_health.limit_time(fixed)

    async def test_a_stale_limit_shows_nothing(self, live):
        rid, _ = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert await _paused(live, [rid], live.org_a) == {rid: "usage_limit"}
        with live.admin.begin() as c:
            c.execute(
                text("UPDATE agent_box_health SET limits_at = now() - make_interval(secs => :s)"),
                {"s": agent_oauth.BOX_LIMIT_FRESH_S + 5},
            )
        assert await _paused(live, [rid], live.org_a) == {}
        boxes = bh._boxes(await _person(live, OWNER_A, MACHINES))
        assert boxes[live.c["box_a"]]["limits"] is None

    async def test_an_open_limit_on_org_b_never_shows_in_org_a(self, live):
        await _report(live, "box_b", [_limit()])
        boxes = bh._boxes(await _person(live, ADMIN_A, MACHINES))
        assert live.c["box_b"] not in boxes


# ── R8: the paused field (rules 4 to 7) ─────────────────────────────────────


class TestThePausedField:
    async def test_the_paused_field_for_two_orgs_and_two_members(self, live):
        mine, mine_task = _run(live, OWNER_A, host=" vj pc ", label="LANE-1 ")
        other_lane, _ = _run(live, OWNER_A, label="lane-2")
        other_host, _ = _run(live, OWNER_A, host="metorite-home")
        no_label, _ = _run(live, OWNER_A, label=None)
        awaiting, _ = _run(live, OWNER_A, status="awaiting")
        ended, _ = _run(live, OWNER_A, status="completed", ended_ago_h=1)
        second, _ = _run(live, MEMBER_A2)
        org_b, _ = _run(live, MEMBER_B)
        await _report(live, "box_a", [_limit(), _limit("api_credits", lanes=["lane-9"])])
        await _report(live, "box_a2", [])
        await _report(live, "box_b", [])
        assert await _paused(
            live, [mine, other_lane, other_host, no_label, awaiting, ended, second], live.org_a
        ) == {mine: "usage_limit", awaiting: "usage_limit"}
        assert await _paused(live, [org_b, mine], live.org_b) == {}
        # The runs wire of a task: the field, only while the flag is on.
        r = await _person(live, OWNER_A, f"/projects/tasks/{mine_task}/agent-runs")
        assert r.status_code == 200, r.text
        (run,) = r.json()["runs"] if "runs" in r.json() else r.json()["rows"]
        assert run["id"] == mine and run["paused_limit"] == "usage_limit"

    async def test_the_task_rows_carry_the_chip_facts(self, live, monkeypatch):
        """FLEET-4: the single read and the list give the word and the future
        reset to a viewer who sees the task, and they clear on recovery."""
        _, task = _run(live, OWNER_A)
        _, idle = _run(live, OWNER_A, label="lane-2")
        ahead = (datetime.now(UTC) + timedelta(hours=3)).replace(microsecond=0)
        stamp = ahead.isoformat().replace("+00:00", "Z")
        path = f"/projects/tasks/{task}"
        listing = f"/projects/tasks?project_id={live.project[OWNER_A]}"

        async def facts() -> tuple[Any, Any]:
            one = await _person(live, OWNER_A, path)
            assert one.status_code == 200, one.text
            page = await _person(live, OWNER_A, listing)
            assert page.status_code == 200, page.text
            rows = {r["id"]: r for r in page.json()["rows"]}
            got = (one.json().get("paused_limit"), one.json().get("paused_resets_at"))
            assert (rows[task].get("paused_limit"), rows[task].get("paused_resets_at")) == got
            assert rows[idle].get("paused_limit") is None
            return got

        await _report(live, "box_a", [_limit(resets_at=stamp)])
        word, resets = await facts()
        assert word == "usage_limit"
        assert datetime.fromisoformat(resets.replace("Z", "+00:00")) == ahead
        runs = await _person(live, OWNER_A, f"{path}/agent-runs")
        (run,) = runs.json()["runs"] if "runs" in runs.json() else runs.json()["rows"]
        assert (run["paused_limit"], run["paused_resets_at"]) == (word, resets)
        # A reset that passed is no promise. Credits have no reset.
        await _report(live, "box_a", [_limit(resets_at="2026-01-01T00:00:00Z")])
        assert await facts() == ("usage_limit", None)
        await _report(live, "box_a", [_limit("api_credits", resets_at=stamp)])
        assert await facts() == ("credits_out", None)
        # The run resumes: the next report holds no limit.
        await _report(live, "box_a", [])
        assert await facts() == (None, None)
        await _report(live, "box_a", [_limit()])
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        off = (await _person(live, OWNER_A, path)).json()
        assert "paused_limit" not in off and "paused_resets_at" not in off

    async def test_credits_win_when_both_kinds_match(self, live):
        rid, _ = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit(), _limit("api_credits")])
        assert await _paused(live, [rid], live.org_a) == {rid: "credits_out"}

    async def test_the_member_of_the_box_must_be_the_member_of_the_run(self, live):
        """MEMBER_A2 reports the same host and lane: OWNER_A's run stays
        unpaused, and so does the run of org B with the same names."""
        rid, _ = _run(live, OWNER_A)
        org_b, _ = _run(live, MEMBER_B)
        await _report(live, "box_a2", [_limit()])
        assert await _paused(live, [rid], live.org_a) == {}
        assert await _paused(live, [org_b], live.org_b) == {}
        await _report(live, "box_b", [_limit()])
        assert await _paused(live, [org_b], live.org_b) == {org_b: "usage_limit"}
        assert await _paused(live, [rid], live.org_a) == {}

    async def test_the_map_session_node_carries_the_field(self, live, monkeypatch):
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        r = await _person(live, OWNER_A, "/projects/agents/overview?shape=map")
        assert r.status_code == 200, r.text
        (node,) = r.json()["sessions"]
        assert node["paused_limit"] == "usage_limit"
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        r = await _person(live, OWNER_A, "/projects/agents/overview?shape=map")
        (node,) = r.json()["sessions"]
        assert "paused_limit" not in node

    @pytest.mark.parametrize("extra", ["&detail=summary", "&detail=tree"])
    async def test_the_summary_and_the_tree_carry_the_field(self, live, monkeypatch, extra):
        monkeypatch.setattr(get_settings(), "agent_lenses_orgs", "*", raising=False)
        _run(live, OWNER_A)
        _run(live, OWNER_A, label="lane-2")
        await _report(live, "box_a", [_limit()])
        path = "/projects/agents/overview?shape=map" + extra
        r = await _person(live, OWNER_A, path)
        assert r.status_code == 200, r.text
        words = sorted((n["name"], n["paused_limit"]) for n in r.json()["sessions"])
        assert words == [(LANE, "usage_limit"), ("lane-2", None)]
        # The edge map tool reads the full map: it keeps the pinned keys only,
        # and its output schema takes the answer.
        out = bh._ok(await bh._call(live, "read_owner_a", "get_agent_map"))
        assert out["sessions"] and all("paused_limit" not in n for n in out["sessions"])
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        r = await _person(live, OWNER_A, path)
        assert r.json()["sessions"] and all("paused_limit" not in n for n in r.json()["sessions"])

    async def test_the_session_read_carries_the_field(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_lenses_orgs", "*", raising=False)
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit("api_credits")])
        summary = await _person(live, OWNER_A, "/projects/agents/overview?shape=map&detail=summary")
        (node,) = summary.json()["sessions"]
        path = f"/projects/agents/overview?shape=map&session={node['id']}"
        r = await _person(live, OWNER_A, path)
        assert r.status_code == 200, r.text
        (one,) = r.json()["sessions"]
        assert one["paused_limit"] == "credits_out"
        # The member of org B and another member of org A never see the node.
        other = await _person(live, MEMBER_A2, path)
        assert other.status_code == 200 and other.json()["sessions"] == []
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        r = await _person(live, OWNER_A, path)
        (one,) = r.json()["sessions"]
        assert "paused_limit" not in one

    async def test_the_flag_off_wire_has_no_field(self, live, monkeypatch):
        _, task = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        r = await _person(live, OWNER_A, f"/projects/tasks/{task}/agent-runs")
        body = r.json()
        (run,) = body["runs"] if "runs" in body else body["rows"]
        assert "paused_limit" not in run

    async def test_the_shared_label_pairs(self, live):
        """Rule 5: the trim and the fold of the server match, on the list
        that the host-chip match reads too."""
        pairs = json.loads(_PAIRS.read_text(encoding="utf-8"))["pairs"]
        assert pairs
        sql = (
            "SELECT "
            + limit_pause.limit_match_sql("r", "CAST(:lanes AS jsonb)", "CAST(:host AS text)")
            + " AS hit FROM (SELECT CAST(:a AS text) AS agent_host,"
            " CAST(:a AS text) AS agent_label) r"
        )
        with live.admin.connect() as c:
            for pair in pairs:
                hit = c.execute(
                    text(sql), {"a": pair["a"], "host": pair["b"], "lanes": json.dumps([pair["b"]])}
                ).scalar()
                assert bool(hit) is pair["match"], pair


# ── R8: one bell for each incident ──────────────────────────────────────────


class TestOneBell:
    async def test_one_bell_for_each_incident(self, live):
        """The member and each admin who can see a task get ONE bell. The
        owner of the box is an admin too, and still gets one. An admin who
        sees no task gets none. A report with the same ``since`` sends no
        second bell. A new ``since`` is a new incident."""
        _, old_task = _run(live, OWNER_A, age_s=60)
        _, new_task = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        bells = _bells(live)
        assert sorted(b.recipient for b in bells) == [ADMIN_A, OWNER_A]
        assert {(b.kind, b.actor) for b in bells} == {("nudge", box_health.LIMIT_ACTOR)}
        # The newest matched run gives the task.
        assert {b.task_id for b in bells} == {new_task} and old_task != new_task
        assert "a***@example.com" in bells[0].excerpt and HOST in bells[0].excerpt
        await _report(live, "box_a", [_limit()])
        await _report(live, "box_a", [_limit()])
        assert len(_bells(live)) == 2
        await _report(live, "box_a", [_limit(since="2026-12-01T12:00:00Z")])
        assert len(_bells(live)) == 4

    async def test_the_bell_of_another_member_reaches_that_member(self, live):
        _run(live, MEMBER_A2)
        await _report(live, "box_a2", [_limit()])
        assert sorted(b.recipient for b in _bells(live)) == [ADMIN_A, MEMBER_A2]

    async def test_two_concurrent_first_reports_send_one_bell(self, live):
        _run(live, OWNER_A)
        for round_no in range(5):
            with live.admin.begin() as c:
                c.execute(text("DELETE FROM agent_box_health"))
                c.execute(text("DELETE FROM pm_notifications"))
            since = (datetime(2026, 12, 1, 6, tzinfo=UTC) + timedelta(minutes=round_no)).isoformat()
            first, second = await asyncio.gather(
                _report(live, "box_a", [_limit(since=since)]),
                _report(live, "box_a", [_limit(since=since)]),
            )
            assert first.status_code == second.status_code == 200, (first.text, second.text)
            assert sorted(b.recipient for b in _bells(live)) == [ADMIN_A, OWNER_A], round_no

    async def test_no_run_means_no_bell_and_a_later_report_sends_it(self, live):
        await _report(live, "box_a", [_limit()])
        assert _bells(live) == [] and _box(live, "box_a").limits_notified == {}
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert len(_bells(live)) == 2

    async def test_the_recovery_sends_one_back_bell(self, live):
        _run(live, OWNER_A, status="completed", ended_ago_h=0)
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert len(_bells(live)) == 2
        with live.admin.begin() as c:
            c.execute(
                text(
                    "UPDATE pm_agent_runs SET status = 'completed',"
                    " ended_at = now() WHERE status = 'in_progress'"
                )
            )
        await _report(live, "box_a", [])
        bells = _bells(live)
        backs = [b for b in bells if "again" in b.excerpt]
        assert sorted(b.recipient for b in backs) == [ADMIN_A, OWNER_A]
        assert _box(live, "box_a").limits_notified == {}
        await _report(live, "box_a", [])
        assert len(_bells(live)) == len(bells)

    async def test_a_parallel_report_never_drops_a_kind_without_a_back_bell(
        self, live, monkeypatch
    ):
        """F3. The read that decides ``need`` takes no lock. A parallel report
        can write ``limits_notified`` after it. Then a report with no limit
        has no recipients, and the kind must stay, so a later report sends
        the "back" bell."""
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert len(_bells(live)) == 2
        real = box_health._stored_notified
        stale = AsyncMock(return_value={})
        monkeypatch.setattr(box_health, "_stored_notified", stale)
        await _report(live, "box_a", [])
        assert stale.await_count == 1
        assert _box(live, "box_a").limits_notified == {
            "subscription": "2026-12-01T05:55:00+00:00",
            box_health.LIMIT_HELD_LANES_KEY: {"subscription": [LANE]},
        }
        assert len(_bells(live)) == 2
        monkeypatch.setattr(box_health, "_stored_notified", real)
        await _report(live, "box_a", [])
        backs = [b for b in _bells(live) if "again" in b.excerpt]
        assert sorted(b.recipient for b in backs) == [ADMIN_A, OWNER_A]
        assert _box(live, "box_a").limits_notified == {}

    async def test_a_repeat_report_asks_for_no_recipients(self, live, monkeypatch):
        """Review P2 a. The route asks ``provider_alerts.recipients`` only
        when a bell may be due: a new kind, a new ``since``, or a kind that
        left or waits on its "back" bell. A repeat report asks zero times."""
        from gateway import provider_alerts

        real = provider_alerts.recipients
        calls: list[str] = []

        async def counted(org: str) -> list[str]:
            calls.append(org)
            return await real(org)

        monkeypatch.setattr(provider_alerts, "recipients", counted)
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        assert len(calls) == 1 and len(_bells(live)) == 2
        for _ in range(3):
            await _report(live, "box_a", [_limit()])
        assert len(calls) == 1 and len(_bells(live)) == 2
        # No limit before and none now: no recipients either.
        await _report(live, "box_a2", [])
        assert len(calls) == 1
        # A new `since` is a new incident, so the route asks again.
        await _report(live, "box_a", [_limit(since="2026-12-01T12:00:00Z")])
        assert len(calls) == 2 and len(_bells(live)) == 4
        # The kind leaves: the route asks once, and sends the "back" bell.
        await _report(live, "box_a", [])
        assert len(calls) == 3
        assert len([b for b in _bells(live) if "again" in b.excerpt]) == 2
        await _report(live, "box_a", [])
        assert len(calls) == 3

    async def test_a_kind_that_waits_on_its_back_bell_asks_for_recipients(self, live, monkeypatch):
        """Review P2 a with F3. A notified kind that left with no "back" bell
        stays in ``limits_notified``. Each later report asks for recipients
        until the "back" bell goes, also a report with the same open kinds."""
        from gateway import provider_alerts

        real = provider_alerts.recipients
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        # A fault of the recipient read keeps the kind, with its lanes.
        broken = AsyncMock(side_effect=RuntimeError("down"))
        monkeypatch.setattr(provider_alerts, "recipients", broken)
        await _report(live, "box_a", [])
        assert broken.await_count == 1
        assert _box(live, "box_a").limits_notified[box_health.LIMIT_HELD_LANES_KEY] == {
            "subscription": [LANE]
        }
        calls: list[str] = []

        async def counted(org: str) -> list[str]:
            calls.append(org)
            return await real(org)

        monkeypatch.setattr(provider_alerts, "recipients", counted)
        await _report(live, "box_a", [])
        assert len(calls) == 1
        assert sorted(b.recipient for b in _bells(live) if "again" in b.excerpt) == [
            ADMIN_A,
            OWNER_A,
        ]
        assert _box(live, "box_a").limits_notified == {}

    async def test_the_bell_holds_no_raw_address_and_no_error_text(self, live):
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit("api_credits", account_masked=None)])
        (one, _) = _bells(live)
        assert "an unknown account" in one.excerpt and "@" not in one.excerpt


# ── R8: the bell and the privacy flag (FORGE-W10b, task 6154) ──────────────

#: The masked name of :func:`_limit`.
MASKED = "a***@example.com"


def _excerpts(world) -> dict[str, list[str]]:
    """The excerpt of each bell, by recipient."""
    out: dict[str, list[str]] = {}
    for bell in _bells(world):
        out.setdefault(bell.recipient, []).append(bell.excerpt)
    return out


class TestTheBellPrivacy:
    async def test_the_flag_on_bell_of_an_admin_names_no_account(self, live, monkeypatch):
        """Flag on both orgs. The member of the box gets the masked name. The
        admin gets the machine, the reset time and the stop words, with no
        name and no address. Each kind keeps the rule."""
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs",
                            f"{live.org_a}, {live.org_b}")
        _run(live, MEMBER_A2)
        await _report(live, "box_a2", [_limit(), SIGNED_OUT, _limit("api_credits")])
        got = _excerpts(live)
        assert sorted(got) == [ADMIN_A, MEMBER_A2]
        assert len(got[ADMIN_A]) == len(got[MEMBER_A2]) == 3
        for one in got[MEMBER_A2]:
            assert MASKED in one and HOST in one
        for one in got[ADMIN_A]:
            assert MASKED not in one and "@" not in one and "a***" not in one
            assert HOST in one and "The agents of its lanes wait." in one
        assert any("reached its limit" in one and "resets at 09:30 UTC" in one
                   for one in got[ADMIN_A])
        assert any("Claude login on VJ PC expired" in one for one in got[ADMIN_A])

    async def test_the_person_of_the_box_who_is_an_admin_still_reads_the_name(
        self, live, monkeypatch
    ):
        """OWNER_A is the person of ``box_a`` and an admin too. The person
        wins, so the one bell of OWNER_A names the account."""
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "*")
        _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        got = _excerpts(live)
        assert sorted(got) == [ADMIN_A, OWNER_A]
        assert MASKED in got[OWNER_A][0]
        assert MASKED not in got[ADMIN_A][0] and "@" not in got[ADMIN_A][0]

    async def test_the_flag_off_bells_name_the_account_for_both(self, live):
        _run(live, MEMBER_A2)
        await _report(live, "box_a2", [_limit()])
        got = _excerpts(live)
        assert sorted(got) == [ADMIN_A, MEMBER_A2]
        assert got[ADMIN_A] == got[MEMBER_A2] == [box_health._bell_text(_limit(), HOST)]

    async def test_the_flag_on_another_org_changes_nothing(self, live, monkeypatch):
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", live.org_b)
        _run(live, MEMBER_A2)
        await _report(live, "box_a2", [_limit()])
        got = _excerpts(live)
        assert got[ADMIN_A] == got[MEMBER_A2] == [box_health._bell_text(_limit(), HOST)]

    async def test_a_flag_flip_sends_no_second_bell(self, live, monkeypatch):
        """The rule changes only the text. The key of each incident stays, so
        a flip with the same open limit sends nothing new."""
        _run(live, MEMBER_A2)
        await _report(live, "box_a2", [_limit()])
        assert len(_bells(live)) == 2
        monkeypatch.setattr(get_settings(), "agent_account_privacy_orgs", "*")
        await _report(live, "box_a2", [_limit()])
        assert len(_bells(live)) == 2
        await _report(live, "box_a2", [])
        backs = [b for b in _bells(live) if "again" in b.excerpt]
        assert sorted(b.recipient for b in backs) == [ADMIN_A, MEMBER_A2]
        assert all("@" not in b.excerpt for b in backs)


# ── R8: the kind signed_out (FLEET-3, task 5083, D252) ──────────────────────


class TestSignedOut:
    async def test_a_signed_out_run_reads_signed_out_and_the_read_names_the_sign_in(self, live):
        """Acceptance 3. The run reads ``signed_out``, and the machine read
        and the MCP read carry ``sign_in``."""
        rid, task = _run(live, OWNER_A)
        r = await _report(live, "box_a", [SIGNED_OUT])
        assert r.status_code == 200, r.text
        assert await _paused(live, [rid], live.org_a) == {rid: "signed_out"}
        r = await _person(live, OWNER_A, f"/projects/tasks/{task}/agent-runs")
        body = r.json()
        (run,) = body["runs"] if "runs" in body else body["rows"]
        assert run["paused_limit"] == "signed_out"
        r = await _person(live, OWNER_A, "/projects/agents/overview?shape=map")
        (node,) = r.json()["sessions"]
        assert node["paused_limit"] == "signed_out"
        boxes = bh._boxes(await _person(live, OWNER_A, MACHINES))
        (item,) = boxes[live.c["box_a"]]["limits"]
        assert item["kind"] == "signed_out" and item["sign_in"] == ["claude"]
        assert item["resets_at"] is None
        out = bh._ok(await bh._call(live, "read_owner_a", "list_agent_machines"))
        (mine,) = [m for m in out["machines"] if m["connection_id"] == live.c["box_a"]]
        assert mine["limits"][0]["sign_in"] == ["claude"]

    async def test_the_order_of_the_three_words(self, live):
        """D5. credits_out, then signed_out, then usage_limit."""
        rid, _ = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit(), SIGNED_OUT])
        assert await _paused(live, [rid], live.org_a) == {rid: "signed_out"}
        await _report(live, "box_a", [_limit(), SIGNED_OUT, _limit("api_credits")])
        assert await _paused(live, [rid], live.org_a) == {rid: "credits_out"}
        assert len(_box(live, "box_a").limits) == 3

    async def test_an_unknown_stored_kind_never_reads_as_usage_limit(self, live):
        """D5. No ELSE: a kind outside the closed list matches nothing."""
        rid, _ = _run(live, OWNER_A)
        await _report(live, "box_a", [_limit()])
        with live.admin.begin() as c:
            c.execute(
                text("UPDATE agent_box_health SET limits = CAST(:l AS jsonb)"),
                {"l": json.dumps([{**_limit(), "kind": "weekly"}])},
            )
        assert await _paused(live, [rid], live.org_a) == {}

    async def test_one_bell_for_each_incident_and_a_sub_kind_change_sends_none(self, live):
        """Acceptance 4 and D8. One bell for the member (and each admin who
        can see the task). A repeat report sends none. A change of
        ``sign_in`` with the same ``since`` sends none. The recovery sends one
        "back" bell."""
        _, task = _run(live, OWNER_A)
        await _report(live, "box_a", [SIGNED_OUT])
        bells = _bells(live)
        assert sorted(b.recipient for b in bells) == [ADMIN_A, OWNER_A]
        assert [b.recipient for b in bells].count(OWNER_A) == 1
        assert {b.task_id for b in bells} == {task}
        assert all("Claude login of a***@example.com expired" in b.excerpt for b in bells)
        await _report(live, "box_a", [SIGNED_OUT])
        await _report(live, "box_a", [{**SIGNED_OUT, "sign_in": ["claude", "metorite"]}])
        assert len(_bells(live)) == 2
        await _report(live, "box_a", [])
        backs = [b for b in _bells(live) if "signed in again" in b.excerpt]
        assert sorted(b.recipient for b in backs) == [ADMIN_A, OWNER_A]
        await _report(live, "box_a", [])
        assert len(_bells(live)) == 4

    async def test_a_report_of_org_a_reaches_no_row_and_no_bell_of_org_b(self, live):
        """Acceptance 5. The same host and lane in org B: no run of org B
        reads signed_out, and no bell goes to org B."""
        a_run, _ = _run(live, OWNER_A)
        b_run, _ = _run(live, MEMBER_B)
        await _report(live, "box_a", [SIGNED_OUT])
        await _report(live, "box_b", [])
        assert await _paused(live, [a_run], live.org_a) == {a_run: "signed_out"}
        assert await _paused(live, [b_run], live.org_b) == {}
        assert await _paused(live, [a_run], live.org_b) == {}
        assert MEMBER_B not in {b.recipient for b in _bells(live)}
        with live.admin.connect() as c:
            orgs = c.execute(text(
                "SELECT DISTINCT CAST(organization_id AS text) FROM pm_notifications")).all()
        assert [o[0] for o in orgs] == [live.org_a]

    async def test_the_flag_off_clears_a_signed_out_limit_and_sends_no_word(
        self, live, monkeypatch
    ):
        """Acceptance 6, pinned for the new kind."""
        _, task = _run(live, OWNER_A)
        await _report(live, "box_a", [SIGNED_OUT])
        monkeypatch.setattr(get_settings(), "agent_limit_alerts_orgs", "")
        await _report(live, "box_a", [SIGNED_OUT])
        row = _box(live, "box_a")
        assert (row.limits, row.limits_at, row.limits_notified) == (None, None, None)
        r = await _person(live, OWNER_A, f"/projects/tasks/{task}/agent-runs")
        body = r.json()
        (run,) = body["runs"] if "runs" in body else body["rows"]
        assert "paused_limit" not in run
        r = await _person(live, OWNER_A, "/projects/agents/overview?shape=map")
        (node,) = r.json()["sessions"]
        assert "paused_limit" not in node
