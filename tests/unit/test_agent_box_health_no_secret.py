"""FLEET-8 (task 5089): the machine record holds no secret and no address.

Spec: ``project-docs/specs/agent_coordination.md`` §3.14, rules F2, F3 and F4.
Metorite holds no provider login (F2), a login token never leaves its
machine (F3), and an account on the record holds no token field (F4). The
owner keyed an account by its 12-hex hub id, never an address (answer
79b874eb, 2026-12-06).

Hermetic. The test reads each place that names a field of the machine record:

1. the columns of ``agent_box_health``, from each migration file that
   creates the table or adds a column to it,
2. the body model of the route (``BoxHealthIn`` and each nested model),
3. the input schema of the edge tool ``report_box_health``,
4. the output schema of the edge tool ``list_agent_machines``,
5. the read of the route (``box_health._machine``) and the edge row
   (``tools.machine``) for a full row.

A field whose name holds ``token``, ``secret``, ``credential``, ``password``,
``key`` or ``email`` fails, unless :data:`ALLOWED` names it with its reason.

Mutations (R7), each turns this file red:

* Add ``account_email: StrictStr | None = None`` to ``BoxAccountIn``:
  ``test_no_field_of_the_record_names_a_secret``.
* Add ``ADD COLUMN IF NOT EXISTS session_token TEXT`` to a migration of the
  table: the same test.
* Add a key to ``BOX_ACCOUNT_KEYS`` and not to the edge output schema:
  ``test_the_account_keys_are_one_list``.

FORGE-W10b (task 6154, ``metorite_forge.md`` §14.2). The key ``initial`` is
one lower-case letter or digit, never a name or a domain. Mutations (R7):

* ``agent_oauth.BOX_ACCOUNT_INITIAL_PATTERN`` reads ``[a-z0-9]{1,2}``, so an
  initial with 2 characters passes: ``test_a_bad_initial_is_refused_everywhere``.
* The pattern reads ``[A-Za-z0-9]``, so an upper-case initial passes: the
  same test.
* The pattern reads ``.``, so ``@`` passes: the same test.
* ``_box_account_ok`` drops the check of ``initial``: the same test.
* The edge row ``tools._box_accounts`` passes ``initial`` with no check:
  ``test_the_edge_row_keeps_only_a_good_initial``.
* ``box_health._person_only`` keeps the accounts of another person, or
  matches an empty address: ``test_person_only_blanks_the_accounts_of_another_person``.
  The R8 twin is ``test_agent_box_health_r8.py::TestTheAccountPrivacy``.
* ``_person_only`` keeps ``from`` or ``to`` of ``last_switch``, or
  ``account_masked`` of a limit, on a row of another person: the same test.
* ``_person_only`` drops the switch record or the list of limits, so the stop
  state goes too: the same test.
* ``box_health._no_initial`` keeps the initial of another person, or matches
  an empty address: ``test_the_initial_is_person_only_with_no_flag``.
* ``_is_mine`` drops ``.lower()`` of the address of the row, or drops it and
  ``.strip()`` on both sides: ``test_the_person_check_ignores_case_and_padding``.
* ``_bell`` drops ``.lower()`` of the recipient (the ``who`` side):
  ``test_agent_limit_alerts_r8.py::test_the_bell_matches_the_person_in_any_case``.
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.box_health", reason="gateway not installed")

from acb_auth import agent_oauth
from agent_edge import tools
from gateway.routes import box_health
from pydantic import BaseModel

_REPO = Path(__file__).resolve().parents[2]
_MIGRATIONS = _REPO / "infra" / "postgres"

#: The parts of a field name that a secret or an address would use.
BANNED: tuple[str, ...] = ("token", "secret", "credential", "password", "key", "email")

#: The fields that may hold a banned part, each with its reason. Frozen: a
#: new entry needs a reason that a reviewer reads, never a quiet add.
ALLOWED: Mapping[str, str] = {
    "member_email": (
        "The Metorite member of the box connection, the owner of the row (SW-77a, R5)."
        " The server takes it from the connection row. It is never a provider login."),
}


def _banned(name: str) -> str | None:
    """The banned part that *name* holds, or ``None``."""
    low = name.lower()
    return next((word for word in BANNED if word in low), None)


def _columns() -> set[str]:
    """Each column of ``agent_box_health``, from the migration files."""
    columns: set[str] = set()
    create = re.compile(
        r"CREATE TABLE IF NOT EXISTS (?:public\.)?agent_box_health \((.*?)\n\);", re.DOTALL)
    # Review: each form of ADD COLUMN, with or without COLUMN and IF NOT
    # EXISTS, never ADD CONSTRAINT.
    add = re.compile(r"\bADD\s+(?:COLUMN\s+)?(?:IF\s+NOT\s+EXISTS\s+)?(?!CONSTRAINT\b)(\w+)",
                     re.IGNORECASE)
    for path in sorted(_MIGRATIONS.glob("[0-9]*_*.sql")):
        sql = path.read_text(encoding="utf-8")
        if "agent_box_health" not in sql:
            continue
        found = create.search(sql)
        if found:
            for line in found.group(1).splitlines():
                # A column line: four spaces, a lower-case name, a type.
                word = re.match(r" {4}([a-z_]+)\s+[A-Z]", line)
                if word:
                    columns.add(word.group(1))
        for statement in re.split(r";\s*\n", sql):
            if re.search(r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?(?:public\.)?"
                         r"agent_box_health\b", statement, re.IGNORECASE):
                columns.update(add.findall(statement))
    return columns


def _model_fields(model: type[BaseModel], seen: set[type] | None = None) -> Iterator[str]:
    """Each field name of *model* and of each model nested in it."""
    seen = seen if seen is not None else set()
    if model in seen:
        return
    seen.add(model)
    for name, field in model.model_fields.items():
        yield name
        for inner in _nested_models(field.annotation):
            yield from _model_fields(inner, seen)


def _nested_models(annotation: Any) -> Iterator[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        yield annotation
    for arg in getattr(annotation, "__args__", ()) or ():
        yield from _nested_models(arg)


def _schema_fields(schema: Any) -> Iterator[str]:
    """Each property name of a JSON schema, at each depth."""
    if isinstance(schema, dict):
        for name, sub in (schema.get("properties") or {}).items():
            yield name
            yield from _schema_fields(sub)
        for key in ("items", "additionalProperties"):
            yield from _schema_fields(schema.get(key))
        for sub in schema.get("anyOf") or ():
            yield from _schema_fields(sub)
    elif isinstance(schema, list):
        for sub in schema:
            yield from _schema_fields(sub)


def _dict_keys(value: Any) -> Iterator[str]:
    """Each key of a JSON value, at each depth."""
    if isinstance(value, dict):
        for key, sub in value.items():
            yield key
            yield from _dict_keys(sub)
    elif isinstance(value, list):
        for sub in value:
            yield from _dict_keys(sub)


_ACCOUNT = {"id": "0123456789ab", "provider": "claude", "plan": "Max", "live": True,
            "session_pct": 1, "session_resets_at": "2026-12-06T00:00:00Z",
            "weekly_pct": 2, "weekly_resets_at": "2026-12-07T00:00:00Z",
            "usage_error": None, "initial": "v"}
_LIMIT = {"kind": "signed_out", "since": "2026-12-06T00:00:00Z", "resets_at": None,
          "account_masked": "a***@example.com", "lanes": ["lane-1"], "sign_in": ["claude"]}


def _full_row() -> SimpleNamespace:
    """A row of the read with each field set, the limits and the accounts too."""
    return SimpleNamespace(
        connection_id="c", member_email="m@x.test",
        reported_at=datetime(2026, 12, 6, tzinfo=UTC), offline=False, mem_free_mb=1,
        disk_free_mb=1, load_1m=1, sessions=1, sign_in_state="unknown",
        account_state="unknown", quota_state="unknown", ci_lane_busy=None,
        leases={"db": 1}, idle_counts={"S1": {"did": 0, "would": 1}},
        **dict.fromkeys(agent_oauth.BOX_CAPACITY_KEYS), limits=[_LIMIT],
        accounts=[_ACCOUNT], accounts_at=datetime(2026, 12, 6, tzinfo=UTC),
        switch_at=datetime(2026, 12, 6, tzinfo=UTC), switch_from="a***@x.test",
        switch_to="b***@x.test", switch_test="passed", switch_status="completed")


def _places() -> dict[str, set[str]]:
    """Each place of the record, and the field names that it holds."""
    read = box_health._machine(_full_row(), limits_on=True)
    return {
        "the columns of agent_box_health": _columns(),
        "BoxHealthIn and its nested models": set(_model_fields(box_health.BoxHealthIn)),
        "the edge input of report_box_health": set(
            _schema_fields(tools.REPORT_BOX_HEALTH.input_schema)),
        "the edge output of list_agent_machines": set(
            _schema_fields(tools.LIST_AGENT_MACHINES.output_schema)),
        "the read of the route": set(_dict_keys(read)),
        "the row of the edge": set(_dict_keys(tools.machine(read))),
    }


def test_the_places_are_read() -> None:
    """The control: each place is found, and it holds the account keys. A
    parse that finds nothing would pass the next test for no reason."""
    places = _places()
    columns = places["the columns of agent_box_health"]
    assert {"member_email", "reported_at", "limits", "accounts", "accounts_at"} <= columns
    for where, names in places.items():
        assert names, where
        if where != "the columns of agent_box_health":
            assert set(agent_oauth.BOX_ACCOUNT_KEYS) <= names, where


def test_no_field_of_the_record_names_a_secret() -> None:
    """F2 to F4: no place gains a field for a token, a secret, a login or an
    address. ``member_email`` is the one allowed field, with its reason."""
    found = sorted(
        (where, name, word)
        for where, names in _places().items()
        for name in names
        if (word := _banned(name)) and name not in ALLOWED
    )
    assert found == [], found


@pytest.mark.parametrize("name", ["account_email", "session_token", "apiKey",
                                  "client_secret", "credentials", "password_hash"])
def test_the_rule_catches_each_banned_part(name: str) -> None:
    assert _banned(name) is not None


def test_the_allow_list_is_frozen() -> None:
    assert set(ALLOWED) == {"member_email"}


def test_the_account_keys_are_one_list() -> None:
    """The account item keys are exactly ``BOX_ACCOUNT_KEYS`` in the route
    model, the edge input, the edge output and the read."""
    keys = set(agent_oauth.BOX_ACCOUNT_KEYS)
    assert set(box_health.BoxAccountIn.model_fields) == keys
    edge_in = tools.REPORT_BOX_HEALTH.input_schema["properties"]["accounts"]["items"]
    assert set(edge_in["properties"]) == keys and edge_in["additionalProperties"] is False
    assert set(edge_in["required"]) == set(agent_oauth.BOX_ACCOUNT_REQUIRED)
    props = tools.LIST_AGENT_MACHINES.output_schema["properties"]["machines"]["items"][
        "properties"]
    (item,) = [s for s in props["accounts"]["anyOf"] if s.get("type") == "array"]
    assert set(item["items"]["properties"]) == keys
    read = box_health._machine(_full_row())
    assert [tuple(a) for a in read["accounts"]] == [agent_oauth.BOX_ACCOUNT_KEYS]
    assert [tuple(a) for a in tools.machine(read)["accounts"]] == [
        agent_oauth.BOX_ACCOUNT_KEYS]
    # A stored item with an extra key reads with the pinned keys only.
    extra = SimpleNamespace(**{**vars(_full_row()), "accounts": [
        {**_ACCOUNT, "token": "x", "email": "a@b.c"}]})
    assert tuple(box_health._machine(extra)["accounts"][0]) == agent_oauth.BOX_ACCOUNT_KEYS
    assert "accounts" in tools.BOX_HEALTH_BODY_KEYS


@pytest.mark.parametrize("statement", [
    "ALTER TABLE agent_box_health ADD COLUMN session_token TEXT;",
    "ALTER TABLE IF EXISTS agent_box_health ADD COLUMN IF NOT EXISTS session_token TEXT;",
    "ALTER TABLE public.agent_box_health ADD session_token TEXT;",
    "alter table only agent_box_health add column session_token text;",
])
def test_each_form_of_add_column_is_read(statement, tmp_path, monkeypatch):
    """Verifier: the column read matched only ``ADD COLUMN IF NOT EXISTS``
    after a plain ``ALTER TABLE agent_box_health``. Main holds the other forms."""
    (tmp_path / "999_x.sql").write_text(
        statement + "\nALTER TABLE agent_box_health ADD CONSTRAINT c CHECK (true);\n",
        encoding="utf-8")
    monkeypatch.setattr(sys.modules[__name__], "_MIGRATIONS", tmp_path)
    assert _columns() == {"session_token"}


# ── FORGE-W10b: the initial and the person-only rule (task 6154) ────────────

_BAD_INITIALS: tuple[object, ...] = ("vv", "V", "@", "", " ", ".", "v\n", "\u00e9", 7, True,
                                     ["v"])


@pytest.mark.parametrize("bad", _BAD_INITIALS)
def test_a_bad_initial_is_refused_everywhere(bad: object) -> None:
    """The one rule, the route model and the edge each refuse it. A name, a
    second character, an upper case letter and ``@`` never pass."""
    item = {**_ACCOUNT, "initial": bad}
    assert not agent_oauth.box_accounts_ok([item])
    with pytest.raises(ValueError):
        box_health.BoxHealthIn.model_validate({"accounts": [item]})
    with pytest.raises(tools.ToolError):
        args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"accounts": [item]})
        if not agent_oauth.box_accounts_ok(args.get("accounts")):
            raise tools.ToolError(tools.TEXT_BOX_ACCOUNTS_REFUSED)


@pytest.mark.parametrize("good", ["v", "z", "0", "9", None])
def test_a_good_initial_passes_and_is_optional(good: object) -> None:
    item = {**_ACCOUNT, "initial": good}
    assert agent_oauth.box_accounts_ok([item])
    body = box_health.BoxHealthIn.model_validate({"accounts": [item]})
    assert body.accounts is not None and body.accounts[0].initial == good
    args = tools.check_input(tools.REPORT_BOX_HEALTH.input_schema, {"accounts": [item]})
    assert agent_oauth.box_accounts_ok(args["accounts"])
    # An old reporter sends no key. The read gives null.
    old = {k: v for k, v in _ACCOUNT.items() if k != "initial"}
    assert agent_oauth.box_accounts_ok([old])
    assert box_health.BoxHealthIn.model_validate({"accounts": [old]}).accounts[0].initial is None
    stale = SimpleNamespace(**{**vars(_full_row()), "accounts": [old]})
    assert box_health._machine(stale)["accounts"][0]["initial"] is None


def test_the_initial_is_not_a_required_key() -> None:
    assert "initial" not in agent_oauth.BOX_ACCOUNT_REQUIRED
    assert agent_oauth.BOX_ACCOUNT_KEYS[-1] == "initial"


def test_the_edge_row_keeps_only_a_good_initial() -> None:
    """A stored value out of its shape reads null at the edge."""
    for stored, want in (("v", "v"), ("vv", None), ("V", None), ("@", None),
                         ("a@b.c", None), (1, None), (None, None)):
        read = box_health._machine(SimpleNamespace(**{
            **vars(_full_row()), "accounts": [{**_ACCOUNT, "initial": stored}]}))
        assert tools.machine(read)["accounts"][0]["initial"] == want, stored


def _read(member: str) -> dict[str, Any]:
    return box_health._machine(SimpleNamespace(**{**vars(_full_row()), "member_email": member}),
                               limits_on=True)


#: The keys that the gate of the flag changes on a row of another person.
_GATED = ("accounts", "accounts_at", "accounts_hidden", "last_switch", "limits")


def test_person_only_blanks_the_accounts_of_another_person() -> None:
    """The person of the machine keeps each key. Each other address, and an
    empty one, gets null for the accounts, the time of the list, the two
    names of the switch and the name of each limit. The time, the test and
    the state of the switch, the other keys of each limit, and each other key
    of the row stay."""
    upper = _read("M@x.test")
    assert box_health._person_only(upper, "m@x.test") is upper
    own = _read("m@x.test")
    assert box_health._person_only(own, "m@x.test") is own
    assert own["accounts"] and own["accounts_at"]
    assert own["last_switch"]["from"] and own["last_switch"]["to"]
    assert own["limits"][0]["account_masked"] == "a***@example.com"
    for me in ("other@x.test", "", "m@x.tes"):
        out = box_health._person_only(_read("m@x.test"), me)
        assert out["accounts"] is None and out["accounts_at"] is None, me
        assert out["accounts_hidden"] is True, me
        assert out["last_switch"] == {**own["last_switch"], "from": None, "to": None}, me
        assert out["limits"] == [{**own["limits"][0], "account_masked": None}], me
        assert "***@" not in json.dumps(out), me
        rest = {k: v for k, v in out.items() if k not in _GATED}
        assert rest == {k: v for k, v in own.items() if k not in _GATED}
    assert "accounts_hidden" not in own
    # FORGE-W10c. A machine that sent no list hides nothing, so the panel keeps
    # "Not reported". An empty list ("no login") is a list, so it is hidden.
    # Mutation: set the key on each row, or only on a list with an item.
    unsent = box_health._person_only({**own, "accounts": None}, "x@x.test")
    assert unsent["accounts"] is None and "accounts_hidden" not in unsent
    assert box_health._person_only({**own, "accounts": []}, "x@x.test")["accounts_hidden"] is True
    # No switch, and limits that are null or absent, stay as they are.
    bare = {**own, "last_switch": None, "limits": None}
    assert box_health._person_only(bare, "x@x.test")["last_switch"] is None
    assert box_health._person_only(bare, "x@x.test")["limits"] is None
    off = {k: v for k, v in own.items() if k != "limits"}
    assert "limits" not in box_health._person_only(off, "x@x.test")


def test_the_initial_is_person_only_with_no_flag() -> None:
    """``_no_initial`` sets ``initial`` to null in each account item of a row
    of another person, and of each row for an empty address. Each other key
    stays. The person keeps the initial."""
    own = _read("M@x.test")
    assert box_health._no_initial(own, "m@x.test") is own
    assert own["accounts"][0]["initial"] == "v"
    for me in ("other@x.test", "", "m@x.tes"):
        out = box_health._no_initial(_read("M@x.test"), me)
        assert out["accounts"] == [{**own["accounts"][0], "initial": None}], me
        assert {k: v for k, v in out.items() if k != "accounts"} == {
            k: v for k, v in own.items() if k != "accounts"}
    gone = {**own, "accounts": None}
    assert box_health._no_initial(gone, "x@x.test") is gone


@pytest.mark.parametrize("stored", [
    "M@X.Test", " m@x.test ", "  M@X.TEST\t", "m@x.test",
])
def test_the_person_check_ignores_case_and_padding(stored: str) -> None:
    """A row stored in mixed case or with spaces still counts as the person
    of the lower-case session address. Each rule keeps the data of the row.
    Another person stays blanked, and an empty address fails closed."""
    me = "m@x.test"
    row = _read(stored)
    assert box_health._is_mine(row, me) is True
    assert box_health._person_only(row, me) is row
    assert box_health._no_initial(row, me) is row
    assert row["accounts"] and row["accounts"][0]["initial"] == "v"
    assert row["limits"][0]["account_masked"] == "a***@example.com"
    # Another person stays blanked, with the same padded row.
    assert box_health._is_mine(row, "other@x.test") is False
    assert box_health._person_only(row, "other@x.test")["accounts"] is None
    assert box_health._no_initial(row, "other@x.test")["accounts"][0]["initial"] is None
    # An empty session address matches no row.
    assert box_health._is_mine(row, "") is False
    assert box_health._person_only(row, "")["accounts"] is None
    assert box_health._no_initial(row, "")["accounts"][0]["initial"] is None
    # A row with no address matches no person.
    assert box_health._is_mine({"member_email": None}, me) is False
