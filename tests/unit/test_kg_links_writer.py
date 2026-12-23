"""WS-KG KG-4 — the writers of ``kb_links``, with no database.

Spec: ``project-docs/specs/knowledge_graph.md`` §3.2, §4.1, §4.3, §4.4 and
the KG-4 row of §9. Code: ``gateway/kb_entities/graph.py``. The R8 suite is
``tests/unit/test_kg_links_r8.py``.

Fences (R7):

* ``kg-one-writer-each-form``: one module writes the page rows
  (``routes/knowledge/backlinks.py``) and one writes the graph rows
  (``kb_entities/graph.py``), each with one INSERT.
* ``kg-no-graph-row-with-page``: the graph INSERT writes ``page_id`` NULL,
  and the removal touches a row with ``page_id`` NULL only.
* ``kg-evidence-end``: each relation names the end that holds its link.
* ``kg-closed-relations``: the writer refuses a relation outside
  ``RELATIONS``, and ``RELATIONS`` equals the rows of §4.1 that are built.
* ``kg-ambiguous-rows`` (KG-5): only a relation that §4.1 marks "or
  AMBIGUOUS" counts candidates, and only a KG-5 form does it.
* ``kg-no-free-mail-company`` (KG-5): the domain forms import
  ``CONSUMER_DOMAINS`` and leave out each of its domains.
* ``kg-switch``: ``GRAPH_SWEEP_ORGS`` is off by default, and the seed hook
  opens no session for an org off the switch.
* ``kg-no-company-entity`` (KG-31b): ``graph.py`` calls no
  ``ensure_entity``, and no file names ``add_aliases`` or ``remove_aliases``.
"""

from __future__ import annotations

import ast
import itertools
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.kb_entities import graph
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS

_ROOT = Path(__file__).resolve().parents[2]
_SPEC = _ROOT / "project-docs/specs/knowledge_graph.md"
_GATEWAY = _ROOT / "apps/services/gateway/gateway"
_INSERT = re.compile(r"\bINSERT\s+INTO\s+kb_links\b", re.IGNORECASE)

#: The relations of §4.1 that a writer of today writes. KG-10 adds
#: `mentions` and `relates_to`. Each slice adds its row here and in
#: `RELATIONS`.
PINNED = ("links_to", "deal_contact", "deal_company", "contact_company",
          "activity_on", "origin", "task_link", "attendee", "participant",
          "domain_company", "books_customer", "studio_relation")


def _migration() -> str:
    for path in sorted((_ROOT / "infra/postgres").glob("*.sql")):
        body = path.read_text(encoding="utf-8")
        if "CREATE UNIQUE INDEX IF NOT EXISTS kb_links_graph_key" in body:
            return body
    raise AssertionError("no migration makes kb_links_graph_key")


def _strings(source: str) -> list[str]:
    """Each string literal of *source*, with the parts of an implicit join
    joined, as the parser sees them."""
    return [n.value for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def _spec_table() -> dict[str, tuple[str, str]]:
    """The slice and the provenance of each row of the table of §4.1."""
    body = _SPEC.read_text(encoding="utf-8")
    start = body.index("### 4.1 The relations")
    end = body.index("### 4.2", start)
    rows: dict[str, tuple[str, str]] = {}
    for line in body[start:end].splitlines():
        m = re.match(r"\|\s*`([a-z_]+)`\s*\|[^|]*\|[^|]*\|([^|]*)\|([^|]*)\|", line)
        if m:
            rows[m.group(1)] = (m.group(2).strip(), m.group(3).strip())
    return rows


def _spec_rows() -> dict[str, str]:
    """The relation and the slice of each row of the table of §4.1."""
    return {name: slice_ for name, (slice_, _prov) in _spec_table().items()}


# ── The closed list ─────────────────────────────────────────────────────────


def test_relations_equal_the_pinned_list() -> None:
    assert tuple(graph.RELATIONS) == PINNED


def test_relations_equal_the_built_kg4_and_kg5_rows_of_the_spec() -> None:
    rows = _spec_rows()
    assert len(rows) >= 12, "the table of §4.1 did not parse"
    built = {name for name, slice_ in rows.items()
             if slice_.startswith("Built") or "KG-4" in slice_ or "KG-5" in slice_}
    assert built == set(graph.RELATIONS)
    assert "mentions" not in graph.RELATIONS  # KG-10
    assert "relates_to" not in graph.RELATIONS  # KG-10


def test_every_relation_is_extracted_or_ambiguous_as_the_spec_says() -> None:
    table = _spec_table()
    for rel in graph.RELATIONS.values():
        assert rel.provenance in graph.PROVENANCES
        assert rel.provenance == "EXTRACTED"
        assert rel.ambiguous == ("AMBIGUOUS" in table[rel.name][1]), rel.name
    # A host that two companies share gives no row, so `domain_company` is
    # never AMBIGUOUS (KG-5 review).
    assert {r.name for r in graph.RELATIONS.values() if r.ambiguous} == {
        "attendee", "participant", "books_customer"}


def test_every_relation_names_its_evidence_end() -> None:
    for rel in graph.RELATIONS.values():
        assert rel.evidence in ("source", "app"), rel.name
        assert set(rel.sources) <= set(graph.NODE_KINDS), rel.name
        assert set(rel.targets) <= set(graph.NODE_KINDS), rel.name
        if rel.evidence == "app":
            kinds = graph.APP_KINDS[rel.app or ""]
            assert set(rel.sources) | set(rel.targets) <= kinds, rel.name
        else:
            assert rel.app is None, rel.name


# ── The writer refuses what the list does not hold ─────────────────────────


def test_each_sweep_form_is_a_listed_relation_and_passes_the_check() -> None:
    seen = set()
    for form in (*graph.SWEEP_FORMS, *graph.CONNECTION_FORMS, *graph.STUDIO_FORMS):
        assert graph.check_form(form).name == form.relation
        seen.add(form.relation)
    # KG-20: `books_customer` comes from an outside read, not from the sweep.
    assert seen == set(PINNED) - {"links_to"}
    assert {f.relation for f in graph.CONNECTION_FORMS} == {"books_customer"}
    assert "books_customer" not in {f.relation for f in graph.SWEEP_FORMS}
    # BRAIN-7: the Studio forms join the sweep behind their own flag only.
    assert {f.relation for f in graph.STUDIO_FORMS} == {"studio_relation"}
    assert "studio_relation" not in {f.relation for f in graph.SWEEP_FORMS}
    assert graph.SWEEP_FORMS == graph.STRUCTURAL_FORMS + graph.RESOLVE_FORMS


def test_only_the_kg5_forms_count_candidates() -> None:
    assert not any(f.ambiguous or f.identifier for f in graph.STRUCTURAL_FORMS)
    assert all(f.identifier for f in graph.RESOLVE_FORMS)
    for form in graph.RESOLVE_FORMS:
        assert re.search(r"\bAS n\b", form.select), form
        assert form.ambiguous == graph.RELATIONS[form.relation].ambiguous, form
    assert {(f.relation, f.source_kind, f.target_kind) for f in graph.RESOLVE_FORMS} == {
        ("participant", "email", "person"), ("participant", "email", "contact"),
        ("participant", "whatsapp", "contact"),
        ("domain_company", "email", "company"), ("attendee", "meeting", "person"),
    }


def test_the_address_attendee_form_runs_after_the_id_form() -> None:
    order = [(f.relation, f.identifier) for f in graph.SWEEP_FORMS]
    assert order.index(("attendee", False)) < order.index(("attendee", True))
    (form,) = [f for f in graph.RESOLVE_FORMS if f.relation == "attendee"]
    assert graph._ATTENDEE_IDS in form.select  # an id pair stays at n = 1


def test_the_insert_gives_ambiguous_rows_at_one_over_n() -> None:
    sql = graph._INSERT_EDGES_SQL
    assert "CASE WHEN e.n > 1 THEN 'AMBIGUOUS' ELSE CAST(:prov AS text) END" in sql
    assert "CAST(:conf AS real) / GREATEST(e.n, 1)" in sql
    assert "min({count}) AS n" in sql and "GROUP BY x.s, x.t" in sql


def test_the_reconcile_touches_own_live_identifier_rows_only() -> None:
    """§4.4 and the KG-5 review: only a row of an identifier form, with no
    `removed_at`, changes after it is written."""
    for sql in (graph._UPDATE_EDGES_SQL, graph._DELETE_STALE_SQL):
        assert graph._OWN_ROWS in sql
    for clause in ("l.removed_at IS NULL", "l.created_by = :by", "l.page_id IS NULL",
                   "l.organization_id = CAST(:org AS uuid)"):
        assert clause in graph._OWN_ROWS
    form = graph.STRUCTURAL_FORMS[0]
    assert graph._params("o", form, graph.check_form(form))["by"] == graph.SYSTEM
    for form in graph.RESOLVE_FORMS:
        assert graph._params("o", form, graph.check_form(form))["by"] == graph.RESOLVER
    assert graph.RESOLVER != graph.SYSTEM
    # The update writes only a row whose value differs, so a sweep with no
    # change counts 0.
    assert "IS DISTINCT FROM" in graph._UPDATE_EDGES_SQL


async def test_the_reconcile_refuses_a_structural_form() -> None:
    with pytest.raises(ValueError):
        await graph._reconcile(object(), "o", graph.STRUCTURAL_FORMS[0])


def test_the_domain_forms_never_map_a_free_mail_or_site_host() -> None:
    src = (_GATEWAY / "kb_entities/graph.py").read_text(encoding="utf-8")
    assert "from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS" in src
    assert "gmail.com" not in src  # imported, never copied (§4.2)
    (form,) = [f for f in graph.RESOLVE_FORMS if f.relation == "domain_company"]
    for domain in CONSUMER_DOMAINS | graph.SITE_HOSTS:
        assert f"'{domain}'" in form.select
    assert "HAVING count(DISTINCT c.t) = 1" in form.select  # a shared host names none
    assert "co.email" not in src  # the website host only (KG-5 review)


#: The pinned site hosts. A change here is a change of what names a company.
_SITE_HOSTS = frozenset({
    "linkedin.com", "facebook.com", "instagram.com", "twitter.com", "x.com",
    "youtube.com", "sites.google.com", "wixsite.com", "business.site",
    "github.io", "wordpress.com", "medium.com", "linktr.ee", "behance.net",
    "dribbble.com", "pinterest.com", "tiktok.com", "quora.com",
    "vercel.app", "netlify.app", "herokuapp.com",
    "github.com", "gitlab.com", "bitbucket.org", "google.com", "goo.gl",
    "docs.google.com", "drive.google.com", "play.google.com", "notion.so",
    "slack.com", "zoom.us", "calendly.com", "apple.com", "microsoft.com",
    "office.com", "live.com", "outlook.com", "amazon.com", "amazonaws.com",
    "cloudfront.net",
    "crunchbase.com", "glassdoor.com", "indeed.com", "naukri.com",
    "justdial.com", "indiamart.com", "tradeindia.com",
    "whatsapp.com", "t.me", "telegram.me", "wa.me", "bit.ly", "tinyurl.com",
})


def test_the_site_hosts_are_pinned() -> None:
    assert _SITE_HOSTS == graph.SITE_HOSTS
    # A host under a site host is left out too.
    assert "LIKE '%.' || sh.v" in graph._COMPANY_HOSTS


def test_no_not_in_over_a_select_in_the_graph() -> None:
    """A ``NOT IN (SELECT`` over a form is quadratic on a big org. The graph
    uses ``NOT EXISTS``, which Postgres plans as a hash anti-join."""
    for name in ("graph.py", "registry.py"):
        src = (_GATEWAY / "kb_entities" / name).read_text(encoding="utf-8")
        assert not re.search(r"NOT\s+IN\s*\(\s*SELECT", src, re.IGNORECASE), name
    assert "AND NOT EXISTS (SELECT 1 FROM ({select}) AS x" in graph._DELETE_STALE_SQL


def test_no_form_reads_a_private_field_of_people() -> None:
    """`routes/tasks/people.py` PRIVATE_FIELDS: the graph never reads one."""
    from gateway.routes.tasks.people import PRIVATE_FIELDS

    sql = " ".join(f.select for f in graph.SWEEP_FORMS)
    for name in PRIVATE_FIELDS:
        assert not re.search(rf"\bp\.{name}\b", sql), name
    assert "p.phone" not in sql and "p.personal_email" not in sql


def test_the_kg5_forms_hold_no_third_record() -> None:
    """§4.3: each form reads the record that holds the identifier and the
    records of the candidates, and no other table."""
    tables = {
        ("participant", "email"): {"email_messages", "people", "crm_contacts"},
        # WS-WB WB-1a: `wa_accounts` only filters the owner kind
        # (`graph._MEMBER_NUMBER_MESSAGE`). No column of it is a record.
        ("participant", "whatsapp"): {"wa_messages", "wa_accounts", "crm_contacts"},
        ("domain_company", "email"): {"email_messages", "crm_companies"},
        ("attendee", "meeting"): {"meeting", "people"},
    }
    for form in graph.RESOLVE_FORMS:
        named = set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)\b", form.select))
        named -= {"ids", "cand", "counted", "unnest"}
        assert named == tables[(form.relation, form.source_kind)], form


@pytest.mark.parametrize("form", [
    graph.EdgeForm("mentions", "page", "task", "SELECT 1 AS s, 1 AS t"),
    graph.EdgeForm("participant", "task", "person", "SELECT 1 AS s, 1 AS t", True),
    graph.EdgeForm("participant", "email", "person", "SELECT 1 AS s, 1 AS t", True),
    graph.EdgeForm("deal_company", "deal", "company", "SELECT 1 AS s, 1 AS t", True),
    graph.EdgeForm("made_up", "task", "task", "SELECT 1 AS s, 1 AS t"),
    graph.EdgeForm("links_to", "page", "page", "SELECT 1 AS s, 1 AS t"),
    graph.EdgeForm("deal_company", "deal", "person", "SELECT 1 AS s, 1 AS t"),
    graph.EdgeForm("attendee", "task", "person", "SELECT 1 AS s, 1 AS t"),
])
async def test_the_writer_refuses_a_form_outside_the_list(form: Any) -> None:
    class _Db:
        calls = 0

        async def execute(self, *a: Any, **k: Any) -> Any:
            self.calls += 1
            raise AssertionError("no statement may run")

    db = _Db()
    with pytest.raises(ValueError):
        await graph._write_edges(db, "11111111-1111-4111-8111-111111111111", form)
    assert db.calls == 0


def test_each_form_names_the_org_in_its_own_where() -> None:
    for form in graph.SWEEP_FORMS:
        assert "organization_id = CAST(:org AS uuid)" in form.select, form
        assert re.search(r"\bAS s\b", form.select) and re.search(r"\bAS t\b", form.select)


def test_the_books_customer_forms_pass_the_check_and_name_the_org() -> None:
    """KG-20: one form for each target kind, each an identifier form of the
    resolver, each AMBIGUOUS-able. The contact form holds the shared rule."""
    ends = []
    for form in graph.CONNECTION_FORMS:
        rel = graph.check_form(form)
        assert rel.name == "books_customer" and form.identifier and form.ambiguous
        assert "organization_id = CAST(:org AS uuid)" in form.select
        assert "CAST(:org AS uuid) IS NOT NULL" in form.select
        ends.append((form.source_kind, form.target_kind))
    assert ends == [("connection_record", "contact"), ("connection_record", "company")]
    (contact,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "contact"]
    assert f"c.n < {graph.SHARED_KEY_MIN}" in contact.select
    assert graph._params("o", contact, graph.check_form(contact))["by"] == graph.RESOLVER


def test_the_attendee_form_checks_each_id_against_people() -> None:
    (form,) = [f for f in graph.STRUCTURAL_FORMS if f.relation == "attendee"]
    assert "JOIN people p ON p.id = a.pid" in form.select
    assert "p.organization_id = m.organization_id" in form.select


# ── One writer for each form, and no graph row with a page ─────────────────


def _inserts() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for root in (_ROOT / "apps", _ROOT / "packages", _ROOT / "scripts"):
        for path in sorted(root.rglob("*.py")):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            src = path.read_text(encoding="utf-8-sig")
            if "kb_links" not in src:
                continue
            hits = [s for s in _strings(src) if _INSERT.search(s)]
            if hits:
                found[path.relative_to(_ROOT).as_posix()] = hits
    return found


def test_one_writer_for_each_form() -> None:
    found = _inserts()
    page = "apps/services/gateway/gateway/routes/knowledge/backlinks.py"
    edge = "apps/services/gateway/gateway/kb_entities/graph.py"
    assert set(found) == {page, edge}, found
    assert len(found[page]) == 1 and len(found[edge]) == 1
    assert "source_kind" not in found[page][0]
    assert "page_id" in found[page][0]


def test_the_graph_insert_writes_page_id_null_on_the_graph_key() -> None:
    sql = graph._INSERT_EDGES_SQL
    cols = re.search(r"INSERT INTO kb_links \(([^)]*)\)", sql).group(1)
    values = re.search(r"SELECT DISTINCT (.*?) FROM \(", sql).group(1)
    assert [c.strip() for c in cols.split(",")][1] == "page_id"
    assert values.split(", ")[1] == "CAST(NULL AS uuid)"
    assert "WHERE page_id IS NULL DO NOTHING" in sql


def test_the_removal_touches_a_graph_row_only() -> None:
    assert "page_id IS NULL" in graph._REMOVE_SQL
    assert "organization_id = CAST(:org AS uuid)" in graph._REMOVE_SQL
    assert "DELETE" not in graph._REMOVE_SQL.upper()


def test_the_page_link_reads_still_key_on_page_id() -> None:
    """A graph row has page_id NULL, so the three page reads never meet it."""
    backlinks = (_GATEWAY / "routes/knowledge/backlinks.py").read_text(encoding="utf-8")
    core = (_GATEWAY / "routes/knowledge/core.py").read_text(encoding="utf-8")
    expiry = (_GATEWAY / "routes/knowledge/proposal_expiry.py").read_text(encoding="utf-8")
    assert "ON p.id = l.page_id" in backlinks
    assert "AND page_id = CAST(:pid AS uuid) ORDER BY created_at" in core
    assert "AND page_id = CAST(:pid AS uuid) AND target_kind = 'page'" in expiry


# ── The migration mirrors the code ──────────────────────────────────────────


def _check_values(body: str, name: str) -> set[str]:
    start = body.index(f"ADD CONSTRAINT {name}")
    clause = body[start:body.index(";", start)]
    return set(re.findall(r"'([a-zA-Z_]+)'", clause))


def _numbered() -> list[Path]:
    """The migrations in number order. A sort by name puts 99_ after 521_."""
    paths = [p for p in (_ROOT / "infra/postgres").glob("*.sql") if p.name[0].isdigit()]
    return sorted(paths, key=lambda p: int(re.match(r"\d+", p.name).group()))


def _setters(name: str) -> list[str]:
    """The body of each migration that adds the CHECK *name*, in number order."""
    out = [p.read_text(encoding="utf-8") for p in _numbered()]
    return [body for body in out if f"ADD CONSTRAINT {name}" in body]


def _last_check(name: str) -> set[str]:
    """The values of the CHECK *name* as the last migration that adds it sets them."""
    setters = _setters(name)
    assert setters, f"no migration adds {name}"
    return _check_values(setters[-1], name)


def test_the_migration_mirrors_the_node_kinds_and_provenance() -> None:
    body = _migration()
    old = {"page", "task", "project", "crm_record", "email_thread", "meeting",
           "artifact", "url"}
    # The last migration that sets each kind CHECK mirrors NODE_KINDS (CI-R1c
    # widened both, migration 521).
    assert _last_check("kb_links_target_kind_check") == old | set(graph.NODE_KINDS)
    assert _last_check("kb_links_source_kind_check") == set(graph.NODE_KINDS)
    assert _last_check("kb_links_provenance_check") == set(graph.PROVENANCES)
    assert "relation_check" not in body  # the code list is the list (§3.2)


def test_each_kind_check_only_grows() -> None:
    # R6: a later migration keeps every value that an earlier one took, so the
    # old code meets the new schema (CI-R1c).
    for name in ("kb_links_target_kind_check", "kb_links_source_kind_check"):
        values = [_check_values(body, name) for body in _setters(name)]
        assert len(values) >= 2, f"{name}: expected the KG-4 and the CI-R1c migration"
        for before, after in itertools.pairwise(values):
            assert before <= after, f"{name} dropped {sorted(before - after)}"


def test_the_migration_is_expand_only() -> None:
    body = re.sub(r"--[^\n]*", "", _migration())
    assert "DROP COLUMN" not in body.upper()
    assert "RENAME" not in body.upper()
    assert "SET NOT NULL" not in body.upper()
    for col in ("source_kind", "source_id", "relation", "provenance", "confidence",
                "removed_at", "removed_by"):
        assert re.search(rf"ADD COLUMN IF NOT EXISTS {col}\s+\w+\s*[,;]", body), col


# ── The switch and the seed hook ────────────────────────────────────────────


@pytest.fixture
def orgs(monkeypatch):
    from acb_common import get_settings

    def set_(value: str) -> None:
        monkeypatch.setattr(get_settings(), "graph_sweep_orgs", value, raising=False)

    return set_


def test_the_switch_is_off_by_default() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["graph_sweep_orgs"].default == ""


def test_the_switch_reads_a_list_and_a_star(orgs) -> None:
    a, b = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    orgs("")
    assert not graph.sweep_allowed(a)
    orgs(f" {a.upper()} ")
    assert graph.sweep_allowed(a) and not graph.sweep_allowed(b)
    orgs("*")
    assert graph.sweep_allowed(a) and graph.sweep_allowed(b)
    assert not graph.sweep_allowed(None) and not graph.sweep_allowed("")


async def test_the_seed_opens_no_session_off_the_switch_or_before_night(
        orgs, monkeypatch) -> None:
    opened: list[str] = []

    def _no_session(org: str) -> Any:
        opened.append(org)
        raise AssertionError("no session may open")

    monkeypatch.setattr(graph, "tenant_session", _no_session)
    org = "11111111-1111-4111-8111-111111111111"
    orgs("")
    await graph.seed(org, datetime(2026, 11, 5, 22, 0, tzinfo=UTC))
    orgs(org)
    await graph.seed(org, datetime(2026, 11, 5, graph.SWEEP_HOUR_UTC - 1, 59, tzinfo=UTC))
    assert opened == []


def test_the_kind_and_the_hook_are_registered() -> None:
    from gateway.jobs import worker

    assert worker.effects()[graph.SWEEP_KIND] == ("own_rows", None)
    assert graph.seed in worker.seed_hooks


def test_no_code_writes_an_alias_of_a_company_entity() -> None:
    """R7 fence of KG-31b (task 4273, ``knowledge_graph.md`` KG-31b row).

    The sweep made an entity of a CRM company, with a mail host as its alias,
    only when org mail matched the company. A member who cannot read that
    mail then saw an ``id`` on the matched companies only. So ``graph.py``
    calls no ``ensure_entity``, no file names ``add_aliases`` or
    ``remove_aliases``, and only the Knowledge create route passes
    ``aliases=`` to ``ensure_entity``. ``graph.py`` is scanned too.
    """
    graph_src = (_GATEWAY / "kb_entities/graph.py").read_text(encoding="utf-8")
    graph_calls = [
        node for node in ast.walk(ast.parse(graph_src))
        if isinstance(node, ast.Call)
        and getattr(node.func, "attr", getattr(node.func, "id", "")) == "ensure_entity"
    ]
    assert graph_calls == [], "the sweep must make no entity (KG-31b)"
    callers: dict[str, list[str]] = {}
    for path in sorted(_GATEWAY.rglob("*.py")):
        rel = path.relative_to(_GATEWAY).as_posix()
        src = path.read_text(encoding="utf-8")
        for name in ("add_aliases", "remove_aliases"):
            if re.search(rf"\b{name}\b", src):
                callers.setdefault(name, []).append(rel)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call)
                    and getattr(node.func, "attr", getattr(node.func, "id", "")) == "ensure_entity"
                    and any(k.arg == "aliases" for k in node.keywords)):
                callers.setdefault("ensure_entity(aliases=)", []).append(rel)
    assert callers == {"ensure_entity(aliases=)": ["routes/knowledge/entities.py"]}, callers


# ── KG-21: the phone in E.164 form, behind GRAPH_KEYS_ORGS ──────────────────
#
# Fences (R7): `kg-e164-phone` (the normaliser and the default code),
# `kg-shared-key` (a key that SHARED_KEY_MIN records hold links nothing) and
# `kg-keys-switch` (with the org off GRAPH_KEYS_ORGS, the sweep runs the
# statements of KG-5 and reads no WhatsApp account). R8:
# `test_kg_resolve_r8.py`.

_IN = graph.DefaultCode("91", 10)


_SG = graph.DefaultCode("65", 8)
_SAME = "919876543210"


@pytest.mark.parametrize(("raw", "default", "want"), [
    # A trunk 0 takes the default code.
    ("098765 43210", _IN, {_SAME}),
    ("(0)98765 43210", _IN, {_SAME}),
    # The national length with no + is read both ways: the digits as
    # written (the KG-5 key) and the default code with the digits.
    ("98765-43210", _IN, {_SAME, "9876543210"}),
    # A Singapore contact with no + still gives its KG-5 key.
    ("65 9123 4567", _IN, {"6591234567", "916591234567"}),
    ("65 9123 4567", None, {"6591234567"}),
    # A number with + or 00 stays, with or without a default.
    ("+91 98765 43210", _IN, {_SAME}),
    ("+91 98765 43210", None, {_SAME}),
    ("0091 98765 43210", None, {_SAME}),
    ("+1 (415) 555-0100", _IN, {"14155550100"}),
    ("+65 9123 4567", _IN, {"6591234567"}),
    # A number that already holds a code stays.
    ("919876543210", _IN, {_SAME}),
    ("14155550100", None, {"14155550100"}),
    # With no default, a trunk 0 links nothing, and 10 digits give the
    # KG-5 key only.
    ("098765 43210", None, set()),
    ("9876543210", None, {"9876543210"}),
    # The national length comes from the default, so a short one works.
    ("9123 4567", _SG, {"6591234567", "91234567"}),
    # Leading white space: both twins trim the six ASCII spaces, so a tab
    # before + keeps the +. A non-breaking space stays in both, so the +
    # is lost and the number reads as national.
    ("\t+65 9123 4567", _IN, {"6591234567"}),
    (" \n +65 9123 4567", _IN, {"6591234567"}),
    ("\u00a0+65 9123 4567", _IN, {"6591234567", "916591234567"}),
    # Too short or too long is no phone.
    ("12345", _IN, set()),
    ("+1234567890123456", _IN, set()),
    ("", _IN, set()),
    (None, _IN, set()),
])
def test_the_e164_normaliser(raw: Any, default: Any, want: Any) -> None:
    assert graph.e164_keys(raw, default) == frozenset(want)


def test_the_sql_twin_trims_the_same_space_as_python() -> None:
    main, second = graph._e164_keys_sql("y.raw", "y.d")
    trim = f"regexp_replace(coalesce(y.raw, ''), '{graph._LEAD_SPACE}', '') LIKE '+%'"
    assert trim in main and trim in second
    assert graph._LEAD_SPACE == r"^[ \t\n\r\f\v]+"
    assert "btrim" not in main + second
    # Both keys go into the candidates, and each contact counts once a key.
    assert "SELECT DISTINCT x.tk, x.t, x.k" in graph._E164_CANDIDATES
    assert f"(VALUES ({main}), ({second})) AS kk(k)" in graph._E164_CANDIDATES


def test_the_calling_code_of_an_international_number() -> None:
    assert graph.calling_code("14155550100") == "1"
    assert graph.calling_code("79161234567") == "7"
    assert graph.calling_code("919876543210") == "91"
    assert graph.calling_code("447700900123") == "44"
    assert graph.calling_code("971501234567") == "971"
    assert graph.calling_code("0987654321") is None
    assert graph.calling_code("12345") is None


def test_the_default_code_needs_one_code_from_the_org_numbers() -> None:
    # One code: each WhatsApp number of the org is Indian.
    assert graph.default_code(["+91 80123 44420", "+919876543210"]) == _IN
    # Two codes give no default.
    assert graph.default_code(["+91 80123 44420", "+1 415 555 0100"]) is None
    # One code with two national lengths gives no default.
    assert graph.default_code(["+91 80123 44420", "+91 8012 3444"]) is None
    # No account, or a number that is not international, gives no default.
    assert graph.default_code([]) is None
    assert graph.default_code(["080123 44420"]) is None
    # A number with no + or 00 is free text: no default (fail closed). It
    # never reads as international (`98` would be Iran).
    assert graph.default_code(["9876543210"]) is None
    assert graph.default_code(["919876543210"]) is None
    assert graph.default_code(["9876543210", "+919876543210"]) is None
    # An empty value (a pairing row of the bridge) is skipped.
    assert graph.default_code(["", "+919876543210"]) == _IN
    assert graph.default_code(["  ", "0091 98765 43210"]) == _IN
    assert graph.default_code([""]) is None
    # A + number of India and a + number of the US give no default.
    assert graph.default_code(["+919876543210", "+1 415 555 0100"]) is None


async def test_the_calling_params_read_the_org_numbers_only() -> None:
    class _Rows:
        def __init__(self, rows: list[tuple[str]]) -> None:
            self.rows = rows

        def fetchall(self) -> list[tuple[str]]:
            return self.rows

    class _Db:
        def __init__(self, rows: list[tuple[str]]) -> None:
            self.rows, self.seen = rows, []

        async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
            self.seen.append((str(stmt), params))
            return _Rows(self.rows)

    one = _Db([("+91 80123 44420",)])
    assert await graph._calling_params(one, "o") == {"cc": "91", "nsn": 10}
    (sql, params), = one.seen
    assert "FROM wa_accounts a WHERE a.organization_id = CAST(:org AS uuid)" in sql
    assert params == {"org": "o"}
    two = _Db([("+91 80123 44420",), ("+14155550100",)])
    assert await graph._calling_params(two, "o") == {"cc": None, "nsn": graph.NATIONAL_DIGITS}
    none = _Db([])
    assert await graph._calling_params(none, "o") == {"cc": None, "nsn": graph.NATIONAL_DIGITS}


def test_a_shared_key_links_nothing() -> None:
    """A key that SHARED_KEY_MIN candidates hold gives no row. One fewer
    still gives AMBIGUOUS rows (the R8 suite seeds both sides)."""
    assert graph.SHARED_KEY_MIN == 5
    (form,) = graph.KEY_FORMS
    assert f"WHERE c.tk = 'contact' AND c.n < {graph.SHARED_KEY_MIN}" in form.select
    assert form.ambiguous and form.identifier and form.calling
    assert graph.check_form(form).name == "participant"
    # The KG-5 forms keep no limit, so their output does not change.
    for kg5 in graph.RESOLVE_FORMS:
        assert "c.n <" not in kg5.select


def test_the_key_form_holds_no_third_record_and_no_private_field() -> None:
    from gateway.routes.tasks.people import PRIVATE_FIELDS

    (form,) = graph.KEY_FORMS
    named = set(re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)\b", form.select))
    # WS-WB WB-1a: `wa_accounts` only filters the owner kind.
    assert named - {"ids", "cand", "counted", "LATERAL"} == {
        "wa_messages", "wa_accounts", "crm_contacts"}
    assert "organization_id = CAST(:org AS uuid)" in form.select
    for name in PRIVATE_FIELDS:
        assert not re.search(rf"\bp\.{name}\b", form.select), name
    assert "people" not in named
    assert "CAST(:cc AS text)" in form.select and "CAST(:nsn AS integer)" in form.select


@pytest.fixture
def keys(monkeypatch):
    from acb_common import get_settings

    def set_(value: str) -> None:
        monkeypatch.setattr(get_settings(), "graph_keys_orgs", value, raising=False)

    return set_


def test_the_keys_switch_is_off_by_default() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["graph_keys_orgs"].default == ""


def test_the_keys_switch_picks_the_forms(keys) -> None:
    a, b = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"
    keys("")
    assert not graph.keys_allowed(a)
    assert graph.sweep_forms(a) is graph.SWEEP_FORMS
    keys(f" {a.upper()} ")
    assert graph.keys_allowed(a) and not graph.keys_allowed(b)
    assert graph.sweep_forms(b) is graph.SWEEP_FORMS
    on = graph.sweep_forms(a)
    # The keyed form takes the place of the KG-5 phone form, and only it.
    assert len(on) == len(graph.SWEEP_FORMS)
    changed = [(old, new) for old, new in zip(graph.SWEEP_FORMS, on, strict=True)
               if old is not new]
    assert len(changed) == 1
    old, new = changed[0]
    assert (old.relation, old.source_kind, old.target_kind) == (
        new.relation, new.source_kind, new.target_kind) == ("participant", "whatsapp", "contact")
    assert new is graph.KEY_FORMS[0]
    keys("*")
    assert graph.keys_allowed(b)
    assert not graph.keys_allowed(None)


class _SweepDb:
    """A session that records each statement and its parameters."""

    def __init__(self) -> None:
        self.seen: list[tuple[str, dict[str, Any]]] = []

    def begin_nested(self) -> Any:
        import contextlib

        @contextlib.asynccontextmanager
        async def _nested() -> Any:
            yield

        return _nested()

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        self.seen.append((str(stmt), dict(params)))

        class _R:
            rowcount = 0

            def fetchall(self) -> list[Any]:
                return []

        return _R()


async def test_with_the_keys_off_the_sweep_runs_the_kg5_statements(keys) -> None:
    org = "11111111-1111-4111-8111-111111111111"
    keys("")
    off = _SweepDb()
    await graph.sweep_org(off, org)
    # The read of the org's numbers (`_ORG_NUMBERS_SQL`). The WB-1a owner
    # filter of the WhatsApp forms names `wa_accounts` too, so the test
    # matches the statement itself.
    numbers = graph._ORG_NUMBERS_SQL
    assert not any(numbers in sql for sql, _p in off.seen)
    assert not any("cc" in p or "nsn" in p for _s, p in off.seen)
    selects = {f.select for f in graph.SWEEP_FORMS}
    assert not any(graph.KEY_FORMS[0].select in sql for sql, _p in off.seen)
    assert all(any(s in sql for sql, _p in off.seen) for s in selects)

    keys(org)
    on = _SweepDb()
    await graph.sweep_org(on, org)
    reads = [sql for sql, _p in on.seen if numbers in sql]
    assert len(reads) == 1
    keyed = [p for sql, p in on.seen if graph.KEY_FORMS[0].select in sql]
    assert len(keyed) == 3  # the delete, the update and the insert
    assert all(p["cc"] is None and p["nsn"] == graph.NATIONAL_DIGITS for p in keyed)
    # Every other statement is the same as with the keys off.
    rest = [(s, p) for s, p in on.seen
            if numbers not in s and graph.KEY_FORMS[0].select not in s]
    phone = graph._PHONE_FORM.select
    assert rest == [(s, p) for s, p in off.seen if phone not in s]


# ── KG-21: the tax id half (a GSTIN), behind GRAPH_KEYS_ORGS ────────────────
#
# Fence `kg21-tax-id-strict`: only a GSTIN of the standard form with a correct
# check character links. Python makes every tax id key, on the Books side and
# on the CRM side, so no SQL twin can disagree with it. The R8 half is in
# `test_kg_resolve_r8.py`.

_A36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _check(first14: str) -> str:
    """The check character, written again here so the test does not read
    the code that it tests."""
    total = 0
    for i, ch in enumerate(first14):
        p = _A36.index(ch) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return _A36[(36 - total % 36) % 36]


def _gstin(state: str, pan: str, entity: str = "1") -> str:
    head = f"{state}{pan}{entity}Z"
    return head + _check(head)


#: Three GSTINs from public records. Their check characters prove the rule.
_REAL = ("27AAPFU0939F1ZV", "29AAGCB7383J1Z4", "07AAGFF2194N1Z1")
_G = _REAL[0]
#: The same PAN in another state: the same legal entity.
_G_KA = _gstin("29", "AAPFU0939F")


def test_the_gstin_check_character_matches_public_records() -> None:
    for real in _REAL:
        assert graph.gstin_check(real[:14]) == real[14] == _check(real[:14]), real
        assert graph.valid_gstin(real)
    assert _G_KA != _G and graph.valid_gstin(_G_KA)


def _swap_last(key: str) -> str:
    return key[:14] + ("0" if key[14] != "0" else "1")


@pytest.mark.parametrize(("raw", "want"), [
    # The forms that link: case, spaces, hyphens, full stops, a label, a note.
    (_G, {_G}),
    (_G.lower(), {_G}),
    (" 27 AAPFU 0939 F1ZV ", {_G}),
    ("27-AAPFU-0939-F1Z-V", {_G}),
    ("27.AAPFU.0939.F1ZV.", {_G}),
    ("27\u00a0AAPFU\u00a00939\u00a0F1ZV", {_G}),
    ("GSTIN: " + _G, {_G}),
    ("GSTIN:" + _G, {_G}),
    ("GSTIN No. " + _G + " (Maharashtra)", {_G}),
    # A label of the closed list before a spaced or a hyphenated id, and a
    # full stop that ends the label (F1 and P3 of the KG-21 review).
    ("GSTIN: 27 AAPFU 0939 F1ZV", {_G}),
    ("gstin: 27 aapfu 0939 f1zv", {_G}),
    ("GSTIN 27-AAPFU-0939-F1ZV", {_G}),
    ("GST No.27AAPFU0939F1ZV", {_G}),
    ("GST NO. 27-AAPFU-0939-F1ZV", {_G}),
    ("GST IN: 27AAPFU0939F1ZV", {_G}),
    ("GSTN # 27 AAPFU 0939 F1ZV", {_G}),
    ("GST Number - 27 AAPFU 0939 F1ZV", {_G}),
    ("GSTIN: 27 AAPFU 0939 F1ZV (Maharashtra)", {_G}),
    ("27 AAPFU 0939 F1ZV (Maharashtra)", {_G}),
    ("Note 27AAPFU0939F1ZV", {_G}),         # one whole word is an id
    # No join across a boundary: an unknown label before a spaced id, more
    # text after it, an id cut by a comma, a label not at the start, a digit
    # more, a glued label, and a wrong check character all link nothing.
    ("Ref 27 AAPFU 0939 F1ZV", set()),
    ("Note: 27 AAPFU 0939 F1ZV", set()),
    ("GSTIN: 27 AAPFU 0939 F1ZV and more", set()),
    ("GSTIN: 27 AAPFU 0939 F1ZV 5", set()),
    ("GSTIN: 27AAPFU, 0939F1ZV", set()),
    ("GSTIN: 27 AAPFU / 0939 F1ZV", set()),
    ("XGSTIN: 27 AAPFU 0939 F1ZV", set()),
    ("Old GSTIN: 27 AAPFU 0939 F1ZV", set()),
    ("GSTIN27 AAPFU 0939 F1ZV", set()),
    ("GSTIN: 27 AAPFU 0939 F1ZW", set()),
    ("27 AAPFU 0939 F1ZV 29 AAPFU 0939 F1Z", set()),
    # F3: a second id of another PAN anywhere refuses the whole value: in a
    # note, with spaces, after a full stop, or with a wrong check character.
    (f"{_G} (parent {_REAL[1]})", set()),
    (f"GSTIN: {_G} (old: {_REAL[1]})", set()),
    (f"{_G} 29 AAGCB 7383 J1Z4", set()),
    (f"GSTIN: {_G}. Parent GSTIN: 29 AAGCB7383J1Z4", set()),
    (f"{_G} (parent 29-AAGCB-7383-J1Z9)", set()),   # a wrong check character
    (f"{_G} PAN AAGCB7383J", set()),                # a PAN alone
    # The price of the loose check: a PAN shape that is no id refuses too.
    (f"GSTIN {_G}, Suite 1201 B", set()),
    # The same PAN in the note still links (one legal entity).
    (f"{_G} (Karnataka {_G_KA})", {_G}),
    # Several ids of one legal entity (one PAN) give each key.
    (f"{_G}, {_G_KA}", {_G, _G_KA}),
    (f"{_G}; {_G_KA}", {_G, _G_KA}),
    (f"{_G}\n{_G_KA}", {_G, _G_KA}),
    (f"{_G} / {_G_KA}", {_G, _G_KA}),
    (f"{_G} {_G_KA}", {_G, _G_KA}),
    # Two PANs are two legal entities: the value links nothing.
    (f"{_G}, {_REAL[1]}", set()),
    (f"{_G} and {_REAL[1]}", set()),
    # Placeholders and junk link nothing.
    ("NA", set()), ("N/A", set()), ("0000", set()), ("URD", set()),
    ("Unregistered", set()), ("unregistered business", set()), ("-", set()),
    ("000000000000000", set()), ("AAAAAAAAAAAAAAA", set()),
    ("22AAAAA0000A1Z5", set()),             # the sample of the GST portal
    (_gstin("22", "AAAAA0000A"), set()),    # the same, with a true check
    (_gstin("27", "AAAAA1234F"), set()),    # five equal letters
    (_gstin("27", "ABCDE0000F"), set()),    # the digits 0000
    # A malformed id links nothing.
    (_swap_last(_G), set()),                # a wrong check character
    (_G[:-1], set()),                       # 14 characters
    (_G + "1", set()),                      # 16 characters
    ("GSTIN" + _G, set()),                  # a label glued to the id
    (_gstin("00", "AAPFU0939F"), set()),    # no state 00
    (_gstin("39", "AAPFU0939F"), set()),    # no state 39
    (_gstin("99", "AAPFU0939F"), set()),    # a centre id: not the standard form
    (_gstin("27", "AAPFU0939F", "0"), set()),  # entity number 0
    ("27AAPFU0939F1AV", set()),             # no Z
    ("AAPFU0939F", set()),                  # a PAN alone is no GSTIN
    # Letters outside ASCII never fold to ASCII.
    (_gstin("27", "AAIFU0939F").replace("I", "\u0131"), set()),
    (_gstin("27", "AASFU0939F").replace("S", "\u017f"), set()),
    # No text, or too much text.
    (None, set()), ("", set()), (27, set()), (["x"], set()),
    ("x" * graph.TAX_ID_MAX_TEXT + " " + _G, set()),
])
def test_the_tax_id_normaliser(raw: Any, want: set[str]) -> None:
    assert graph.tax_id_keys(raw) == frozenset(want)


def test_the_values_of_the_r8_fixtures_give_the_keys_that_r8_expects() -> None:
    """Each CRM value that ``test_kg_resolve_r8.py`` seeds, against the pure
    rule. So a hermetic run finds what the R8 run would find."""
    from tests.unit import test_kg_resolve_r8 as r8

    g1, g2 = r8.G1, r8.G2
    assert graph.valid_gstin(g1) and graph.valid_gstin(g2) and g1[2:12] != g2[2:12]
    g1_ka = r8._restate(g1, "29")
    assert graph.valid_gstin(g1_ka) and g1_ka[2:12] == g1[2:12]
    links = {
        r8.G1_TYPED: {g1},                  # the fixture company of each org
        g1: {g1}, g2: {g2},                 # the Books keys and the new field
        g1.lower(): {g1},                   # the shared case
        f"{g1}, {g1_ka}": {g1, g1_ka},      # the twin: one PAN, two states
    }
    for value, want in links.items():
        assert graph.tax_id_keys(value) == frozenset(want), value
    # The junk case: no value is a candidate.
    for value in ("NA", "URD", "Unregistered", "0" * 15, g1[:14] + "?", g1 + "1",
                  f"{g1}, {g2}"):
        assert graph.tax_id_keys(value) == frozenset(), value


def test_a_tax_id_key_is_its_own_normal_form() -> None:
    """A key that the normaliser made gives itself again, so a second pass
    of the Books side and the CRM side meet."""
    for key in (*_REAL, _G_KA):
        assert graph.tax_id_keys(key) == frozenset({key})


def test_the_company_form_meets_the_tax_ids_with_one_count_for_each_customer() -> None:
    (form,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "company"]
    sel = form.select
    # The domain and the tax id are one set of candidates for each customer.
    assert "UNION SELECT j.s, c.t FROM unnest(CAST(:conn_ts AS text[])" in sel
    assert sel.startswith("SELECT m.s AS s, m.t AS t, count(*) OVER (PARTITION BY m.s) AS n")
    # A GSTIN that five companies hold names none. Two to four: AMBIGUOUS.
    assert f"WHERE c.n < {graph.SHARED_KEY_MIN}" in sel
    assert "count(*) OVER (PARTITION BY c.k) AS n" in graph._TAX_COMPANIES
    # A bound company id names a company of the org only.
    assert ("JOIN crm_companies co ON co.id = CAST(x.t AS uuid) "
            "AND co.organization_id = CAST(:org AS uuid)") in sel
    # No SQL normalises a tax id: the statement compares bound keys only.
    assert "upper(" not in sel.lower() and "regexp" not in graph._TAX_COMPANIES
    assert "tax_id" in graph.CONNECTION_KEY_KINDS


def test_the_company_tax_read_names_the_org_and_reads_a_string_only() -> None:
    sql = graph._COMPANY_TAX_SQL
    assert "co.organization_id = CAST(:org AS uuid)" in sql
    assert "jsonb_typeof(co.custom -> CAST(:field AS text)) = 'string'" in sql
    assert "FROM crm_companies co" in sql


class _TaxDb(_SweepDb):
    """A session whose company read answers *rows*."""

    def __init__(self, rows: list[tuple[str, Any]]) -> None:
        super().__init__()
        self.rows = rows

    async def execute(self, stmt: Any, params: dict[str, Any]) -> Any:
        self.seen.append((str(stmt), dict(params)))
        rows = self.rows if "FROM crm_companies co WHERE" in str(stmt) else []

        class _R:
            rowcount = 0

            def fetchall(self) -> list[Any]:
                return rows

        return _R()


def _certified(monkeypatch: Any, value: Any) -> list[str]:
    from gateway.routes.crm import questions

    asked: list[str] = []

    async def fake(db: Any, org: str) -> Any:
        asked.append(org)
        return value

    monkeypatch.setattr(questions, "certified_tax_id_field", fake)
    return asked


_ORG = "11111111-1111-4111-8111-111111111111"
_CO1, _CO2 = "aaaaaaaa-0000-4000-8000-000000000001", "aaaaaaaa-0000-4000-8000-000000000002"


async def test_the_company_tax_keys_need_the_keys_switch_and_a_certified_field(
        keys, monkeypatch) -> None:
    rows = [(_CO1, f"GSTIN: {_G} / {_G_KA}"), (_CO2, "NA"),
            ("aaaaaaaa-0000-4000-8000-000000000003", f"{_G}, {_REAL[1]}")]
    # The keys switch off: no read of the certified field, and no SQL.
    keys("")
    asked = _certified(monkeypatch, "GSTIN_No")
    db = _TaxDb(rows)
    assert await graph.company_tax_keys(db, _ORG) == []
    assert asked == [] and db.seen == []
    # On, with no certified field: no SQL of the companies.
    keys(_ORG)
    asked = _certified(monkeypatch, None)
    db = _TaxDb(rows)
    assert await graph.company_tax_keys(db, _ORG) == []
    assert asked == [_ORG] and db.seen == []
    # On, with a certified field: the org and the key are bound, and Python
    # normalises each value. NA and a value with two PANs give nothing.
    asked = _certified(monkeypatch, "GSTIN_No")
    db = _TaxDb(rows)
    assert await graph.company_tax_keys(db, _ORG) == sorted({(_CO1, _G), (_CO1, _G_KA)})
    ((sql, params),) = db.seen
    assert sql == graph._COMPANY_TAX_SQL and params == {"org": _ORG, "field": "GSTIN_No"}


async def test_the_writer_reads_the_certified_field_only_for_a_books_tax_id(
        keys, monkeypatch) -> None:
    keys(_ORG)
    called: list[str] = []

    async def companies(db: Any, org: str) -> list[tuple[str, str]]:
        called.append(org)
        return [(_CO1, _G)]

    monkeypatch.setattr(graph, "company_tax_keys", companies)
    src = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01:1"
    (company_form,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "company"]

    # No tax id from Books (or only a malformed one): no read, empty arrays.
    for triples in ([(src, "domain", "acme.example")], [(src, "tax_id", "NA")]):
        db = _SweepDb()
        await graph.write_connection_edges(db, _ORG, triples)
        assert called == []
        company = [p for s, p in db.seen if company_form.select in s]
        assert len(company) == 3  # the delete, the update and the insert
        assert all(p["conn_ts"] == [] and p["tax_ct"] == [] for p in company)

    # A Books GSTIN: the CRM keys are read once and bound.
    db = _SweepDb()
    await graph.write_connection_edges(db, _ORG, [(src, "tax_id", _G)])
    assert called == [_ORG]
    company = [p for s, p in db.seen if company_form.select in s]
    assert len(company) == 3
    assert all(p["conn_ts"] == [src] and p["conn_tk"] == [_G] and p["tax_ct"] == [_CO1]
               and p["tax_ck"] == [_G] for p in company)


async def test_a_certified_field_that_goes_away_meets_nothing(keys, monkeypatch) -> None:
    """With no certified field the tax ids meet nothing. The company form
    still runs, so its reconcile deletes each tax id row of before (an
    identifier row follows the data). A removed row is never touched."""
    keys(_ORG)
    _certified(monkeypatch, None)
    src = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01:1"
    db = _SweepDb()
    await graph.write_connection_edges(db, _ORG, [(src, "tax_id", _G)])
    (company_form,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "company"]
    company = [(s, p) for s, p in db.seen if company_form.select in s]
    assert len(company) == 3
    assert all(p["conn_ts"] == [] and p["tax_ct"] == [] for _s, p in company)
    deletes = [s for s, _p in company if s.startswith("DELETE FROM kb_links")]
    assert len(deletes) == 1 and "l.removed_at IS NULL" in deletes[0]


async def test_a_failed_tax_read_keeps_the_company_rows(keys, monkeypatch) -> None:
    keys(_ORG)

    async def broken(db: Any, org: str) -> list[tuple[str, str]]:
        raise RuntimeError("the read failed")

    monkeypatch.setattr(graph, "company_tax_keys", broken)
    src = "0b0e8c1e-5c7a-4f6e-9a35-c3d0c0de3a01:1"
    db = _SweepDb()
    result = await graph.write_connection_edges(
        db, _ORG, [(src, "tax_id", _G), (src, "address", "a@acme.example")])
    (company_form,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "company"]
    (contact_form,) = [f for f in graph.CONNECTION_FORMS if f.target_kind == "contact"]
    assert not any(company_form.select in s for s, _p in db.seen), "no delete of a company row"
    assert sum(contact_form.select in s for s, _p in db.seen) == 3
    assert "books_customer:company" not in result.written


def _fuzz_id(rng: Any, pan: str) -> str:
    state = rng.choice(["07", "27", "29", "33", "36"])
    return _gstin(state, pan, rng.choice("123456789AB"))


def _fuzz_render(rng: Any, key: str) -> str:
    """One id as a member may type it: plain, spaced, hyphenated, dotted,
    in lower case, or with a wrong check character."""
    groups = [key[:2], key[2:7], key[7:11], key[11:]]
    form = rng.randrange(6)
    if form == 1:
        out = " ".join(groups)
    elif form == 2:
        out = "-".join(groups)
    elif form == 3:
        out = ".".join(groups)
    elif form == 4:
        out = key[:14] + ("0" if key[14] != "0" else "1")
    else:
        out = key
    return out.lower() if rng.random() < 0.3 else out


_LABELS = ("", "GSTIN: ", "GSTIN ", "GST No.", "GST NO. ", "GSTN # ", "GST IN: ",
           "Ref ", "Note: ", "gstin:")
_MIDDLES = (" ", ", ", "; ", " / ", " | ", "\n", "\t", " and ", ". ", " (parent ",
            " (old: ", ". Parent GSTIN: ", " - ", " ", "\u00a0")


def _pan(rng: Any) -> str:
    letters = "".join(rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ") for _ in range(5))
    return letters + f"{rng.randrange(1, 10000):04d}" + rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ")


def test_fuzz_two_pans_never_link() -> None:
    """F3: values with ids of two different PANs, under random labels,
    joiners, separators and notes. None links. Seeded and bounded."""
    import random

    rng = random.Random(4176)
    for _ in range(5000):
        p1, p2 = _pan(rng), _pan(rng)
        if p1 == p2:
            continue
        one = _fuzz_render(rng, _fuzz_id(rng, p1))
        two = _fuzz_render(rng, _fuzz_id(rng, p2))
        if rng.random() < 0.5:
            one, two = two, one
        middle = rng.choice(_MIDDLES)
        value = rng.choice(_LABELS) + one + middle + rng.choice(("", "GSTIN: ")) + two
        if "(" in middle:
            value += ")"
        assert graph.tax_id_keys(value) == frozenset(), value


def test_fuzz_one_pan_in_two_states_still_links() -> None:
    """Two branches of one legal entity (one PAN): a list of plain or spaced
    ids under a label of the closed list links both."""
    import random

    rng = random.Random(4177)
    for _ in range(2000):
        pan = _pan(rng)
        a, b = _gstin("27", pan), _gstin("29", pan)
        if not (graph.valid_gstin(a) and graph.valid_gstin(b)):
            continue  # a placeholder PAN
        render = (lambda k: " ".join([k[:2], k[2:7], k[7:11], k[11:]])) if (
            rng.random() < 0.5) else (lambda k: k)
        sep = rng.choice((", ", "; ", "\n", " / ", " | "))
        value = rng.choice(("", "GSTIN: ", "GST No.")) + render(a) + sep + render(b)
        assert graph.tax_id_keys(value) == frozenset({a, b}), value
