"""How many people of a customer used AI, for our staff. USG-1 (task 7034).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.1, §6 and §10 USG-1.

The failure modes:

  1. **The answer holds a person or the text of a customer.** An address, a
     name, an id, or the name of an app in ``module_slug``.
  2. **Automatic work counts as a person.** ``job_member_scope`` proves the
     member of a mail rule and of a brief too, so the proof is not enough.
  3. **Our own staff count as use of the customer.**
  4. **One person counts twice**, by two spellings or in two of their own apps.
  5. **A day from before migration 045 reads as 0**, or half a day reads as a
     full one. Nobody recorded the proof there.
  6. **Off and "no such customer" look alike**, so the page guesses.
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import apply_ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
_ROOT = pathlib.Path(__file__).resolve().parents[2]

r8 = pytest.mark.skipif(
    not _URL, reason="R8 requires a REAL Postgres; set CUSTOMER_CONSOLE_DATABASE_URL"
)

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}
IST = ZoneInfo("Asia/Kolkata")
PATH = "/admin/usage/people"
STATUS = "/admin/usage/status"


def test_the_module_keys_are_the_shell_manifests():
    """The Console holds a copy, so a new manifest must reach it."""
    from customer_console.usage_keys import CUSTOM_APP, MODULE_KEYS

    folder = _ROOT / "packages/acb_common/acb_common/app_manifests/shell"
    ids = {json.loads(f.read_text(encoding="utf-8"))["id"] for f in folder.glob("*.json")}
    assert len(ids) > 20
    assert ids | {CUSTOM_APP} == MODULE_KEYS


#: The agent, the module, and how many people the row counts.
AGENTS = [
    # A chat turn reports the name of its agent.
    ("orchestrator", "chat", 1),
    ("email-assistant", "email", 1),
    ("CRM Assistant", "crm", 1),
    # A member may name an agent like ours, and it reports `agent:<name>`.
    ("agent:email.rule_match", "email", 1),
    ("agent:email.automation", "email", 1),
    # A dot is no proof: this is not the shape of our own names.
    ("sales-bot.v2", "crm", 1),
    # A person in an app that a customer made, with the backstop name.
    ("app:acme-payroll.automation", "app:acme-payroll", 1),
    # Only a real module makes the backstop name, so this is a member's agent.
    ("sales-team.automation", "crm", 1),
    # The buttons that only a signed-in person can press.
    ("chat.direct", "chat", 1),
    ("chat.voice", "chat", 1),
    ("crm.value_groups", "crm", 1),
    ("projects.rules_propose", "projects", 1),
    # A background path can cause each of these.
    ("team_chats.voice", "team-chats", 0),
    ("email.compose_assist", "email", 1),
    ("integrations.discover", "integrations", 0),
    ("chat.analyze_image", "chat", 0),
    ("chat.compact", "chat", 0),
    ("email.automation", "email", 0),
    ("email.rule_match", "email", 0),
    ("auto.headless", "auto", 0),
    ("workflows.automation", "workflows", 0),
    ("brief.automation", "brief", 0),
    ("team-chats.automation", "team-chats", 0),
    ("company-map.automation", "company-map", 0),
    (None, "chat", 0),
    ("", "chat", 0),
    ("  ", "chat", 0),
]


def test_the_shape_of_our_names_is_the_shape_of_acb_common():
    """The pattern is a copy of the rule of ``acb_common``. Hold the two together."""
    from acb_common._log import AUTOMATION_AGENT_RE, attributed_agent, chat_agent_label
    from customer_console.usage_keys import AUTOMATIC_AGENT, CUSTOM_APP, MODULE_KEYS

    for module in MODULE_KEYS - {CUSTOM_APP}:
        assert re.search(AUTOMATIC_AGENT, attributed_agent({}, module)), module
    for agent, _module, _counts in AGENTS:
        if not (agent or "").strip() or agent.endswith(".automation"):
            continue
        ours = bool(AUTOMATION_AGENT_RE.fullmatch(agent))
        assert bool(re.search(AUTOMATIC_AGENT, agent)) == ours, agent
        if ours:
            assert not re.search(AUTOMATIC_AGENT, chat_agent_label(agent)), agent


#: Where the code writes each name, and the words that prove a signed-in person.
_GW = "apps/services/gateway/gateway/"
PERSON_PROOF = {
    "chat.direct": ({_GW + "routes/chat_helper.py"},
                    r"feature=STREAM_FEATURE", r'"/helper-stream"\)\n.*?get_current_user'),
    "chat.voice": ({_GW + "routes/chat_transcribe.py"},
                   r'agent="chat\.voice"', r'post\("/transcribe".*?get_current_user'),
    "crm.value_groups": ({_GW + "routes/crm/value_groups.py", _GW + "decide_features.py"},
                         r"payer\(FEATURE", r'"/value-groups/suggest".*?get_current_user'),
    # Both doors of "Draft with AI", and one model step behind them.
    "email.compose_assist": ({_GW + "routes/email/automation/drafting.py"},
                             r"await _llm_compose_assist\(",
                             r'"/compose-assist"\)\n.*?get_current_user.*?"/compose-assist/stream"\)\n.*?get_current_user'),
    "projects.rules_propose": ({_GW + "routes/project_rules_propose.py"},
                               r"feature=FEATURE", r'/propose"\)\n.*?get_current_user.*?_refuse_agent'),
}


def test_a_person_feature_is_still_the_act_of_a_signed_in_person():
    """A name that is gone, that a second file writes, or that an agent tool or
    a job can reach, must leave ``PERSON_FEATURES``."""
    from customer_console.usage_keys import AUTOMATIC_AGENT, PERSON_FEATURES

    assert set(PERSON_PROOF) == PERSON_FEATURES
    code = {
        str(f.relative_to(_ROOT)): f.read_text(encoding="utf-8")
        for top in ("apps", "packages") for f in (_ROOT / top).rglob("*.py")
        if not {"tests", "node_modules", ".venv", "customer_console"} & set(f.parts)
    }
    for name, (files, call, door) in PERSON_PROOF.items():
        assert re.search(AUTOMATIC_AGENT, name), f"{name} needs no entry"
        assert {f for f, src in code.items() if f'"{name}"' in src} == files, name
        src = code[min(files, key=lambda f: "decide_features" in f)]
        assert len(re.findall(call, src)) == 1, f"{name} has another caller"
        assert re.search(door, src, re.S), f"{name} lost its signed-in door"
    # No agent tool and no job of ours calls the four doors.
    doors = ("/chat/helper-stream", "/chat/transcribe", "/value-groups/suggest", "/project-rules/projects")
    allowed = ("chat_parity.py", "app_manifests", "/routes/")
    for f, src in code.items():
        if not any(a in f for a in allowed):
            assert not [d for d in doors if f'"{d}' in src], f


@pytest.fixture(scope="module")
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db(_schema):
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("OPERATOR_USAGE", "1")
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def org(db) -> str:
    slug = f"kite-{uuid.uuid4().hex[:8]}"
    with db.begin() as c:
        c.execute(text("INSERT INTO organization (slug, name) VALUES (:s, 'Kite Works')"),
                  {"s": slug})
    return slug


def _call(db, slug: str, email: str | None, *, module: str | None = "chat",
          agent: str | None = "orchestrator", proven: bool | None = True, at: datetime | None = None,
          refused: str | None = None) -> None:
    with db.begin() as c:
        c.execute(
            text(
                "INSERT INTO usage_event (organization_id, request_id, user_email, "
                "module_slug, agent, member_proven, refusal_reason, created_at) "
                "SELECT id, :r, :e, :m, :g, :p, :f, :at FROM organization WHERE slug = :s"
            ),
            {"r": f"up-{uuid.uuid4().hex}", "e": email, "m": module, "g": agent, "p": proven,
             "f": refused, "at": at or datetime.now(IST), "s": slug},
        )


def _read(client, slug: str, **params) -> dict:
    r = client.get(PATH, headers=OP, params={"org_slug": slug, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _modules(body: dict) -> dict:
    return {m["module"]: (m["people"], m["calls"]) for m in body["modules"]}


def _ago(days: int, hour: int = 12) -> datetime:
    day = datetime.now(IST).date() - timedelta(days=days)
    return datetime.combine(day, time(hour), tzinfo=IST)


@r8
class TestWhoCounts:
    def test_a_proved_person_counts_one_time_in_a_day(self, client, db, org):
        _call(db, org, f"asha@{org}.example")
        _call(db, org, f"ASHA@{org}.example")
        _call(db, org, f"ben@{org}.example")
        body = _read(client, org)
        assert body["days"][-1] == {
            "day": datetime.now(IST).date().isoformat(), "people": 2}
        assert (body["people"], body["people7"], body["people30"]) == (2, 2, 2)

    @pytest.mark.parametrize(("agent", "module", "counts"), AGENTS)
    def test_only_a_person_who_started_the_ai_counts(self, client, db, org, agent, module, counts):
        _call(db, org, f"asha@{org}.example", agent=agent, module=module)
        body = _read(client, org)
        assert body["people"] == body["people30"] == body["days"][-1]["people"] == counts
        # Automatic work is still a call of its module.
        assert [(m["people"], m["calls"]) for m in body["modules"]] == [(counts, 1)]

    def test_a_call_with_no_proof_or_no_address_is_no_person(self, client, db, org):
        _call(db, org, f"asha@{org}.example", proven=False)
        _call(db, org, None, proven=False)
        _call(db, org, None, proven=True)
        body = _read(client, org)
        assert (body["people"], body["people7"]) == (0, 0)
        assert _modules(body) == {"chat": (0, 3)}

    def test_a_refused_call_is_not_a_use(self, client, db, org):
        _call(db, org, f"asha@{org}.example", refused="insufficient_credits")
        body = _read(client, org)
        assert (body["people"], body["modules"]) == (0, [])

    @pytest.mark.parametrize("status", ["active", "suspended", "deactivated"])
    def test_our_staff_do_not_count_in_any_state(self, client, db, org, status):
        staff = f"staff-{uuid.uuid4().hex[:8]}@ours.example"
        with db.begin() as c:
            c.execute(text("INSERT INTO operator (email, status) VALUES (:e, :s)"),
                      {"e": staff, "s": status})
        _call(db, org, staff.upper())
        _call(db, org, staff, proven=False)
        body = _read(client, org)
        assert (body["people"], body["people30"]) == (0, 0)
        assert body["modules"] == []

    def test_another_customer_is_not_in_the_answer(self, client, db, org):
        other = f"other-{uuid.uuid4().hex[:8]}"
        with db.begin() as c:
            c.execute(text("INSERT INTO organization (slug, name) VALUES (:s, 'O')"),
                      {"s": other})
        _call(db, other, "zoe@other.example")
        assert _read(client, org)["people30"] == 0


@r8
class TestTheDays:
    def test_the_week_and_the_month_hold_today(self, client, db, org):
        for days in (0, 6, 7, 29, 30):
            _call(db, org, f"p{days}@{org}.example", at=_ago(days))
        body = _read(client, org, days=7)
        assert (body["windowDays"], len(body["days"])) == (7, 7)
        assert (body["people"], body["people7"], body["people30"]) == (2, 2, 4)
        assert [d["people"] for d in body["days"]] == [1, 0, 0, 0, 0, 0, 1]

    def test_a_day_is_a_day_in_India(self, client, db, org):
        ist = lambda *a: datetime(*a, tzinfo=IST)  # noqa: E731
        _call(db, org, f"a@{org}.example", at=ist(2026, 7, 31, 23, 50))  # before
        _call(db, org, f"b@{org}.example", at=ist(2026, 8, 1, 0, 10))
        _call(db, org, f"c@{org}.example", at=ist(2026, 8, 2, 23, 50))
        _call(db, org, f"d@{org}.example", at=ist(2026, 8, 3, 0, 10))  # after
        body = _read(client, org, **{"from": "2026-08-01", "to": "2026-08-02"})
        assert [(d["day"], d["people"]) for d in body["days"]] == [
            ("2026-08-01", 1), ("2026-08-02", 1)]
        # The week and the month end today, whatever period the page shows.
        assert (body["people"], body["people7"]) == (2, 0)

    def test_each_count_starts_at_the_first_full_known_day(self, client, db, org):
        asha, ben, cy = (f"{n}@{org}.example" for n in ("asha", "ben", "cy"))
        _call(db, org, asha, proven=None, at=_ago(5), module="crm")
        _call(db, org, asha, proven=None, at=_ago(3, 1))  # the day of the release,
        _call(db, org, ben, at=_ago(3), module="email")   # and its known half
        _call(db, org, cy, at=_ago(1))
        body = _read(client, org, days=7)
        assert body["knownFrom"] == _ago(2).date().isoformat()
        assert [(d["day"], d["people"]) for d in body["days"]] == [
            (_ago(2).date().isoformat(), 0), (_ago(1).date().isoformat(), 1),
            (_ago(0).date().isoformat(), 0)]
        assert (body["people"], body["people7"], body["people30"]) == (1, 1, 1)
        # The calls start on that day too. So `crm` and `email` are not here.
        assert _modules(body) == {"chat": (1, 1)}

    def test_a_late_row_with_no_proof_moves_no_day(self, client, db, org):
        # `POST /usage/record` still writes NULL.
        asha = f"asha@{org}.example"
        _call(db, org, asha, proven=None, at=_ago(5))
        _call(db, org, asha, at=_ago(4))
        _call(db, org, asha, proven=None, at=_ago(1))
        body = _read(client, org, days=7)
        assert body["knownFrom"] == _ago(4).date().isoformat()
        assert (body["people"], _modules(body)) == (1, {"chat": (1, 2)})

    def test_the_edge_is_the_midnight_of_India(self, client, db, org):
        day = datetime.combine(_ago(3).date(), time(0), tzinfo=IST)
        _call(db, org, f"old@{org}.example", proven=None, at=day - timedelta(minutes=1))
        _call(db, org, f"last@{org}.example", at=day - timedelta(seconds=30))
        _call(db, org, f"first@{org}.example", at=day)
        body = _read(client, org, days=7)
        assert body["knownFrom"] == day.date().isoformat()
        assert (body["people"], _modules(body)) == (1, {"chat": (1, 1)})

    @pytest.mark.parametrize("days", [7, 30, 90])
    def test_today_with_no_proof_is_not_known_at_all(self, client, db, org, days):
        now = datetime.now(IST)
        _call(db, org, f"asha@{org}.example", proven=None, at=_ago(3))
        _call(db, org, f"asha@{org}.example", proven=None, at=now)
        _call(db, org, f"asha@{org}.example", at=now)
        body = _read(client, org, days=days)
        assert body["knownFrom"] == (now.date() + timedelta(days=1)).isoformat()
        assert (body["people"], body["people7"], body["people30"]) == (None, None, None)
        assert (body["days"], body["modules"]) == ([], [])

    def test_a_period_before_the_first_known_day_is_not_known(self, client, db, org):
        _call(db, org, f"asha@{org}.example", proven=None, at=_ago(40))
        _call(db, org, f"asha@{org}.example", proven=None, at=_ago(10))
        _call(db, org, f"asha@{org}.example", at=_ago(2))
        old = {"from": _ago(45).date().isoformat(), "to": _ago(10).date().isoformat()}
        body = _read(client, org, **old)
        assert (body["people"], body["people7"], body["people30"]) == (None, 1, 1)
        assert (body["days"], body["modules"]) == ([], [])
        # One day more, and the period holds one known day.
        body = _read(client, org, **{**old, "to": _ago(9).date().isoformat()})
        assert (body["people"], len(body["days"])) == (0, 1)

    def test_all_known_has_no_known_from(self, client, db, org):
        assert _read(client, org)["knownFrom"] is None
        _call(db, org, None, proven=False)
        assert _read(client, org)["knownFrom"] is None

    def test_an_unanswerable_range_is_a_422(self, client, org):
        r = client.get(PATH, headers=OP, params={"org_slug": org, "to": "2026-08-02"})
        assert r.status_code == 422, r.text


@r8
class TestTheAnswerHoldsNoText:
    def test_each_module_word_becomes_a_key(self, client, db, org):
        asha, ben = f"asha@{org}.example", f"ben@{org}.example"
        _call(db, org, asha, module="app:acme-payroll")
        _call(db, org, asha, module="app:acme-salaries")
        _call(db, org, ben, module="crm")
        _call(db, org, ben, module="Secret Merger")
        _call(db, org, asha, module=None)
        body = _read(client, org)
        # One person in two of their apps is one person of `custom-app`.
        assert _modules(body) == {"custom-app": (1, 2), "crm": (1, 1), None: (2, 2)}
        assert body["modules"][-1]["module"] is None

    def test_no_address_no_name_and_no_id(self, client, db, org):
        with db.begin() as c:
            org_id = str(c.execute(text("SELECT id FROM organization WHERE slug = :s"),
                                   {"s": org}).scalar_one())
        for person in ("asha", "ben"):
            _call(db, org, f"{person}@{org}.example", module="app:acme-payroll")
            _call(db, org, f"{person}@{org}.example", module="Secret Merger", proven=False)
        r = client.get(PATH, headers=OP, params={"org_slug": org})
        assert r.json()["people"] == 2
        raw = r.text.lower()
        for word in ("@", "asha", "ben", "acme", "payroll", "app:", "secret", "merger",
                     "kite", org, org_id):
            assert word not in raw, word


@r8
class TestTheSwitch:
    @pytest.mark.parametrize("value", [None, "", "0", "false", "maybe"])
    def test_off_is_a_404_with_a_closed_word(self, client, org, monkeypatch, value):
        if value is None:
            monkeypatch.delenv("OPERATOR_USAGE")
        else:
            monkeypatch.setenv("OPERATOR_USAGE", value)
        for slug in (org, "no-such-customer"):
            r = client.get(PATH, headers=OP, params={"org_slug": slug})
            assert (r.status_code, r.json()) == (404, {"detail": "usage_off"})

    def test_the_status_is_the_switch_and_reads_no_customer(self, client, monkeypatch):
        import customer_console.main as main

        monkeypatch.setattr(main, "get_engine", lambda: pytest.fail("the status ran SQL"))
        r = client.get(STATUS, headers=OP)
        assert (r.status_code, r.json()) == (200, {"on": True})
        assert client.get(STATUS).status_code == 401
        monkeypatch.delenv("OPERATOR_USAGE")
        r = client.get(STATUS, headers=OP)
        assert (r.status_code, r.json()) == (404, {"detail": "usage_off"})

    def test_an_absent_customer_is_another_404(self, client, _schema):
        r = client.get(PATH, headers=OP, params={"org_slug": "no-such-customer"})
        assert r.status_code == 404
        assert r.json()["detail"] != "usage_off"

    def test_nobody_reads_it_with_no_credential(self, client, org, monkeypatch):
        assert client.get(PATH, params={"org_slug": org}).status_code == 401
        monkeypatch.delenv("OPERATOR_USAGE")
        assert client.get(PATH, params={"org_slug": org}).status_code == 401
