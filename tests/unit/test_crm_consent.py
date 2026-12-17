"""CRM-FORMS S4 (task 1439): the consent record of a web form, hermetic.

Spec: ``project-docs/specs/crm_conversational.md`` "S4 build notes" (B1 to
B8) and CRM-M11 "Consent wording v1" (D175.4). Code:
``gateway/routes/crm/form_consent.py``, ``public_form.py``,
``form_page.py`` and ``forms.py``. Migration 622.

What it pins:

* The wording of each version, word for word, by its hash. A change of a
  word in place fails here. v1 carries the note "Not read by a lawyer".
* ``render`` fills ``{org}`` and ``{contact}`` with a plain replace, and the
  version of a page changes with each text.
* The page shows the notice and an unticked box with a reserved name. It
  never shows the note. A closed and a paused page show no notice. A live
  form with no ``privacy_contact`` shows the paused page, and its submit is
  the flat 404.
* The check order of a post: the honeypot, then ``ft``, then the version,
  then the values. A missing or stale version is 422 ``reload``.
* The marketing rule: the JSON ``true``, a box that showed, a valid email.
* Append only: ``public_form.py`` is the one file that inserts in
  ``crm_consents``. ``form_erase.py`` (CRM-M10-UX-7b, owner answer D1 of task
  5017) is the one file that deletes a row, with the submission of the row.
  No file updates a row. The migration has no trigger, no address hash and no
  member column.
* The start over keeps the table, and the member purge never names it.

The R8 half, on a real database, is ``tests/unit/test_crm_consent_r8.py``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.crm import core, form_consent, form_page, forms, public_form

from tests.unit.test_crm_public_form import ORG_NAME, _form, _good, _post, world  # noqa: F401

_ROOT = Path(__file__).resolve().parents[2]
_CODE_DIRS = ("apps", "packages", "scripts")

#: The SHA-256 of each version of the wording. A new version adds a line.
#: Never change a line: a change of a word is a new version (B3).
PINNED: dict[str, str] = {
    "v1": "b92361fcefd5297cb79004b8eca99550e1505bf510b9e84e3ed67d0a36931bb4",
}

V1_NOTICE = ("{org} uses your name, email and phone to answer this request. We keep them in "
             "our customer records. To see, correct or delete them, write to {contact}. You "
             "can also complain to the Data Protection Board of India.")
V1_BOX = ("Send me news and offers from {org} by email. I can stop them at any time with the "
          "link in each email.")


def _migration() -> str:
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql"))
            if "CREATE TABLE IF NOT EXISTS crm_consents (" in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0].read_text(encoding="utf-8")


def _config(page: str) -> dict[str, Any]:
    return json.loads(re.search(r"var C=(\{.*?\});\(function", page).group(1))


# ── The wording ─────────────────────────────────────────────────────────────


def test_each_version_has_its_pinned_hash() -> None:
    assert set(form_consent.WORDINGS) == set(PINNED)
    for version, digest in PINNED.items():
        assert form_consent.wording_hash(version) == digest, version


def test_v1_is_the_wording_of_the_spec_word_for_word() -> None:
    v1 = form_consent.WORDINGS["v1"]
    assert (v1.notice, v1.box, v1.note) == (V1_NOTICE, V1_BOX, "Not read by a lawyer")
    spec = (_ROOT / "project-docs" / "specs" / "crm_conversational.md").read_text(encoding="utf-8")
    assert V1_NOTICE in spec and V1_BOX in spec
    assert form_consent.CURRENT == "v1"


def test_render_fills_org_and_contact_as_text() -> None:
    out = form_consent.render("Shop {contact} Ltd", "privacy@shop.test")
    assert out.notice.startswith("Shop {contact} Ltd uses your name")
    assert "write to privacy@shop.test." in out.notice
    assert out.box.startswith("Send me news and offers from Shop {contact} Ltd by email.")
    assert re.fullmatch(r"v1:[0-9a-f]{16}", out.notice_version)


def test_the_version_of_a_page_follows_each_text() -> None:
    base = form_consent.render("Shop Ltd", "a@shop.test").notice_version
    assert form_consent.render("Shop Ltd", "a@shop.test").notice_version == base
    assert form_consent.render("Shop Ltd.", "a@shop.test").notice_version != base
    assert form_consent.render("Shop Ltd", "b@shop.test").notice_version != base


@pytest.mark.parametrize(("value", "ok"), [
    ("privacy@shop.test", True), (" privacy@shop.test ", True), ("", False), (None, False),
    ("privacy", False), ("a@b", False), ("a b@shop.test", False), ("x" * 250 + "@a.test", False),
])
def test_the_email_check_of_a_contact(value: str | None, ok: bool) -> None:
    assert form_consent.is_email(value) is ok


def test_the_box_shows_only_with_the_switch_and_an_email_field() -> None:
    with_email = [{"key": "e", "type": "email"}]
    no_email = [{"key": "n", "type": "text"}, {"key": "p", "type": "phone"}]
    assert form_consent.box_shows(with_email, True) is True
    assert form_consent.box_shows(with_email, False) is False
    assert form_consent.box_shows(no_email, True) is False


def test_wording_out_gives_the_note_to_members_only() -> None:
    out = form_consent.wording_out("Shop Ltd", "privacy@shop.test")
    assert out["version"] == "v1" and out["note"] == "Not read by a lawyer"
    assert out["notice"].startswith("Shop Ltd uses") and out["box"].startswith("Send me news")
    assert form_consent.wording_out("Shop Ltd", None)["notice"] is None


def test_the_form_object_carries_the_wording() -> None:
    row = SimpleNamespace(
        id="f", name="n", target="lead", lead_pipeline_id=None, deal_pipeline_id=None,
        deal_stage_id=None, fields=[], owner_rule={"kind": "member", "email": "a@b.test"},
        allowed_origins=[], thank_you={"kind": "message", "text": "t"}, show_marketing_box=True,
        source_tags=[], daily_cap=500, privacy_contact="privacy@shop.test", campaign_id=None,
        closes_at=None, status="draft", version=1, token=None, submissions_total=0,
        created_by="a@b.test", created_at=None, updated_at=None)
    assert "consent_wording" not in forms.form_out(row)
    out = forms.form_out(row, "Shop Ltd")
    assert out["consent_wording"]["note"] == "Not read by a lawyer"
    # The keys of a PATCH merge stay the FormIn keys.
    assert "consent_wording" not in forms._form_in_of(row)


# ── The page ────────────────────────────────────────────────────────────────


def test_a_live_page_shows_the_notice_and_an_unticked_box(world) -> None:  # noqa: F811
    token = world.add(_form())
    page = world.client.get(f"/f/{token}").text
    want = form_consent.render(ORG_NAME, "hello@shop.test")
    assert f'<p class="notice" id="notice">{form_page.esc(want.notice)}</p>' in page
    box = re.search(r'<input type="checkbox" id="mk"[^>]*>', page).group(0)
    assert f'name="{form_consent.BOX_NAME}"' in box and "checked" not in box
    assert form_page.esc(want.box) in page
    assert "Not read by a lawyer" not in page
    assert _config(page)["nv"] == want.notice_version


@pytest.mark.parametrize("over", [{"show_marketing_box": False},
                                  {"fields": _form().fields[:1]}])
def test_no_box_without_the_switch_or_an_email_field(world, over) -> None:  # noqa: F811
    token = world.add(_form(**over))
    page = world.client.get(f"/f/{token}").text
    assert 'id="mk"' not in page and 'id="notice"' in page


def test_the_notice_escapes_the_org_name(world, monkeypatch) -> None:  # noqa: F811
    async def bad_name(db: Any, org: str) -> str:
        return '<img src=x onerror=alert(1)>'

    monkeypatch.setattr(form_consent, "org_name", bad_name)
    token = world.add(_form())
    page = world.client.get(f"/f/{token}").text
    assert "<img" not in page and "&lt;img src=x onerror=alert(1)&gt; uses your name" in page


@pytest.mark.parametrize("status", ["closed", "paused"])
def test_a_closed_or_paused_page_has_no_notice(world, status) -> None:  # noqa: F811
    token = world.add(_form(status=status))
    page = world.client.get(f"/f/{token}").text
    assert 'id="notice"' not in page and 'id="mk"' not in page


@pytest.mark.parametrize("contact", [None, "", "   "])
def test_a_live_form_with_no_contact_is_paused_and_its_submit_is_404(world, contact) -> None:  # noqa: F811
    token = world.add(_form(privacy_contact=contact))
    page = world.client.get(f"/f/{token}")
    assert page.status_code == 200 and form_page.PAUSED_TEXT in page.text
    assert "<form" not in page.text
    post = _post(world, token, _good(world, token))
    assert (post.status_code, post.content) == (404, b'{"error":"not_found"}')
    assert world.stored == []


def test_the_preview_shows_the_notice_and_the_box_with_no_script() -> None:
    page = form_page.render_form("Contact us", _form().fields, "n0nce", None,
                                 notice="The notice", box="The box").decode()
    assert "<script" not in page
    assert '<p class="notice" id="notice">The notice</p>' in page and "The box" in page


# ── The post ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("consent", [None, {}, {"notice_version": None},
                                     {"notice_version": "v1:0000000000000000"},
                                     {"notice_version": "v1:é"}, "v1"])
def test_a_missing_or_stale_version_is_422_reload(world, consent) -> None:  # noqa: F811
    token = world.add(_form())
    res = _post(world, token, _good(world, token, consent=consent))
    assert (res.status_code, res.json()) == (422, {"error": "reload"})
    assert world.stored == []


def test_the_check_order_honeypot_ft_version_values(world) -> None:  # noqa: F811
    token = world.add(_form())
    stale = {"notice_version": "v1:0000000000000000"}
    # The honeypot comes first: the thank-you, and nothing stored.
    hit = _post(world, token, _good(world, token, hp="spam", consent=stale))
    assert hit.status_code == 200 and world.stored == []
    # The fill time comes before the version: the honest fast-fill text.
    fast = _post(world, token, _good(world, token, ft=None, consent=stale))
    assert fast.status_code == 429 and fast.json()["error"] == "too_fast"
    # The version comes before the values: a stale page reloads first.
    bad = _post(world, token, _good(world, token, consent=stale, fields={"first_name": ""}))
    assert (bad.status_code, bad.json()) == (422, {"error": "reload"})


def test_a_good_post_gives_the_server_texts_to_the_store(world) -> None:  # noqa: F811
    token = world.add(_form())
    res = _post(world, token, _good(world, token))
    assert res.status_code == 200
    assert world.stored[0]["wording"] == form_consent.render(ORG_NAME, "hello@shop.test")


@pytest.mark.parametrize(("consent", "box", "email", "want"), [
    ({"marketing": True}, True, "a@b.test", True),
    ({"marketing": False}, True, "a@b.test", False),
    ({"marketing": "true"}, True, "a@b.test", False),
    ({"marketing": 1}, True, "a@b.test", False),
    ({"marketing": True}, False, "a@b.test", False),
    ({"marketing": True}, True, None, False),
    (None, True, "a@b.test", False),
    ([True], True, "a@b.test", False),
])
def test_marketing_counts_only_for_true_a_shown_box_and_an_email(consent, box, email, want) -> None:
    fields = [{"key": "email", "type": "email"}]
    form = SimpleNamespace(show_marketing_box=box)
    assert public_form.wants_marketing(consent, fields, form, email) is want


def test_the_email_and_phone_of_a_row_are_the_first_answers() -> None:
    fields = [{"key": "n", "type": "text"}, {"key": "e1", "type": "email"},
              {"key": "e2", "type": "email"}, {"key": "p", "type": "phone"}]
    answers = {"n": "Asha", "e2": "b@shop.test", "p": "+919845012345"}
    assert form_consent.first_answer(fields, answers, "email") == "b@shop.test"
    assert form_consent.first_answer(fields, answers, "phone") == "+919845012345"
    assert form_consent.first_answer(fields, {}, "email") is None


# ── Append only, and keep (B2, B8) ──────────────────────────────────────────

_WRITE_RE = re.compile(r"\b(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+(TABLE\s+)?crm_consents\b",
                       re.IGNORECASE)


def test_only_public_form_inserts_and_only_form_erase_deletes_crm_consents() -> None:
    hits: dict[str, set[str]] = {}
    for top in _CODE_DIRS:
        for path in (_ROOT / top).rglob("*.py"):
            if "node_modules" in path.parts or ".venv" in path.parts:
                continue
            for match in _WRITE_RE.finditer(path.read_text(encoding="utf-8", errors="replace")):
                verb = re.sub(r"\s+", " ", match.group(1).upper())
                hits.setdefault(str(path.relative_to(_ROOT)).replace("\\", "/"), set()).add(verb)
    assert hits == {
        "apps/services/gateway/gateway/routes/crm/public_form.py": {"INSERT INTO"},
        # UX-7b (task 5017, D1): the delete of one submission takes its rows.
        "apps/services/gateway/gateway/routes/crm/form_erase.py": {"DELETE FROM"},
    }, hits


def test_the_migration_shape() -> None:
    sql = _migration()
    assert sql.index("SET lock_timeout") < sql.index("CREATE TABLE IF NOT EXISTS crm_consents (")
    assert "CREATE UNIQUE INDEX IF NOT EXISTS crm_form_submissions_org_id_key" in sql
    assert "REFERENCES crm_form_submissions (organization_id, id) ON DELETE NO ACTION" in sql
    assert "REFERENCES crm_forms (organization_id, id) ON DELETE NO ACTION" in sql
    assert "ALTER TABLE crm_consents FORCE  ROW LEVEL SECURITY" in sql
    for clause in ("USING      (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)",
                   "WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"):
        assert clause in sql
    assert "CHECK (purpose IN ('enquiry_notice', 'marketing_email'))" in sql
    body = re.sub(r"--[^\n]*", "", sql)
    assert "TRIGGER" not in body.upper()
    table = body[body.index("CREATE TABLE IF NOT EXISTS crm_consents ("):]
    table = table[:table.index(");")]
    assert "address_hash" not in table
    for word in ("member", "owner", "created_by", "user_", "actor"):
        assert word not in table, word


def test_the_start_over_keeps_the_consents_and_the_member_purge_never_names_them() -> None:
    from gateway.routes.admin.members import _PURGE_DELETES, _PURGE_KEEPS

    assert "crm_consents" in core.RESET_KEEPS
    assert "crm_consents" not in core.RESET_TABLES
    assert "crm_consents" not in {r.table for r in (*_PURGE_DELETES, *_PURGE_KEEPS)}


def test_the_page_script_sends_the_box_and_the_version() -> None:
    assert "consent:{marketing:mk?mk.checked===true:false,notice_version:C.nv}" in form_page._SCRIPT
    assert form_consent.BOX_NAME != form_page.HONEYPOT_NAME and "-" in form_consent.BOX_NAME
