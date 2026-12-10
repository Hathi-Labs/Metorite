"""SEM-15a (task 3745): the connections provider of the org-facts seam.

Spec: ``project-docs/specs/semantic_model.md`` §10.11. Hermetic. The R8 case
is in ``test_org_facts_r8.py``.

Mutations, each red here: drop ``member_may_use`` (the member with no grant),
drop ``scope_open``, drop the ``untrusted_origin`` test, copy each key of the
body into a row (the figure case), drop the flag test, drop the savepoint
guard, drop the row cap, drop the ``isprintable`` replace, drop the row filter
of the tool.
"""

from __future__ import annotations

import contextlib
import json
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from gateway import org_facts
from gateway.connections import facts
from gateway.connections import mcp as mcp_registry
from gateway.connections import semantic_model as sm
from gateway.crm_sync import catalogue as cat

ORG = "11111111-1111-1111-1111-111111111111"
NOW = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
BODY: dict[str, Any] = {
    "v": 1,
    "code": {
        "entities": [{"key": "Sales", "label": "Sales vouchers", "records": 987654,
                      "first_date": "2019-04-01", "sample": 4242}],
        "fields": [{"entity": "Sales", "key": "Amount", "label": "Net amount",
                    "type": "decimal", "fill": 0.31337, "distinct": 7771,
                    "len_min": 8881, "len_max": 9991, "patterns": [{"word": "zzpattern"}]}],
    },
    "ai": {"fields": [{"entity": "Sales", "key": "Amount", "text": "The billed amount."}]},
    "admin": {"synonyms": [{"word": "turnover", "target": "Sales"}],
              "instructions": [{"text": "Count billed\nonly\u2028today."}]},
}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(get_settings(), "connection_model_orgs", ORG)


class _DB:
    #: The count of open savepoints.
    depth = 0

    @contextlib.asynccontextmanager
    async def begin_nested(self):
        self.depth += 1
        try:
            yield self
        finally:
            self.depth -= 1


def _server(name: str = "tally", **over: Any) -> SimpleNamespace:
    return SimpleNamespace(**{"name": name, "enabled": True, "agent_scope": ("*",),
                              "connection_id": f"cid-{name}", **over})


def _user(*granted: str, org: str | None = ORG) -> SimpleNamespace:
    allowed = {f"integrations:use:mcp-{n}" for n in granted}
    return SimpleNamespace(organization_id=org, has_permission=lambda p: p in allowed)


@pytest.fixture
def world(monkeypatch):
    w = SimpleNamespace(servers=[_server()], reads=[], registry=0, untrusted=False)

    async def _meta(org: str, *, link_filter: str = "fresh") -> list[Any]:
        assert org == ORG
        # LNK-4b part b: the facts make no call through the link, so they
        # take the flag only. The owner confirmed this choice on
        # 5 Dec 2026 (task 5190).
        assert link_filter == "flag"
        w.registry += 1
        return list(w.servers)

    async def _read(db: Any, cid: str) -> Any:
        w.reads.append(cid)
        return SimpleNamespace(body=BODY, approved_at=NOW, untrusted_origin=w.untrusted)

    monkeypatch.setattr(mcp_registry, "enabled_meta", _meta)
    monkeypatch.setattr(sm, "read_approved", _read)
    return w


async def test_a_member_with_the_grant_reads_the_approved_model(on, world) -> None:
    rows = await facts.connection_facts(_DB(), _user("tally"))
    assert {r.app for r in rows} == {"connections"}
    assert all(r.subject.startswith("connection:tally:") for r in rows)
    by = {(r.subject, r.key): r for r in rows}
    assert "Sales vouchers" in by[("connection:tally:Sales", "label")].meaning
    assert "The billed amount." in by[("connection:tally:Sales.Amount", "meaning")].meaning
    assert by[("connection:tally:Sales", "synonym")].source == "admin"
    for r in rows:
        header = facts.ADMIN_HEADER if r.source == "admin" else facts.NOTES_HEADER
        assert r.meaning.startswith(header + ": "), r.meaning
        assert "\n" not in r.meaning and "\u2028" not in r.meaning


async def test_a_member_without_the_grant_reads_nothing(on, world) -> None:
    assert await facts.connection_facts(_DB(), _user()) == []
    assert await facts.connection_facts(_DB(), _user("other")) == []
    assert world.reads == [], "no model is read before the grant"


async def test_no_figure_and_no_record_count_gets_into_a_row(on, world) -> None:
    assert set(cat.FIGURE_KEYS) <= {"sample", "fill", "distinct", "len_min", "len_max",
                                    "patterns"}
    rows = await facts.connection_facts(_DB(), _user("tally"))
    dump = json.dumps([r.as_json() | {"set_at": None} for r in rows])
    for word in ("987654", "2019-04-01", "4242", "0.31337", "7771", "8881", "9991",
                 "zzpattern"):
        assert word not in dump, word


@pytest.mark.parametrize("server", [
    _server(agent_scope=()), _server(agent_scope=("mira",)), _server(enabled=False)])
async def test_a_server_that_is_not_open_to_all_gives_nothing(on, world, server) -> None:
    world.servers = [server]
    assert await facts.connection_facts(_DB(), _user("tally")) == []
    assert world.reads == []


async def test_an_untrusted_origin_model_gives_nothing(on, world) -> None:
    world.untrusted = True
    assert await facts.connection_facts(_DB(), _user("tally")) == []


async def test_with_the_org_off_the_list_nothing_is_read(monkeypatch, world) -> None:
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "")
    assert await facts.connection_facts(_DB(), _user("tally")) == []
    monkeypatch.setattr(get_settings(), "connection_model_orgs", ORG)
    assert await facts.connection_facts(_DB(), _user("tally", org=None)) == []
    assert (world.registry, world.reads) == (0, [])


async def test_a_fault_of_one_model_keeps_the_others(on, world, monkeypatch) -> None:
    world.servers = [_server("bad"), _server("tally")]
    good = sm.read_approved

    async def _read(db: Any, cid: str) -> Any:
        if cid == "cid-bad":
            raise RuntimeError("secret text")
        return await good(db, cid)

    monkeypatch.setattr(sm, "read_approved", _read)
    rows = await facts.connection_facts(_DB(), _user("bad", "tally"))
    assert rows and all(r.subject.startswith("connection:tally:") for r in rows)


async def test_each_model_read_is_inside_its_own_savepoint(on, world, monkeypatch) -> None:
    """A failed statement with no savepoint ends the session, and then the
    providers after this one fail too."""
    world.servers = [_server("bad"), _server("tally")]
    depths: list[int] = []
    good = sm.read_approved

    async def _read(db: Any, cid: str) -> Any:
        depths.append(db.depth)
        return await good(db, cid)

    monkeypatch.setattr(sm, "read_approved", _read)
    db = _DB()
    await facts.connection_facts(db, _user("bad", "tally"))
    assert (depths, db.depth) == ([1, 1], 0)


async def test_one_read_holds_at_most_the_row_cap(on, world, monkeypatch) -> None:
    body = {"code": {"entities": [{"key": f"E{n}", "label": "x"}
                                  for n in range(facts.MAX_ROWS - 1)]}}

    async def _read(db: Any, cid: str) -> Any:
        world.reads.append(cid)
        return SimpleNamespace(body=body, approved_at=NOW, untrusted_origin=False)

    monkeypatch.setattr(sm, "read_approved", _read)
    world.servers = [_server("a"), _server("b"), _server("c")]
    rows = await facts.connection_facts(_DB(), _user("a", "b", "c"))
    assert len(rows) == facts.MAX_ROWS
    assert world.reads == ["cid-a", "cid-b"], "no read after the cap"


def test_no_control_or_format_character_gets_into_a_row() -> None:
    """A label of a third-party server can hold a direction override."""
    body = {"code": {"entities": [{"key": "Sales", "label": "a\u202eb\u200bc\x00d\x1be"}]}}
    (row,) = facts.model_facts("tally", body, NOW)
    assert row.value == "a b c d e"
    assert all(c.isprintable() for c in row.meaning)


async def test_a_registry_fault_gives_nothing(on, monkeypatch) -> None:
    async def _boom(org: str, **_k: Any) -> list[Any]:
        raise RuntimeError("down")

    monkeypatch.setattr(mcp_registry, "enabled_meta", _boom)
    assert await facts.connection_facts(_DB(), _user("tally")) == []


def test_the_seam_registers_the_provider() -> None:
    assert org_facts.providers()["connections"] is facts.connection_facts


async def test_the_tool_shows_no_connection_fact(monkeypatch) -> None:
    """The fence "a run with the email pack reads nothing": in SEM-15a no run
    reads a connection fact through the tool, with any app word."""
    from acb_skills import org_facts_tools as tools

    assert tools.CONNECTION_APP == facts.APP
    row = org_facts.fact(facts.APP, "connection:tally:Sales", "label", None,
                         "zzconnection words", "code").as_json()
    crm = org_facts.fact("crm", "term:revenue", "revenue", "x", "Revenue words.",
                         "code").as_json()
    served = [row]

    async def _get(path: str, params: Any) -> Any:
        return {"facts": list(served)}

    monkeypatch.setattr(tools, "_get", _get)
    fn = getattr(tools.org_facts, "__wrapped__", tools.org_facts)
    for app in ("", "connections", "crm"):
        assert "zzconnection" not in await fn(app=app)
    served.append(crm)
    out = await fn(app="")
    assert "Revenue words." in out and "zzconnection" not in out
