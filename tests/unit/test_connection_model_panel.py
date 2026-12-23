"""The model panel of an MCP server, with no database (WS-SEM SEM-16a, task 3746).

Spec: ``project-docs/specs/semantic_model.md`` §10.14. Code: the four panel
routes in ``routes/integrations.py`` and ``profile_trigger.request_profile``.
The R8 half (FORCE RLS, two orgs, the real writer and the real queue) is
``test_connection_model_panel_r8.py``.

The registry, the session and the four functions of
``connections/semantic_model.py`` are fakes here. The fake ``accept_part``
runs the real ``catalogue.shape_only`` and the ``expected`` check, as the
writer does. The R8 suite proves the writer itself.

**Mutations (R7), each red here.**

* Drop the flag check of ``_model_server``: the flag-off cases write.
* Drop ``_REQUIRE_MANAGE`` from a route: its 403 case fails.
* Take the item from the body, or drop ``extra="forbid"``: the 422 case fails.
* Remove every copy of an item on a reject: the duplicate case fails.
* Drop the figure strip of an entity reject: ``shape_only`` refuses with
  ``code.fields:floor``, and the case answers 422.
* Drop ``_hidden_keys`` from the read: the figure case fails.
* Pass a role from the body, or a fixed role, to ``approve``: the role case fails.

SEM-18b-2 (task 6385), each ran on 2026-12-21 and was restored: drop
``_REQUIRE_MANAGE`` from the API read (the 403 case fails). Let a missing
row go on in ``_model_api_row`` (the org B case fails). Drop its flag check
(the flag-off case fails). Answer ``queued`` with no call of the door (the
read-again case fails).
"""

from __future__ import annotations

import copy
import dataclasses
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.connections import profile_trigger
from gateway.connections import semantic_model as sm
from gateway.crm_sync.catalogue import FIGURE_KEYS, shape_only
from gateway.routes import integrations

from tests.unit import _mcp_oauth_fakes as f

ORG = "11111111-1111-1111-1111-111111111111"
CID = "00000000-0000-0000-0000-0000000000aa"
SERVER = "tally"
PERMS = ["feature:integrations", "integrations:manage", "admin:members:read"]
TWIN = "Revenue is billed, not draft."


def _body() -> dict[str, Any]:
    """A draft with a figure on each code item, a code join, and two equal
    admin instructions."""
    return {
        "v": 1,
        "code": {
            "entities": [
                {"key": "Sales", "label": "Sales vouchers", "sample": 20},
                {"key": "Items", "label": "Items", "sample": 12},
            ],
            "fields": [
                {"entity": "Sales", "key": "status", "label": "Status", "type": "text",
                 "fill": 0.5, "distinct": 6},
                {"entity": "Items", "key": "name", "label": "Name", "type": "text",
                 "fill": 0.9, "distinct": 10},
            ],
            # A ``question`` join in the shape of SEM-19 (§10.12.4).
            "joins": [{"kind": "join", "module": "Sales", "field": "status", "target": "Items",
                       "target_field": "name", "verdict": "question"}],
        },
        "ai": {},
        "admin": {"instructions": [{"text": TWIN}, {"text": TWIN}]},
    }


@dataclass
class Rows:
    """The versions of the model of the one connection, by version."""

    rows: dict[int, dict[str, Any]] = field(default_factory=dict)
    writes: list[tuple[str, ...]] = field(default_factory=list)
    roles: list[str] = field(default_factory=list)

    def top(self) -> Any:
        if not self.rows:
            return None
        n = max(self.rows)
        return self.model_row(n)

    def model_row(self, n: int) -> Any:
        r = self.rows.get(n)
        if r is None:
            return None
        return sm.ModelRow(version=n, state=r["state"], made_by="code", shape_hash="ab" * 8,
                           body=copy.deepcopy(r["body"]),
                           untrusted_origin=bool(r.get("untrusted", False)))

    # ── The fake writer: the same refusals as ``semantic_model`` ──

    async def read_model_row(self, db: Any, cid: Any, version: Any = None) -> Any:
        assert cid == CID
        return self.top() if version is None else self.model_row(version)

    async def read_approved(self, db: Any, cid: Any) -> Any:
        n = next((k for k, r in self.rows.items() if r["state"] == sm.STATE_APPROVED), None)
        if n is None:
            return None
        return sm.ApprovedModel(connection_id=CID, version=n, body=self.rows[n]["body"],
                                shape_hash="ab" * 8, made_by="code", approved_role="executive",
                                approved_at=None, untrusted_origin=False)

    def _draft(self, version: Any) -> dict[str, Any]:
        r = self.rows.get(version)
        if r is None:
            raise sm.ModelRefused("version")
        if r["state"] != sm.STATE_DRAFT:
            raise sm.ModelRefused("not_draft")
        return r

    async def accept_part(self, db: Any, cid: Any, version: Any, section: Any, key: Any,
                          change: Any, *, expected: Any = sm._ANY) -> dict[str, Any]:
        r = self._draft(version)
        body = copy.deepcopy(r["body"])
        parts = dict(body.get(section) or {})
        if expected is not sm._ANY and list(parts.get(key) or []) != list(expected or []):
            raise sm.ModelRefused("stale")
        if change is None:
            parts.pop(key, None)
        else:
            parts[key] = change
        body[section] = parts
        found = shape_only(body)
        if found is not None:
            raise sm.ModelRefused(f"shape:{found}")
        r["body"] = body
        self.writes.append((section, key))
        return body

    async def approve(self, db: Any, cid: Any, version: Any, role: Any) -> None:
        r = self._draft(version)
        if version != max(self.rows):
            raise sm.ModelRefused("stale")
        for other in self.rows.values():
            if other["state"] == sm.STATE_APPROVED:
                other["state"] = sm.STATE_ARCHIVED
        r["state"] = sm.STATE_APPROVED
        self.roles.append(role)
        self.writes.append(("approve",))


@pytest.fixture
def world(monkeypatch) -> Rows:
    """The flag on, one server of the org, and the writer faked."""
    from gateway.connections import mcp as mcp_registry

    rows = Rows()
    rows.rows[1] = {"state": sm.STATE_APPROVED, "body": {
        "v": 1, "code": {"entities": [{"key": "Sales", "label": "Sales vouchers", "sample": 20}]},
        "ai": {}, "admin": {"instructions": [{"text": "Old rule of the org."}]}}}
    rows.rows[2] = {"state": sm.STATE_DRAFT, "body": _body()}
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "*", raising=False)
    monkeypatch.setattr(integrations, "audit_integration", lambda *a, **kw: None)

    async def list_servers(org: str) -> list[Any]:
        assert org == ORG
        return [SimpleNamespace(name=SERVER, connection_id=CID)]

    monkeypatch.setattr(mcp_registry, "list_servers", list_servers)

    @asynccontextmanager
    async def session(org: str):
        assert org == ORG
        yield SimpleNamespace(org=org)

    monkeypatch.setattr(integrations, "tenant_session", session)

    for name in ("read_model_row", "read_approved", "accept_part", "approve"):
        monkeypatch.setattr(sm, name, getattr(rows, name))
    return rows


def _who(perms: list[str] | None = None, role: str = "executive") -> Any:
    from acb_auth import UserRole

    user = f.user("admin@a.test", ORG, PERMS if perms is None else perms)
    return dataclasses.replace(user, role=UserRole(role))


async def _call(method: str, path: str, body: Any = None, *, who: Any = None) -> Any:
    content = json.dumps(body).encode() if body is not None else None
    if content is None and method == "POST":
        content = b"{}"
    return await f.call(who or _who(), method, f"/integrations/mcp/{SERVER}/model{path}",
                        routers=(integrations.router,), content=content)


def _ids(out: dict[str, Any], section: str, key: str) -> list[str]:
    for s in out["sections"]:
        for p in s["parts"]:
            if s["section"] == section and p["key"] == key:
                return [i["id"] for i in p["items"]]
    return []


def _id(world: Rows, section: str, key: str, at: int = 0) -> str:
    return integrations.model_item_id(world.rows[2]["body"][section][key][at])


def _verdict(world: Rows, section: str, key: str, verdict: str, at: int = 0) -> dict[str, Any]:
    return {"section": section, "key": key, "item_id": _id(world, section, key, at),
            "verdict": verdict}


# ── 1. With the flag off nothing reads and nothing writes ──────────────────


async def test_with_the_flag_off_each_route_answers_off_or_404_and_writes_nothing(
        world, monkeypatch) -> None:
    calls: list[str] = []

    async def door(org: Any, cid: Any) -> str:
        calls.append("door")
        return profile_trigger.QUEUED

    monkeypatch.setattr(profile_trigger, "request_profile", door)
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    res = await _call("GET", "")
    assert res.status_code == 200 and res.json() == {"server": SERVER, "state": "off"}
    for path, body in (("/2/part", _verdict(world, "admin", "instructions", "reject")),
                       ("/2/approve", None), ("/read-again", None)):
        res = await _call("POST", path, body)
        assert res.status_code == 404, (path, res.text)
    assert world.writes == [] and calls == []


# ── 2. Each route needs integrations:manage ────────────────────────────────


@pytest.mark.parametrize("method,path", [("GET", ""), ("POST", "/2/part"),
                                         ("POST", "/2/approve"), ("POST", "/read-again")])
async def test_a_member_without_manage_gets_403(world, method, path) -> None:
    body = _verdict(world, "admin", "instructions", "reject") if path.endswith("part") else None
    res = await _call(method, path, body, who=_who(["feature:integrations"]))
    assert res.status_code == 403, res.text
    assert world.writes == []


@pytest.mark.parametrize("method,path", [("GET", ""), ("POST", "/2/part"),
                                         ("POST", "/2/approve"), ("POST", "/read-again")])
async def test_a_name_that_the_org_does_not_hold_is_404(world, method, path) -> None:
    body = _verdict(world, "admin", "instructions", "reject") if path.endswith("part") else None
    content = json.dumps(body).encode() if body is not None else b"{}"
    res = await f.call(_who(), method, f"/integrations/mcp/other/model{path}",
                       routers=(integrations.router,),
                       content=None if method == "GET" else content)
    assert res.status_code == 404, res.text
    assert world.writes == []


# ── 3. The read: a diff against the approved version, and no figure ─────────


async def test_the_read_is_a_diff_against_the_approved_version(world) -> None:
    res = await _call("GET", "")
    assert res.status_code == 200, res.text
    out = res.json()
    assert out["state"] == "draft" and out["draft"]["version"] == 2
    assert out["approved"]["version"] == 1
    changes = {(s["section"], p["key"], i["item"].get("key") or i["item"].get("text")): i["change"]
               for s in out["sections"] for p in s["parts"] for i in p["items"]}
    assert changes[("code", "entities", "Sales")] == "same"
    assert changes[("code", "entities", "Items")] == "new"
    removed = [r["item"] for s in out["sections"] for p in s["parts"] for r in p["removed"]]
    assert removed == [{"text": "Old rule of the org."}]


async def test_with_no_approved_version_each_item_is_new(world) -> None:
    del world.rows[1]
    out = (await _call("GET", "")).json()
    assert out["approved"] is None
    assert {i["change"] for s in out["sections"] for p in s["parts"] for i in p["items"]} == {"new"}


async def test_the_read_holds_no_figure_no_sample_and_no_records(world) -> None:
    world.rows[2]["body"]["code"]["entities"][1]["records"] = 12
    text = (await _call("GET", "")).text
    for key in (*FIGURE_KEYS, "records"):
        assert f'"{key}"' not in text, key


async def test_the_id_leaves_out_the_figures() -> None:
    a = {"key": "Sales", "label": "Sales vouchers", "sample": 20}
    b = {"key": "Sales", "label": "Sales vouchers", "sample": 21}
    assert integrations.model_item_id(a) == integrations.model_item_id(b)
    assert integrations.model_item_id(a) != integrations.model_item_id({**a, "label": "Sales"})


async def test_a_join_with_a_verdict_goes_to_the_two_lists(world) -> None:
    joins = world.rows[2]["body"]["code"]["joins"]
    joins.append({**joins[0], "target_field": "id", "verdict": "confirmed", "matched": 0.96,
                  "checked": 25})
    out = (await _call("GET", "")).json()
    assert [r["target_field"] for r in out["links"]] == ["id"]
    assert [r["target_field"] for r in out["questions"]] == ["name"]
    assert "matched" not in json.dumps(out) and "checked" not in json.dumps(out)
    assert _ids(out, "code", "joins") == []


# ── 4. Accept and reject: ids only, exactly one item ────────────────────────


async def test_a_reject_removes_exactly_one_item(world) -> None:
    res = await _call("POST", "/2/part", _verdict(world, "admin", "instructions", "reject"))
    assert res.status_code == 200, res.text
    assert world.rows[2]["body"]["admin"]["instructions"] == [{"text": TWIN}]


async def test_an_accept_keeps_the_item(world) -> None:
    before = copy.deepcopy(world.rows[2]["body"])
    res = await _call("POST", "/2/part", _verdict(world, "code", "entities", "accept", 1))
    assert res.status_code == 200, res.text
    assert world.rows[2]["body"] == before
    assert world.rows[2]["body"]["code"]["entities"][1]["sample"] == 12


@pytest.mark.parametrize("extra", [
    {"item": {"text": "Revenue is cash."}},
    {"change": [{"text": "Revenue is cash."}]},
    {"connection_id": CID},
    {"untrusted_origin": False},
])
async def test_a_body_with_item_content_or_another_key_is_422(world, extra) -> None:
    body = {**_verdict(world, "admin", "instructions", "accept"), **extra}
    res = await _call("POST", "/2/part", body)
    assert res.status_code == 422, res.text
    assert world.writes == []


async def test_an_id_that_the_stored_draft_lacks_is_422(world) -> None:
    body = {**_verdict(world, "admin", "instructions", "accept"),
            "item_id": integrations.model_item_id({"text": "Revenue is cash."})}
    res = await _call("POST", "/2/part", body)
    assert res.status_code == 422 and res.json()["detail"] == "item"
    assert world.writes == []


async def test_a_part_outside_the_section_is_422(world) -> None:
    body = {**_verdict(world, "admin", "instructions", "reject"), "section": "ai"}
    res = await _call("POST", "/2/part", body)
    assert res.status_code == 422 and res.json()["detail"] == "part"


async def test_a_verdict_on_a_version_that_is_not_a_draft_is_409(world) -> None:
    body = {"section": "admin", "key": "instructions", "verdict": "reject",
            "item_id": integrations.model_item_id({"text": "Old rule of the org."})}
    res = await _call("POST", "/1/part", body)
    assert res.status_code == 409 and res.json()["detail"] == "not_draft"
    assert (await _call("POST", "/9/part", body)).status_code == 404


async def test_the_reject_of_a_code_entity_drops_the_figures_of_its_fields(world) -> None:
    """§10.9: the entity leaves with its sample. Mutation: keep the figures,
    and ``shape_only`` refuses with ``code.fields:floor`` (422)."""
    res = await _call("POST", "/2/part", _verdict(world, "code", "entities", "reject"))
    assert res.status_code == 200, res.text
    code = world.rows[2]["body"]["code"]
    assert [e["key"] for e in code["entities"]] == ["Items"]
    sales, items = code["fields"]
    assert not FIGURE_KEYS & set(sales) and sales["label"] == "Status"
    assert items["fill"] == 0.9 and items["distinct"] == 10
    assert shape_only(world.rows[2]["body"]) is None
    # SEM-19: the code join that names Sales leaves first (§10.14).
    assert "joins" not in code
    assert world.writes == [("code", "joins"), ("code", "fields"), ("code", "entities")]


async def test_the_accept_of_a_code_join_adds_the_admin_join(world) -> None:
    res = await _call("POST", "/2/part", _verdict(world, "code", "joins", "accept"))
    assert res.status_code == 200, res.text
    assert world.rows[2]["body"]["admin"]["joins"] == [
        {"kind": "join", "module": "Sales", "field": "status", "target": "Items",
         "target_field": "name"}]
    assert shape_only(world.rows[2]["body"]) is None
    # A second accept adds no second admin join.
    assert (await _call("POST", "/2/part", _verdict(world, "code", "joins", "accept"))).status_code == 200
    assert len(world.rows[2]["body"]["admin"]["joins"]) == 1


async def test_the_reject_of_a_code_join_removes_it_and_adds_no_admin_join(world) -> None:
    res = await _call("POST", "/2/part", _verdict(world, "code", "joins", "reject"))
    assert res.status_code == 200, res.text
    assert "joins" not in world.rows[2]["body"]["code"]
    assert "joins" not in world.rows[2]["body"]["admin"]


# ── 5. Approve: the role of the session ─────────────────────────────────────


@pytest.mark.parametrize("role", ["executive", "employee"])
async def test_approve_records_the_role_of_the_session(world, role) -> None:
    res = await _call("POST", "/2/approve", {"role": "agent"}, who=_who(role=role))
    assert res.status_code == 200, res.text
    assert world.roles == [role]
    assert world.rows[2]["state"] == sm.STATE_APPROVED
    assert world.rows[1]["state"] == sm.STATE_ARCHIVED


async def test_approve_of_a_version_that_is_not_a_draft_is_409(world) -> None:
    res = await _call("POST", "/1/approve")
    assert res.status_code == 409 and res.json()["detail"] == "not_draft"
    assert world.roles == []


# ── 6. Read it again: the door, its answers ─────────────────────────────────


@pytest.mark.parametrize("outcome,code", [
    (profile_trigger.QUEUED, 200), (profile_trigger.LIVE, 200),
    (profile_trigger.OFF, 409), (profile_trigger.FAILED, 503),
])
async def test_read_again_calls_the_door_with_the_org_and_the_row(
        world, monkeypatch, outcome, code) -> None:
    seen: list[tuple[Any, Any]] = []

    async def door(org: Any, cid: Any) -> str:
        seen.append((org, cid))
        return outcome

    monkeypatch.setattr(profile_trigger, "request_profile", door)
    res = await _call("POST", "/read-again", {"connection_id": "00000000-0000-0000-0000-0000000000bb"})
    assert res.status_code == code, res.text
    if code == 200:
        assert res.json() == {"state": outcome}
    assert seen == [(ORG, CID)]


# ── 7. Fix round: the origin of the draft, and a lower draft ────────────────


async def test_the_read_names_the_origin_of_the_draft(world) -> None:
    """The panel warns before the approve of an untrusted draft. Mutation:
    drop ``untrusted_origin`` from the draft of the read, and this fails."""
    assert (await _call("GET", "")).json()["draft"]["untrusted_origin"] is False
    world.rows[2]["untrusted"] = True
    assert (await _call("GET", "")).json()["draft"]["untrusted_origin"] is True


async def test_approve_of_a_lower_draft_is_409_stale(world) -> None:
    world.rows[3] = {"state": sm.STATE_DRAFT, "body": _body()}
    res = await _call("POST", "/2/approve")
    assert res.status_code == 409 and res.json()["detail"] == "stale"
    assert world.roles == []


# ── 8. A real SEM-19 join in the draft (merge round) ────────────────────────


def _sem19_body() -> dict[str, Any]:
    """The body that ``profiler._Shape`` writes for the pinned fixture of
    §10.12.6: one ``confirmed`` join and one ``question`` join."""
    from tests.unit.test_connection_join_confirm import _fixture, _shape

    body = _shape(**_fixture()).body()
    assert shape_only(body) is None
    return body


def _four(j: dict[str, Any]) -> tuple[Any, ...]:
    return (j["module"], j["field"], j["target"], j["target_field"])


async def test_sem19_read_hides_the_join_figures_and_fills_both_lists(world) -> None:
    world.rows[2]["body"] = _sem19_body()
    out = (await _call("GET", "")).json()
    assert [(j["module"], j["target"]) for j in out["links"]] == [("invoices", "customers")]
    assert [(j["module"], j["target"]) for j in out["questions"]] == [("payments", "customers")]
    text = json.dumps(out)
    assert "matched" not in text and "checked" not in text and '"verdict"' not in text
    # The id leaves the figures out: the same join with other figures has the same id.
    [q] = [j for j in _sem19_body()["code"]["joins"] if j["verdict"] == "question"]
    assert out["questions"][0]["id"] == integrations.model_item_id({**q, "matched": 0.5})


async def test_sem19_yes_adds_an_admin_join_with_target_field(world) -> None:
    world.rows[2]["body"] = _sem19_body()
    q = (await _call("GET", "")).json()["questions"][0]
    res = await _call("POST", "/2/part", {"section": "code", "key": "joins", "item_id": q["id"], "verdict": "accept"})
    assert res.status_code == 200, res.text
    body = world.rows[2]["body"]
    assert body["admin"]["joins"] == [{"kind": "join", "module": "payments",
                                       "field": "customer_id", "target": "customers",
                                       "target_field": "id"}]
    assert shape_only(body) is None and len(body["code"]["joins"]) == 2


async def test_sem19_no_removes_only_that_code_join(world) -> None:
    world.rows[2]["body"] = _sem19_body()
    q = (await _call("GET", "")).json()["questions"][0]
    res = await _call("POST", "/2/part", {"section": "code", "key": "joins", "item_id": q["id"], "verdict": "reject"})
    assert res.status_code == 200, res.text
    body = world.rows[2]["body"]
    assert [_four(j) for j in body["code"]["joins"]] == [
        ("invoices", "customer_id", "customers", "id")]
    assert shape_only(body) is None


@pytest.mark.parametrize(("part", "match"), [
    ("entities", lambda i: i["key"] == "customers"),
    ("fields", lambda i: (i["entity"], i["key"]) == ("payments", "customer_id")),
])
async def test_sem19_reject_of_an_item_that_a_join_names_drops_that_join(world, part, match) -> None:
    """A code join must name two code entities and their fields (§10.12.4).
    Mutation: drop the join step of the reject, and the write refuses with
    ``shape:code.joins:ref`` (422)."""
    world.rows[2]["body"] = _sem19_body()
    out = (await _call("GET", "")).json()
    [code] = [s for s in out["sections"] if s["section"] == "code"]
    [items] = [p["items"] for p in code["parts"] if p["key"] == part]
    [one] = [i for i in items if match(i["item"])]
    res = await _call("POST", "/2/part", {"section": "code", "key": part, "item_id": one["id"], "verdict": "reject"})
    assert res.status_code == 200, res.text
    body = world.rows[2]["body"]
    assert shape_only(body) is None
    left = [_four(j) for j in body["code"].get("joins", [])]
    if part == "entities":
        assert left == []
    else:
        assert left == [("invoices", "customer_id", "customers", "id")]


# ── 9. SEM-18b-2: the same panel on an API connection ───────────────────────
#
# Spec: ``semantic_model.md`` §10.15 and row SEM-18b-2. The four routes under
# ``/integrations/api/{connection_id}/model`` call the same helpers as the MCP
# routes. The row comes from ``profiler_api.api_row_of``, the one rule of a
# served ``api:`` org row. Here ``store.get_by_id`` is a fake, so the REAL row
# rule runs.

OTHER_ORG = "22222222-2222-2222-2222-222222222222"
API_PROVIDER = "api:zoho_books"


def _api_row(**change: Any) -> SimpleNamespace:
    row = SimpleNamespace(id=CID, provider=API_PROVIDER, owning_app="integrations",
                          scope_kind="org", status="connected", provider_meta={})
    for key, value in change.items():
        setattr(row, key, value)
    return row


@pytest.fixture
def api_world(world, monkeypatch) -> SimpleNamespace:
    """The world of the MCP panel, and one API row of the org. The session
    records its org and asserts none, so a request of org B reaches the row
    rule. Each audit line and each call of the door is recorded."""
    from gateway.connections import store

    w = SimpleNamespace(rows=world, row=_api_row(), sessions=[], audits=[], door=[])

    @asynccontextmanager
    async def session(org: str):
        w.sessions.append(org)
        yield SimpleNamespace(org=org)

    monkeypatch.setattr(integrations, "tenant_session", session)

    async def get_by_id(db: Any, org: str, connection_id: str) -> Any:
        return w.row if org == ORG and connection_id == CID else None

    monkeypatch.setattr(store, "get_by_id", get_by_id)
    monkeypatch.setattr(integrations, "audit_integration",
                        lambda user, org, target, **kw: w.audits.append((org, target, kw)))

    async def door(org: Any, cid: Any) -> str:
        w.door.append((org, cid))
        return profile_trigger.QUEUED

    monkeypatch.setattr(profile_trigger, "request_profile", door)
    return w


async def _api(method: str, path: str, body: Any = None, *, who: Any = None,
               cid: str = CID) -> Any:
    content = json.dumps(body).encode() if body is not None else None
    if content is None and method == "POST":
        content = b"{}"
    return await f.call(who or _who(), method, f"/integrations/api/{cid}/model{path}",
                        routers=(integrations.router,), content=content)


_API_ROUTES = [("GET", ""), ("POST", "/2/part"), ("POST", "/2/approve"),
               ("POST", "/read-again")]


def _api_body(world: Rows, path: str) -> Any:
    return _verdict(world, "admin", "instructions", "reject") if path.endswith("part") else None


async def test_api_with_the_flag_off_each_route_answers_off_or_404_and_writes_nothing(
        api_world, monkeypatch) -> None:
    """Mutation: drop the flag check of ``_model_api_row`` -> a POST writes -> red."""
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    res = await _api("GET", "")
    assert res.status_code == 200 and res.json() == {"connection_id": CID, "state": "off"}
    for method, path in _API_ROUTES[1:]:
        res = await _api(method, path, _api_body(api_world.rows, path))
        assert res.status_code == 404 and res.json()["detail"] == "off", (path, res.text)
    assert api_world.rows.writes == [] and api_world.door == [] and api_world.audits == []
    assert api_world.sessions == []


@pytest.mark.parametrize("method,path", _API_ROUTES)
async def test_api_a_member_without_manage_gets_403(api_world, method, path) -> None:
    """The same refusal as the MCP routes. Mutation: drop ``_REQUIRE_MANAGE``
    from an API route -> its case is not 403 -> red."""
    res = await _api(method, path, _api_body(api_world.rows, path),
                     who=_who(["feature:integrations"]))
    assert res.status_code == 403, res.text
    mcp = await _call(method, path, _api_body(api_world.rows, path),
                      who=_who(["feature:integrations"]))
    assert mcp.status_code == 403 and mcp.json() == res.json()
    assert api_world.rows.writes == [] and api_world.door == [] and api_world.sessions == []


@pytest.mark.parametrize("method,path", _API_ROUTES)
async def test_api_the_id_of_org_a_is_not_found_for_org_b(api_world, method, path) -> None:
    """R5: the org comes from the session. Org B sends the id of the row of
    org A and gets 404, and nothing reads or writes the model. Mutation: drop
    the org of the row read -> org B reads the draft of org A -> red."""
    b = f.user("admin@b.test", OTHER_ORG)
    res = await _api(method, path, _api_body(api_world.rows, path), who=b)
    assert res.status_code == 404, res.text
    assert res.json()["detail"] == "API connection not found."
    assert "Revenue" not in res.text
    assert api_world.sessions == [OTHER_ORG]
    assert api_world.rows.writes == [] and api_world.door == [] and api_world.audits == []


@pytest.mark.parametrize("change", [
    {"provider": "mcp:tally"}, {"provider": "zoho_crm"}, {"owning_app": "crm"},
    {"scope_kind": "member"}, {"status": "disconnected"}])
async def test_api_a_row_that_is_not_a_served_api_org_row_is_404(api_world, change) -> None:
    """The row rule of ``profiler_api.api_row_of``, the same as the profile."""
    api_world.row = _api_row(**change)
    for method, path in _API_ROUTES:
        res = await _api(method, path, _api_body(api_world.rows, path))
        assert res.status_code == 404, (change, path, res.text)
    assert api_world.rows.writes == [] and api_world.door == []


async def test_api_a_bad_id_and_an_unknown_id_are_404(api_world) -> None:
    for cid in ("not-a-uuid", "00000000-0000-0000-0000-0000000000bb"):
        assert (await _api("GET", "", cid=cid)).status_code == 404


async def test_api_a_row_that_needs_reconnect_is_served(api_world) -> None:
    api_world.row = _api_row(status="needs_reconnect")
    assert (await _api("GET", "")).status_code == 200


async def test_api_the_read_has_the_answer_shape_of_the_mcp_read(api_world) -> None:
    """One helper builds both answers. Only the key that names the target
    differs."""
    api = (await _api("GET", "")).json()
    mcp = (await _call("GET", "")).json()
    assert api.pop("connection_id") == CID and mcp.pop("server") == SERVER
    assert api == mcp
    assert api["state"] == "draft" and api["draft"]["version"] == 2


async def test_api_a_reject_removes_one_item_and_audits_the_provider(api_world) -> None:
    res = await _api("POST", "/2/part", _verdict(api_world.rows, "admin", "instructions",
                                                 "reject"))
    assert res.status_code == 200 and res.json() == {"ok": True, "version": 2}
    assert api_world.rows.rows[2]["body"]["admin"]["instructions"] == [{"text": TWIN}]
    [(org, target, kw)] = api_world.audits
    assert (org, target, kw["action"]) == (ORG, API_PROVIDER, "integrations.api_model.part")


async def test_api_approve_records_the_role_of_the_session(api_world) -> None:
    res = await _api("POST", "/2/approve", {"role": "agent"}, who=_who(role="employee"))
    assert res.status_code == 200, res.text
    assert api_world.rows.roles == ["employee"]
    assert api_world.rows.rows[2]["state"] == sm.STATE_APPROVED
    assert api_world.rows.rows[1]["state"] == sm.STATE_ARCHIVED
    [(_org, target, kw)] = api_world.audits
    assert (target, kw["action"]) == (API_PROVIDER, "integrations.api_model.approve")
    # A lower draft is stale, as on the MCP route.
    assert (await _api("POST", "/1/approve")).status_code == 409


@pytest.mark.parametrize("outcome,code", [
    (profile_trigger.QUEUED, 200), (profile_trigger.LIVE, 200),
    (profile_trigger.OFF, 409), (profile_trigger.FAILED, 503),
])
async def test_api_read_again_calls_the_door_with_the_org_and_the_row(
        api_world, monkeypatch, outcome, code) -> None:
    """The same door as the MCP route: the job runs with ``again`` true.
    Mutation: answer ``queued`` with no call of the door -> red."""
    seen: list[tuple[Any, Any]] = []

    async def door(org: Any, cid: Any) -> str:
        seen.append((org, cid))
        return outcome

    monkeypatch.setattr(profile_trigger, "request_profile", door)
    res = await _api("POST", "/read-again", {"connection_id": "00000000-0000-0000-0000-0000000000bb"})
    assert res.status_code == code, res.text
    if code == 200:
        assert res.json() == {"state": outcome}
    assert seen == [(ORG, CID)]
