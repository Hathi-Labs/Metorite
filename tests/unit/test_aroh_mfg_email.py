"""AROH-DEMO S2 (task 6281): the OWNER's mailbox of the Kaveri demo.

Code: ``scripts/demo_seed/aroh_mfg/email.py``.

Two halves:

* **Hermetic.** The pure builder: the counts and the mix, the same rows for
  the same clock, the ids do not depend on the clock, every time is in the
  window and never after "now", every address is fictional and joins the
  world, every thread has a label and a priority, the statuses agree with the
  last mail, and the hero threads of the storylines and the S6 prompts exist.
* **R8.** ``seed`` -> ``verify`` -> ``seed`` -> ``verify`` -> ``reset`` on a
  real, phase-4-promoted database (``promoted`` of
  ``test_h3_rls_promotion_rehearsal.py``), as the app role under FORCE RLS.
  The CHECK constraints take the rows, another org sees none of them, and
  the mail of the orgs ``default`` and ``northwind-demo`` stays as it was. It
  skips with no ``TENANT_LADDER_DATABASE_URL``.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_aroh_mfg_email.py -v -rs
"""

from __future__ import annotations

import base64
import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta

import pytest

world = pytest.importorskip(
    "scripts.demo_seed.aroh_mfg.world",
    reason="scripts/demo_seed/aroh_mfg/world.py is absent (slice S0 has not landed)")

from scripts.demo_seed.aroh_mfg import email  # noqa: E402
from scripts.demo_seed.aroh_mfg.ctx import IST, Ctx, monday_of  # noqa: E402

TODAY = date(2026, 12, 14)
NOW = email.clock(TODAY, datetime(2026, 12, 14, 15, 20, tzinfo=IST))
BOX = email.build_mailbox(NOW)
OWNER_BOX = email.mailbox_address()
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)


def _world_emails() -> set[str]:
    return {e.lower() for e in world.all_emails()}


# ==========================================================================
# Hermetic: the builder
# ==========================================================================

def test_the_builder_is_deterministic() -> None:
    again = email.build_mailbox(NOW)
    assert again.threads == BOX.threads
    assert again.rule_runs == BOX.rule_runs
    assert again.senders == BOX.senders


def test_the_ids_do_not_depend_on_the_clock() -> None:
    """Reset deletes by the ids of today's build, so a later day must find
    the rows of an earlier seed."""
    later = email.build_mailbox(NOW + timedelta(days=9))
    assert email._all_ids(later) == email._all_ids(BOX)


def test_counts_and_mix() -> None:
    threads, msgs = BOX.threads, BOX.messages
    assert 380 <= len(threads) <= 450
    assert 800 <= len(msgs) <= 1200
    kinds = Counter(t.kind for t in threads)
    outside = (kinds["customer"] + kinds["supplier"]) / len(threads)
    internal = kinds["internal"] / len(threads)
    assert 0.38 <= outside <= 0.52, kinds
    assert 0.20 <= internal <= 0.32, kinds
    assert len(BOX.insights) >= 40
    assert len(BOX.rule_runs) >= 300
    assert 4 <= len(BOX.drafts) <= 10
    status = Counter(t.status for t in threads)
    assert status["NEEDS_REPLY"] >= 15 and status["AWAITING"] >= 15
    assert status["FYI"] > 0 and status["DONE"] > 0


def test_the_last_week_is_denser_than_the_oldest_week() -> None:
    def in_week(lo: int) -> int:
        return sum(1 for t in BOX.threads
                   if lo <= (NOW - t.messages[0].at).days < lo + 7)
    assert in_week(0) > 3 * max(1, in_week(80))


def test_read_starred_and_flagged_variety() -> None:
    msgs = BOX.messages
    assert any(not m.is_read for m in msgs) and any(m.is_read for m in msgs)
    assert sum(m.is_starred for m in msgs) >= 5
    assert sum(m.is_flagged for m in msgs) >= 3
    assert {m.importance for m in msgs} == {"high", "normal", "low"}


def test_every_time_is_in_the_window_and_in_order() -> None:
    floor = NOW - timedelta(days=email.WINDOW_DAYS)
    for t in BOX.threads:
        times = [m.at for m in t.messages if m.folder != "drafts"]
        assert times == sorted(times), t.key
        for m in t.messages:
            assert floor <= m.at <= NOW, (t.key, m.at)


def test_every_address_is_fictional_and_business_mail_joins_the_world() -> None:
    known = _world_emails() | {OWNER_BOX}
    for t in BOX.threads:
        for m in t.messages:
            for a in (m.sender, *m.to, *m.cc):
                assert a.email.endswith(".example"), a
                assert a.email == a.email.lower(), a
            if t.kind != "noise":
                for a in (m.sender, *m.to, *m.cc):
                    assert a.email in known, (t.key, a)
            if m.inbound:
                assert m.sender.email != OWNER_BOX
            assert not LINK.search(m.body), t.key


def test_customer_mail_comes_from_the_world_contact() -> None:
    """S3 joins the CRM contact on ``lower(from_address->>'email')``."""
    contacts = {c.email for c in world.all_contacts()}
    froms = {m.sender.email for t in BOX.threads if t.kind in ("customer", "supplier")
             for m in t.messages if m.inbound}
    assert len(froms & contacts) >= 40
    for key in ("nilgiri", "deccan", "sahyadri", "tungabhadra"):
        cust = world.customer(key)
        assert any(c.email in froms for c in cust.contacts), key


def test_every_thread_has_a_label_and_a_priority() -> None:
    for t in BOX.threads:
        assert t.label in email.RULE_OF_LABEL, t.key
        assert any(m.categories for m in t.messages), t.key
        assert t.importance in email.IMPORTANCE
        assert all(m.importance in email.IMPORTANCE for m in t.messages)
        if t.kind == "noise":
            assert t.status is None and t.label in email.NOISE_LABELS
        else:
            assert t.status in email.STATUS_LABEL, t.key
            assert email.STATUS_LABEL[t.status] in t.last.categories, t.key


def test_no_inbound_mail_reads_as_uncategorized() -> None:
    """The app's Uncategorized chip counts inbound mail with no rule label
    (``core.UNCATEGORIZED_SQL``). The demo inbox shows none."""
    known = {c.lower() for c in (*email.NOISE_LABELS, *email.STATUS_LABEL.values())}
    for m in BOX.messages:
        if m.inbound:
            assert known & {c.lower() for c in m.categories}, m.key


@pytest.mark.parametrize("hh", [9, 15, 2])
def test_moved_threads_do_not_pile_up_on_one_minute(hh: int) -> None:
    now = email.clock(TODAY, datetime(2026, 12, 14, hh, 5, tzinfo=IST))
    ends = Counter(t.last.at for t in email.build_mailbox(now).threads)
    assert max(ends.values()) <= 2, ends.most_common(3)


def test_the_status_agrees_with_the_last_mail() -> None:
    for t in BOX.threads:
        if t.status == "AWAITING":
            assert t.last.folder == "sent", t.key
        if t.status == "NEEDS_REPLY":
            assert t.last.inbound, t.key
            assert any(a.email == OWNER_BOX for a in t.last.to), t.key


def test_no_duplicate_ids_or_keys() -> None:
    ids = email._all_ids(BOX)
    for name, values in ids.items():
        assert len(set(values)) == len(values), name
        assert all(uuid.UUID(v).version == 5 for v in values), name
    keys = [i.dedupe_key for i in BOX.insights]
    assert len(set(keys)) == len(keys)
    pids = [m.provider_id for m in BOX.messages]
    assert len(set(pids)) == len(pids)


def test_insights_keep_the_check_constraints() -> None:
    from_keys = {m.key for m in BOX.messages}
    for i in BOX.insights:
        assert i.domain in ("finance", "projects", "sales", "company")
        assert i.direction in (None, "payable", "receivable")
        assert i.state in ("open", "done", "dismissed")
        assert 0 <= i.confidence <= 1
        assert len(i.title) <= 120 and len(i.quote) <= 200
        assert i.message_key in from_keys
        msg = next(m for m in BOX.messages if m.key == i.message_key)
        assert msg.inbound, i.key


def test_rule_runs_are_past_runs_only() -> None:
    for r in BOX.rule_runs:
        assert r.status in ("APPLIED", "SKIPPED")
        assert "REPLY" not in r.actions and "FORWARD" not in r.actions
        assert r.message.inbound


def test_drafts_answer_an_open_thread() -> None:
    for t in BOX.drafts:
        assert t.status == "NEEDS_REPLY", t.key
        draft = t.messages[-1]
        assert draft.folder == "drafts" and draft.body == t.draft
        assert draft.to == (t.last.sender,)


def test_the_placeholder_is_no_fernet_token() -> None:
    """``key_store.decrypt`` must refuse the placeholder before any call."""
    from cryptography.fernet import Fernet, InvalidToken

    raw = base64.urlsafe_b64decode(email.PLACEHOLDER_CREDENTIAL)
    assert raw[0] != 0x80  # a Fernet token starts with the version byte 0x80
    with pytest.raises(InvalidToken):
        Fernet(Fernet.generate_key()).decrypt(raw)
    assert b"token" not in raw.lower() and b"password" not in raw.lower()


# ── The hero threads ─────────────────────────────────────────────────────

def _thread(key: str):
    return next(t for t in BOX.threads if t.key == key)


def test_every_storyline_thread_exists_and_has_replies() -> None:
    for story in world.STORYLINES:
        for key in story.threads:
            t = _thread(key)
            assert t.hero and len(t.messages) >= 2, key
            assert t.party == story.customer or key == "deccan-bearing-delivery"


def test_orbit_is_late_this_week_on_the_deccan_bearings() -> None:
    t = _thread("deccan-bearing-delivery")
    orbit = world.supplier("orbit-bearings").contact.email
    late = [m for m in t.messages if m.sender.email == orbit and "late" in m.body]
    assert late and (NOW - late[-1].at).days < 7
    assert t.status == "NEEDS_REPLY" and t.importance == "high"
    assert any("PO-7731" in m.subject for m in t.messages)
    assert {i.fact_type for i in t.insights} == {"delivery", "blocker"}


def test_the_latest_nilgiri_rfq_is_from_raghav() -> None:
    raghav = world.contact("nilgiri-1").email
    rfqs = [m for t in BOX.threads if t.label == "RFQ" for m in t.messages
            if m.inbound and m.sender.email.endswith("@nilgiriauto.example")]
    assert rfqs
    latest = max(rfqs, key=lambda m: m.at)
    assert latest.sender.email == raghav
    assert _thread("nilgiri-rfq-brackets").draft


def test_a_nilgiri_quality_complaint_is_open() -> None:
    t = _thread("nilgiri-quality-complaint")
    assert t.label == "Quality" and t.status == "NEEDS_REPLY"
    assert t.messages[0].sender.email == world.contact("nilgiri-2").email
    assert "complaint" in t.messages[0].subject.lower()


def test_tungabhadra_waits_on_the_po_and_60_day_credit() -> None:
    quote = _thread("tungabhadra-tender")
    assert "Q-2420" in quote.messages[-1].body
    assert _thread("tungabhadra-po-followup").status == "AWAITING"
    credit = _thread("tungabhadra-credit-terms")
    assert credit.status == "NEEDS_REPLY"
    anita = world.person("anita").email
    assert any(m.sender.email == anita for m in credit.messages)
    assert any("60-day" in m.body for m in credit.messages)


# ==========================================================================
# R8: a real database, as the app role under FORCE RLS
# ==========================================================================

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: E402,F401

OTHER_SLUGS = ("default", "northwind-demo")


@pytest.fixture(scope="module")
def kaveri(promoted):  # noqa: F811
    """The Kaveri org, two other orgs with a mailbox each, and a psycopg
    connection as the app role, bound to Kaveri."""
    import psycopg
    from sqlalchemy import text

    org = str(world.ORG_ID)
    with promoted.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text("INSERT INTO organization (id, slug, display_name, domain) "
                       "VALUES (:id, 'kaveri-demo', :n, :d) ON CONFLICT (id) DO NOTHING"),
                  {"id": org, "n": world.COMPANY.name, "d": world.COMPANY.domain})
    others = {}
    for slug in OTHER_SLUGS:
        with promoted.admin_engine.begin() as c:
            oid = c.execute(text("SELECT id::text FROM organization WHERE slug = :s"),
                            {"s": slug}).scalar()
            if oid is None:
                oid = str(uuid.uuid4())
                c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                          {"o": oid})
                c.execute(text("INSERT INTO organization (id, slug, display_name) "
                               "VALUES (:id, :s, :s)"), {"id": oid, "s": slug})
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": oid})
            acct = str(uuid.uuid4())
            c.execute(text(
                "INSERT INTO email_accounts (id, organization_id, user_id, provider, "
                "email_address, credentials_encrypted) VALUES (:a, :o, :u, 'imap', "
                ":e, 'x')"), {"a": acct, "o": oid, "u": f"owner@{slug}.example",
                              "e": f"owner@{slug}.example"})
            for n in range(3):
                c.execute(text(
                    "INSERT INTO email_messages (account_id, provider_message_id, "
                    "thread_id, from_address, to_addresses, subject) VALUES (:a, :p, "
                    "'t', CAST(:f AS jsonb), '[]'::jsonb, 's')"),
                    {"a": acct, "p": f"m{n}", "f": '{"email": "x@y.example"}'})
            others[slug] = (oid, acct)
    dsn = promoted.app_url.set(drivername="postgresql").render_as_string(hide_password=False)
    conn = psycopg.connect(dsn, autocommit=True)
    ctx = Ctx(conn=conn, api=None, org_id=org, anchor=monday_of(TODAY), today=TODAY)
    ctx.bind()
    ctx.others = others  # type: ignore[attr-defined]
    try:
        yield ctx
    finally:
        conn.close()


def _other_counts(promoted, others) -> dict[str, tuple[int, int]]:  # noqa: F811
    from sqlalchemy import text

    out = {}
    for slug, (oid, acct) in others.items():
        with promoted.admin_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": oid})
            accounts = c.execute(text(
                "SELECT count(*) FROM email_accounts WHERE organization_id = :o"),
                {"o": oid}).scalar()
            msgs = c.execute(text(
                "SELECT count(*) FROM email_messages WHERE account_id = :a"),
                {"a": acct}).scalar()
        out[slug] = (accounts, msgs)
    return out


@_DB_GATE
def test_r8_seed_twice_then_reset(kaveri, promoted) -> None:  # noqa: F811
    before = _other_counts(promoted, kaveri.others)
    assert all(v == (1, 3) for v in before.values()), before

    # A second mailbox in the SAME org (another member, not the seed's own).
    # The seed and its reset must leave it, and its messages, alone.
    other_acct = str(uuid.uuid4())
    kaveri.conn.execute(
        "INSERT INTO email_accounts (id, organization_id, user_id, provider, "
        "email_address, credentials_encrypted) VALUES (%s, %s, %s, 'imap', %s, 'x')",
        (other_acct, str(world.ORG_ID), "member.other@kaveri.example",
         "member.other@kaveri.example"))
    for n in range(2):
        kaveri.conn.execute(
            "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
            "from_address, to_addresses, subject) VALUES (%s, %s, 't', "
            "'{\"email\": \"x@y.example\"}'::jsonb, '[]'::jsonb, 's')",
            (other_acct, f"o{n}"))

    def same_org_mailbox() -> tuple[int, int]:
        return (
            kaveri.conn.execute(
                "SELECT count(*) FROM email_accounts WHERE id = %s", (other_acct,)
            ).fetchone()[0],
            kaveri.conn.execute(
                "SELECT count(*) FROM email_messages WHERE account_id = %s", (other_acct,)
            ).fetchone()[0],
        )

    assert same_org_mailbox() == (1, 2)
    try:
        _r8_seed_and_reset(kaveri, promoted, before)
        # The reset touched its own mailbox only: the second mailbox of the
        # same org and the mailboxes of Kite and northwind-demo all survive.
        assert same_org_mailbox() == (1, 2)
    finally:
        kaveri.conn.execute("DELETE FROM email_accounts WHERE id = %s", (other_acct,))


def _r8_seed_and_reset(kaveri, promoted, before) -> None:  # noqa: F811
    email.seed(kaveri)
    first = email.verify(kaveri)
    print(f"\nverify after seed: {first}")
    box = email.build_mailbox(email.clock(TODAY))
    assert first["email_accounts"] == 1
    assert first["email_messages"] == len(box.messages)
    assert first["email_threads"] == len(box.threads)
    assert first["email_senders"] == len(box.senders)
    assert first["email_thread_status"] == sum(1 for t in box.threads if t.status)
    assert first["email_insights"] == len(box.insights)
    assert first["email_executed_rules"] == len(box.rule_runs)
    assert first["email_ai_drafts"] == len(box.drafts)

    q = kaveri.conn.execute
    acct = email.account_id()
    row = q("SELECT sync_enabled, credentials_encrypted, user_id, provider, "
            "email_address, last_history_id, webhook_subscription_id, "
            "preset_rules_seeded_at IS NOT NULL, is_default, organization_id::text "
            "FROM email_accounts WHERE id = %s", (acct,)).fetchone()
    assert row[0] is False and row[1] == email.PLACEHOLDER_CREDENTIAL
    assert row[2] == world.OWNER.email.lower()
    assert row[3:5] == ("imap", OWNER_BOX)
    assert row[5] is None and row[6] is None and row[7] is True and row[8] is True
    assert row[9] == str(world.ORG_ID)
    # The CRM join of S3: the owner's mailbox, by the contact's address.
    raghav = world.contact("nilgiri-1").email
    found = q("SELECT count(DISTINCT em.thread_id) FROM email_messages em "
              "WHERE em.account_id IN (SELECT id FROM email_accounts WHERE user_id = %s) "
              "AND lower(em.from_address->>'email') = %s",
              (world.OWNER.email, raghav)).fetchone()[0]
    assert found >= 2
    # The fts trigger filled the search column.
    assert q("SELECT count(*) FROM email_messages WHERE account_id = %s AND fts IS NULL",
             (acct,)).fetchone()[0] == 0

    email.seed(kaveri)
    second = email.verify(kaveri)
    print(f"verify after re-seed: {second}")
    assert second == first

    # Another org sees none of the rows (FORCE RLS).
    kaveri.conn.execute("SELECT set_config('app.tenant_id', %s, false)",
                        (promoted.org_b,))
    try:
        assert kaveri.conn.execute(
            "SELECT count(*) FROM email_messages WHERE account_id = %s",
            (acct,)).fetchone()[0] == 0
        assert kaveri.conn.execute(
            "SELECT count(*) FROM email_insights WHERE account_id = %s",
            (acct,)).fetchone()[0] == 0
    finally:
        kaveri.bind()

    email.reset(kaveri)
    after = email.verify(kaveri)
    print(f"verify after reset: {after}")
    assert set(after.values()) == {0}
    assert _other_counts(promoted, kaveri.others) == before
