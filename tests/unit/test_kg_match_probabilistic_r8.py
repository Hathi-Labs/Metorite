"""R8 — KG-22a (task 4177): the name scorer of the graph on a real database.

Spec: ``project-docs/specs/knowledge_graph.md`` §8 and the KG-22a row of §9,
``project-docs/specs/semantic_model.md`` §15.6 to §15.8 (KG-V1). Code:
``gateway/kb_entities/graph.py`` (``score_names``, the call in
``sweep_job``) and ``gateway/kb_entities/probable.py``. The checks with no
database are in ``test_kg_match_probabilistic.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS). The sweep of KG-5 writes
each AMBIGUOUS row, and ``sweep_job`` runs the scorer, so no row here is
hand made. Orgs A and B hold the same addresses and the same names:

1. with the flag for A only, A gets one pick at 0.95 or more, and B stays at
   1/n. No pick points at a record of another org. The log holds no name;
2. a second run gives the same rows;
3. search shows no pick: ``neighbour_edges`` and ``visible_links`` drop it;
4. with the flag off, the next run sets the pick back to 1/n;
5. after a remove of the pick, the next run picks no other row, though the
   runner-up alone would fit. Two display names of one address give no
   pick. Over the row cap, a run writes nothing and logs ``capped``;
6. after a confirm, the next run leaves the kept row and the sibling;
7. a set with a kept row and a new candidate gives no pick;
8. a tie gives no pick, and the review route answers ``suggestion`` for the
   pick and null for the tie;
9. KG-22a-2 (task 5384): a slow scorer times out alone, and the sweep
   commits. A failed ``participant`` form stops the scorer. After an
   unconfirm, the review shows no suggestion with the flag off.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_kc_entities_r8 import (  # noqa: F401
    CAPABILITY,
    CRM,
    PEOPLE,
    _add_member,
    _address,
    _app_dsn,
    _assert_non_priv,
    _in_tenant,
    _ok,
    _principal,
    _set_crm_access,
    ns,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
HOST = f"kg22-{TAG}.test"
EMAIL = "feature:email"
HALF, THIRD = 0.5, round(1 / 3, 4)
#: The words that no log line may hold.
NAMES = ("Asha", "Menon", "Rahul", "Iyer", "Amit", "Kumar", "Neha", "Vik", "Om Sen",
         "Priya", "Ortiz", "Lumen", HOST)


def _person(c: Any, org: str, name: str, address: str) -> str:
    return str(c.execute(text(
        "INSERT INTO people (name, email, status, organization_id) VALUES "
        "(:n, :e, 'active', CAST(:o AS uuid)) RETURNING id"),
        {"n": name, "e": address, "o": org}).scalar_one())


def _contact(c: Any, org: str, first: str, last: str, address: str) -> str:
    return str(c.execute(text(
        "INSERT INTO crm_contacts (first_name, last_name, email, organization_id) VALUES "
        "(:f, :l, :e, CAST(:o AS uuid)) RETURNING id"),
        {"f": first, "l": last, "e": address, "o": org}).scalar_one())


def _mail(c: Any, org: str, account: str, sender: str, name: str) -> str:
    return str(c.execute(text(
        "INSERT INTO email_messages (account_id, provider_message_id, folder, "
        "from_address, to_addresses, subject, body_text, received_at, "
        "organization_id) VALUES (CAST(:a AS uuid), :pm, 'inbox', CAST(:f AS jsonb), "
        "'[]'::jsonb, 'Hi', 'body', now(), CAST(:o AS uuid)) RETURNING id"),
        {"a": account, "pm": uuid.uuid4().hex, "o": org,
         "f": json.dumps({"email": sender, "name": name})}).scalar_one())


def _seed(c: Any, org: str, owner: str) -> dict[str, str]:
    """Three sets of one org:

    * ``e1``: "Asha Menon" <asha@>. Candidates: the person Asha Menon and
      the contact Rahul Iyer. One name fits, so one pick.
    * ``e2``: "Amit Kumar" <amit@>. Two contacts Amit Kumar: a tie.
    * ``e3``: "Neha Rao" <neha@>. Contacts Vik Das and Om Sen: no name fits.
    """
    s: dict[str, str] = {}
    s["account"] = str(c.execute(text(
        "INSERT INTO email_accounts (user_id, provider, email_address, "
        "credentials_encrypted, in_all_inboxes, organization_id) VALUES (:u, "
        "'microsoft', :m, 'x', true, CAST(:o AS uuid)) RETURNING id"),
        {"u": owner, "m": f"box-{uuid.uuid4().hex[:8]}@kg22.test", "o": org}).scalar_one())
    s["asha"] = _person(c, org, "Asha Menon", f"asha@{HOST}")
    s["rahul"] = _contact(c, org, "Rahul", "Iyer", f"ASHA@{HOST}")
    s["amit1"] = _contact(c, org, "Amit", "Kumar", f"amit@{HOST}")
    s["amit2"] = _contact(c, org, "Amit", "Kumar", f"amit@{HOST}")
    s["vik"] = _contact(c, org, "Vik", "Das", f"neha@{HOST}")
    s["om"] = _contact(c, org, "Om", "Sen", f"neha@{HOST}")
    s["e1"] = _mail(c, org, s["account"], f"Asha@{HOST}", "Asha Menon")
    s["e2"] = _mail(c, org, s["account"], f"amit@{HOST}", "Amit Kumar")
    s["e3"] = _mail(c, org, s["account"], f"neha@{HOST}", "Neha Rao")
    return s


@pytest.fixture
def world(ns, monkeypatch):  # noqa: F811 — a fixture
    """Both orgs seeded alike. The sweep and the review are on for each org,
    and the scorer for org A only."""
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "graph_sweep_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_review_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_name_match_orgs", ns.org_a, raising=False)
    w: dict[str, Any] = {}
    for side, org in (("a", ns.org_a), ("b", ns.org_b)):
        manager = _address(f"manager-{side}")
        _add_member(ns, org, manager)
        _set_crm_access(ns, org, "everyone", [])
        with ns.admin_engine.begin() as c:
            w[side] = _seed(c, org, manager)
        w[f"manager_{side}"] = _principal(manager, org, CAPABILITY, CRM, PEOPLE, EMAIL)
    ns.w = w
    yield ns
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE page_id IS NULL"))
        for side in ("a", "b"):
            s = w[side]
            c.execute(text("DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
                      {"a": s["account"]})
            c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                      {"a": s["account"]})
        c.execute(text("DELETE FROM crm_contacts WHERE email ILIKE :h"), {"h": f"%@{HOST}"})
        c.execute(text("DELETE FROM people WHERE email ILIKE :h"), {"h": f"%@{HOST}"})


async def _run(p: Any, org: str) -> None:
    """One night: the ``graph.sweep`` handler, as the worker runs it."""
    from gateway.kb_entities import graph

    await _in_tenant(p, org, lambda db: graph.sweep_job(db, {}))


def _rows(p: Any, org: str) -> dict[tuple[str, str], dict[str, Any]]:
    """Each `participant` row of *org*, by (source, target)."""
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text AS id, source_id, target_id, provenance, confidence, "
            "created_by, removed_at IS NOT NULL AS removed, removed_by FROM kb_links "
            "WHERE organization_id = CAST(:o AS uuid) AND page_id IS NULL "
            "AND relation = 'participant'"), {"o": org}).fetchall()
    return {(r.source_id, r.target_id): {
        "id": r.id, "provenance": r.provenance, "confidence": round(float(r.confidence), 4),
        "created_by": r.created_by, "removed": r.removed, "removed_by": r.removed_by,
    } for r in rows}


def _expected_pick() -> float:
    """The score of the pick of ``e1``, from the scorer itself."""
    from gateway.kb_entities import probable

    pick, scores = probable.score_set("Asha Menon", HOST, [
        probable.Candidate("person:a", "person", "Asha Menon"),
        probable.Candidate("contact:r", "contact", "Rahul Iyer")])
    assert pick == "person:a"
    return scores["person:a"]


# ── 1. The flag of org A only, no pair across orgs, no name in the log ──────

async def test_the_flag_of_a_picks_in_a_only_and_logs_no_name(world, app_engine, caplog) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    import structlog

    a, b = world.org_a, world.org_b
    sa, sb = world.w["a"], world.w["b"]
    with structlog.testing.capture_logs() as logs:
        await _run(world, a)
        await _run(world, b)
    rows_a, rows_b = _rows(world, a), _rows(world, b)

    pick = rows_a[(sa["e1"], sa["asha"])]
    assert pick["provenance"] == "AMBIGUOUS" and pick["confidence"] == _expected_pick() == 0.9974
    assert pick["created_by"] == "system:identifier"
    assert rows_a[(sa["e1"], sa["rahul"])]["confidence"] == HALF
    # The tie and the set that no name fits give no pick.
    for t in ("amit1", "amit2"):
        assert rows_a[(sa["e2"], sa[t])] | {"id": None} == {
            "id": None, "provenance": "AMBIGUOUS", "confidence": HALF,
            "created_by": "system:identifier", "removed": False, "removed_by": None}
    for t in ("vik", "om"):
        assert rows_a[(sa["e3"], sa[t])]["confidence"] == HALF
    # Org B holds the same names, and its flag is off.
    assert {(r["provenance"], r["confidence"]) for r in rows_b.values()} == {("AMBIGUOUS", HALF)}
    assert len(rows_b) == 6 and {k[0] for k in rows_b} == {sb["e1"], sb["e2"], sb["e3"]}

    # No pick, in any org, points at a record of another org.
    with world.admin_engine.connect() as c:
        picks = c.execute(text(
            "SELECT l.organization_id::text AS org, l.target_kind, "
            "COALESCE(p.organization_id, k.organization_id)::text AS target_org "
            "FROM kb_links l "
            "LEFT JOIN people p ON l.target_kind = 'person' AND p.id::text = l.target_id "
            "LEFT JOIN crm_contacts k ON l.target_kind = 'contact' AND k.id::text = l.target_id "
            "WHERE l.page_id IS NULL AND l.relation = 'participant' "
            "AND l.provenance = 'AMBIGUOUS' AND l.confidence >= 0.95")).fetchall()
    assert [(r.org, r.target_org) for r in picks] == [(a, a)]

    # The log holds counts only. Non-vacuity: the scorer did log its line.
    done = [e for e in logs if e.get("event") == "graph.name_match.done"]
    assert len(done) == 1 and done[0]["picks"] == 1 and done[0]["written"] == 1
    assert done[0]["sets"] == 3 and done[0]["capped"] is False
    text_of_logs = json.dumps(logs, default=str) + caplog.text
    for word in NAMES:
        assert word not in text_of_logs, word


# ── 2. A second run gives the same rows ─────────────────────────────────────

async def test_a_second_run_gives_the_same_rows(world) -> None:
    org = world.org_a
    await _run(world, org)
    first = _rows(world, org)
    await _run(world, org)
    assert _rows(world, org) == first
    assert sum(r["confidence"] >= 0.95 for r in first.values()) == 1


# ── 3. Search shows no pick ─────────────────────────────────────────────────

async def test_search_shows_no_pick(world) -> None:
    from gateway.kb_entities import graph, visibility

    from tests.unit.test_kg_entity_visibility_r8 import _as

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _run(world, org)
    pick = _rows(world, org)[(s["e1"], s["asha"])]
    assert pick["confidence"] >= 0.95
    nodes = [("email", s["e1"]), ("person", s["asha"])]
    kinds = ["email", "person", "contact"]

    async def neighbours() -> list[Any]:
        return await graph.neighbour_edges(admin, nodes, kinds=kinds)

    assert await _as(world, admin, neighbours) == []
    edges = await _in_tenant(world, org, lambda db: graph.read_edges(db, admin, "email", s["e1"]))
    assert {e.id for e in edges} >= {pick["id"]}
    assert await _as(world, admin, lambda: visibility.visible_links(admin, edges)) == []

    # Non-vacuity: the same row as INFERRED reaches both reads.
    with world.admin_engine.begin() as c:
        c.execute(text("UPDATE kb_links SET provenance = 'INFERRED' WHERE id = CAST(:i AS uuid)"),
                  {"i": pick["id"]})
    got = await _as(world, admin, neighbours)
    assert {(n.node_id, n.id) for n in got} == {(s["e1"], s["asha"]), (s["asha"], s["e1"])}
    edges = await _in_tenant(world, org, lambda db: graph.read_edges(db, admin, "email", s["e1"]))
    shown = await _as(world, admin, lambda: visibility.visible_links(admin, edges))
    assert [e.id for e in shown] == [pick["id"]]


# ── 4. The flag off: the next run clears the pick ───────────────────────────

async def test_with_the_flag_off_the_next_run_clears_the_pick(world, monkeypatch) -> None:
    from acb_common import get_settings

    org, s = world.org_a, world.w["a"]
    await _run(world, org)
    assert _rows(world, org)[(s["e1"], s["asha"])]["confidence"] >= 0.95
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "", raising=False)
    await _run(world, org)
    rows = _rows(world, org)
    assert rows[(s["e1"], s["asha"])]["confidence"] == HALF
    assert {(r["provenance"], r["confidence"]) for r in rows.values()} == {("AMBIGUOUS", HALF)}


# ── 5. A removed pick: the runner-up never becomes the pick ────────────────

def _company(c: Any, org: str, name: str, website: str) -> str:
    return str(c.execute(text(
        "INSERT INTO crm_companies (name, website, organization_id) VALUES "
        "(:n, :w, CAST(:o AS uuid)) RETURNING id"),
        {"n": name, "w": website, "o": org}).scalar_one())


async def test_after_a_remove_of_the_pick_the_runner_up_is_no_pick(world) -> None:
    """Three candidates of ``priya@``. Two contacts Priya Shah, each of a
    company named Lumen, and the display name names Lumen. Only the first
    Lumen has the mail domain as its host, so its contact is the pick. The
    third candidate is the contact Ben Ortiz. Once a manager removes the
    pick, the runner-up alone WOULD fit, so a scorer that reads the live
    rows would pick it. The scorer reads the tables, so it picks nothing."""
    from gateway.kb_entities import graph, probable

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    address = f"priya@{HOST}"
    with world.admin_engine.begin() as c:
        lumen = _company(c, org, "Lumen", f"https://www.{HOST}/about")
        winner = _contact(c, org, "Priya", "Shah", address)
        c.execute(text("UPDATE crm_contacts SET company_id = CAST(:co AS uuid) "
                       "WHERE id = CAST(:i AS uuid)"), {"co": lumen, "i": winner})
        other_lumen = _company(c, org, "Lumen", "https://lumen-other.test")
        runner = _contact(c, org, "Priya", "Shah", address)
        c.execute(text("UPDATE crm_contacts SET company_id = CAST(:co AS uuid) "
                       "WHERE id = CAST(:i AS uuid)"), {"co": other_lumen, "i": runner})
        other = _contact(c, org, "Ben", "Ortiz", address)
        mail = _mail(c, org, s["account"], address, "Priya Shah - Lumen")
    await _run(world, org)
    rows = _rows(world, org)
    assert rows[(mail, winner)]["confidence"] >= 0.95
    assert rows[(mail, runner)]["confidence"] == THIRD == rows[(mail, other)]["confidence"]
    # The premise: without the winner, the runner-up is a pick.
    alone = probable.score_set("Priya Shah - Lumen", HOST, [
        probable.Candidate("r", "contact", "Priya Shah", "Lumen", "lumen-other.test"),
        probable.Candidate("o", "contact", "Ben Ortiz")])
    assert alone[0] == "r"

    pick = rows[(mail, winner)]["id"]
    assert await _in_tenant(world, org, lambda db: graph.remove_edge(db, admin, pick))
    await _run(world, org)
    rows = _rows(world, org)
    assert rows[(mail, winner)]["removed"]
    for t in (runner, other):
        assert rows[(mail, t)] | {"id": None} == {
            "id": None, "provenance": "AMBIGUOUS", "confidence": THIRD,
            "created_by": "system:identifier", "removed": False, "removed_by": None}
    assert not [r for k, r in rows.items()
                if k[0] == mail and not r["removed"] and r["confidence"] >= 0.95]


# ── 5b. Two display names of one address: no pick ──────────────────────────

async def test_two_display_names_of_one_address_give_no_pick(world) -> None:
    """The mail names ``two@`` as "Asha Menon" in From and "Rahul Iyer" in
    To. Each name alone fits one candidate, so the set has no single name."""
    org, s = world.org_a, world.w["a"]
    address = f"two@{HOST}"
    with world.admin_engine.begin() as c:
        asha = _person(c, org, "Asha Menon", address)
        rahul = _contact(c, org, "Rahul", "Iyer", address)
        mail = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, subject, body_text, received_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :pm, 'inbox', CAST(:f AS jsonb), "
            "CAST(:t AS jsonb), 'Hi', 'body', now(), CAST(:o AS uuid)) RETURNING id"),
            {"a": s["account"], "pm": uuid.uuid4().hex, "o": org,
             "f": json.dumps({"email": address, "name": "Asha Menon"}),
             "t": json.dumps([{"email": address, "name": "Rahul Iyer"}])}).scalar_one())
        # The control: the same set with one name gives a pick.
        one = _mail(c, org, s["account"], address, "Asha Menon")
    await _run(world, org)
    rows = _rows(world, org)
    assert rows[(one, asha)]["confidence"] >= 0.95
    assert {rows[(mail, t)]["confidence"] for t in (asha, rahul)} == {HALF}


# ── 5c. Over the row cap: the run writes nothing ───────────────────────────

async def test_over_the_row_cap_the_run_writes_nothing_and_logs_capped(
        world, monkeypatch) -> None:
    import structlog
    from gateway.kb_entities import graph

    org, s = world.org_a, world.w["a"]
    # Org A reads 6 rows. A cap of 2 reads 3, and 3 is over the cap.
    monkeypatch.setattr(graph, "NAME_MATCH_MAX_ROWS", 2)
    with structlog.testing.capture_logs() as logs:
        await _run(world, org)
    rows = _rows(world, org)
    assert {(r["provenance"], r["confidence"]) for r in rows.values()} == {("AMBIGUOUS", HALF)}
    assert [e for e in logs if e.get("event") == "graph.name_match.capped"]
    done = [e for e in logs if e.get("event") == "graph.name_match.done"]
    assert len(done) == 1 and done[0]["capped"] is True and done[0]["written"] == 0
    # Non-vacuity: the default cap writes the pick of e1.
    monkeypatch.setattr(graph, "NAME_MATCH_MAX_ROWS", 100_000)
    await _run(world, org)
    assert _rows(world, org)[(s["e1"], s["asha"])]["confidence"] >= 0.95


# ── 6. A confirmed pick: the next run leaves the set ────────────────────────

async def test_after_a_confirm_the_next_run_leaves_the_set(world) -> None:
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _run(world, org)
    pick = _rows(world, org)[(s["e1"], s["asha"])]
    done = await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, pick["id"]))
    assert done is not None and len(done.changed) == 1
    after = _rows(world, org)
    assert after[(s["e1"], s["asha"])]["provenance"] == "EXTRACTED"
    assert after[(s["e1"], s["asha"])]["created_by"] == admin.email.lower()
    assert after[(s["e1"], s["rahul"])]["removed"]
    await _run(world, org)
    assert _rows(world, org) == after


# ── 7. A kept row and a new candidate: no pick ──────────────────────────────

async def test_a_set_with_a_kept_row_and_a_new_candidate_gives_no_pick(world) -> None:
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _run(world, org)
    vik = _rows(world, org)[(s["e3"], s["vik"])]
    assert await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, vik["id"]))
    # A new contact whose name fits the mail. Alone, it would be the pick.
    with world.admin_engine.begin() as c:
        neha = _contact(c, org, "Neha", "Rao", f"neha@{HOST}")
    await _run(world, org)
    rows = _rows(world, org)
    assert rows[(s["e3"], neha)]["provenance"] == "AMBIGUOUS"
    assert rows[(s["e3"], neha)]["confidence"] == THIRD
    assert rows[(s["e3"], s["vik"])]["provenance"] == "EXTRACTED"
    assert rows[(s["e3"], s["om"])]["removed"]


# ── 8. The review route: the suggestion of a pick, and null for a tie ───────

async def test_the_review_answers_the_suggestion_and_null_for_a_tie(world) -> None:
    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _run(world, org)
    rows = _rows(world, org)
    got = await _ok(world, admin, "GET", "/knowledge/graph/review")
    mine = {x["source"]["id"]: x for x in got["sets"]
            if x["source"]["id"] in (s["e1"], s["e2"], s["e3"])}
    assert set(mine) == {s["e1"], s["e2"], s["e3"]}
    pick = rows[(s["e1"], s["asha"])]
    assert mine[s["e1"]]["suggestion"] == pick["id"]
    scores = {c["edge_id"]: c["score"] for c in mine[s["e1"]]["candidates"]}
    assert scores == {pick["id"]: _expected_pick(), rows[(s["e1"], s["rahul"])]["id"]: HALF}
    assert mine[s["e2"]]["suggestion"] is None
    assert mine[s["e3"]]["suggestion"] is None
    assert {c["score"] for c in mine[s["e2"]]["candidates"]} == {HALF}
    assert "Asha" not in json.dumps(got) and HOST not in json.dumps(got)


# ── 9. KG-22a-2 (task 5384): a slow scorer fails alone ─────────────────────

async def test_a_slow_scorer_times_out_alone_and_the_sweep_commits(world, monkeypatch) -> None:
    """The read of the scorer sleeps past its budget. The LOCAL
    ``statement_timeout`` stops it, its savepoint rolls back, and the rows of
    the sweep commit. The session gets its old timeout back."""
    import structlog
    from gateway.kb_entities import graph

    org, s = world.org_a, world.w["a"]
    slow = graph._NAME_SETS_SQL.replace(
        "FROM kb_links l ", "FROM kb_links l CROSS JOIN pg_sleep(3) AS z ", 1)
    assert slow != graph._NAME_SETS_SQL
    monkeypatch.setattr(graph, "_NAME_SETS_SQL", slow)
    monkeypatch.setattr(graph, "NAME_MATCH_MAX_S", 1.0)
    monkeypatch.setattr(graph, "NAME_MATCH_MIN_S", 0.1)

    async def job(db: Any) -> str:
        await graph.sweep_job(db, {})
        return str((await db.execute(text("SELECT current_setting('statement_timeout')")))
                   .scalar_one())

    with structlog.testing.capture_logs() as logs:
        after = await _in_tenant(world, org, job)
    with world.admin_engine.connect() as c:
        before = str(c.execute(text("SELECT current_setting('statement_timeout')")).scalar_one())
    assert after == before
    failed = [e for e in logs if e.get("event") == "graph.name_match.failed"]
    assert len(failed) == 1 and failed[0]["error"] != "RuntimeError"
    assert not [e for e in logs if e.get("event") == "graph.name_match.done"]
    # The sweep committed each row, and the scorer wrote no pick.
    rows = _rows(world, org)
    assert len(rows) == 6
    assert {(r["provenance"], r["confidence"]) for r in rows.values()} == {("AMBIGUOUS", HALF)}
    # Non-vacuity: with the fast read, the same job writes the pick. After a
    # SUCCESS too, the session holds its old timeout for ``queue.complete``.
    monkeypatch.setattr(graph, "_NAME_SETS_SQL", slow.replace(" CROSS JOIN pg_sleep(3) AS z", ""))

    async def timed_job(db: Any) -> tuple[str, str, list[str]]:
        seen: list[str] = []
        real = graph.score_names

        async def spy(d: Any, o: str, **kw: Any) -> Any:
            got = await real(d, o, **kw)
            seen.append(str((await d.execute(text(
                "SELECT current_setting('statement_timeout')"))).scalar_one()))
            return got

        monkeypatch.setattr(graph, "score_names", spy)
        first = str((await db.execute(text("SELECT current_setting('statement_timeout')")))
                    .scalar_one())
        await graph.sweep_job(db, {})
        last = str((await db.execute(text("SELECT current_setting('statement_timeout')")))
                   .scalar_one())
        return first, last, seen

    with structlog.testing.capture_logs() as logs:
        first, last, seen = await _in_tenant(world, org, timed_job)
    done = [e for e in logs if e.get("event") == "graph.name_match.done"]
    assert len(done) == 1 and done[0]["written"] == 1
    # The scorer ran under its own LOCAL limit, and the job got the old one back.
    assert len(seen) == 1 and seen[0] != first
    assert last == first
    assert _rows(world, org)[(s["e1"], s["asha"])]["confidence"] == _expected_pick()


# ── 10. KG-22a-2: a failed participant form stops the scorer ────────────────

async def test_a_failed_participant_form_stops_the_scorer(world, monkeypatch) -> None:
    """One ``participant`` form fails in its savepoint. Its rows keep the
    state of yesterday, and the scorer writes nothing on them."""
    import structlog
    from gateway.kb_entities import graph

    org, s = world.org_a, world.w["a"]
    await _run(world, org)
    pick = _rows(world, org)[(s["e1"], s["asha"])]
    assert pick["confidence"] == _expected_pick()
    # The state of an old row that the scorer would raise to the pick.
    with world.admin_engine.begin() as c:
        c.execute(text("UPDATE kb_links SET confidence = 0.5 WHERE id = CAST(:i AS uuid)"),
                  {"i": pick["id"]})
    real = graph._write_edges

    async def broken(db: Any, o: str, form: Any, extra: Any = None) -> int:
        made = await real(db, o, form, extra)
        if form.relation == "participant" and form.target_kind == "contact":
            raise RuntimeError("boom")
        return made

    monkeypatch.setattr(graph, "_write_edges", broken)
    with structlog.testing.capture_logs() as logs:
        await _run(world, org)
    assert [e["reason"] for e in logs if e.get("event") == "graph.name_match.skipped"] == [
        "form_failed"]
    assert not [e for e in logs if e.get("event") == "graph.name_match.done"]
    assert _rows(world, org)[(s["e1"], s["asha"])]["confidence"] == HALF
    # Non-vacuity: with the form whole again, the scorer writes the pick.
    monkeypatch.setattr(graph, "_write_edges", real)
    await _run(world, org)
    assert _rows(world, org)[(s["e1"], s["asha"])]["confidence"] == _expected_pick()


# ── 11. KG-22a-2: an unconfirm makes no suggestion with the flag off ───────

async def test_after_an_unconfirm_the_flag_off_shows_no_suggestion(world, monkeypatch) -> None:
    """A confirm that removes no sibling, then its unconfirm, leaves the row
    at 1.0, and no scorer wrote it. With the scorer off for the org, the
    review shows no suggestion."""
    from acb_common import get_settings
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _run(world, org)
    pick = _rows(world, org)[(s["e1"], s["asha"])]
    done = await _in_tenant(world, org, lambda db: graph.confirm_edge(
        db, admin, pick["id"], siblings=()))
    assert done is not None and done.changed == ()
    back = await _in_tenant(world, org, lambda db: graph.unconfirm_edge(db, admin, pick["id"]))
    assert back is not None and back.changed == ()
    row = _rows(world, org)[(s["e1"], s["asha"])]
    assert (row["provenance"], row["confidence"]) == ("AMBIGUOUS", 1.0)

    async def suggestion() -> Any:
        got = await _ok(world, admin, "GET", "/knowledge/graph/review")
        mine = [x for x in got["sets"] if x["source"]["id"] == s["e1"]]
        assert len(mine) == 1
        return mine[0]["suggestion"]

    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", "", raising=False)
    assert await suggestion() is None
    # Non-vacuity: with the scorer on, the same set shows the row.
    monkeypatch.setattr(get_settings(), "graph_name_match_orgs", org, raising=False)
    assert await suggestion() == pick["id"]
