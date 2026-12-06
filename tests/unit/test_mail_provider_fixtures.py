"""DIG-4 (task 5255): documented mail provider shapes, and the parser tests.

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.2 and §24.9b.

Each fixture in ``tests/unit/fixtures/mail_providers/`` comes from a public
documentation page or from a shape that the repo already holds. Its
``_provenance`` names the source. The README of that folder holds the rules.

Each parse goes through a production entry point on a fake transport:

* Outlook: ``list_messages`` (the read that stores a row, and the one that
  stamps the folder key), ``_parse_graph_message``, ``_delta_folder``,
  ``move_to_folder`` and ``partial_item_reason``.
* Gmail: ``_history_page``, ``_history_sync`` and ``get_message``.
* IMAP: ``_parse_imap_fetch_full``, ``imap_message_id``, ``list_folders`` and
  the import read ``_fetch_planned``.
* The Graph change notification: the route ``microsoft_webhook``, with the
  harness of ``test_outlook_all_mail_webhook.py``.

Each stored row obeys the invariants of §24.2. The id patterns of
``bad_id_form`` come out of ``gateway.mail_health``, so no copy exists here.
No test reads a database or a network.

Known gap, held as a strict xfail: the Outlook parse gives a draft with no
``receivedDateTime`` no date.

Run::

    uv run pytest tests/unit/test_mail_provider_fixtures.py -q -rs
"""
from __future__ import annotations

import base64
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock
from urllib.parse import unquote, urlencode

import httpx
import pytest
from email_ingestion.persist import refusal_class
from email_ingestion.providers import imap as imap_mod
from email_ingestion.providers.base import EmailMessage, canonical_folder
from email_ingestion.providers.gmail import GMAIL_API_BASE, GmailProvider
from email_ingestion.providers.imap import (
    IMAPProvider,
    imap_message_id,
    split_imap_message_id,
)
from email_ingestion.providers.outlook import (
    GRAPH_API_BASE,
    OutlookProvider,
    partial_item_reason,
)
from gateway import mail_health
from gateway.routes.email.transport import sync as sync_mod
from starlette.background import BackgroundTasks
from starlette.requests import Request

# ``env`` is a fixture, used by name, so the import is load-bearing.
from tests.unit.test_outlook_all_mail_webhook import ORG, env  # noqa: F401

_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "mail_providers"
_JSON = sorted(_FIXTURES.rglob("*.json"))
_PROVIDERS = {"outlook": "microsoft", "gmail": "gmail", "imap": "imap"}


def _load(name: str) -> dict[str, Any]:
    return json.loads((_FIXTURES / name).read_text(encoding="utf-8"))


def _rel(path: Path) -> str:
    return path.relative_to(_FIXTURES).as_posix()


# ── 1. Provenance and scrub, for every file of the folder ───────────────────

_DOC_HOSTS = (
    "https://learn.microsoft.com/",
    "https://developers.google.com/",
    "https://www.zoho.com/mail/help/",
)
_REPO_REF = re.compile(r"^(?P<path>(?:tests|apps|packages)/[^:\s]+):[1-9][0-9]*$")
_ADDRESS = re.compile(r"[A-Za-z0-9._%+\-]+@((?:[A-Za-z0-9\-]+\.)+[A-Za-z]{2,})")
_SECRET = re.compile(
    r"(?i:\bbearer\b|authorization|\bcookie\b|set-cookie|access_token"
    r"|refresh_token|id_token|client_secret)|eyJ[\w\-]{10,}|ya29\.")
#: A paging token of a link must be an invented one.
_PAGE_TOKEN = re.compile(r"(?:\$deltatoken|\$skiptoken|pageToken)=(?!fixture-)")


def _allowed_domain(domain: str) -> bool:
    d = domain.lower()
    return d.endswith(".test") or any(
        d == base or d.endswith("." + base)
        for base in ("example.com", "example.org"))


def _walk(node: Any, key: str = "") -> list[tuple[str, str]]:
    """Each string of a JSON value, with the key that holds it. A Gmail body
    also gives its decoded text."""
    if isinstance(node, dict):
        out: list[tuple[str, str]] = []
        for k, v in node.items():
            out.append((key, k))
            out += _walk(v, k)
        return out
    if isinstance(node, list):
        return [pair for item in node for pair in _walk(item, key)]
    if not isinstance(node, str):
        return []
    out = [(key, node)]
    if key == "data":
        pad = "=" * (-len(node) % 4)
        out.append(("decoded", base64.urlsafe_b64decode(node + pad).decode("utf-8")))
    return out


def _assert_scrubbed(strings: list[tuple[str, str]], name: str) -> None:
    for key, value in strings:
        text = unquote(value)
        for found in _ADDRESS.finditer(text):
            assert _allowed_domain(found.group(1)), f"{name}: address {found.group(0)}"
        if key == "address":
            assert _allowed_domain(value.rpartition("@")[2]), f"{name}: {value}"
        assert not _SECRET.search(text), f"{name}: a token or a cookie in {key!r}"
        assert not _PAGE_TOKEN.search(text), f"{name}: a paging token that is not invented"


def test_the_folder_holds_json_fixtures_and_one_readme() -> None:
    files = {_rel(p) for p in _FIXTURES.rglob("*") if p.is_file()}
    assert files == {_rel(p) for p in _JSON} | {"README.md"}
    for provider in _PROVIDERS:
        assert any(p.parent.name == provider for p in _JSON), provider
    assert all(p.parent.name in _PROVIDERS for p in _JSON)


@pytest.mark.parametrize("path", _JSON, ids=_rel)
def test_each_fixture_names_its_source(path: Path) -> None:
    provenance = json.loads(path.read_text(encoding="utf-8"))["_provenance"]
    assert set(provenance) == {"source", "ref"}
    # The value "recorded" is reserved for a DIG-5 canary. DIG-5 widens this
    # line in the change that adds the first such fixture.
    assert provenance["source"] in ("doc", "repo")
    refs = provenance["ref"].split(" ; ")
    if provenance["source"] == "doc":
        assert refs[0].startswith(_DOC_HOSTS), refs[0]
    for ref in refs:
        if ref.startswith("https://"):
            assert provenance["source"] == "doc" and ref.startswith(_DOC_HOSTS), ref
            continue
        found = _REPO_REF.match(ref)
        assert found, ref
        assert (_ROOT / found["path"]).is_file(), ref


@pytest.mark.parametrize("path", _JSON, ids=_rel)
def test_each_fixture_is_scrubbed(path: Path) -> None:
    _assert_scrubbed(_walk(json.loads(path.read_text(encoding="utf-8"))), _rel(path))


def test_the_readme_is_scrubbed() -> None:
    text = (_FIXTURES / "README.md").read_text(encoding="utf-8")
    for found in _ADDRESS.finditer(text):
        assert _allowed_domain(found.group(1)), found.group(0)


@pytest.mark.parametrize("text", [
    "x@contoso.com", "x%40contoso.com", "x@example.com.evil.net",
])
def test_the_scrub_finds_a_foreign_address(text: str) -> None:
    with pytest.raises(AssertionError):
        _assert_scrubbed([("v", text)], "probe")


# ── 2. The invariants of §24.2 ──────────────────────────────────────────────


def _bad_id_patterns() -> dict[str, tuple[str, str]]:
    """``provider -> (operator, pattern)``, read out of the SQL of the health
    check. A new form of that SQL fails here."""
    found = re.findall(
        r"a\.provider = '(\w+)' AND m\.provider_message_id (!?~) '([^']+)'",
        mail_health._BAD_ID_SQL)
    patterns = {provider: (op, pattern) for provider, op, pattern in found}
    assert set(patterns) == set(_PROVIDERS.values()) and len(found) == 3
    return patterns


def _bad_id(provider: str, pid: str) -> bool:
    op, pattern = _bad_id_patterns()[provider]
    hit = re.search(pattern, pid) is not None
    return hit if op == "~" else not hit


def _broken(provider: str, msg: EmailMessage) -> set[str]:
    """The classes of §24.2 that one parsed row breaks."""
    broken: set[str] = set()
    kind = canonical_folder(msg.folder)
    if msg.received_at is None:
        broken.add("no_date")
    if kind != "drafts" and not (msg.from_address and msg.from_address.email):
        broken.add("no_sender")
    if refusal_class(msg) is not None:
        broken.add("empty_shell")
    if _bad_id(provider, msg.provider_message_id):
        broken.add("bad_id_form")
    # §24.2 "Expected on day one": an IMAP INBOX row stores ``INBOX``.
    if msg.folder != kind and not (provider == "imap" and msg.folder == "INBOX"):
        broken.add("folder_key")
    return broken


def _assert_rows(provider: str, rows: list[EmailMessage]) -> None:
    """Each row that the parse would insert obeys each invariant. A stub
    (``update_only``) inserts no row."""
    stored = [m for m in rows if not m.update_only]
    assert stored, "no row to check"
    for msg in stored:
        assert _broken(provider, msg) == set(), msg.provider_message_id
    if provider != "microsoft":
        # §24.2: a Gmail or IMAP list copy and a direct copy can share one
        # Message-ID, so ``duplicate`` (a) is a ``log`` class there.
        return
    by_id = {m.provider_message_id: m for m in stored}
    keys = [(canonical_folder(m.folder), m.internet_message_id)
            for m in by_id.values() if m.internet_message_id]
    assert len(keys) == len(set(keys)), "two rows of one folder share a Message-ID"
    for pid in by_id:
        twin = pid.translate(str.maketrans("/+", "-_"))
        assert twin == pid or twin not in by_id, "an id is the twin of another"


@pytest.mark.parametrize(("provider", "pid"), [
    ("microsoft", "AAMk/stub"), ("microsoft", "AAMk+stub"),
    ("gmail", "19a1-not-hex"), ("imap", "draft-Drafts"),
])
def test_the_id_patterns_find_a_wrong_form(provider: str, pid: str) -> None:
    assert _bad_id(provider, pid)


@pytest.mark.parametrize("klass", ["bad_id_form", "duplicate"])
@pytest.mark.parametrize("provider", ["gmail", "imap"])
def test_a_class_stays_log_until_a_recorded_shape_pins_it(
    klass: str, provider: str,
) -> None:
    """§24.2 and §24.9b. Documented shapes do not move a class to ``file``."""
    recorded = any(
        json.loads(p.read_text(encoding="utf-8"))["_provenance"]["source"] == "recorded"
        for p in _JSON if p.parent.name == provider)
    assert recorded or mail_health.severity(klass, provider) == "log"


# ── 3. Outlook ──────────────────────────────────────────────────────────────

Handler = Callable[[httpx.Request], httpx.Response]


def _client(base: str, handler: Handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(base_url=base, transport=httpx.MockTransport(handler))


def _outlook(client: httpx.AsyncClient | None = None) -> OutlookProvider:
    provider = OutlookProvider({"access_token": "x", "refresh_token": "y"})
    if client is not None:
        provider._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    return provider


async def _list_page(
    page: dict[str, Any], folder: str = "inbox",
) -> tuple[list[EmailMessage], str | None]:
    """One page through ``list_messages``, the read that stores a row."""
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path.endswith("/messages"), request.url.path
        return httpx.Response(200, json=page)

    async with _client(GRAPH_API_BASE, handler) as client:
        return await _outlook(client).list_messages(folder=folder)


def _items(name: str) -> list[dict[str, Any]]:
    return [i for i in _load(name)["response"]["value"] if "@removed" not in i]


async def test_outlook_list_page_gives_whole_rows_and_the_next_link() -> None:
    page = _load("outlook/list_page.json")["response"]
    rows, token = await _list_page(page)
    assert token == page["@odata.nextLink"]
    assert [m.provider_message_id for m in rows] == [i["id"] for i in page["value"]]
    assert [m.is_flagged for m in rows] == [False, True]
    assert not any(m.update_only or refusal_class(m) for m in rows)
    _assert_rows("microsoft", rows)


async def test_outlook_parse_alone_keeps_the_folder_id_of_graph() -> None:
    """``list_messages`` stamps the folder key. The parse alone stores the
    opaque ``parentFolderId``, so each invariant read goes through the list."""
    raw = _items("outlook/list_page.json")[0]
    assert _outlook()._parse_graph_message(raw).folder == raw["parentFolderId"]


async def test_outlook_delta_round_follows_two_pages_to_the_delta_link() -> None:
    first = _load("outlook/delta_page_1.json")["response"]
    last = _load("outlook/delta_page_2.json")["response"]
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert request.url.path.endswith("/me/mailFolders/inbox/messages/delta")
        later = "skiptoken" in unquote(str(request.url))
        return httpx.Response(200, json=last if later else first)

    after = datetime(2026, 11, 4, tzinfo=UTC)
    async with _client(GRAPH_API_BASE, handler) as client:
        round_ = await _outlook(client)._delta_folder(
            "inbox", None, since=None, after=after)
    assert len(seen) == 2 and all("Prefer" in r.headers for r in seen)
    assert round_.ended and round_.removed == 1
    assert round_.entry["link"] == last["@odata.deltaLink"]
    items = _items("outlook/delta_page_1.json") + _items("outlook/delta_page_2.json")
    assert round_.new_ids == {
        i["id"] for i in items
        if i.get("receivedDateTime", "") > "2026-11-04T00:00:00Z"}
    assert len(round_.new_ids) == 2


async def test_outlook_delta_items_give_whole_rows_and_one_stub() -> None:
    """The changed item of the documented second round holds a few properties
    only. It has no date and no Message-ID, so it inserts no row."""
    items = _items("outlook/delta_page_1.json") + _items("outlook/delta_page_2.json")
    rows, _ = await _list_page({"value": items})
    stubs = [(raw, m) for raw, m in zip(items, rows, strict=True) if m.update_only]
    assert [partial_item_reason(raw) for raw, _m in stubs] == ["no_date_no_message_id"]
    assert stubs[0][1].known_state == {"is_read": True}
    _assert_rows("microsoft", rows)


async def test_outlook_move_gives_the_new_id() -> None:
    fixture = _load("outlook/move_answer.json")
    old = _items("outlook/list_page.json")[0]["id"]
    new = fixture["response"]["id"]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/v1.0" + fixture["request"]["path"]
        assert json.loads(request.content) == fixture["request"]["body"]
        return httpx.Response(fixture["status"], json=fixture["response"])

    async with _client(GRAPH_API_BASE, handler) as client:
        got = await _outlook(client).move_to_folder(
            old, fixture["request"]["body"]["destinationId"])
    assert got == new != old
    assert not _bad_id("microsoft", got)
    rows, _ = await _list_page({"value": [fixture["response"]]}, folder="archive")
    before, _ = await _list_page(_load("outlook/list_page.json")["response"])
    _assert_rows("microsoft", rows + before[1:])


async def test_outlook_documented_draft_keeps_every_invariant() -> None:
    raw = _load("outlook/draft_documented.json")["response"]
    rows, _ = await _list_page({"value": [raw]}, folder="drafts")
    assert rows[0].from_address is None and rows[0].update_only is False
    assert refusal_class(rows[0]) is None
    _assert_rows("microsoft", rows)


async def _draft_with_no_received_date() -> list[EmailMessage]:
    raw = _load("outlook/draft_no_received_date.json")["response"]
    assert "receivedDateTime" not in raw
    assert partial_item_reason(raw) is None
    rows, _ = await _list_page({"value": [raw]}, folder="drafts")
    return rows


async def test_outlook_draft_with_no_received_date_is_kept() -> None:
    """It is no stub and no empty shell, and it breaks no class of §24.2."""
    (row,) = await _draft_with_no_received_date()
    assert row.update_only is False and refusal_class(row) is None
    assert _broken("microsoft", row) == set()
    # The fixture carries no date at all, so the date is an estimate.
    assert row.received_at is not None and row.received_at_estimated is True


async def test_outlook_draft_with_no_received_date_keeps_every_invariant() -> None:
    """DIG-4a (task 5378) repaired the DIG-4 finding: the parse gives the
    draft a date, so it breaks no class of §24.2."""
    _assert_rows("microsoft", await _draft_with_no_received_date())


@pytest.mark.parametrize("extra, estimated", [
    # A draft takes its last change, and that date is no estimate.
    ({"lastModifiedDateTime": "2026-12-01T08:00:00Z"}, False),
    # The received time wins over the last change.
    ({"receivedDateTime": "2026-11-30T08:00:00Z",
      "lastModifiedDateTime": "2026-12-01T08:00:00Z"}, False),
])
def test_outlook_draft_date_order(extra: dict[str, Any], estimated: bool) -> None:
    raw = {**_load("outlook/draft_no_received_date.json")["response"], **extra}
    msg = _outlook()._parse_graph_message(raw)
    want = extra.get("receivedDateTime") or extra["lastModifiedDateTime"]
    assert msg.received_at == datetime.fromisoformat(want.replace("Z", "+00:00"))
    assert msg.received_at_estimated is estimated


def test_outlook_mail_that_is_no_draft_gets_no_date() -> None:
    """Only a draft takes its last change. A mail with no receivedDateTime
    keeps no date, so ``refusal_class`` can still refuse an empty shell."""
    raw = {**_load("outlook/draft_no_received_date.json")["response"],
           "isDraft": False, "lastModifiedDateTime": "2026-12-01T08:00:00Z"}
    msg = _outlook()._parse_graph_message(raw)
    assert msg.received_at is None and msg.received_at_estimated is False


def test_outlook_draft_with_only_a_creation_time_gets_an_estimate() -> None:
    raw = {**_load("outlook/draft_no_received_date.json")["response"],
           "createdDateTime": "2026-12-01T08:00:00Z"}
    msg = _outlook()._parse_graph_message(raw)
    assert msg.received_at == datetime(2026, 12, 1, 8, tzinfo=UTC)
    assert msg.received_at_estimated is True


def test_outlook_stub_gets_no_date() -> None:
    raw = _load("outlook/stub_id_not_rest.json")["response"]
    msg = _outlook()._parse_graph_message(raw)
    assert msg.received_at is None and msg.received_at_estimated is False


async def test_outlook_stub_of_task_5248_inserts_no_row() -> None:
    raw = _load("outlook/stub_id_not_rest.json")["response"]
    assert "receivedDateTime" not in raw and "internetMessageId" not in raw
    msg = _outlook()._parse_graph_message(raw)
    assert msg.update_only is True
    assert partial_item_reason(raw) == "id_not_rest"
    assert _bad_id("microsoft", msg.provider_message_id)
    rows, _ = await _list_page({"value": [raw]})
    assert [m.update_only for m in rows] == [True]


async def test_outlook_empty_item_is_an_empty_shell() -> None:
    raw = _load("outlook/empty_item.json")["response"]
    rows, _ = await _list_page({"value": [raw]})
    assert [(m.update_only, refusal_class(m)) for m in rows] == [(False, "empty_shell")]


def _notification_request(body: dict[str, Any]) -> Request:
    query = urlencode({"org": ORG, "sig": sync_mod.sign_webhook_org(ORG)})

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": json.dumps(body).encode()}

    return Request({
        "type": "http", "method": "POST", "path": "/email/webhook/microsoft",
        "query_string": query.encode(),
        "headers": [(b"content-type", b"application/json")],
    }, receive)


@pytest.mark.parametrize("stored_matches", [True, False])
async def test_outlook_change_notification_starts_one_sync(
    env, stored_matches: bool,  # noqa: F811
) -> None:
    body = _load("outlook/change_notification.json")["request"]
    sent = body["value"][0]
    env.row = SimpleNamespace(
        id="acc-1",
        webhook_client_state=sent["clientState"] if stored_matches else "other")
    background = BackgroundTasks()
    answer = await sync_mod.microsoft_webhook(_notification_request(body), background)
    assert answer.status_code == 202
    assert env.db.execute.call_args.args[1] == {"sid": sent["subscriptionId"]}
    queued = [(t.func, t.args) for t in background.tasks]
    assert queued == ([(sync_mod._webhook_sync, ("acc-1", ORG))]
                      if stored_matches else [])


# ── 4. Gmail ────────────────────────────────────────────────────────────────

_GMAIL_MESSAGES = (
    "gmail/message_full_direct.json", "gmail/message_full_list_copy.json",
    "gmail/draft.json", "gmail/empty_item.json",
)


def _gmail_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path.removeprefix("/gmail/v1/users/me")
    if path == "/history":
        return httpx.Response(200, json=_load("gmail/history_page.json")["response"])
    if path == "/labels":
        return httpx.Response(200, json={"labels": []})
    for name in _GMAIL_MESSAGES:
        raw = _load(name)["response"]
        if path == f"/messages/{raw['id']}":
            assert request.url.params["format"] == "full"
            return httpx.Response(200, json=raw)
    return httpx.Response(404, json={"error": {"code": 404}})


def _gmail(client: httpx.AsyncClient) -> GmailProvider:
    provider = GmailProvider({"access_token": "x", "refresh_token": "y"})
    provider._get_client = AsyncMock(return_value=client)  # type: ignore[method-assign]
    return provider


async def _gmail_message(name: str) -> EmailMessage:
    async with _client(GMAIL_API_BASE, _gmail_handler) as client:
        return await _gmail(client).get_message(_load(name)["response"]["id"])


async def test_gmail_history_page_reads_the_documented_records() -> None:
    page = _load("gmail/history_page.json")["response"]
    async with _client(GMAIL_API_BASE, _gmail_handler) as client:
        got = await _gmail(client)._history_page(client, {"startHistoryId": "9000"})
    assert got == page


async def test_gmail_history_sync_fetches_each_change_and_marks_the_delete() -> None:
    records = _load("gmail/history_page.json")["response"]["history"]
    added = records[0]["messagesAdded"][0]["message"]["id"]
    labelled = records[1]["labelsAdded"][0]["message"]["id"]
    deleted = records[2]["messagesDeleted"][0]["message"]["id"]
    async with _client(GMAIL_API_BASE, _gmail_handler) as client:
        result = await _gmail(client)._history_sync(("9000", 0), 100, None, None)
    assert not result.errors and result.new_history_id == "9003"
    markers = [m for m in result.messages if m.deletion_marker]
    assert [m.provider_message_id for m in markers] == [deleted]
    assert not _bad_id("gmail", deleted)
    # A marker moves a stored row to trash. It is no new row.
    rows = [m for m in result.messages if not m.deletion_marker]
    assert [m.provider_message_id for m in rows] == [added, labelled]
    assert [m.folder for m in rows] == ["inbox", "inbox"]
    assert [m.is_starred for m in rows] == [False, True]
    assert not any(refusal_class(m) for m in rows)
    _assert_rows("gmail", rows)


async def test_gmail_list_copy_and_direct_copy_share_one_message_id() -> None:
    """The documented exception of ``duplicate`` (a) (``persist.py``)."""
    direct = await _gmail_message("gmail/message_full_direct.json")
    copy = await _gmail_message("gmail/message_full_list_copy.json")
    assert direct.provider_message_id != copy.provider_message_id
    assert direct.internet_message_id == copy.internet_message_id
    assert canonical_folder(direct.folder) == canonical_folder(copy.folder)
    assert mail_health.severity("duplicate", "gmail") == "log"
    assert direct.body_text == "The delivery window is Tuesday morning."


async def test_gmail_draft_keeps_every_invariant() -> None:
    draft = await _gmail_message("gmail/draft.json")
    assert draft.folder == "drafts" and refusal_class(draft) is None
    _assert_rows("gmail", [draft])


async def test_gmail_empty_item_is_an_empty_shell() -> None:
    msg = await _gmail_message("gmail/empty_item.json")
    assert refusal_class(msg) == "empty_shell"


# ── 5. IMAP ─────────────────────────────────────────────────────────────────

_IMAP_FETCHES = (
    "imap/fetch_attributes_before_literal.json",
    "imap/fetch_attribute_after_literal.json",
)


def _fetch_data(name: str) -> list[Any]:
    """The answer of ``imaplib`` to a FETCH: a tuple for each literal, and
    bytes for the text after it. The octet count of each literal is exact."""
    data: list[Any] = []
    for part in _load(name)["fetch"]:
        if "bytes" in part:
            data.append(part["bytes"].encode())
            continue
        head = part["literal"]["head"]
        body = "\r\n".join(part["literal"]["lines"]).encode()
        assert head.endswith(f"{{{len(body)}}}"), head
        data.append((head.encode(), body))
    return data


def _parsed(name: str) -> list[EmailMessage]:
    return imap_mod._parse_imap_fetch_full(_fetch_data(name))


class _Imap:
    """The part of ``imaplib.IMAP4`` that the folder list and one import read
    use. Its answers come from the fixtures."""

    def __init__(self, fetch: list[Any] | None = None) -> None:
        self.fetch = fetch or []
        self.selected: list[str] = []

    def noop(self):
        return "OK", [b""]

    def list(self):
        return "OK", [line.encode() for line in _load("imap/list_mailboxes.json")["list"]]

    def select(self, name: str, readonly: bool = False):
        assert readonly
        self.selected.append(name.strip('"'))
        return "OK", [b"1"]

    def status(self, name: str, items: str):
        if "UIDVALIDITY" in items:
            return "OK", [f"{name} (UIDNEXT 100 UIDVALIDITY 7)".encode()]
        return "OK", [f"{name} (MESSAGES 1 UNSEEN 0)".encode()]

    def uid(self, command: str, *_args: Any):
        assert command == "FETCH", command
        return "OK", self.fetch


async def _mailbox_names() -> list[str]:
    provider = IMAPProvider({})
    provider._get_imap = AsyncMock(return_value=_Imap())  # type: ignore[method-assign]
    return [f.provider_folder_id for f in await provider.list_folders()]


@pytest.mark.parametrize("name", _IMAP_FETCHES)
def test_imap_fetch_gives_whole_inbox_rows(name: str) -> None:
    rows = _parsed(name)
    assert len(rows) == sum("literal" in p for p in _load(name)["fetch"])
    for msg in rows:
        assert msg.folder == "INBOX" and refusal_class(msg) is None
        assert msg.provider_message_id == imap_message_id(
            "INBOX", msg.provider_message_id)
        assert msg.received_at is not None and msg.received_at.tzinfo is not None
    _assert_rows("imap", rows)


def test_imap_reads_an_attribute_on_each_side_of_the_literal() -> None:
    before = _parsed("imap/fetch_attributes_before_literal.json")
    assert [(m.provider_message_id, m.is_read, m.is_flagged) for m in before] == [
        ("41", True, False), ("42", False, True)]
    (after,) = _parsed("imap/fetch_attribute_after_literal.json")
    assert (after.provider_message_id, after.is_read) == ("57", True)


async def test_imap_list_reads_an_atom_and_names_with_a_separator() -> None:
    assert await _mailbox_names() == [
        "INBOX", "Sent", "[Gmail]/Sent Mail", "Work:2024"]


@pytest.mark.parametrize(("mailbox", "canon"), [
    ("Sent", "sent"),
    ("[Gmail]/Sent Mail", "sent"),
    ("Work:2024", canonical_folder("Work:2024")),
])
async def test_imap_mail_outside_inbox_takes_the_mailbox_id(
    mailbox: str, canon: str,
) -> None:
    assert mailbox in await _mailbox_names()
    server = _Imap(_fetch_data("imap/fetch_attribute_after_literal.json"))
    rows = imap_mod._fetch_planned(
        server, [imap_mod._Planned(mailbox, canon, 7, 57, None)])
    assert rows is not None and server.selected == [mailbox]
    (msg,) = rows
    assert msg.provider_message_id == imap_message_id(mailbox, "57") == f"{mailbox}:57"
    assert split_imap_message_id(msg.provider_message_id) == (mailbox, "57")
    assert refusal_class(msg) is None
    _assert_rows("imap", rows)


def test_imap_empty_item_is_an_empty_shell() -> None:
    (msg,) = _parsed("imap/fetch_empty_item.json")
    assert msg.received_at is None
    assert refusal_class(msg) == "empty_shell"
