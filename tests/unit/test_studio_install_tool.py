"""PAR-9b (task 4816) — the chat twin of the Install button, with no database.

Spec: ``project-docs/specs/chat_parity.md`` §6.4, the PAR-9b row. Code:
``studio_install_package`` and ``_install_card`` in
``packages/acb_skills/acb_skills/studio_tools.py``. The R8 twin is
``tests/unit/test_studio_install_tool_r8.py``. It runs the real install route
on a real database.

Here a fake gateway (``httpx.MockTransport``) answers the two routes of the
tool, ``GET .../install/consent`` and ``POST .../install``, with the shapes
and the codes of ``gateway/routes/studio/packages.py``. Each copy of a route
value in the tool is read against the real value (section 1).

The checks here:

1. Each path is a literal in the source. Each copy of a route value matches.
   Each key of ``studio_consent.consent`` has a label on the card, and the
   labels are the labels of the install screen (``installConsent.ts``).
2. The tool takes a package id and a scope only (R5).
3. A bad id and a scope that is not org or a group send nothing and show no
   card. The scope folds as the route folds it.
4. The card rule: one card, in a clear chat and in a held chat. Its rows come
   from the consent read of this call. The POST carries that read's hash and
   version. Only approved installs.
5. Each answer of the route: 201, 200, 202 pending, 409 ``consent_changed``,
   409 ``version_changed``, and the refusals of the read. None shows a second
   card.
5b. The name of the app comes from ``GET /studio/packages/{id}`` of the same
   call (review P2). A hidden character in it, a failed read, and two reads
   that disagree each show no card.
6. Terms that hold characters that no person sees, and terms that do not
   fit, are refused with no card. A scope that holds the live version shows
   no card.

**R7, the mutations (2026-12-01).** M1: drop the hidden check of
``_install_card``. Four cases of section 6 go red. M2: drop ``version`` from
the body of the POST. Three tests of sections 4 and 5 go red. A key that
``studio_consent.consent`` gains with no label turns section 1 red, because
the test compares the two sets.
"""

from __future__ import annotations

import inspect
import json
import re
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common.studio_consent import RULE_REACH, consent, consent_hash
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from gateway.package_host import studio_app
from gateway.routes.studio import packages

from tests.unit import _r8_lists as r8_lists
from tests.unit.test_studio_skill_tools import Card, Mark

ROOT = Path(__file__).resolve().parents[2]
OWEN = "owen@par9b.test"
PID = str(uuid.uuid4())
#: The bound tenant of the STU-UX-1 case (STUDIO_INSTALL_WORDS_ORGS).
ORG_ID = str(uuid.uuid4())


def _manifest(objects: int = 1) -> dict[str, Any]:
    names = [f"visit{n}" if n else "visit" for n in range(objects)]
    return {"studio": 1, "id": "visits", "name": "Site visits", "purpose": "Track visits.",
            "objects": [{"name": n, "fields": [{"key": "site", "type": "text"}]} for n in names],
            "actions": [{"id": f"find{i}", "uses": f"object:{n}.list"}
                        for i, n in enumerate(names)]}


class _Gateway:
    """The two install routes. ``read`` is the answer of the consent GET, and
    ``post`` the status and the body of the install POST."""

    def __init__(self) -> None:
        manifest = _manifest()
        self.read: dict[str, Any] = {
            "scope_kind": "org", "scope": "org", "version": 2, "installed_version": None,
            "consent": consent(manifest, run_as=None), "consent_hash": consent_hash(manifest),
            "widens": None}
        self.read_status = 200
        self.post: tuple[int, Any] = (201, {"install": {
            "id": str(uuid.uuid4()), "app_id": PID, "version": 2, "scope_kind": "org",
            "scope_subject": "org"}, "created": True})
        self.seen: list[tuple[str, str, Any]] = []
        self.fail_post = False
        self.package: tuple[int, Any] = (200, {"package": {
            "id": PID, "name": "Site visits", "live_version": 2, "status": "active"},
            "objects": []})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        path = request.url.path + (f"?{request.url.query.decode()}" if request.url.query else "")
        self.seen.append((request.method, path, body))
        if request.method == "GET" and request.url.path.endswith("/install/consent"):
            return httpx.Response(self.read_status, json=self.read)
        if request.method == "GET" and request.url.path == f"/studio/packages/{PID}":
            return httpx.Response(self.package[0], json=self.package[1])
        if request.method == "POST" and request.url.path.endswith("/install"):
            if self.fail_post:
                raise httpx.ConnectError("down")
            return httpx.Response(self.post[0], json=self.post[1])
        return httpx.Response(404, json={"detail": "Not found"})

    def posts(self) -> list[Any]:
        return [b for m, _, b in self.seen if m == "POST"]

    def gets(self) -> list[str]:
        """The consent reads."""
        return [p for m, p, _ in self.seen if m == "GET" and "/install/consent" in p]

    def app_reads(self) -> list[str]:
        """The package reads, for the name of the app."""
        return [p for m, p, _ in self.seen if m == "GET" and p == f"/studio/packages/{PID}"]


class _World:
    def __init__(self, gw: _Gateway, card: Card, mark: Mark) -> None:
        self.gw, self.card, self.mark = gw, card, mark


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    gw = _Gateway()
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(gw), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: OWEN)
    mark, card = Mark(), Card()
    monkeypatch.setattr(egress, "write_must_show_card", mark)
    monkeypatch.setattr(egress, "chat_is_held", mark.chat_is_held)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: card.open)
    return _World(gw, card, mark)


def _msg(out: dict[str, Any]) -> str:
    return out["errors"][0]["message"]


def _rows(world: _World) -> list[str]:
    [shown] = world.card.shown
    return shown["context"].split("\n")


# ── 1. The paths, the copies and the labels ───────────────────────────────


def test_each_path_is_a_literal_in_the_source() -> None:
    """A reader of the source finds each route of the tool."""
    assert 'f"/studio/packages/{pid}/install"' in inspect.getsource(st.studio_install_package)
    assert 'f"/studio/packages/{pid}/install/consent?scope=' in inspect.getsource(
        st._install_card)


def test_each_copy_of_a_route_value_matches_the_route() -> None:
    assert st._INS_BAD_SCOPE == studio_app.BAD_SCOPE
    assert st._CONSENT_CHANGED == packages.CONSENT_CHANGED
    assert st._VERSION_CHANGED == packages.VERSION_CHANGED


def _ts_table(name: str, words: bool = False) -> dict[str, str]:
    """The ``const <name>: Record<string, string> = {...}`` table of installConsent.ts, or with
    *words* of installWords.ts (STU-UX-1, dark by STU-LAND) and providerLabel.ts."""
    files = (("lib/studio/installWords.ts", "app/integrations/lib/providerLabel.ts") if words
             else ("lib/studio/installConsent.ts",))
    text = "".join((ROOT / "workbench/control_plane/src" / f).read_text(encoding="utf-8")
                   for f in files)
    found = re.search(rf"const {name}: Record<string, string> = \{{(.*?)\n\}};", text, re.S)
    assert found, name
    return dict(re.findall(r'^\s*(\w+): "([^"]*)",', found.group(1), re.M))


#: BRAIN-9a: the keys that the consent holds only when they hold something, so a stored
#: consent hash of an app with no export stays as it is.
OPTIONAL_KEYS = {"exports", "app_reads"}
OTHER = "11111111-2222-4333-8444-555555555555"


def test_each_key_of_the_consent_has_a_label_of_the_install_screen() -> None:
    """Acceptance g. Each key of ``consent()`` has a card label, so a new key
    fails here until it has one. The labels and the empty lines are those of
    the install screen. Mutation: add a key to ``consent()`` -> red."""
    shared = {"actions": [{"id": "a", "uses": f"app:{OTHER}.items.list"}],
              "exports": [{"object": "ticket", "fields": ["subject"]}]}
    for manifest, optional in (({}, set()), (_manifest(3), set()), (shared, OPTIONAL_KEYS)):
        keys = set(consent(manifest, run_as="ann@x.test"))
        assert keys == set(st.CONSENT_LABELS) - OPTIONAL_KEYS | optional
        assert set(st.CONSENT_LABELS) == set(st.INSTALL_LABELS)
    # The panel of before and the card of an org off STUDIO_INSTALL_WORDS_ORGS.
    assert _ts_table("LABELS") == st.CONSENT_LABELS
    assert _ts_table("EMPTY") == st._CONSENT_EMPTY
    # STU-UX-1 (dark by STU-LAND): the install dialog and the install card say the labels in plain
    # words. The approve card keeps CONSENT_LABELS and the raw terms.
    assert _ts_table("LABELS", words=True) == st.INSTALL_LABELS
    assert _ts_table("EMPTY", words=True) == st._INSTALL_EMPTY
    assert _ts_table("PLAIN_LABELS", words=True) == st._PLAIN_LABELS
    assert _ts_table("OP_VERBS", words=True) == st._PLAIN_VERBS
    assert _ts_table("KNOWN", words=True) == st._PROVIDER_NAMES
    # FLOW-3: the same cases as providerLabel.test.ts. ``api:`` is no word for a member.
    assert [st._pconn(p) for p in ("api:zoho_books", "api:salesforce", "acme-crm")] == [
        "Zoho Books", "Salesforce", "Acme crm"]
    # The detail in words (owner decision 2026-12-23): the key words, the rule words of the
    # consent and the fill words are one table each, in both twins.
    assert _ts_table("KEY_WORDS", words=True) == st._WORD_KEYS
    assert _ts_table("RULE_REACH", words=True) == RULE_REACH
    assert _ts_table("FILL_WORDS", words=True) == st._W_FILL


#: The Support desk of the owner, the one case that the screen fence (``installWords.test.ts``)
#: and this fence both read, from one file, so the twins cannot drift. It has an object that is
#: called ``ticket_reply``, a connection scope, an object access role, a runtime package, an
#: override and a timer rule.
CASES: dict[str, Any] = json.loads(
    (ROOT / "tests/fixtures/install_words_cases.json").read_text(encoding="utf-8"))
SUPPORT_DESK: dict[str, Any] = CASES["support_desk"]
SUPPORT_DESK_ROWS: dict[str, list[str]] = CASES["support_desk_rows"]


def test_the_plain_rows_are_those_of_the_screen() -> None:
    """STU-UX-1. ``_plain_rows`` is the twin of ``plainSummaryOf``: the same case gives the same
    sentences in ``installWords.test.ts``. Mutation: change a sentence on one side -> red."""
    rows = st._plain_rows(SUPPORT_DESK)
    assert [label for _k, label, _l in rows] == [
        "What it does", "What it reads", "What it changes", "Who sees it", "What it sends",
        "Where it runs"]
    assert {k: lines for k, _label, lines in rows} == SUPPORT_DESK_ROWS


def test_the_card_says_what_an_app_gives_and_what_it_reads_of_another_app() -> None:
    """BRAIN-9a. The one case of the screen fence too. The name of the other app stands in
    quotes with its owner before it, and an app that the member cannot open is "another app".
    Mutation: drop the owner, or the replacement of a UUID -> red."""
    case = CASES["exports"]
    read = st._named_apps({"version": 1, **case["wire"]})
    assert read["widens"] == case["widens"]
    rows = {k: lines for k, _label, lines in st._plain_rows(read["consent"])}
    assert (rows["reads"], rows["sees"]) == (case["reads"], case["sees"])
    assert {k: lines for k, _label, lines in st._words_sections(read["consent"])} == case["detail"]
    raw = [t for _k, t in st._consent_rows(read["consent"])[0]]
    assert raw == [f"{label}: \u00ab{lead} {text}\u00bb" for label, lead, text in case["raw"]]
    assert OTHER not in str(read["consent"]) + str(read["widens"])
    with_none = st._named_apps({"version": 1, "consent": {"reads": []}, "widens": None})
    assert with_none == {"version": 1, "consent": {"reads": []}, "widens": None}


def test_the_card_says_that_other_apps_can_keep_a_copy() -> None:
    """BRAIN-9c. The one case of the screen fence too. The limit of the row stands on the card:
    the owner of the other app reads the copy, and that app can export it. Mutation: drop the
    copy line of ``_plain_rows``, or the words of ``_wexports`` -> red."""
    case = CASES["export_copy"]
    rows = {k: lines for k, _label, lines in st._plain_rows(case["consent"])}
    assert rows["sees"] == case["sees"] and rows["sends"] == case["sends"]
    assert {k: lines for k, _label, lines in st._words_sections(case["consent"])} == {
        "exports": case["detail"]}
    raw = [t for _k, t in st._consent_rows(case["consent"])[0]]
    assert raw == [f"{label}: \u00ab{lead} {text}\u00bb" for label, lead, text in case["raw"]]


def test_an_approver_judges_an_export_as_a_read() -> None:
    """BRAIN-9a. An approver who cannot open the other app still gets the card: the catalog
    of the approver has no row, and the grammar says that an export is a read."""
    rows, refused, _ = st._approve_action_rows(
        {"actions": [{"id": "stock", "uses": f"app:{OTHER}.items.list"}]}, {})
    assert refused == 0 and any("(class A)" in t for _k, t in rows)
    assert st._approve_action_rows({"actions": [{"id": "x", "uses": "crm.nope"}]}, {})[1] == 1


def test_the_plain_rows_hold_no_snake_case_id_and_no_banned_term() -> None:
    """The plain part of the card (before the line of the raw terms) is in plain words."""
    terms, _ = st._plain_terms(SUPPORT_DESK)
    rows = [t for _k, t in terms]
    plain = rows[:rows.index(st._INS_ALL_TERMS)]
    text = chr(10).join(plain)
    assert not re.search(r"[a-z]+_[a-z]+", text)
    for banned in ("ops:", "Kind", "Action sets", "View sources", "ticket_reply"):
        assert banned not in text
    assert "Rules and layout: «" in text


def _card_text(consent: dict[str, Any]) -> list[str]:
    return [t for _k, t in st._plain_terms(consent)[0]]


def test_the_card_with_the_words_on_shows_each_term_that_the_app_gets() -> None:
    """A consent card never shows less than the app gets: the member approves ``consent_hash``,
    which binds every term. Mutation: drop ``_words_sections`` from ``_plain_terms`` -> red."""
    rows = _card_text(SUPPORT_DESK)
    assert st._INS_ALL_TERMS in rows
    shown = chr(10).join(rows)
    for what, token in CASES["shows_chat"].items():
        assert token in shown, what


def test_each_key_with_a_label_shows_on_the_card_with_the_words_on() -> None:
    """A key with an ``INSTALL_LABELS`` label always has a row in words, and a key that no table
    of words knows gets generic words. Mutation: skip a key in ``_plain_terms`` -> red."""
    assert set(SUPPORT_DESK) >= set(st.INSTALL_LABELS) - OPTIONAL_KEYS
    words = _card_text(SUPPORT_DESK)
    words = words[words.index(st._INS_ALL_TERMS) + 1:]
    for key, label in st.INSTALL_LABELS.items():
        if key in OPTIONAL_KEYS:
            continue
        assert any(r.startswith(f"{label}: ") for r in words), key
        only = _card_text({key: SUPPORT_DESK[key]})
        assert any(r.startswith(f"{label}: ") for r in only[only.index(st._INS_ALL_TERMS):]), key
    unknown = _card_text({**SUPPORT_DESK, "brand_new_part": [{"name": "vault", "level": "high"}]})
    assert any(r.startswith("Brand new part: ") and "vault" in r for r in unknown)


SUPPORT_DESK_DETAIL: dict[str, list[str]] = CASES["support_desk_detail"]


def test_the_detail_in_words_is_that_of_the_screen() -> None:
    """Owner decision 2026-12-23 ("Detail in words"). ``_words_sections`` is the twin of
    ``sectionsOf`` in ``installWords.ts``: the same case gives the same sentences there. Mutation:
    change a sentence on one side -> red."""
    shown = {k: lines for k, _label, lines in st._words_sections(SUPPORT_DESK)}
    assert shown == SUPPORT_DESK_DETAIL
    rows = _card_text(SUPPORT_DESK)
    words = rows[rows.index(st._INS_ALL_TERMS) + 1:]
    expected = [f"{label}: «{line}»" if lines else f"{label}: {st._INSTALL_EMPTY.get(key, 'None')}"
                for key, label, lines in st._words_sections(SUPPORT_DESK) for line in (lines or [""])]
    assert words == expected


def _detail_text(answer: dict[str, Any]) -> str:
    return chr(10).join(f"{label}: {line}" for _k, label, lines in st._words_sections(answer)
                        for line in (lines or ["None"]))


def _dumps(value: Any) -> str:
    """A value as a JSON text again, with each number as its own text (the inverse of ``_wjson``)."""
    if isinstance(value, st._WNum):
        return str(value)
    if isinstance(value, list):
        return "[" + ",".join(_dumps(x) for x in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k)}:{_dumps(x)}" for k, x in value.items()) + "}"
    return json.dumps(value)


def _mutants(value: Any) -> list[Any]:
    """Each answer with one term changed, by the fixed rule of ``installWords.test.ts``: a text
    gains a letter, a number gains a digit, a flag flips, a null becomes false, and a key gains a
    letter. A JSON text of the answer changes inside it."""
    if isinstance(value, st._WNum):
        return [st._WNum(f"{value}1")]
    if isinstance(value, str):
        inner = st._wjson(value)
        return [f"{value}x"] if inner is value else [_dumps(m) for m in _mutants(inner)]
    if isinstance(value, bool):
        return [not value]
    if value is None:
        return [False]
    if isinstance(value, list):
        return [[m if j == i else y for j, y in enumerate(value)]
                for i, x in enumerate(value) for m in _mutants(x)]
    out: list[Any] = []
    items = list(value.items())
    for i, (_k, x) in enumerate(items):
        out.append({(f"{kk}x" if j == i else kk): y for j, (kk, y) in enumerate(items)})
        out.extend({kk: (m if j == i else y) for j, (kk, y) in enumerate(items)} for m in _mutants(x))
    return out


def test_each_change_of_a_term_changes_the_words() -> None:
    """The lossless read: each leaf and each key of the answer, also inside a JSON text, shows in
    the words, so two answers that differ in one term never read the same. Mutation: skip the
    ``min`` of a rule in ``_wval`` -> red."""
    base = _detail_text(SUPPORT_DESK)
    changed = _mutants(SUPPORT_DESK)
    assert len(changed) > 150
    for answer in changed:
        assert _detail_text(answer) != base, json.dumps(answer)


def test_the_detail_holds_no_brace_quote_key_or_count() -> None:
    """STU-UX-2 (task 5593), the lint rule of the install detail: no ``{ } [ ] " _``, no ``a.b`` key
    with a letter on each side, and no count line. A number such as 1.26 shows as it is."""
    text = _detail_text(SUPPORT_DESK)
    assert not re.search(r'[{}\[\]"_]', text)
    assert not re.search(r"\b[A-Za-z]\w*\.[A-Za-z]\w*", text)
    assert not re.search(r"^\w[\w ]*: \d+$", text, re.M)


def test_the_card_with_the_words_off_is_as_before() -> None:
    """Flag off: the rows of ``_consent_rows`` stay byte for byte as before this change, with the
    counts and the raw text. The approve card of another holder shares them."""
    assert [t for _k, t in st._consent_rows(SUPPORT_DESK)[0]] == CASES["support_desk_card_off"]


def test_a_hidden_character_inside_a_json_text_counts() -> None:
    """A JSON text can hold an escaped character that no person sees. The parse makes it real, so
    the card counts it and refuses (``_INS_HIDDEN``)."""
    _rows, dropped = st._plain_terms({"shapes": {"app": {"id": '"a\\u200bb"'}}})
    assert dropped == 1


def _set_words(action_set: dict[str, Any]) -> list[str]:
    manifest = {"studio": 1, "id": "desk", "name": "Desk",
                "objects": [{"name": "ticket", "fields": [{"key": "open", "type": "checkbox"},
                                                          {"key": "kind", "type": "text"}]}],
                "actions": [{"id": "close_it", "uses": "object:ticket.update", "set": action_set}]}
    shapes = {k: lines for k, _l, lines in st._words_sections(consent(manifest))}["shapes"]
    return [line for line in shapes if line.startswith("The action close it ")]


def test_the_keys_that_the_author_wrote_keep_their_own_names() -> None:
    """Review P2 of PR 4818. A key of an action set is a field that the author named. The words of
    the consent keys (``kind`` reads type, ``open`` reads open to everyone) would make a member
    read a change of who sees the app. Mutation: give ``_wkey`` the table for every key -> red."""
    assert _set_words({"open": False, "kind": "done"}) == [
        "The action close it sets kind to done and open to no."]
    assert _set_words({"kind": "done"}) != _set_words({"type": "done"})
    # A key of the consent answer itself keeps its words: the app kind reads as its type.
    app = {k: lines for k, _l, lines in st._words_sections({"shapes": {"app": {"kind": "null"}}})}
    assert app["shapes"] == ["The app has no type."]


def test_a_connection_as_org_is_not_run_with_their_own_access() -> None:
    org = {**SUPPORT_DESK, "connections": {
        "providers": ["xero"], "mcp_servers": [],
        "needs": [{"name": "xero", "as": "org", "scopes": None}], "unknown": []}}
    rows = _card_text(org)
    assert not any("with their own access" in r for r in rows if r.startswith("Where it runs: "))
    assert any(r.startswith("Where it runs: ") and "one shared account" in r for r in rows)


def test_a_named_member_and_a_runtime_read_as_true_sentences() -> None:
    rows = {k: lines for k, _l, lines in st._plain_rows(
        {**SUPPORT_DESK, "run_as": "ann@x.test", "runtime": {"kind": "python", "packages": {}}})}
    assert rows["runs"] == [
        "In each person's browser.",
        "A run uses the access of ann@x.test, not of the person who starts it.",
        "Part of it runs as python code on a server."]


def test_no_part_drops_out_of_the_plain_rows() -> None:
    wide = {k: lines for k, _l, lines in st._plain_rows({
        **SUPPORT_DESK,
        "hooks": {"extends": "crm", "contributes": [], "slots": [], "needs": [], "overrides": []},
        "unclassified": {"brand_new": "{}"},
        "viewers": {"roles": [], "restricted": ["ticket"], "open": [], "access": {}},
        "connections": {"providers": ["xero"], "mcp_servers": [],
                        "needs": [{"name": "xero", "as": "org", "scopes": None}], "unknown": []}})}
    assert "Adds parts to the shell or to other apps." in wide["changes"]
    assert "Has parts that this screen cannot describe: brand new." in wide["does"]
    assert wide["sees"][0] == "Only some roles see: Tickets."
    assert "Connects to: Xero." in wide["sends"]
    assert "Uses one shared account for: Xero." in wide["sends"]
    # A shared account is not "their own access".
    assert wide["runs"] == ["In each person's browser.",
                            "Uses one shared account, not the access of each person, for: Xero."]
    quiet = {k: lines for k, _l, lines in st._plain_rows(
        {"reads": [{"object": "visit", "ops": ["list"]}], "sends": {}, "viewers": {}})}
    assert quiet["changes"] == ["Nothing. It does not change records."]
    assert quiet["sends"] == ["Nothing leaves this app."]


def test_the_lines_of_a_section_are_those_of_the_screen() -> None:
    """``linesOf`` and ``summaryOf`` of installConsent.ts, in Python."""
    c = consent(_manifest(), run_as=None)
    assert st._consent_lines(c["reads"]) == ["visit ops: list"]
    assert st._consent_lines(c["writes"]) == []
    assert st._consent_lines(c["viewers"]) == ["Open: visit"]
    assert st._consent_lines(c["runtime"]) == ["Kind: none"]
    assert st._consent_lines(True) == ["true"]
    assert st._consent_summary(c["shapes"]) == ["App: 3", "Action sets: 1", "Fields: 1"]
    assert st._human_key("sensitive_fields") == "Sensitive fields"


# ── 2. No identity argument ───────────────────────────────────────────────


def test_the_tool_takes_a_package_id_a_scope_and_an_act_only() -> None:
    """R5. Mutation: add a ``member`` or ``consent_hash`` argument -> red."""
    fn = st.studio_install_package
    assert list(inspect.signature(fn).parameters) == ["package_id", "scope", "act"]
    assert inspect.iscoroutinefunction(fn)
    assert fn.__tool_risk__["read_only"] is False
    assert fn.__tool_risk__["idempotent"] is False
    assert fn.__tool_risk__["open_world"] is False
    assert fn in st.STUDIO_APPROVAL_TOOLS


# ── 3. A bad id and a bad scope send nothing ──────────────────────────────


async def test_a_bad_id_sends_nothing(world: _World) -> None:
    out = await st.studio_install_package("not-a-uuid", "org")
    assert out["ok"] is False and _msg(out) == st._INS_NO_ID
    assert world.gw.seen == [] and world.card.shown == []


@pytest.mark.parametrize("scope", ["", "  ", "private", "ann@x.test", "group:", "org\x00",
                                   "everyone", 7, None, "group:\ud800", "\udfffgroup:ops"])
async def test_a_scope_that_is_not_org_or_a_group_sends_nothing(world: _World, scope: Any) -> None:
    """Acceptance e. A personal scope and an address are 422 with the route's text."""
    out = await st.studio_install_package(PID, scope)
    assert out["ok"] is False and out["status"] == 422 and out["code"] == "bad_scope", out
    assert _msg(out) == studio_app.BAD_SCOPE
    assert world.gw.seen == [] and world.card.shown == []


@pytest.mark.parametrize(("sent", "folded"), [(" ORG ", "org"), ("Group:Ops", "group:ops")])
async def test_the_scope_folds_as_the_route_folds_it(world: _World, sent: str,
                                                     folded: str) -> None:
    world.gw.read["scope"] = folded
    out = await st.studio_install_package(PID, sent)
    assert out["ok"] is True, out
    assert world.gw.gets() == [
        f"/studio/packages/{PID}/install/consent?scope={folded.replace(':', '%3A')}"]
    assert world.gw.posts()[0]["scope"] == folded
    assert studio_app.install_scope(sent)[1] == folded


# ── 4. The card rule ──────────────────────────────────────────────────────


@pytest.mark.parametrize("held_chat", [False, True])
async def test_one_card_always_shows_and_the_post_carries_the_read(
        world: _World, held_chat: bool) -> None:
    """Acceptance b. A clear chat shows the card too. The POST carries the
    hash and the version of the read of this call, never of the model."""
    world.mark.held = held_chat
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True and out["created"] is True, out
    assert len(world.card.shown) == 1
    assert world.gw.posts() == [{"scope": "org", "version": 2,
                                 "consent_hash": world.gw.read["consent_hash"]}]
    rows = _rows(world)
    assert rows[0] == st._INS_NOTE
    assert rows[1:3] == ["App: «Site visits»", f"Package: {PID}"]
    assert world.gw.app_reads() == [f"/studio/packages/{PID}"]
    assert world.card.shown[0]["title"] == (
        "Install the app «Site visits» for the whole organization?")
    assert "Scope: the whole organization" in rows
    assert "Version: install version 2" in rows
    assert f"Terms hash: {world.gw.read['consent_hash']}" in rows
    assert "Reads: «visit ops: list»" in rows
    assert "Sensitive fields: No field of this app is marked sensitive." in rows
    assert "Runs as: No member is named. A run uses the member who starts it." in rows
    for key, label in st.CONSENT_LABELS.items():
        assert any(r.startswith(f"{label}: ") for r in rows) is (key not in OPTIONAL_KEYS), label


@pytest.fixture
def words_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """STU-UX-1 (dark by STU-LAND): STUDIO_INSTALL_WORDS_ORGS holds the org of the run."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "studio_install_words_orgs", ORG_ID)
    monkeypatch.setattr(st, "_run_org", lambda: ORG_ID)


async def test_the_card_says_the_terms_in_plain_rows_with_the_flag_on(
        world: _World, words_on: Any) -> None:
    """STU-UX-1. Mutation: read no flag in ``_install_rows`` -> the off case above or this one
    turns red."""
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True, out
    rows = _rows(world)
    assert "What it reads: «Visits.»" in rows
    assert "What it changes: «Nothing. It does not change records.»" in rows
    assert "Where it runs: «In each person's browser, with their own access.»" in rows
    assert "Rules and layout: «The exact rules, fields and layout are part of what you approve.»" in rows
    for label in st._PLAIN_LABELS.values():
        assert any(r.startswith(f"{label}: ") for r in rows), label
    # Every term stays under the plain rows, in words: a card never shows less than the app gets.
    assert st._INS_ALL_TERMS in rows
    assert "Records it reads: «Looks through visit records.»" in rows
    assert "Rules and layout: «Visit records hold the fields site (text).»" in rows
    assert not any(r.startswith(("Reads: ", "Rules and shapes: ")) for r in rows)


async def test_the_post_carries_the_files_hash_of_the_read_and_the_card_shows_it(
        world: _World) -> None:
    """STU-CF-1a. The consent read names the hash of the files of the live
    version. The card shows it, and the POST sends it back, so a self
    approval of the org install binds the files of the read."""
    world.gw.read["files_sha256"] = "c" * 64
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True, out
    assert world.gw.posts() == [{"scope": "org", "version": 2, "files_sha256": "c" * 64,
                                 "consent_hash": world.gw.read["consent_hash"]}]
    assert f"Files hash: {'c' * 64}" in _rows(world)


async def test_a_read_with_no_files_hash_sends_none(world: _World) -> None:
    world.gw.read["files_sha256"] = None
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True, out
    assert "files_sha256" not in world.gw.posts()[0]
    assert not any(r.startswith("Files hash:") for r in _rows(world))


async def test_a_move_shows_the_versions_and_what_the_live_version_adds(world: _World) -> None:
    gw = world.gw
    gw.read.update(scope="group:ops", scope_kind="group", installed_version=1,
                   widens=["Writes `note`: create, delete, update"])
    gw.read["consent"] = consent(_manifest(), run_as="ann@par9b.test")
    gw.post = (200, {"install": {**gw.post[1]["install"], "scope_kind": "group",
                                 "scope_subject": "group:ops"}, "created": False})
    out = await st.studio_install_package(PID, "group:ops")
    assert out["ok"] is True and out["created"] is False and out["note"] == st._INS_MOVED
    rows = _rows(world)
    assert "Scope: the group «ops»" in rows
    assert "Version: move from version 1 to version 2" in rows
    assert "Adds: «Writes `note`: create, delete, update»" in rows
    assert "Runs as: «ann@par9b.test»" in rows
    assert world.card.shown[0]["title"] == "Install the app «Site visits» for the group «ops»?"


@pytest.mark.parametrize("answer", [False, ask_tools.REVISED])
async def test_only_approved_installs(world: _World, answer: Any) -> None:
    world.card.answer = answer
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["decision"] in ("stopped", "revised"), out
    assert world.gw.posts() == []


async def test_no_card_channel_installs_nothing(world: _World) -> None:
    world.card.answer, world.card.open = False, False
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["decision"] == "no_card", out
    assert world.gw.posts() == []


# ── 5. The answers of the route ───────────────────────────────────────────


async def test_a_pending_org_install_installs_nothing_and_shows_no_second_card(
        world: _World) -> None:
    """Acceptance d. 202: the owner must install again after the approval."""
    world.gw.post = (202, {"install": None, "created": False, "review_status": "pending",
                           "version": 2})
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True and out["install"] is None, out
    assert out["review_status"] == "pending" and out["note"] == st._INS_PENDING
    assert "install it again" in out["note"]
    assert len(world.card.shown) == 1 and len(world.gw.gets()) == 1


async def test_a_consent_that_moved_is_refused_with_its_lines_and_no_second_card(
        world: _World) -> None:
    world.gw.post = (409, {"detail": {"code": "consent_changed", "message": packages.CONSENT_MOVED,
                                      "widens": ["Writes `note`: create"],
                                      "installed_version": None}})
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["status"] == 409 and out["code"] == "consent_changed"
    assert out["widens"] == ["Writes `note`: create"] and _msg(out) == st._INS_CHANGED
    assert len(world.card.shown) == 1 and len(world.gw.gets()) == 1


async def test_a_version_published_while_the_card_is_open_is_refused(world: _World) -> None:
    """Acceptance c. The route's 409 ``version_changed``, and no second card."""
    world.gw.post = (409, {"detail": {"code": "version_changed", "message": packages.LIVE_MOVED,
                                      "live_version": 3}})
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["status"] == 409 and out["code"] == "version_changed"
    assert _msg(out) == packages.LIVE_MOVED and out["live_version"] == 3
    assert out["note"] == st._INS_VERSION_MOVED
    assert len(world.card.shown) == 1 and len(world.gw.gets()) == 1


@pytest.mark.parametrize(("status", "detail", "code"), [
    (403, {"code": "forbidden", "message": packages.NO_SHARE_RIGHT}, "forbidden"),
    (403, {"code": "unknown_group", "message": packages.NO_SUCH_GROUP}, "unknown_group"),
    (409, {"code": "not_published", "message": packages.NOT_LIVE}, "not_published"),
    (422, {"code": "bad_scope", "message": studio_app.BAD_SCOPE}, "bad_scope"),
])
async def test_a_refused_read_gives_the_route_text_and_no_card(
        world: _World, status: int, detail: dict[str, str], code: str) -> None:
    """Acceptance e. The route's refusal, no card, and nothing written."""
    world.gw.read_status, world.gw.read = status, {"detail": detail}
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["status"] == status and out["code"] == code, out
    assert _msg(out) == detail["message"]
    assert world.card.shown == [] and world.gw.posts() == []


async def test_a_read_that_finds_no_package_names_each_cause(world: _World) -> None:
    world.gw.read_status, world.gw.read = 404, {"detail": "Not found"}
    out = await st.studio_install_package(PID, "org")
    assert out["status"] == 404 and _msg(out) == st._INS_NOT_FOUND
    assert world.card.shown == [] and world.gw.posts() == []


async def test_a_refused_install_gives_the_route_text(world: _World) -> None:
    world.gw.post = (423, {"detail": {"code": "package_paused", "message": "The app is paused."}})
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and out["status"] == 423 and out["code"] == "package_paused"
    assert _msg(out) == "The app is paused."


async def test_a_network_fault_on_the_post_says_it_may_have_worked(world: _World) -> None:
    world.gw.fail_post = True
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and _msg(out) == st._INS_MAYBE


@pytest.mark.parametrize("bad", [
    {"scope": "group:ops"}, {"consent_hash": "abc"}, {"version": "2"}, {"version": 0},
    {"widens": "Writes"}, {"installed_version": "1"}, {"consent": []},
    {"files_sha256": "abc"}, {"files_sha256": 7}, {"files_sha256": "C" * 64},
])
async def test_an_answer_of_another_shape_shows_no_card(world: _World, bad: dict[str, Any]) -> None:
    world.gw.read.update(bad)
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and _msg(out) == st._INS_SHAPE, out
    assert world.card.shown == [] and world.gw.posts() == []


def test_the_r8_twin_is_in_the_must_run_list() -> None:
    """The lists of the R8 guard live in ``tests/fences.json`` (CIV-33c-2)."""
    assert "tests/unit/test_studio_install_tool_r8.py" in r8_lists.must_run()


# ── 5b. The name of the app comes from the package read of this call ──────


@pytest.mark.parametrize("name", ["Site\u200bvisits", "Site visits\u2066", "\U000e0041pp"])
async def test_a_name_with_hidden_characters_shows_no_card(world: _World, name: str) -> None:
    """Review P2. The name row is the server's name, so a hidden character in
    it refuses the card."""
    world.gw.package[1]["package"]["name"] = name
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and _msg(out) == st._INS_HIDDEN, out
    assert world.card.shown == [] and world.gw.posts() == []


@pytest.mark.parametrize(("status", "body", "message"), [
    (404, {"detail": "Not found"}, st._INS_NOT_FOUND),
    (200, {"package": {"id": str(uuid.uuid4()), "name": "Other", "live_version": 2}},
     st._INS_APP_UNREAD),
    (200, {"package": {"id": PID, "name": "", "live_version": 2}}, st._INS_APP_UNREAD),
    (200, {"package": {"id": PID, "name": 7, "live_version": 2}}, st._INS_APP_UNREAD),
    (200, {"package": {"id": PID, "name": "Site visits", "live_version": 1}},
     st._INS_READS_DIFFER),
])
async def test_a_package_read_that_fails_or_disagrees_shows_no_card(
        world: _World, status: int, body: Any, message: str) -> None:
    """Review P2. The two reads must name the same package and live version."""
    world.gw.package = (status, body)
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and _msg(out) == message, out
    assert world.card.shown == [] and world.gw.posts() == []


# ── 6. Nothing to do, hidden characters, and no room ──────────────────────


async def test_a_scope_that_holds_the_live_version_shows_no_card(world: _World) -> None:
    world.gw.read.update(installed_version=2, widens=[])
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is True and out["changed"] is False, out
    assert out["note"] == st._INS_SAME.format(version=2)
    assert world.card.shown == [] and world.gw.posts() == []


@pytest.mark.parametrize("where", ["object", "widens", "run_as", "scope"])
async def test_terms_with_hidden_characters_are_refused_with_no_card(
        world: _World, where: str) -> None:
    """Acceptance f. Mutation: drop the hidden check of ``_install_card`` -> red."""
    gw = world.gw
    if where == "object":
        gw.read["consent"]["reads"] = [{"object": "vis​it", "ops": ["list"]}]
    elif where == "widens":
        gw.read.update(installed_version=1, widens=["Writes `no⁦te`"])
    elif where == "run_as":
        gw.read["consent"]["run_as"] = "ann‍@par9b.test"
    else:
        gw.read["scope"] = "group:o​ps"
    scope = gw.read["scope"]
    out = await st.studio_install_package(PID, scope)
    assert out["ok"] is False and _msg(out) == st._INS_HIDDEN, out
    assert world.card.shown == [] and world.gw.posts() == []


async def test_terms_that_do_not_fit_are_refused_with_no_card(world: _World) -> None:
    """Acceptance f. No row is cut: all the terms show, or no card shows."""
    big = _manifest(150)
    world.gw.read.update(consent=consent(big, run_as=None), consent_hash=consent_hash(big))
    out = await st.studio_install_package(PID, "org")
    assert out["ok"] is False and _msg(out) == st._INS_WONT_FIT, out
    assert world.card.shown == [] and world.gw.posts() == []
