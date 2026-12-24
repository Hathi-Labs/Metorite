"""An agent-list load with no tenant bound reads the file and never writes.

Before this, every such load ran two failing INSERTs into dynamic_agents (the
organization_id default casts '' to uuid). Production logged about 12,000
``invalid input syntax for type uuid`` errors a day from it. Fence for the
guard in ``_load_dynamic_agents``.
"""

from __future__ import annotations

import gateway.routes.agent as routes_agent


def test_unbound_load_reads_file_and_skips_every_db_write(monkeypatch) -> None:
    # Task 2956: "unbound" is no tenant in the request or run context.
    monkeypatch.setattr(routes_agent, "current_tenant", lambda: None)

    def _boom(*_a, **_k):
        raise AssertionError("an unbound load must not write to the database")

    monkeypatch.setattr(routes_agent, "_sync_file_into_db", _boom)
    monkeypatch.setattr(routes_agent, "_save_dynamic_agents", _boom)
    monkeypatch.setattr(routes_agent, "_registry_orgs", _boom)
    monkeypatch.setattr(
        routes_agent, "_read_agents_file", lambda: [{"name": "from-file"}]
    )

    assert routes_agent._load_dynamic_agents() == [{"name": "from-file"}]


def test_read_agents_file_strips_strings_and_survives_a_missing_file(
    monkeypatch, tmp_path
) -> None:
    f = tmp_path / "agents.json"
    f.write_text('[{"name": " a ", "tags": ["x"]}]', encoding="utf-8")
    monkeypatch.setattr(routes_agent, "_get_agents_file", lambda: f)
    assert routes_agent._read_agents_file() == [{"name": "a", "tags": ["x"]}]

    monkeypatch.setattr(routes_agent, "_get_agents_file", lambda: tmp_path / "none.json")
    assert routes_agent._read_agents_file() == []


# ── Task 2956: with a tenant bound, the shared file is never a fallback ─────


def _db_down(monkeypatch) -> None:
    import acb_graph

    def _down(_org=None):
        raise RuntimeError("database is down")

    monkeypatch.setattr(acb_graph, "tenant_session", _down)


def test_a_failed_save_with_a_tenant_answers_503_and_writes_no_file(
    monkeypatch, tmp_path
) -> None:
    import pytest
    from fastapi import HTTPException

    f = tmp_path / "agents.json"
    monkeypatch.setattr(routes_agent, "_get_agents_file", lambda: f)
    monkeypatch.setattr(routes_agent, "current_tenant", lambda: "org-a")
    _db_down(monkeypatch)

    with pytest.raises(HTTPException) as err:
        routes_agent._save_dynamic_agents([{"name": "of-org-a"}])
    assert err.value.status_code == 503
    assert not f.exists()


def test_a_failed_load_with_a_tenant_reads_the_file_only_for_its_owner(
    monkeypatch, tmp_path
) -> None:
    f = tmp_path / "agents.json"
    f.write_text('[{"name": "deployment-agent"}]', encoding="utf-8")
    monkeypatch.setattr(routes_agent, "_get_agents_file", lambda: f)
    monkeypatch.setattr(routes_agent, "current_tenant", lambda: "org-b")
    _db_down(monkeypatch)

    for orgs in (frozenset(), frozenset({"org-a"}), frozenset({"*"}),
                 frozenset({"org-a", "org-b"})):
        monkeypatch.setattr(routes_agent, "_registry_orgs", lambda o=orgs: o)
        assert routes_agent._load_dynamic_agents() == [], orgs

    monkeypatch.setattr(routes_agent, "_registry_orgs", lambda: frozenset({"org-b"}))
    assert routes_agent._load_dynamic_agents() == [{"name": "deployment-agent"}]
