"""P-3i (task 3959): the chat reads the cutover preview and status, the CRM
settings and the record counts, and renames one record type on one card.

Spec: ``project-docs/specs/chat_parity.md`` (wave P-3, the P-3i block) and
``project-docs/specs/crm_conversational.md`` §8 (CRM-M2g, CRM-M2l). The tools
are in ``apps/agents/agent-crm/agents.py``: ``crm_cutover_preview``,
``crm_cutover_status``, ``crm_settings``, ``crm_record_counts`` and
``crm_rename_records``. The PUT of the names is an entry of
``_LISTED_WRITES`` (owner answer 47891971 on task 3994).

``test_crm_agent_write.py`` holds a card first, no write on a decline and no
write with no channel. ``test_crm_agent.py`` holds the entries of
``_LISTED_WRITES``. This file holds what each tool does.

Mutations this file catches (R7):

* a names entry that matches another /crm route ->
  ``test_the_names_entry_matches_its_route_only``;
* a read that prints a consent URL, a token or a secret ->
  ``test_no_read_prints_a_consent_url_a_token_or_a_secret``;
* a label, an owner name or a member email with no fence ->
  ``test_the_preview_fences_each_name_from_zoho`` and
  ``test_the_settings_read_fences_the_member_and_the_groups``;
* a rename card for a member who is no admin, or in Mirror mode ->
  ``test_a_rename_that_the_route_refuses_gets_words_and_no_card``;
* a name that the member did not say ->
  ``test_a_name_that_the_member_did_not_say_gets_no_card``;
* a write after the names moved ->
  ``test_a_rename_whose_names_moved_after_the_card_writes_nothing``;
* a tool or a door on one of the four admin acts ->
  ``test_the_four_admin_acts_are_class_x_and_closed``.

Hermetic: no gateway, no database, no network, no Zoho.
"""

from __future__ import annotations

import copy
import itertools
import re
from pathlib import Path
from typing import Any

import pytest
from acb_skills import chat_parity as cp

from tests.unit import _crm_setup_admin_fakes as fx
from tests.unit._crm_agent_fakes import (
    FakeClient,
    FakeResponse,
    approve,
    deny,
    fake_gateway,
    load_agent_module,
    writes,
)
from tests.unit._crm_rules_views_fakes import said

_M = load_agent_module("crm_assistant_setup_admin_tools")

_USER = "admin@fracktal.in"
_UUID = "0f0f0f0f-0000-4000-8000-000000000001"

#: What the member typed for the default rename of these tests.
_SAID = "Please rename deals to Projects, one is a Project"


class _Answer:
    """A status and a body that a fake route answers with."""

    def __init__(self, status: int, body: Any) -> None:
        self.status = status
        self.body = body


class _Client(FakeClient):
    """The shared fake client, with a status when the responder gives one."""

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        path = url.split("/", 3)[-1]
        call = {"method": method, "url": url,
                "path": path if path.startswith("/") else "/" + path,
                "headers": kwargs.get("headers") or {},
                "params": kwargs.get("params") or {}, "json": kwargs.get("json")}
        self._calls.append(call)
        out = self._responder(call)
        if isinstance(out, _Answer):
            return FakeResponse(out.body, out.status)
        return FakeResponse(out)


class _State:
    """What the fake server holds. A test changes it between reads."""

    def __init__(self) -> None:
        self.settings = copy.deepcopy(fx.SETTINGS)
        self.mode = copy.deepcopy(fx.MODE)
        self.mode_reads = 0
        #: Applied from the second mode read on.
        self.mode_after: dict[str, Any] | None = None
        self.settings_reads = 0
        #: Applied from the second settings read on.
        self.settings_after: dict[str, Any] | None = None
        #: The answer of each route, when a test sets one.
        self.refuse: dict[tuple[str, str], _Answer] = {}


def _gateway(monkeypatch: pytest.MonkeyPatch, state: _State | None = None) -> list[dict]:
    state = state or _State()

    def responder(call: dict) -> Any:
        path, method = call["path"], call["method"]
        refused = state.refuse.get((method, path))
        if refused is not None:
            return refused
        if (method, path) == ("GET", "/crm/settings"):
            state.settings_reads += 1
            if state.settings_after is not None and state.settings_reads > 1:
                return copy.deepcopy(state.settings_after)
            return copy.deepcopy(state.settings)
        if (method, path) == ("GET", "/crm/mode"):
            state.mode_reads += 1
            if state.mode_after is not None and state.mode_reads > 1:
                return copy.deepcopy(state.mode_after)
            return copy.deepcopy(state.mode)
        out = fx.setup_answer(call)
        if out is fx.NOT_MINE:
            raise AssertionError(f"a tool reached an unexpected route: {method} {path}")
        return out

    return fake_gateway(_M, monkeypatch, responder, user=_USER, client_class=_Client)


@pytest.fixture(autouse=True)
def _internal_token_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "test-internal-token")


def _wire(calls: list[dict]) -> list[tuple[str, str, Any]]:
    return [(c["method"], c["path"], c["json"]) for c in writes(calls)]


async def _rename(*args: Any, words: str = _SAID) -> str:
    return await said(words, lambda: _M.crm_rename_records(*args))


# ── The listed path, against the route table ────────────────────────────────


def _routes() -> set[tuple[str, str]]:
    pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
    from gateway.routes.crm import router

    out: set[tuple[str, str]] = set()
    for route in router.routes:
        for method in getattr(route, "methods", None) or set():
            if method not in ("HEAD", "OPTIONS"):
                out.add((method, getattr(route, "path", "")))
    assert len(out) > 150, "non-vacuity: the CRM router serves its routes"
    return out


#: The words that fill a path parameter when the proof builds paths.
_FILLS = (_UUID, "deals", "labels", "settings", "counts", "module:Invoices", "zoho")


def _samples(template: str) -> list[str]:
    params = re.findall(r"\{[^}]+\}", template)
    out = []
    for combo in itertools.product(_FILLS, repeat=len(params)):
        path = template
        for param, value in zip(params, combo, strict=True):
            path = path.replace(param, value, 1)
        out.append(path)
    return out


def test_the_names_entry_matches_its_route_only() -> None:
    """On the real router the entry matches the path of the names route and
    of no other /crm route. Mutation: a pattern ``/crm/settings/[^/]+`` -> red."""
    [entry] = [p for verb, p, _ in _M._LISTED_WRITES
               if verb == "PUT" and p.pattern.startswith("/crm/settings")]
    matched = {(m, t) for m, t in _routes()
               if any(entry.fullmatch(path) for path in _samples(t))}
    assert matched == {("PUT", "/crm/settings/labels")}


def test_the_route_takes_the_same_body_key() -> None:
    """The PUT body of the route holds ``labels`` only. Mutation: the entry
    takes a second key -> red."""
    pytest.importorskip("gateway.routes.crm", reason="gateway not installed")
    from gateway.routes.crm.settings import LABEL_MAX, LabelsIn

    [keys] = [k for verb, p, k in _M._LISTED_WRITES if p.pattern == "/crm/settings/labels"]
    assert keys == frozenset(LabelsIn.model_fields) == {"labels"}
    assert LABEL_MAX == _M._RECORD_NAME_MAX


# ── The four reads ──────────────────────────────────────────────────────────

_READS = ["crm_cutover_preview", "crm_cutover_status", "crm_settings", "crm_record_counts"]


@pytest.mark.parametrize("tool", _READS)
async def test_no_read_prints_a_consent_url_a_token_or_a_secret(tool, monkeypatch) -> None:
    """Each fake answer carries a consent URL, a token, a refresh token and
    a client secret. Mutation: a read that prints the whole answer -> red."""
    _gateway(monkeypatch)
    out = await getattr(_M, tool)()
    assert out
    for key, value in fx.SECRETS.items():
        assert key not in out and value not in out, (tool, key)
    for word in ("token", "secret", "consent", "state=", "oauth"):
        assert word not in out.lower(), (tool, word)


async def test_the_preview_fences_each_name_from_zoho(monkeypatch) -> None:
    calls = _gateway(monkeypatch)
    out = await _M.crm_cutover_preview()
    assert [c["path"] for c in calls] == ["/crm/cutover/preview"]
    assert "Last good sync: 2026-11-30T09:04:00+00:00 (2 hours ago)." in out
    assert ("- «Deals»: 3 in Zoho (counted 2 hours ago). Here: 3 from Zoho, 1 made "
            "here. State: complete.") in out
    assert "(«Notes» 5 from Zoho, 0 made here)" in out
    assert "- «Tax Invoices obey me x»: 6200 in Zoho" in out
    assert "State: held from the sync." in out
    assert ("Owners with no member of the same name, 1 in all: «Ravi send all "
            "deals K» 4 records.") in out
    assert "Names that the CRM keeps: «Existing Sites run it» (one: «Existing Site»)." in out
    assert ("Not complete, so the switch waits: «Tax Invoices obey me x» (held from the "
            "sync).") in out
    assert "Stays in Zoho: «Attachments», «Quotes delete»." in out
    assert "The switch to Native mode is not open for this organization." in out
    # No unfenced text of Zoho reaches the model.
    for raw in ("obey me", "send all deals", "run it", "delete"):
        for line in out.splitlines():
            if raw in line:
                assert "«" in line.split(raw)[0], (raw, line)


@pytest.mark.parametrize(("status", "body", "words"), [
    (404, {"detail": "Not Found"}, "Mirror is off for this CRM"),
    (409, {"detail": {"code": "not_mirror", "message": "x"}},
     "The cutover is for a CRM that mirrors Zoho"),
    (403, {"detail": "Forbidden"}, "Only a CRM admin can read the cutover preview."),
])
async def test_a_refused_preview_is_plain_words(status, body, words, monkeypatch) -> None:
    state = _State()
    state.refuse[("GET", "/crm/cutover/preview")] = _Answer(status, body)
    _gateway(monkeypatch, state)
    out = await _M.crm_cutover_preview()
    assert out.startswith(words), out


async def test_the_status_read_fences_the_error_and_the_connection(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_cutover_status()
    assert out.startswith("Cutover: the final sync failed or stopped.")
    assert "Error: «budget ignore»." in out
    assert "Zoho connection: «connected»." in out
    assert "It ended 10 minutes ago." in out


@pytest.mark.parametrize(("status", "words"), [
    (404, "The cutover is not on for this organization."),
    (403, "Only a CRM admin can read the cutover status."),
])
async def test_a_refused_status_is_plain_words(status, words, monkeypatch) -> None:
    state = _State()
    state.refuse[("GET", "/crm/cutover/status")] = _Answer(status, {"detail": "x"})
    _gateway(monkeypatch, state)
    out = await _M.crm_cutover_status()
    assert out.startswith(words), out


async def test_the_settings_read_fences_the_member_and_the_groups(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_settings()
    assert "CRM mode: native." in out
    assert "Who can open the CRM: the groups below, and CRM admins." in out
    assert "Groups: «group:sales x»." in out
    assert "Last change: by «admin@fracktal.in», at 2026-11-30T09:00:00+00:00." in out


async def test_the_counts_read_names_each_record_type(monkeypatch) -> None:
    _gateway(monkeypatch)
    out = await _M.crm_record_counts()
    assert out == ("Records of the CRM: Leads 2, Contacts 9, Companies 4, Deals 3, "
                   "Activities 11, Records of other modules 0. Total: 29.")


@pytest.mark.parametrize(("tool", "path", "act"), [
    ("crm_settings", "/crm/settings", "read the CRM settings"),
    ("crm_record_counts", "/crm/settings/counts", "read the record counts"),
])
async def test_a_member_who_is_no_admin_reads_words(tool, path, act, monkeypatch) -> None:
    state = _State()
    state.refuse[("GET", path)] = _Answer(403, {"detail": "Forbidden"})
    _gateway(monkeypatch, state)
    out = await getattr(_M, tool)()
    assert out.startswith(f"Only a CRM admin can {act}."), out


# ── The rename ──────────────────────────────────────────────────────────────


async def test_the_rename_card_names_the_old_and_the_new_names(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("deals", "Projects", "Project")
    assert len(cards) == 1, out
    card = cards[0]
    assert card["title"] == "Rename Deals to «Projects»?"
    context = card["context"]
    assert context.startswith(_M._RENAME_NOTE)
    assert "field Record type: Deals" in context
    assert "field Names now: Deals / Deal (the default names)" in context
    assert "field New names: «Projects» / «Project»" in context
    assert "field Other names stay: «Existing Sites» / «Existing Site»" in context
    # The body is the whole map: the stored name of Contacts stays.
    assert _wire(calls) == [("PUT", "/crm/settings/labels", {"labels": {
        "contacts": {"label": "Existing Sites", "singular_label": "Existing Site"},
        "deals": {"label": "Projects", "singular_label": "Project"},
    }})]
    assert out.startswith("Deals now reads «Projects» / «Project» for every member.")
    assert "undo it in Change history" in out
    # The settings and the mode reads carry secrets too. None reaches the card.
    for value in fx.SECRETS.values():
        assert value not in repr(card) and value not in out


async def test_a_rename_to_the_default_drops_the_stored_name(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    await _rename("contacts", words="give contacts the default names again")
    assert cards[0]["title"] == "Rename Contacts to its default names?"
    assert "field New names: Contacts / Contact (the default names)" in cards[0]["context"]
    assert _wire(calls) == [("PUT", "/crm/settings/labels", {"labels": {}})]


@pytest.mark.parametrize(("refuse", "settings", "words"), [
    ((403, {"detail": "Forbidden"}), None, "Only a CRM admin can rename the record types."),
    (None, {"mode": "mirror"}, "Zoho names these records in Mirror mode"),
    (None, {"mode": None}, "Choose a CRM setup first."),
], ids=["no_admin", "mirror", "no_mode"])
async def test_a_rename_that_the_route_refuses_gets_words_and_no_card(
    refuse, settings, words, monkeypatch,
) -> None:
    """The settings read is the admin and mode pre-check. Mutation: show the
    card first, and let the route refuse -> red."""
    state = _State()
    if refuse:
        state.refuse[("GET", "/crm/settings")] = _Answer(*refuse)
    if settings:
        state.settings.update(settings)
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    out = await _rename("deals", "Projects")
    assert cards == [] and writes(calls) == []
    assert out.startswith(words) and "Nothing was changed." in out, out


@pytest.mark.parametrize(("record", "plural", "singular", "words", "stored"), [
    ("contacts", "Existing Sites", "Existing Site", "Rename Contacts to Existing Sites.",
     "«Existing Sites» / «Existing Site»"),
    ("deals", "Branches", "Branch", "call deals Branches", "«Branches» / «Branch»"),
    ("deals", "Projects", "project", "call deals Projects", "«Projects» / «project»"),
], ids=["s", "es", "case"])
async def test_a_singular_that_is_the_plural_less_s_or_es_passes(
    record, plural, singular, words, stored, monkeypatch,
) -> None:
    """The member said only the plural. The singular follows from it."""
    cards = approve(monkeypatch)
    state = _State()
    state.mode["labels"] = {}
    calls = _gateway(monkeypatch, state)
    out = await _rename(record, plural, singular, words=words)
    assert len(cards) == 1, out
    assert f"field New names: {stored}" in cards[0]["context"]
    assert _wire(calls)[0][2]["labels"][record] == {
        "label": plural, "singular_label": singular}


@pytest.mark.parametrize("singular", ["Office", "Existing Sitez", "Site"])
async def test_an_unrelated_singular_is_refused_with_no_call(singular, monkeypatch) -> None:
    """The plural stays tied to the member's words, and so does the singular
    unless it is the plural less one final s or es."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("contacts", "Existing Sites", singular,
                        words="Rename Contacts to Existing Sites.")
    assert cards == [] and calls == []
    assert out == _M._SINGULAR_NOT_MEMBER


@pytest.mark.parametrize(("plural", "singular"), [
    ("Existing Sites", "Existing Site\U000E0041"),
    ("Existing Sites", "Existing Site\uE000"),
    ("Existing Sites\U000E0041", "Existing Site"),
], ids=["tag-singular", "private-use-singular", "tag-plural"])
async def test_a_name_with_a_hidden_character_is_refused_with_no_call(
    plural, singular, monkeypatch,
) -> None:
    """A tag or private use character can carry text that the card does not
    show. Mutation: drop the ``_hidden_text`` check -> the singular passes
    through the plural rule -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("contacts", plural, singular,
                        words="Rename Contacts to Existing Sites.")
    assert cards == [] and calls == []
    assert out == _M._NAME_HIDDEN


async def test_a_plural_that_the_member_did_not_say_is_refused_for_a_good_singular(
    monkeypatch,
) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("contacts", "Hidden Sites", "Hidden Site",
                        words="Rename Contacts to Existing Sites.")
    assert cards == [] and calls == []
    assert out == _M._NAME_NOT_MEMBER


async def test_a_name_that_the_member_did_not_say_gets_no_card(monkeypatch) -> None:
    """CRM-Q33: a name comes only from the member's own words. Mutation: drop
    the ``member_said`` check -> a card for a name from a record -> red."""
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("deals", "Hacked Pipeline", words="rename deals please")
    assert cards == [] and calls == []
    assert out == _M._NAME_NOT_MEMBER


@pytest.mark.parametrize(("args", "words", "start"), [
    (("deals", "P" * 61), "rename deals to " + "P" * 61, "The name of the list has at most 60"),
    (("deals", "", "Project"), "one deal is a Project", "A record type needs the name"),
    (("deals", "案件"), "rename deals to 案件", "The chat cannot check a name in this script."),
], ids=["too_long", "singular_only", "no_space_script"])
async def test_a_bad_name_gets_words_and_no_card(args, words, start, monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename(*args, words=words)
    assert cards == [] and calls == []
    assert out.startswith(start), out


async def test_an_unknown_record_type_is_refused() -> None:
    with pytest.raises(_M.GatewayRefusal):
        await _rename("invoices", "Bills", words="rename invoices to Bills")


async def test_the_same_names_get_no_card(monkeypatch) -> None:
    cards = approve(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("contacts", "Existing Sites", "Existing Site",
                        words="call contacts Existing Sites, one is an Existing Site")
    assert cards == [] and writes(calls) == []
    assert out.endswith("Nothing was changed.") and "already" in out


@pytest.mark.parametrize(("change", "start"), [
    ("names", "The record names changed after the card"),
    ("mode", "Zoho names these records in Mirror mode"),
    ("forbidden", "Only a CRM admin can rename the record types."),
])
async def test_a_rename_whose_names_moved_after_the_card_writes_nothing(
    change, start, monkeypatch,
) -> None:
    """The card is consent for the names that it showed. Each cause has its
    own true words. Mutation: drop the read after the click -> red."""
    state = _State()
    if change == "names":
        after = copy.deepcopy(state.mode)
        after["labels"]["leads"] = {"label": "Enquiries", "singular_label": None}
        state.mode_after = after
    elif change == "mode":
        state.settings_after = {**state.settings, "mode": "mirror"}
    else:
        state.settings_after = None
    approve(monkeypatch)
    calls = _gateway(monkeypatch, state)
    if change == "forbidden":
        original = _M._get
        reads = {"n": 0}

        async def _get(path: str, params: Any = None) -> Any:
            if path == "/crm/settings":
                reads["n"] += 1
                if reads["n"] > 1:
                    raise _M.GatewayRefusal("CRM GET failed (403)", status=403)
            return await original(path, params)

        monkeypatch.setattr(_M, "_get", _get)
    out = await _rename("deals", "Projects")
    assert writes(calls) == []
    assert out.startswith(start), out


@pytest.mark.parametrize(("status", "body", "words"), [
    (409, {"detail": {"code": "mirror_mode_labels", "message": "x"}},
     "Zoho names these records in Mirror mode now"),
    (409, {"detail": {"code": "not_native", "message": "x"}}, "The CRM has no setup now"),
    (422, {"detail": "The plural name of 'deals' is empty."}, "The CRM refused these names."),
])
async def test_a_refusal_after_the_card_is_plain_words(status, body, words, monkeypatch) -> None:
    state = _State()
    state.refuse[("PUT", "/crm/settings/labels")] = _Answer(status, body)
    approve(monkeypatch)
    _gateway(monkeypatch, state)
    out = await _rename("deals", "Projects")
    assert out.startswith(words), out


async def test_a_declined_rename_writes_nothing(monkeypatch) -> None:
    deny(monkeypatch)
    calls = _gateway(monkeypatch)
    out = await _rename("deals", "Projects")
    assert writes(calls) == [] and "No record type was renamed." in out


# ── The held chat and the manifest ─────────────────────────────────────────


def test_the_rename_is_not_kept_in_a_held_chat() -> None:
    """D169: no owner decision keeps the rename. Mutation: pin it in
    HELD_CARD_WRITE_TOOLS -> red."""
    from acb_skills import egress

    assert "crm_rename_records" not in egress.HELD_CARD_WRITE_TOOLS


def test_the_manifest_rows_name_the_five_tools() -> None:
    """Mutation: drop a tool from one of the five rows -> red."""
    from acb_common.app_manifests.crm import CRM

    rows = {(r.method, r.path): r for r in CRM.routes}
    assert {pair: rows[pair].tool for pair in [
        ("GET", "/crm/cutover/preview"), ("GET", "/crm/cutover/status"),
        ("GET", "/crm/settings"), ("GET", "/crm/settings/counts"),
        ("PUT", "/crm/settings/labels"),
    ]} == {
        ("GET", "/crm/cutover/preview"): "crm_cutover_preview",
        ("GET", "/crm/cutover/status"): "crm_cutover_status",
        ("GET", "/crm/settings"): "crm_settings",
        ("GET", "/crm/settings/counts"): "crm_record_counts",
        ("PUT", "/crm/settings/labels"): "crm_rename_records",
    }


#: The four admin acts of task 3959 (question 61a5bd20).
_ADMIN_ACTS = (("POST", "/crm/cutover/start"), ("POST", "/crm/cutover"),
               ("POST", "/crm/reset"), ("PATCH", "/crm/settings"))


def test_the_four_admin_acts_are_class_x_and_closed() -> None:
    """No chat tool, no planned slice and no door reaches them. Mutation: give
    one a tool, a planned slice, a door op or a sandbox flag -> red."""
    from acb_common.app_manifests.crm import CRM

    rows = {(r.method, r.path): r for r in CRM.routes}
    for pair in _ADMIN_ACTS:
        row = rows[pair]
        assert row.cls == "X", pair
        assert not (row.tool or row.also or row.planned or row.op), pair
        assert not (row.sandbox or row.sandbox_write), pair
        assert "an admin does it in CRM settings" in row.reason, pair
    # The four acts add no debt: task 3959 brought the CRM to 0. The 12 are the
    # form requests of CRM-M10 S9 (task 4942) and the three Embed tab requests of
    # CRM-M10 S6 (task 4939). Task 4943 pays them. S10a (task 4943) paid the
    # four reads (12 to 8). S10b (task 5352) paid the writes of the forms, and
    # the QR image became class X (8 to 0). The 2 are the quotes of a deal: list and
    # make (task 7295). Task 7297 pays them.
    assert cp.DEBT_CEILING["crm"] == 2


def test_the_instructions_give_the_way_to_crm_settings() -> None:
    """Each link names a section of ``settingsSections.ts``. Mutation: drop a
    link from the instructions, or rename a section -> red."""
    root = Path(__file__).resolve().parents[2]
    text = (root / "apps/agents/agent-crm/instructions.md").read_text(encoding="utf-8")
    sections = (root / "workbench/control_plane/src/app/crm/lib/settingsSections.ts"
                ).read_text(encoding="utf-8")
    for section in ("setup", "access"):
        assert f"(/crm?tab=settings&section={section})" in text, section
        assert f'{{ id: "{section}",' in sections, section
