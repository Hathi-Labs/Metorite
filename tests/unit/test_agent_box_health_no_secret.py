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
"""

from __future__ import annotations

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
            "usage_error": None}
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
