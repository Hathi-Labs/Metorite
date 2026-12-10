"""CRM-M10-UX-5 (task 5015): where a web form was seen, with no database.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, "UX-5 build
notes". Code: ``gateway/routes/crm/form_seen.py``, ``public_form.py`` and
``forms.py``. The real-database half is ``test_crm_form_seen_r8.py``.

* A sighting is a public https website that loaded the form in a frame. A
  hostile ``origin``, an IP address, a port, our own host and the preview of
  a site builder are no sighting.
* The list holds the host of a website only, at most 10. A path, a query and
  a fragment never reach the row, the member, the list of forms or the chat.
* A website that leaves the list of allowed sites leaves the answer at once.
* A host that was seen in the last 10 minutes runs no statement.
* A flood of false hosts takes no place of a host seen in that time.
* The page shows when the write fails, and it never shows the list.
* The list is in the answer of a member, and not in a save or the history.
* Migration 686 (found by content) is expand only.
"""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from acb_common import brand, get_settings
from gateway import public_door
from gateway.routes.crm import form_seen, forms, public_form
from gateway.routes.crm.form_seen import Sighting

from tests.unit.test_crm_public_form import _form, world  # noqa: F401

_ROOT = Path(__file__).resolve().parents[2]
_CRM = _ROOT / "apps/services/gateway/gateway/routes/crm"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
SITE = "https://www.acme-shop.com"
HOST = "www.acme-shop.com"


def _script(origin: str = SITE, page: str | None = None, **over: str) -> dict[str, str]:
    """The query of the script code (``public/embed/form.js``)."""
    return {"embed": "1", "origin": origin, "page_url": page or f"{origin}/contact", **over}


def _row(host: str = HOST, ago: timedelta = timedelta(0),
         first: timedelta | None = None, via: str = "script") -> dict[str, str]:
    return {"host": host, "via": via,
            "first_at": (NOW - (first if first is not None else ago)).isoformat(),
            "last_at": (NOW - ago).isoformat()}


def _minutes(n: int) -> timedelta:
    return timedelta(minutes=n)


# ── The migration and the fences ────────────────────────────────────────────


def test_the_migration_is_expand_only() -> None:
    hits = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
            if "ADD COLUMN IF NOT EXISTS seen_on JSONB" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    sql = hits[0].read_text(encoding="utf-8")
    code = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    assert "SET lock_timeout" in code and "crm_forms_seen_on" in code
    assert "seen_on JSONB;" in code, "nullable, with no default"
    assert f"<= {form_seen.SEEN_MAX} " in code, "the CHECK and the code name one limit"
    for word in ("RENAME", "DROP ", "SET NOT NULL", "UPDATE ", "DELETE "):
        assert word not in code.upper(), word


def test_both_suites_are_in_the_fence_lists() -> None:
    fences = json.loads((_ROOT / "tests" / "fences.json").read_text(encoding="utf-8"))
    assert "tests/unit/test_crm_form_seen.py" in fences["python"]["safety"]
    assert "tests/unit/test_crm_form_seen_r8.py" in fences["r8"]["must_run"]


# ── The website ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "want"), [
    ("https://www.acme-shop.com", HOST),
    ("https://WWW.Acme-Shop.COM/Contact/", HOST),
    ("https://acme.co.in/a/b?token=s3cret&email=a@b.com#frag", "acme.co.in"),
    ("https://xn--fiqs8s.xn--fiqz9s/x", "xn--fiqs8s.xn--fiqz9s"),
    ("https://a1.io/p;jsessionid=123", "a1.io"),
    ("https://shop.com/u/rohan@example.com", "shop.com"),
    ("https://shop.com/<script>", "shop.com"),
    ("https://shop.com?token=1", "shop.com"),
    ("https://shop.com#token", "shop.com"),
])
def test_a_public_website_is_its_host(raw: str, want: str) -> None:
    assert form_seen.site_of(raw) == want


@pytest.mark.parametrize("raw", [
    None, 5, b"https://shop.com", "", "shop.com", "//shop.com", "null", "about:srcdoc",
    "http://shop.com", "ftp://shop.com", "javascript:alert(1)", "data:text/html,x",
    "https://", "https:///x", "https://shop", "https://localhost", "https://localhost:3000",
    "https://127.0.0.1", "https://10.0.0.8/x", "https://2130706433", "https://0x7f.1",
    "https://[::1]", "https://[2001:db8::1]/x", "https://shop.com:8443", "https://shop.com:443",
    "https://shop.com:99999", "https://user@shop.com", "https://user:pw@shop.com",
    "https://shop.com@evil.com", "https://shop.local", "https://db.internal", "https://a.test",
    "https://x.example", "https://x.onion", "https://router.lan", "https://1.0.0.127.in-addr.arpa",
    "https://-shop.com", "https://shop-.com", "https://sh_op.com", "https://shop..com",
    "https://shop.com.", "https://*.shop.com", "https://shöp.com", "https://shop.com/\x00",
    "https://shop.com/a b", "https://shop.com/\nx", " https://shop.com", "https://shop.c",
    "https://shop.c0m", "https://" + "a" * 64 + ".com", "https://" + "a." * 130 + "com",
    "https://shop.com/" + "a" * 5000, "https://<script>.com", "https://shop.com\\@evil.com",
])
def test_anything_else_is_no_website(raw: Any) -> None:
    assert form_seen.site_of(raw) is None


# ── The sighting ────────────────────────────────────────────────────────────


def test_the_script_code_names_the_website() -> None:
    want = Sighting(HOST, "script")
    assert form_seen.sighting_of(_script()) == want
    assert form_seen.sighting_of(_script(), referer=f"{SITE}/", fetch_dest="iframe") == want
    assert form_seen.sighting_of(_script(page="https://evil.com/login")) == want
    assert form_seen.sighting_of({"embed": "1", "origin": SITE}) == want


#: A secret of a visitor, in each part of an address that can hold one.
SECRET = "/account/reset/81e9d182/FR5KsErwifCk?email=a@b.com&t=S3CRET#S3CRET"
#: Each way that an address of the visitor's page reaches the door.
LEAKS = [
    (_script(page=SITE + SECRET), None),
    (_script(SITE + SECRET, page=SITE + SECRET), None),
    (_script(page=SITE + SECRET, referrer=SITE + SECRET), SITE + SECRET),
    ({"embed": "1"}, SITE + SECRET),
    ({"embed": "1", "page_url": SITE + SECRET}, f"{SITE}/"),
]


@pytest.mark.parametrize(("query", "referer"), LEAKS)
async def test_a_path_a_query_and_a_fragment_are_never_stored(query: Any, referer: Any) -> None:
    """A form in the footer of a site loads on each page, also on the page of
    a password reset. Mutation: keep any part of the address but the host ->
    red."""
    db = _Db(SimpleNamespace(seen_on=None))
    req = public_door.DoorRequest(
        public_door.Door(FORM, ORG, "crm_form", FORM, ()), "view", db, b"", query, None, "h",
        "/f/x", referer)
    await form_seen.record(req, _live())
    assert [set(r) for r in db.saved[0]] == [{"host", "via", "first_at", "last_at"}]
    raw = json.dumps(db.saved)
    for part in ("/", "?", "#", "@", "reset", "81e9d182", "S3CRET", "FR5K"):
        assert part not in raw, part


def test_a_stored_path_is_never_read() -> None:
    """A row that another head wrote."""
    old = {**_row(), "path": "/account/reset/S3CRET", "query": "S3CRET"}
    for rows in (form_seen.entries([old]), form_seen.shown([old], []),
                 form_seen.merged([old], Sighting("b.com", "script"), NOW)):
        assert "S3CRET" not in json.dumps(rows) and HOST in json.dumps(rows)


def test_the_iframe_code_counts_where_the_browser_names_the_website() -> None:
    embed = {"embed": "1"}
    assert form_seen.sighting_of(embed, referer=f"{SITE}/") == Sighting(HOST, "iframe")
    assert form_seen.sighting_of(embed, referer=f"{SITE}/a/b?x=1") == Sighting(HOST, "iframe")
    assert form_seen.sighting_of(embed) is None
    # Google Sites takes the plain link, and puts it in a frame.
    assert form_seen.sighting_of({}, referer=f"{SITE}/", fetch_dest="iframe") == Sighting(
        HOST, "iframe")


@pytest.mark.parametrize("dest", ["document", "empty", "script", "image", "DOCUMENT"])
def test_a_link_that_a_person_opens_is_no_website(dest: str) -> None:
    """A click in a mail or in a chat sends a Referer too."""
    assert form_seen.sighting_of({"embed": "1"}, referer=f"{SITE}/", fetch_dest=dest) is None
    assert form_seen.sighting_of(_script(), fetch_dest=dest) is None
    assert form_seen.sighting_of({}, referer=f"{SITE}/") is None


def test_an_origin_that_is_not_a_website_never_falls_back_to_the_referer() -> None:
    for bad in ("null", "", "http://shop.com", "https://10.0.0.1", "https://localhost:3000"):
        assert form_seen.sighting_of(_script(bad), referer=f"{SITE}/") is None, bad


def test_an_origin_that_the_browser_contradicts_is_dropped() -> None:
    assert form_seen.sighting_of(_script("https://victim.com"), referer="https://evil.com/") is None


def test_a_list_of_allowed_sites_counts_only_those() -> None:
    allowed = ["https://WWW.acme-shop.com/"]
    assert form_seen.sighting_of(_script(), allowed=allowed) is not None
    for other in ("https://acme-shop.com", "https://evil.com", "https://www.acme-shop.com.evil.com"):
        assert form_seen.sighting_of(_script(other), allowed=allowed) is None, other
    assert form_seen.sighting_of({"embed": "1"}, referer="https://evil.com/", allowed=allowed) is None


@pytest.mark.parametrize("host", [
    "editor.wix.com", "manage.wix.com", "acme.design.webflow.com", "preview.webflow.com",
    "admin.shopify.com", "abc123.shopifypreview.com", "framer.com", "xyz.framercanvas.com",
    "websites.godaddy.com", "www-acme--shop-com.translate.goog", "wordpress.com", "carrd.co",
])
def test_an_editor_or_a_preview_of_a_site_builder_does_not_count(host: str) -> None:
    """FX-34."""
    assert form_seen.sighting_of(_script(f"https://{host}")) is None
    assert form_seen.sighting_of({"embed": "1"}, referer=f"https://{host}/") is None


@pytest.mark.parametrize("host", [
    "acme.wixsite.com", "acme.webflow.io", "acme.myshopify.com", "acme.framer.website",
    "acme.wordpress.com", "acme.carrd.co", "acme.squarespace.com", "sites.google.com",
    "www-acme-com.filesusr.com", "notwix.com", "mywebflow.com",
])
def test_a_published_website_on_a_name_of_its_builder_counts(host: str) -> None:
    """FX-73: Wix draws an embed of a live site in a frame of filesusr.com."""
    assert form_seen.sighting_of(_script(f"https://{host}")) == Sighting(host, "script")


def test_the_admin_of_a_wordpress_site_is_a_preview_for_the_script_code_only() -> None:
    """The iframe code sends the bare origin, so there a preview counts. The
    help of the Share tab says so."""
    for path in ("/wp-admin", "/wp-admin/post.php", "/wp-admin?x=1"):
        assert form_seen.sighting_of(_script(page=f"{SITE}{path}")) is None
    assert form_seen.sighting_of(_script(page=f"{SITE}/wp-administration")) is not None
    assert form_seen.sighting_of({"embed": "1"}, referer=f"{SITE}/") is not None


def test_our_own_hosts_do_not_count(monkeypatch) -> None:
    for b in brand.BRANDS.values():
        for host in (b.app_host, b.forms_host):
            assert form_seen.sighting_of(_script(f"https://{host}")) is None, host
    monkeypatch.setattr(get_settings(), "forms_public_base_url", SITE, raising=False)
    assert form_seen.sighting_of(_script()) is None


# ── The list ────────────────────────────────────────────────────────────────

SEEN = Sighting(HOST, "script")


def test_the_first_sighting_and_a_later_one_of_the_same_website() -> None:
    first = form_seen.merged(None, SEEN, NOW)
    assert first == [{"host": HOST, "via": "script",
                      "first_at": NOW.isoformat(), "last_at": NOW.isoformat()}]
    later = NOW + _minutes(10)
    again = form_seen.merged(json.dumps(first), Sighting(HOST, "iframe"), later)
    assert again == [{"host": HOST, "via": "iframe",
                      "first_at": NOW.isoformat(), "last_at": later.isoformat()}]


def test_a_host_seen_in_the_window_is_not_written_again() -> None:
    for ago in (timedelta(0), _minutes(9), timedelta(minutes=9, seconds=59)):
        assert form_seen.merged([_row(ago=ago)], SEEN, NOW) is None
    assert form_seen.merged([_row(ago=_minutes(10))], SEEN, NOW) is not None
    assert form_seen.merged([_row()], Sighting("acme-shop.com", "script"), NOW) is not None


def test_a_clock_that_is_ahead_never_stops_the_list_for_good() -> None:
    assert form_seen.merged([_row(ago=-timedelta(days=3))], SEEN, NOW) is not None


def test_the_list_keeps_the_10_newest_websites() -> None:
    """By ``last_at``, and never by the place in the stored list."""
    rows = [_row(f"s{i}.com", ago=_minutes(20 + i)) for i in range(10)]
    out = form_seen.merged([rows[9], *rows[:9]], SEEN, NOW)
    assert [r["host"] for r in out] == [HOST, *(f"s{i}.com" for i in range(9))]
    again = form_seen.merged(rows, Sighting("s9.com", "script"), NOW)
    assert [r["host"] for r in again][:2] == ["s9.com", "s0.com"] and len(again) == 10
    assert again[0]["first_at"] == rows[9]["first_at"]


def test_a_flood_of_false_hosts_never_takes_the_place_of_a_site_seen_in_the_window() -> None:
    """The real site was written 9 minutes ago, so it can be on screen now and
    the list cannot know. Mutation: drop the ``_fresh`` test of the leaver ->
    red."""
    stored: Any = [_row(ago=_minutes(9))]
    for i in range(60):
        stored = form_seen.merged(stored, Sighting(f"fake{i}.com", "script"), NOW) or stored
    assert len(stored) == form_seen.SEEN_MAX
    assert HOST in {r["host"] for r in stored}
    assert form_seen.merged(stored, Sighting("more.com", "script"), NOW) is None


def test_a_site_with_many_pages_is_one_line() -> None:
    """FX-40: the list shows each website once."""
    stored: Any = [_row("small.com", ago=timedelta(days=3))]
    for i in range(30):
        query = _script("https://big.com", page=f"https://big.com/p{i}")
        seen = form_seen.sighting_of(query)
        stored = form_seen.merged(stored, seen, NOW + _minutes(11 * i))
    assert [r["host"] for r in stored] == ["big.com", "small.com"]
    assert stored[0]["first_at"] == NOW.isoformat()


def test_a_website_that_leaves_the_allowed_list_leaves_the_answer() -> None:
    """Mutation: read the stored list with no look at ``allowed_origins`` ->
    red."""
    stored = [_row("a.com"), _row("b.com", ago=_minutes(30))]
    hosts = lambda allowed: [r["host"] for r in form_seen.shown(stored, allowed)]  # noqa: E731
    assert hosts([]) == hosts(None) == ["a.com", "b.com"]
    assert hosts(["https://b.com"]) == ["b.com"]
    assert hosts(["https://B.com/", "https://c.com"]) == ["b.com"]
    assert hosts(["https://www.a.com"]) == [], "www is another website"


@pytest.mark.parametrize("stored", [
    None, "", "x", "{}", "[", b"[]", 7, {}, [1, None, "x", []], [{}], [{"host": HOST}],
    [{**_row(), "host": "javascript:alert(1)"}], [{**_row(), "host": 5}],
    [{**_row(), "last_at": "soon"}], [{**_row(), "last_at": "2026-12-10T10:00:00"}],
    [{**_row(), "via": "mail"}],
])
def test_a_stored_value_that_is_not_valid_is_left_out(stored: Any) -> None:
    assert form_seen.entries(stored) == []
    assert form_seen.merged(stored, SEEN, NOW) is not None


def test_an_entry_keeps_its_own_keys_only() -> None:
    assert form_seen.entries([{**_row(), "ip": "1.2.3.4", "agent": "x"}]) == [_row()]
    assert len(form_seen.entries([_row(f"s{i}.com") for i in range(40)])) == form_seen.SEEN_MAX


# ── The write ───────────────────────────────────────────────────────────────


class _Db:
    """A session that records each statement. *fail* raises on that word."""

    def __init__(self, row: Any = None, fail: str = "") -> None:
        self.row, self.fail, self.sql, self.saved = row, fail, [], []

    @asynccontextmanager
    async def begin_nested(self) -> Any:
        self.sql.append("SAVEPOINT")
        yield self

    async def execute(self, statement: Any, params: Any = None) -> Any:
        sql = str(statement)
        self.sql.append(sql)
        if self.fail and sql.startswith(self.fail):
            raise RuntimeError("the database said no")
        if sql.startswith("UPDATE"):
            self.saved.append(json.loads(params["seen"]))
        return SimpleNamespace(first=lambda: self.row)


ORG = "11111111-1111-1111-1111-111111111111"
FORM = "22222222-2222-2222-2222-222222222222"


def _request(db: Any, query: dict[str, str] | None = None) -> Any:
    door = public_door.Door("33333333-3333-3333-3333-333333333333", ORG, "crm_form", FORM, ())
    query = _script() if query is None else query
    return public_door.DoorRequest(door, "view", db, b"", query, None, "h", "/f/x")


def _live(seen_on: Any = None) -> Any:
    return SimpleNamespace(id=FORM, allowed_origins=[], seen_on=seen_on)


async def test_a_new_sighting_takes_the_row_and_writes_once() -> None:
    db = _Db(SimpleNamespace(seen_on=None))
    await form_seen.record(_request(db), _live())
    assert [s.split(" ", 1)[0] for s in db.sql] == ["SAVEPOINT", "SELECT", "UPDATE"]
    assert [r["host"] for r in db.saved[0]] == [HOST]


async def test_a_fresh_host_and_a_load_with_no_website_run_no_statement(monkeypatch) -> None:
    monkeypatch.setattr(form_seen, "_now", lambda: NOW)
    db = _Db(SimpleNamespace(seen_on=None))
    await form_seen.record(_request(db), _live(json.dumps([_row()])))
    await form_seen.record(_request(db, {}), _live())
    await form_seen.record(_request(db, _script("https://localhost")), _live())
    assert db.sql == []


async def test_a_row_that_a_save_holds_or_that_another_load_wrote_is_left(monkeypatch) -> None:
    monkeypatch.setattr(form_seen, "_now", lambda: NOW)
    for row in (None, SimpleNamespace(seen_on=[_row()])):
        db = _Db(row)
        await form_seen.record(_request(db), _live())
        assert db.saved == [] and len(db.sql) == 2


@pytest.mark.parametrize("fail", ["SELECT", "UPDATE"])
async def test_a_failed_statement_is_swallowed(fail: str) -> None:
    db = _Db(SimpleNamespace(seen_on=None), fail=fail)
    await form_seen.record(_request(db), _live())
    assert db.saved == []


def test_the_write_never_waits_and_never_bumps_the_version() -> None:
    assert form_seen._LOCK_SQL.endswith("FOR NO KEY UPDATE SKIP LOCKED")
    assert "status = 'live'" in form_seen._LOCK_SQL
    sets = re.search(r"SET (.*?) WHERE", form_seen._WRITE_SQL).group(1)
    assert sets == "seen_on = CAST(:seen AS jsonb)"
    for sql in (form_seen._LOCK_SQL, form_seen._WRITE_SQL):
        assert "organization_id = CAST(:org AS uuid)" in sql


# ── The page ────────────────────────────────────────────────────────────────


@pytest.fixture
def calls(monkeypatch):
    out: list[Any] = []

    async def record(req: Any, form: Any) -> None:
        out.append(req)

    monkeypatch.setattr(form_seen, "record", record)
    return out


QUERY = f"?embed=1&origin={SITE}&page_url={SITE}/contact"


def test_a_live_page_records_and_passes_the_two_headers(world, calls) -> None:  # noqa: F811
    token = world.add(_form())
    res = world.client.get(f"/f/{token}{QUERY}", headers={
        "Referer": f"{SITE}/", "Sec-Fetch-Dest": "iframe"})
    assert res.status_code == 200 and len(calls) == 1
    assert (calls[0].referer, calls[0].fetch_dest) == (f"{SITE}/", "iframe")


@pytest.mark.parametrize("over", [
    {"status": "draft"}, {"status": "paused"}, {"status": "closed"}, {"privacy_contact": None},
    {"closes_at": NOW - timedelta(days=900)},
])
def test_a_form_that_is_not_live_records_nothing(world, calls, over) -> None:  # noqa: F811
    token = world.add(_form(**over))
    world.client.get(f"/f/{token}{QUERY}")
    world.client.get(f"/f/{public_door.mint_token()}{QUERY}")
    world.state["open"] = False
    world.client.get(f"/f/{world.add(_form())}{QUERY}")
    assert calls == []


def test_a_post_records_nothing(world, calls) -> None:  # noqa: F811
    token = world.add(_form())
    world.client.post(f"/f/{token}/submit{QUERY}", content=b"{}")
    assert calls == []


@pytest.mark.parametrize("fail", ["", "SELECT", "UPDATE"])
def test_the_page_shows_and_says_nothing_of_the_list(world, monkeypatch, fail) -> None:  # noqa: F811
    """The database refuses, and the visitor reads the same page. Mutation:
    let ``record`` raise -> the flat 404 -> red."""
    db = _Db(SimpleNamespace(seen_on=None), fail=fail)

    @asynccontextmanager
    async def session(org: str) -> Any:
        yield db

    monkeypatch.setattr(public_door, "tenant_session", session)
    secret = _row("secret-partner.com", ago=_minutes(60))
    token = world.add(_form(seen_on=[secret]))
    res = world.client.get(f"/f/{token}{QUERY}")
    assert res.status_code == 200 and "<form" in res.text
    assert len(db.saved) == (0 if fail else 1)
    for word in ("secret-partner", "seen_on", "last_at"):
        assert word not in res.text, word


# ── The member routes ───────────────────────────────────────────────────────


def test_the_list_is_in_no_save_and_not_in_the_history() -> None:
    assert "seen_on" not in forms.FORM_KEYS and "seen_on" not in forms.HISTORY_KEYS
    assert "seen_on" in forms._COLUMNS.split(", ")
    assert "seen_on" in public_form._FORM_COLUMNS.split(", ")


def test_only_one_module_writes_the_list_and_a_new_link_clears_it() -> None:
    """Mutation: a save that writes ``seen_on`` -> red."""
    written = {p.name for p in (_ROOT / "apps/services/gateway").rglob("*.py")
               if re.search(r"seen_on = (?!\{)(CAST|NULL|:)", p.read_text(encoding="utf-8"))}
    assert written == {"form_seen.py", "forms.py"}
    for name in ("_INSERT_SQL", "_UPDATE_SQL", "_STATUS_SQL", "_PUBLISH_SQL", "_MAIL_SQL"):
        assert "seen_on" not in getattr(forms, name).split(" RETURNING ")[0], name
    assert "seen_on = NULL" in forms._TOKEN_SQL


# ── The chat ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("over", "want"), [
    ({"seen_on": [_row()]}, "Last seen on the website «www.acme-shop.com» at "),
    ({"seen_on": [_row(), _row("b.com")]}, "It loaded on 2 websites in all."),
    ({"seen_on": [{**_row(), "path": "/S3CRET"}]}, "website «www.acme-shop.com» at "),
    ({"seen_on": []}, "No website loaded it yet."),
    ({"seen_on": [], "status": "draft"}, None),
    ({}, None),
])
async def test_the_chat_says_where_the_form_was_seen(monkeypatch, over, want) -> None:
    """The website is outside data, so it is fenced."""
    from tests.unit import test_crm_form_tools as tools

    tools._gateway(monkeypatch, lambda _c: (200, tools._form(**over)))
    out = await tools._M.crm_get_form(tools.FORM_ID)
    if want is None:
        assert "seen" not in out.lower() and "No website" not in out
    else:
        assert want in out and "S3CRET" not in out
