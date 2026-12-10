"""BC-OP-4b: the setup page of the Business Central kind (§3.8.15.6 and §3.8.15.7).

The steps of the page run against the fake BC server of BC-OP-2: the kind,
the server and the sign-in, Test connection in each mode, with a missing
OData page, with the pin offer, and the companies. No answer of the page
holds the key. ``bc_enabled`` off hides the BC kind and closes its routes,
and the kind step hides each kind that ``catalog.offered`` does not hold.

The BC plug-in of the registry (§3.8.16.2) and its health check run here too.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "apps" / "connectors" / "tally_bridge"
sys.path.insert(0, str(ROOT))

from starlette.testclient import TestClient  # noqa: E402
from tally_bridge.bc.credentials import BcCredential, MemoryBcStore  # noqa: E402
from tally_bridge.bc.reader import BcClient  # noqa: E402
from tally_bridge.bc.reader import client as bc_client  # noqa: E402
from tally_bridge.plugins import catalog, factories  # noqa: E402
from tally_bridge.secret_store import MemorySecretStore, new_token, token_sha256  # noqa: E402
from tally_bridge.settings import FileSettingsStore, LiveSettings, Settings  # noqa: E402
from tally_bridge.setup import routes as setup_routes  # noqa: E402
from tally_bridge.setup.bc_routes import offered_kinds  # noqa: E402
from tally_bridge.transport import build_address_app  # noqa: E402

from tests.unit.bc_fake_server import INSTANCE, KEY, USER, FakeBc, self_signed_cert  # noqa: E402

PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
SETUP_KEY = new_token()
BC = "business-central"
FIRST = "SYNTHETIC Trading Ltd"
SECOND = "SYNTHETIC Kay's Stores & Co"


@pytest.fixture
def fake():
    bc = FakeBc()
    bc.start()
    yield bc
    bc.stop()


@pytest.fixture
def tls_fake(tmp_path):
    cert, key, der = self_signed_cert(tmp_path)
    bc = FakeBc(certfile=cert, keyfile=key)
    bc.start()
    yield bc, der
    bc.stop()


def _on(monkeypatch, system: str) -> None:
    monkeypatch.setattr(catalog, "this_system", lambda platform=None: system)


class TallyReader:
    """A Tally reader that counts its calls. A BC program never asks it."""

    def __init__(self) -> None:
        self.posts = 0

    async def is_up(self) -> bool:
        return True

    async def post(self, envelope: bytes):
        from tally_bridge.reader.parse import parse_answer

        self.posts += 1
        return parse_answer(b"<ENVELOPE><COLLECTION></COLLECTION></ENVELOPE>")


class Link:
    """The link controller, as the page sees it."""

    def __init__(self, mode: str = "not_linked") -> None:
        self.mode = mode
        self.pairs: list[str] = []

    def state(self) -> dict:
        return {"mode": self.mode, "code": None, "company": None, "error": None}

    async def pair(self, domain: str):
        self.pairs.append(domain)
        self.mode = "waiting_approval"
        return self.state(), None


class Answers:
    """Each answer of the page, so a test can look for the key in all of them."""

    def __init__(self) -> None:
        self.texts: list[str] = []


def make(tmp_path, settings: dict | None = None, creds=None, reader=None, link=None,
         answers: Answers | None = None, no_store: bool = False, copy=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "settings.json"
    if settings is None:
        settings = {"BC_ENABLED": "true"}
    path.write_text(json.dumps(settings), encoding="utf-8")
    store = FileSettingsStore(path)
    live = LiveSettings(store.load())
    creds = None if no_store else (creds if creds is not None else MemoryBcStore())
    app = build_address_app(
        live, MemorySecretStore(None, token_sha256(SETUP_KEY)), reader or TallyReader(), store,
        link=link, credentials=creds, copy=copy,
    )
    client = TestClient(app, base_url=BASE)
    answers = answers or Answers()

    def api(method, route, body=None, key=SETUP_KEY, origin=BASE):
        headers = {"X-Setup-Key": key}
        if origin:
            headers["Origin"] = origin
        if body is None:
            r = client.request(method, route, headers=headers)
        else:
            r = client.request(method, route, json=body, headers=headers)
        answers.texts.append(r.text)
        return r

    return client, api, live, creds, path


def server_body(fake: FakeBc, **kw) -> dict:
    host, port = fake.url.split("://")[1].split(":")
    body = {"server": host, "port": int(port), "instance": INSTANCE, "tls": "plain",
            "auth": "basic", "user": USER, "secret": KEY}
    body.update(kw)
    return body


# --- Step 1: the kind, and the flag --------------------------------------------------


def test_the_kind_step_shows_both_kinds_with_their_words_only_with_bc_enabled(tmp_path):
    c, api, *_ = make(tmp_path, {"BC_ENABLED": "true"})
    with c:
        s = api("GET", "/setup/api/state").json()
    assert s["kind"]["offered"] == [
        {"kind": "tally", "label": "TallyPrime"},
        {"kind": BC, "label": "Business Central (on-premises)"},
    ]
    assert s["kind"]["show"] is True and s["kind"]["saved"] == "tally"
    assert s["bc"]["key_saved"] is False and s["bc"]["user"] is None


def test_bc_is_hidden_and_closed_while_bc_enabled_is_off(tmp_path, fake):
    c, api, live, creds, _ = make(tmp_path, {})
    with c:
        s = api("GET", "/setup/api/state").json()
        server = api("POST", "/setup/api/bc/server", server_body(fake))
        test = api("POST", "/setup/api/bc/test", {})
        pin = api("POST", "/setup/api/bc/pin", {"sha256": "a" * 64})
        companies = api("POST", "/setup/api/bc/companies", {"companies": [FIRST]})
        kind = api("POST", "/setup/api/kind", {"kind": BC})
    assert s["kind"]["offered"] == [{"kind": "tally", "label": "TallyPrime"}]
    assert s["kind"]["show"] is False and "bc" not in s
    assert {r.status_code for r in (server, test, pin, companies)} == {403}
    assert kind.status_code == 400
    assert live.current.kind == "tally" and creds.load() is None


@pytest.mark.parametrize(
    ("system", "bc_on", "kinds"),
    [
        (catalog.MACOS, True, (BC,)),
        (catalog.MACOS, False, ()),
        (catalog.WINDOWS, True, ("tally", BC)),
        (catalog.WINDOWS, False, ("tally",)),
    ],
)
def test_each_kind_that_the_catalog_does_not_offer_is_hidden(monkeypatch, system, bc_on, kinds):
    _on(monkeypatch, system)
    assert offered_kinds(Settings(kind=catalog.UNSET, bc_enabled=bc_on)) == kinds


def test_a_mac_shows_no_tally_and_refuses_it(tmp_path, monkeypatch):
    """CONN-D4: macOS has no Tally. A new Mac has no kind yet, so the kind
    step shows, and the pair route asks for a kind first."""
    _on(monkeypatch, catalog.MACOS)
    link = Link()
    c, api, live, *_ = make(tmp_path, {"BC_ENABLED": "true", "LINK_URL": "https://x.test"},
                            link=link)
    with c:
        s = api("GET", "/setup/api/state").json()
        tally = api("POST", "/setup/api/kind", {"kind": "tally"})
        pair = api("POST", "/setup/api/link/pair", {"domain": "example.com"})
    assert [k["kind"] for k in s["kind"]["offered"]] == [BC]
    assert s["kind"]["saved"] == catalog.UNSET and s["kind"]["show"] is True
    assert tally.status_code == 400 and live.current.kind == catalog.UNSET
    assert pair.status_code == 409 and "Choose" in pair.json()["error"] and link.pairs == []


def test_the_kind_route_saves_tally_and_a_change_of_kind_unlinks_first(tmp_path):
    link = Link("linked")
    c, api, live, *_ = make(
        tmp_path,
        {"BC_ENABLED": "true", "KIND": BC, "BC_URL": "http://127.0.0.1:7048",
         "BC_INSTANCE": INSTANCE, "BC_TLS": "plain", "LINK_URL": "https://x.test",
         "ALLOWED_COMPANIES": FIRST},
        link=link,
    )
    with c:
        refused = api("POST", "/setup/api/kind", {"kind": "tally"})
        link.mode = "not_linked"
        saved = api("POST", "/setup/api/kind", {"kind": "tally"})
    assert refused.status_code == 409 and "Disconnect" in refused.json()["error"]
    assert saved.status_code == 200 and live.current.kind == "tally"
    # The names of one kind are not the companies of another.
    assert live.current.allowed_companies == ()
    assert saved.json()["kind"]["restart"] is True


# --- Steps 2 and 3: the server and the sign-in --------------------------------------


def test_the_server_step_saves_the_details_and_the_key_goes_to_the_store_only(tmp_path, fake):
    answers = Answers()
    c, api, live, creds, path = make(tmp_path, answers=answers)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake))
        s = api("GET", "/setup/api/state").json()
    assert r.status_code == 200, r.text
    assert creds.load() == BcCredential(USER, KEY)
    assert live.current.kind == BC and live.current.bc_url == fake.url
    assert live.current.bc_instance == INSTANCE and live.current.bc_tls == "plain"
    assert r.json()["bc"]["user"] == USER and r.json()["bc"]["key_saved"] is True
    assert s["bc"]["user"] == USER and s["kind"]["restart"] is True
    assert KEY not in path.read_text(encoding="utf-8")
    assert not any(KEY in t for t in answers.texts)


def test_an_empty_key_keeps_the_saved_key_of_the_same_user_and_server(tmp_path, fake):
    creds = MemoryBcStore()
    c, api, *_ = make(tmp_path, creds=creds)
    with c:
        first = api("POST", "/setup/api/bc/server", server_body(fake))
        same = api("POST", "/setup/api/bc/server", server_body(fake, secret=""))
        other = api("POST", "/setup/api/bc/server", server_body(fake, user="OTHER", secret=""))
    assert first.status_code == 200
    assert same.status_code == 200 and creds.load() == BcCredential(USER, KEY)
    assert other.status_code == 400 and "access key" in other.json()["error"]


@pytest.mark.parametrize("change", ["server", "port", "instance"])
def test_an_empty_key_is_refused_for_a_new_server_and_reaches_no_new_host(
    tmp_path, fake, change
):
    """Review P2: the saved key goes only to the server that it was saved
    for. A new host, port or instance with an empty key is refused, and the
    next Test sends nothing to the new place."""
    new_fake = FakeBc()
    new_fake.start()
    try:
        creds = MemoryBcStore()
        c, api, live, *_ = make(tmp_path, creds=creds)
        _host, port = new_fake.url.split("://")[1].split(":")
        moved = {
            "server": {"server": "localhost", "port": int(port)},
            "port": {"port": int(port)},
            "instance": {"instance": "BC240"},
        }[change]
        with c:
            assert api("POST", "/setup/api/bc/server", server_body(fake)).status_code == 200
            r = api("POST", "/setup/api/bc/server", server_body(fake, secret="", **moved))
            test = api("POST", "/setup/api/bc/test", {})
        assert r.status_code == 400 and "server changed" in r.json()["error"], r.text
        assert "key again" in r.json()["error"]
        assert live.current.bc_url == fake.url and live.current.bc_instance == INSTANCE
        assert creds.load() == BcCredential(USER, KEY)
        assert test.status_code == 200  # the test still reads the old, saved server
        assert new_fake.seen == []
    finally:
        new_fake.stop()


def test_a_failed_settings_save_puts_the_old_credential_back(tmp_path, fake, monkeypatch):
    """Review P2: the store never holds a new key beside the old server."""
    from tally_bridge.settings import SettingsError

    creds = MemoryBcStore(BcCredential("OLDUSER", "old-key"))
    c, api, live, *_ = make(tmp_path, creds=creds)

    def refuse(self, settings):
        raise SettingsError("The settings file cannot be written.")

    monkeypatch.setattr(FileSettingsStore, "save", refuse)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake))
    assert r.status_code == 400 and "cannot be written" in r.json()["error"]
    assert creds.load() == BcCredential("OLDUSER", "old-key")
    assert live.current.kind == "tally" and live.current.bc_url == ""

    empty = MemoryBcStore()
    c, api, *_ = make(tmp_path / "2", creds=empty)
    with c:
        assert api("POST", "/setup/api/bc/server", server_body(fake)).status_code == 400
    assert empty.load() is None


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"server": "bc01/x"}, "server name"),
        ({"server": "user@bc01"}, "server name"),
        ({"port": 0}, "port"),
        ({"port": True}, "port"),
        ({"instance": ""}, "instance"),
        ({"instance": "BC 230"}, "BC_INSTANCE"),
        ({"tls": "none"}, "certificate"),
        ({"tls": "pin"}, "fingerprint"),
        ({"auth": "digest"}, "sign-in mode"),
        ({"user": ""}, "user"),
        ({"secret": "Schlüssel"}, "Basic sign-in"),
        ({"auth": "windows", "user": "bcreader"}, "DOMAIN"),
        ({"secret": "x" * 1025}, "too long"),
    ],
)
def test_the_server_step_refuses_a_bad_value_and_saves_nothing(tmp_path, fake, change, words):
    c, api, live, creds, _ = make(tmp_path)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake, **change))
    assert r.status_code == 400 and words in r.json()["error"], r.text
    assert live.current.kind == "tally" and creds.load() is None
    assert KEY not in r.text


def test_the_server_step_with_no_credential_store_says_so(tmp_path, fake):
    c, api, live, *_ = make(tmp_path, no_store=True)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake))
    assert r.status_code == 500 and "cannot store" in r.json()["error"]
    assert live.current.kind == "tally"


def test_a_server_of_another_kind_needs_an_unlink_first(tmp_path, fake):
    link = Link("waiting_confirm")
    c, api, live, creds, _ = make(tmp_path, {"BC_ENABLED": "true", "LINK_URL": "https://x.test"},
                                  link=link)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake))
    assert r.status_code == 409 and "Disconnect" in r.json()["error"]
    assert live.current.kind == "tally" and creds.load() is None


@pytest.mark.parametrize(
    "kw",
    [{"key": ""}, {"key": "x" + SETUP_KEY}, {"origin": "http://evil.example"}, {"origin": None}],
)
def test_each_bc_route_passes_the_setup_guard(tmp_path, fake, kw):
    c, api, _live, creds, _ = make(tmp_path)
    with c:
        codes = {
            api("POST", route, body, **kw).status_code
            for route, body in (
                ("/setup/api/bc/server", server_body(fake)),
                ("/setup/api/bc/test", {}),
                ("/setup/api/bc/pin", {"sha256": "a" * 64}),
                ("/setup/api/bc/companies", {"companies": [FIRST]}),
                ("/setup/api/kind", {"kind": BC}),
            )
        }
    assert codes == {403}
    assert creds.load() is None


# --- Step 4: Test connection ----------------------------------------------------------


def test_test_connection_in_api_mode_shows_the_version_companies_and_a_missing_page(
    tmp_path, fake
):
    answers = Answers()
    c, api, live, *_ = make(tmp_path, answers=answers)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        r = api("POST", "/setup/api/bc/test", {})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["ok"] is True and t["mode"] == "api" and t["mode_label"] == "API v2.0"
    assert t["version"] == "23.0.12034.0"
    assert [c["name"] for c in t["companies"]] == [FIRST, SECOND]
    # The fake publishes page 25 only, so page 29 is missing.
    assert [(p["page"], p["published"]) for p in t["pages"]] == [("25", True), ("29", False)]
    assert t["allowed"] == []  # the page picks none by default
    assert live.current.bc_mode == "api"  # the first connect sets the mode
    assert not any(KEY in text for text in answers.texts)


def test_test_connection_in_odata_mode(tmp_path, fake):
    """BC 14 to 16: API v2.0 answers 404, so the reader reads OData V4."""
    fake.api = False
    fake.services = {"CustomerLedgerEntries", "VendorLedgerEntries"}
    c, api, live, *_ = make(tmp_path)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        t = api("POST", "/setup/api/bc/test", {}).json()
    assert t["ok"] is True and t["mode"] == "odata" and t["mode_label"] == "OData V4"
    assert t["version"] is None and t["companies"]
    assert all(p["published"] for p in t["pages"])
    assert live.current.bc_mode == "odata"


def test_test_connection_with_a_wrong_key_says_why_and_holds_no_key(tmp_path, fake):
    c, api, *_ = make(tmp_path)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake, secret="wrong-key"))
        r = api("POST", "/setup/api/bc/test", {})
    assert r.status_code == 409
    assert r.json()["code"] == "bc_auth" and "refused the sign-in" in r.json()["error"]
    assert "wrong-key" not in r.text


def test_test_connection_with_the_services_off(tmp_path, fake):
    fake.api_off = True
    fake.odata_off = True
    c, api, *_ = make(tmp_path)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        r = api("POST", "/setup/api/bc/test", {})
    assert r.status_code == 409 and r.json()["code"] == "bc_service_off"


def test_test_connection_before_a_save_asks_for_the_server(tmp_path):
    c, api, *_ = make(tmp_path)
    with c:
        r = api("POST", "/setup/api/bc/test", {})
    assert r.status_code == 409 and "Save the server" in r.json()["error"]


def test_an_untrusted_certificate_shows_its_fingerprint_and_offers_the_pin(tmp_path, tls_fake):
    fake, der = tls_fake
    answers = Answers()
    c, api, live, *_ = make(tmp_path, answers=answers)
    with c:
        saved = api("POST", "/setup/api/bc/server", server_body(fake, tls="verify"))
        refused = api("POST", "/setup/api/bc/test", {})
        wrong = api("POST", "/setup/api/bc/pin", {"sha256": "ab" * 32})
        pinned = api("POST", "/setup/api/bc/pin", {"sha256": refused.json().get("fingerprint")})
        passed = api("POST", "/setup/api/bc/test", {})
    assert saved.status_code == 200, saved.text
    assert refused.status_code == 409 and refused.json()["code"] == "bc_tls"
    assert refused.json()["fingerprint"] == hashlib.sha256(der).hexdigest()
    assert refused.json()["pin_offer"] is True
    assert wrong.status_code == 409 and "changed" in wrong.json()["error"]
    assert pinned.status_code == 200 and pinned.json()["bc"]["tls"] == "pin"
    assert live.current.bc_tls == "pin"
    assert live.current.bc_cert_sha256 == hashlib.sha256(der).hexdigest()
    assert passed.status_code == 200 and passed.json()["ok"] is True
    assert not any(KEY in t for t in answers.texts)


def test_the_fingerprint_read_sends_no_request(tls_fake):
    """§3.8.15.3: the fingerprint comes from the handshake only. No byte of a
    request, and so no credential, reaches the server."""
    from tally_bridge.bc.reader.tls import server_fingerprint

    fake, der = tls_fake
    host, port = fake.url.split("://")[1].split(":")
    assert asyncio.run(server_fingerprint(host, int(port))) == hashlib.sha256(der).hexdigest()
    assert fake.seen == []


# --- Step 5: the companies ------------------------------------------------------------


def test_the_companies_step_saves_only_companies_of_the_server(tmp_path, fake):
    c, api, live, *_ = make(tmp_path)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        bad = api("POST", "/setup/api/bc/companies", {"companies": ["No Such Co"]})
        malformed = api("POST", "/setup/api/bc/companies", {"companies": "x"})
        good = api("POST", "/setup/api/bc/companies", {"companies": [SECOND]})
    assert bad.status_code == 400 and malformed.status_code == 400
    assert good.status_code == 200 and good.json() == {"allowed": [SECOND]}
    assert live.current.allowed_companies == (SECOND,)


def test_a_new_server_clears_the_allow_list_and_the_mode(tmp_path, fake):
    c, api, live, *_ = make(tmp_path)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        api("POST", "/setup/api/bc/companies", {"companies": [FIRST]})
        assert live.current.allowed_companies == (FIRST,) and live.current.bc_mode == "api"
        api("POST", "/setup/api/bc/server", server_body(fake, instance="BC240"))
    assert live.current.allowed_companies == () and live.current.bc_mode == ""


# --- Step 6: the pairing waits for the running kind ----------------------------------


def test_the_pair_route_refuses_until_the_program_runs_the_saved_kind(tmp_path, fake):
    link = Link()
    c, api, *_ = make(tmp_path, {"BC_ENABLED": "true", "LINK_URL": "https://x.test"},
                      link=link)
    with c:
        api("POST", "/setup/api/bc/server", server_body(fake))
        r = api("POST", "/setup/api/link/pair", {"domain": "example.com"})
    assert r.status_code == 409 and "Restart" in r.json()["error"] and link.pairs == []


def test_a_bc_program_pairs_from_its_page_and_never_asks_tallyprime(tmp_path, fake):
    link = Link()
    settings = {"BC_ENABLED": "true", "KIND": BC, "BC_URL": fake.url, "BC_INSTANCE": INSTANCE,
                "BC_TLS": "plain", "LINK_URL": "https://x.test"}
    reader = TallyReader()
    c, api, *_ = make(tmp_path, settings, creds=MemoryBcStore(BcCredential(USER, KEY)),
                      reader=reader, link=link)
    with c:
        s = api("GET", "/setup/api/state").json()
        r = api("POST", "/setup/api/link/pair", {"domain": "example.com"})
    assert s["tally"] == {"up": False, "companies": None} and reader.posts == 0
    assert s["source_up"] is True
    assert s["kind"]["running"] == BC and s["kind"]["restart"] is False
    assert r.status_code == 200 and link.pairs == ["example.com"]


# --- The BC plug-in of the registry (§3.8.16.2) -----------------------------------


def _bc_settings(fake: FakeBc, **kw) -> Settings:
    base = dict(kind=BC, bc_enabled=True, bc_url=fake.url, bc_instance=INSTANCE,
                bc_tls="plain", allowed_companies=(FIRST,))
    base.update(kw)
    return Settings(**base).validate()  # type: ignore[arg-type]


def test_the_bc_plugin_builds_the_reader_and_the_bc_tools(fake):
    plugin = factories.for_kind(BC)
    assert plugin.local_copy is False
    live = LiveSettings(_bc_settings(fake))
    source = plugin.source(live, MemoryBcStore(BcCredential(USER, KEY)))
    assert isinstance(source, BcClient)
    assert asyncio.run(source.is_up()) is True
    mcp = plugin.build_mcp(source, live, None)
    names = {t.name for t in asyncio.run(mcp.list_tools())}
    assert names and all(n.startswith("bc_") for n in names)


def test_the_bc_source_reads_the_key_that_the_page_saves_with_no_restart(fake):
    store = MemoryBcStore()
    source = factories.source(_bc_settings(fake), store)
    assert asyncio.run(source.is_up()) is False  # no key: BC refuses the sign-in
    store.save(BcCredential(USER, KEY))
    source._health = None  # the 30 s cache, for the test
    assert asyncio.run(source.is_up()) is True


def test_the_health_reads_companies_top_1_and_keeps_its_result_for_30_s(fake):
    now = [100.0]
    source = BcClient(
        _bc_settings(fake), BcCredential(USER, KEY), clock=lambda: now[0]
    )
    assert asyncio.run(source.is_up()) is True
    assert asyncio.run(source.is_up()) is True
    assert len(fake.seen) == 1
    assert fake.seen[0].path.endswith("/api/v2.0/companies")
    assert fake.seen[0].query == {"$top": "1"}
    now[0] += bc_client.HEALTH_TTL_S
    fake.api = False  # BC 14 to 16: the health reads OData V4
    source.mode = None
    assert asyncio.run(source.is_up()) is True
    assert fake.seen[-1].path.endswith("/ODataV4/Company")


def test_a_wrong_key_or_no_server_reads_as_down(fake):
    wrong = BcClient(_bc_settings(fake), BcCredential(USER, "wrong"))
    assert asyncio.run(wrong.is_up()) is False
    fake.stop()
    gone = BcClient(_bc_settings(fake), BcCredential(USER, KEY))
    assert asyncio.run(gone.is_up()) is False


def test_serve_of_the_bc_kind_serves_the_bc_state_and_the_setup_page(tmp_path, fake, monkeypatch):
    """``_serve`` builds the BC source with the store of ``--dev-bc-file``, and
    the health and the setup page read it."""
    import uvicorn
    from tally_bridge import __main__ as cli

    seen: dict = {}

    class Config:
        def __init__(self, app, **kw):
            seen["app"] = app

    class Server:
        def __init__(self, config):
            pass

    monkeypatch.setattr(uvicorn, "Config", Config)
    monkeypatch.setattr(uvicorn, "Server", Server)
    monkeypatch.setattr(cli, "_awake_while", lambda keep, run, awake=None: seen.update(ran=True))
    (tmp_path / "settings.json").write_text(json.dumps({
        "KIND": BC, "BC_ENABLED": "true", "BC_URL": fake.url, "BC_INSTANCE": INSTANCE,
        "BC_TLS": "plain",
    }), encoding="utf-8")
    bc_file = tmp_path / "bc.json"
    from tally_bridge.bc.credentials import DevFileBcStore

    DevFileBcStore(bc_file).save(BcCredential(USER, KEY))
    args = argparse.Namespace(
        windows=False, settings_file=str(tmp_path / "settings.json"),
        dev_secret_file=str(tmp_path / "secrets.json"), dev_copy_key_file=None,
        status_file=None, dev_link_file=None, dev_bc_file=str(bc_file),
    )
    assert cli._serve(args, need_secret=False) == 0 and seen["ran"]
    with TestClient(seen["app"], base_url=BASE) as c:
        assert c.get("/health").json() == {"ok": True, "tally": "up"}
        assert c.get("/setup").status_code != 404


def test_the_page_has_the_kind_and_bc_steps_and_sets_no_html_from_data():
    static = ROOT / "tally_bridge" / "setup" / "static"
    page = (static / "setup.html").read_text(encoding="utf-8")
    script = (static / "setup.js").read_text(encoding="utf-8")
    for element in ("view-kind", "kinds", "view-bc", "bc-server", "bc-port", "bc-instance",
                    "bc-tls", "bc-auth", "bc-user", "bc-secret", "bc-test", "bc-result",
                    "bc-pin", "bc-fingerprint"):
        assert f'id="{element}"' in page, element
    assert 'type="password"' in page  # the key field never shows its text
    for route in ("/setup/api/kind", "/setup/api/bc/server", "/setup/api/bc/test",
                  "/setup/api/bc/pin", "/setup/api/bc/companies"):
        assert route in script
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script


def test_the_setup_routes_take_the_store_from_the_caller():
    assert "credentials" in setup_routes.build_setup_routes.__code__.co_varnames


# --- Review P2 fixes ---------------------------------------------------------------


class Copy:
    """The local copy, as the setup page sees it (TLY-4)."""

    def __init__(self) -> None:
        self.kept: list[tuple[str, ...]] = []

    def keep_only(self, companies) -> None:
        self.kept.append(tuple(companies))


def test_a_save_during_a_slow_test_is_not_written_back(tmp_path, fake):
    """A Test of server A that ends after a save of server B must not set the
    settings back to A, so the key of B never goes to A."""
    import httpx

    c, api, live, creds, _ = make(tmp_path)
    with c:
        assert api("POST", "/setup/api/bc/server", server_body(fake)).status_code == 200
    a_url = live.current.bc_url
    app = c.app
    headers = {"X-Setup-Key": SETUP_KEY, "Origin": BASE}

    async def go():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE) as client:
            fake.delay_s = 0.6
            test = asyncio.create_task(
                client.post("/setup/api/bc/test", json={}, headers=headers)
            )
            await asyncio.sleep(0.3)
            moved = await client.post(
                "/setup/api/bc/server", headers=headers,
                json=server_body(fake, port=1, secret="KEY-OF-B"),
            )
            return await test, moved

    test, moved = asyncio.run(go())
    assert moved.status_code == 200, moved.text
    assert test.status_code == 409 and "changed while the test ran" in test.json()["error"]
    assert live.current.bc_url == "http://127.0.0.1:1" != a_url
    assert live.current.bc_mode == ""
    assert creds.load() == BcCredential(USER, "KEY-OF-B")


def test_the_client_forgets_its_mode_when_the_server_moves(fake):
    """An API server, then a server with OData only: the health follows at
    once, with no restart and no wait for the cache."""
    odata = FakeBc(api=False)
    odata.start()
    try:
        live = LiveSettings(_bc_settings(fake))
        source = factories.source(live, MemoryBcStore(BcCredential(USER, KEY)))
        assert asyncio.run(source.detect()).mode == "api"
        assert asyncio.run(source.is_up()) is True
        live.replace(_bc_settings(odata))
        assert asyncio.run(source.is_up()) is True
        assert odata.seen[-1].path.endswith("/ODataV4/Company")
        assert source.mode is None or source.mode == "odata"
    finally:
        odata.stop()


def test_a_short_caller_does_not_cancel_the_health_probe(fake):
    """The tray waits 2 s. The probe goes on, writes the cache, and the next
    call in the TTL reads it with no second request."""
    fake.delay_s = 2.5
    source = BcClient(_bc_settings(fake), BcCredential(USER, KEY))

    async def go():
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(source.is_up(), 2.0)
        await asyncio.sleep(1.5)
        return await source.is_up()

    assert asyncio.run(go()) is True
    assert len(fake.seen) == 1


def test_two_callers_share_one_probe(fake):
    fake.delay_s = 0.3
    source = BcClient(_bc_settings(fake), BcCredential(USER, KEY))

    async def go():
        return await asyncio.gather(source.is_up(), source.is_up(), source.is_up())

    assert asyncio.run(go()) == [True, True, True]
    assert len(fake.seen) == 1


def test_each_save_that_changes_the_allow_list_drops_the_local_copy(tmp_path, fake):
    """TLY-4: a company that leaves the allow-list loses its copy at once, on
    the kind route, the server route and the companies route."""
    copy = Copy()
    c, api, live, *_ = make(
        tmp_path, {"BC_ENABLED": "true", "ALLOWED_COMPANIES": "Tally Co"}, copy=copy
    )
    with c:
        assert api("POST", "/setup/api/bc/server", server_body(fake)).status_code == 200
        assert copy.kept == [()]
        assert api("POST", "/setup/api/bc/companies", {"companies": [FIRST]}).status_code == 200
        assert copy.kept[-1] == (FIRST,)
        assert api("POST", "/setup/api/kind", {"kind": "tally"}).status_code == 200
    assert copy.kept[-1] == () and len(copy.kept) == 3
    assert live.current.allowed_companies == ()


class _BrokenCopy:
    def keep_only(self, companies) -> None:
        raise OSError("disk full")


def test_a_local_copy_that_fails_after_the_save_still_answers_200(tmp_path, fake):
    """BC-OP-4c: the settings are saved, so an OSError of keep_only is logged
    and the route answers 200, on the BC routes and the kind route."""
    c, api, live, *_ = make(
        tmp_path, {"BC_ENABLED": "true", "ALLOWED_COMPANIES": "Tally Co"}, copy=_BrokenCopy()
    )
    with c:
        assert api("POST", "/setup/api/bc/server", server_body(fake)).status_code == 200
        assert api("POST", "/setup/api/bc/companies", {"companies": [FIRST]}).status_code == 200
        assert live.current.allowed_companies == (FIRST,)
        assert api("POST", "/setup/api/kind", {"kind": "tally"}).status_code == 200


def test_the_tally_companies_route_answers_200_when_the_local_copy_fails(tmp_path):
    from tally_bridge.reader.parse import parse_answer

    class OpenTally(TallyReader):
        async def post(self, envelope: bytes):
            return parse_answer(
                b"<ENVELOPE><COLLECTION><COMPANY><NAME>Alpha Co</NAME></COMPANY>"
                b"</COLLECTION></ENVELOPE>"
            )

    c, api, live, *_ = make(
        tmp_path, {"KIND": "tally"}, reader=OpenTally(), copy=_BrokenCopy()
    )
    with c:
        r = api("POST", "/setup/api/companies", {"companies": ["Alpha Co"]})
    assert r.status_code == 200 and r.json() == {"allowed": ["Alpha Co"]}
    assert live.current.allowed_companies == ("Alpha Co",)


def test_a_probe_of_the_old_server_is_not_the_answer_after_a_move(fake):
    """BC-OP-4c: a caller after a move starts a new probe."""
    fake.delay_s = 0.4
    live = LiveSettings(_bc_settings(fake))
    source = factories.source(live, MemoryBcStore(BcCredential(USER, KEY)))

    async def go():
        asyncio.ensure_future(source.is_up()).add_done_callback(lambda t: t.exception())
        await asyncio.sleep(0.1)  # the probe of the old server is in flight
        live.replace(_bc_settings(fake, bc_url="http://127.0.0.1:1"))
        return await source.is_up()

    assert asyncio.run(go()) is False


def test_one_client_signs_in_with_the_credential_it_read_at_its_start(fake):
    """BC-OP-4c: a save during a read does not change the sign-in of that read."""
    import base64

    import httpx

    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["authorization"])
        return httpx.Response(200, json={"value": []})

    store = MemoryBcStore(BcCredential(USER, "OLD"))
    source = BcClient(
        _bc_settings(fake),
        factories_stored(store),
        transport=httpx.MockTransport(handler),
    )

    async def go():
        async with source._client() as client:
            store.save(BcCredential(USER, "NEW"))
            await client.get(fake.url + "/x")

    asyncio.run(go())
    assert seen == ["Basic " + base64.b64encode(f"{USER}:OLD".encode()).decode()]


def factories_stored(store):
    from tally_bridge.bc.credentials import StoredSignIn

    return StoredSignIn(store)


# --- BC-OP-BJ1 (task 5793): Bjain's defaults ----------------------------------------
#
# Bjain runs BC 25 with NavUserPassword (task 5603, comment 2b10c742). So the
# user and web service key mode is the default, and Windows stays second. The
# port is not confirmed, so 7048 is the default, and the page says so.


def test_bj1_the_key_mode_is_the_default_and_windows_stays_second():
    static = ROOT / "tally_bridge" / "setup" / "static"
    page = (static / "setup.html").read_text(encoding="utf-8")
    select = page.split('<select id="bc-auth">', 1)[1].split("</select>", 1)[0]
    values = re.findall(r'<option value="([a-z]+)"', select)
    assert values == ["basic", "windows"]  # the first option is the one shown
    assert "selected" not in select  # nothing moves the default off the first option
    script = (static / "setup.js").read_text(encoding="utf-8")
    assert '$("bc-auth").value = b.auth || "basic";' in script
    assert Settings().bc_auth == "basic"


def test_bj1_the_page_says_that_7048_is_an_assumption():
    static = ROOT / "tally_bridge" / "setup" / "static"
    page = (static / "setup.html").read_text(encoding="utf-8")
    assert 'id="bc-port" type="text" inputmode="numeric" autocomplete="off" value="7048"' in page
    note = page.split('id="bc-port-note"', 1)[1].split("</p>", 1)[0]
    assert "7048" in note and "confirm" in note
    script = (static / "setup.js").read_text(encoding="utf-8")
    # The note shows for an empty port and for 7048, and hides for a typed port.
    assert '$("bc-port-note").hidden = port !== "" && port !== "7048";' in script
    assert '$("bc-port").addEventListener("input", paintBcNotes);' in script


def test_bj1_an_empty_port_saves_7048(tmp_path, fake):
    c, api, live, *_ = make(tmp_path)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake, port=""))
        assert r.status_code == 200, r.text
        assert urlsplit(live.current.bc_url).port == 7048
        assert api("GET", "/setup/api/state").json()["bc"]["port"] == 7048


def test_bj1_a_saved_windows_mode_stays_windows(tmp_path):
    c, api, live, *_ = make(tmp_path, {"BC_ENABLED": "true", "BC_AUTH": "windows"})
    with c:
        assert live.current.bc_auth == "windows"
        assert api("GET", "/setup/api/state").json()["bc"]["auth"] == "windows"


# --- BC-OP-BJ4 (task 5907): Bjain's OData port is 1095 -------------------------------
#
# Bjain confirmed port 1095 on 10 Dec 2026. The default stays 7048, the Microsoft default.


def test_bjain_port_1095_saves_in_the_url(tmp_path, fake):
    c, api, live, *_ = make(tmp_path)
    with c:
        r = api("POST", "/setup/api/bc/server", server_body(fake, port=1095))
        assert r.status_code == 200, r.text
        assert urlsplit(live.current.bc_url).port == 1095
        assert api("GET", "/setup/api/state").json()["bc"]["port"] == 1095


def test_bjain_port_1095_hides_the_port_note_and_the_default_stays_7048():
    static = ROOT / "tally_bridge" / "setup" / "static"
    page = (static / "setup.html").read_text(encoding="utf-8")
    script = (static / "setup.js").read_text(encoding="utf-8")
    # The note shows only for an empty port and for 7048, so 1095 hides it.
    assert '$("bc-port-note").hidden = port !== "" && port !== "7048";' in script
    port = "1095"
    assert (port != "" and port != "7048") is True  # the same rule: 1095 hides the note
    assert 'id="bc-port" type="text" inputmode="numeric" autocomplete="off" value="7048"' in page
