"""AROH-DEMO S5 (task 6284): chat, team chats, WhatsApp and files of the Kaveri demo.

Code: ``scripts/demo_seed/aroh_mfg/`` ``chat.py``, ``team_chats.py``,
``whatsapp.py`` and ``artifacts.py``.

Two halves:

* **Hermetic.** The pure builders of each module: the same input gives the
  same rows, the counts are in range, each time is in the last 90 days, each
  address and phone is fictional, no text links to a host, and each id is a
  unique uuid5.
* **R8.** ``seed`` -> ``verify`` -> ``seed`` -> ``verify`` -> ``reset`` ->
  ``verify`` on a real, phase-4-promoted database (``promoted`` of
  ``test_h3_rls_promotion_rehearsal.py``), as the app role under FORCE RLS.
  A second org sees none of the rows. It skips with no
  ``TENANT_LADDER_DATABASE_URL``.

Run::

    bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_aroh_mfg_conversations.py -v -rs
"""

from __future__ import annotations

import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import pairwise

import pytest

world = pytest.importorskip(
    "scripts.demo_seed.aroh_mfg.world",
    reason="scripts/demo_seed/aroh_mfg/world.py is absent (slice S0 has not landed)")

from scripts.demo_seed.aroh_mfg import artifacts, chat, team_chats, whatsapp  # noqa: E402
from scripts.demo_seed.aroh_mfg.ctx import IST, Ctx, monday_of  # noqa: E402

TODAY = date(2026, 12, 14)
NOW = chat.clock(TODAY, datetime(2026, 12, 14, 15, 20, tzinfo=IST))
START = NOW - timedelta(days=chat.WINDOW_DAYS)
OWNER = world.OWNER.email.lower()
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)
WA_DIGITS = re.compile(r"^9198000000\d\d$")
WA_PHONE = re.compile(r"^\+9198000000\d\d$")


def _is_uuid5(value: str) -> bool:
    return uuid.UUID(value).version == 5


# ==========================================================================
# Hermetic: the builders
# ==========================================================================

def test_the_clock_never_runs_ahead_of_the_real_time() -> None:
    real = datetime(2026, 12, 14, 15, 20, 33, tzinfo=IST)
    assert chat.clock(TODAY, real) == datetime(2026, 12, 14, 15, 20, tzinfo=IST)
    night = datetime(2026, 12, 14, 2, 0, tzinfo=IST)
    assert chat.clock(TODAY, night) == datetime(2026, 12, 13, 18, 30, tzinfo=IST)
    assert chat.clock(TODAY, datetime(2026, 1, 1, tzinfo=IST)).date() == TODAY


def test_each_builder_is_deterministic() -> None:
    assert chat.build_sessions(NOW) == chat.build_sessions(NOW)
    assert team_chats.build_groups(NOW) == team_chats.build_groups(NOW)
    assert whatsapp.build_chats(NOW) == whatsapp.build_chats(NOW)
    assert artifacts.build_files(NOW) == artifacts.build_files(NOW)


def test_the_ids_do_not_depend_on_the_clock() -> None:
    """Reset deletes by the ids of today's build, so a later day must find
    the rows of an earlier seed."""
    later = NOW + timedelta(days=9)
    assert [s.id for s in chat.build_sessions(NOW)] == [s.id for s in chat.build_sessions(later)]
    assert [g.id for g in team_chats.build_groups(NOW)] == \
        [g.id for g in team_chats.build_groups(later)]
    assert [a.id for a in whatsapp.build_accounts()] == [a.id for a in whatsapp.build_accounts()]
    assert [f.path for f in artifacts.build_files(NOW)] == \
        [f.path for f in artifacts.build_files(later)]


def test_chat_counts_times_and_owners() -> None:
    sessions = chat.build_sessions(NOW)
    owner = [s for s in sessions if s.owner_email == OWNER]
    assert len(owner) == chat.N_OWNER_CHATS == 40
    assert len(sessions) == 40 + len(chat.OTHER_CHATS)
    for s in sessions:
        assert 4 <= len(s.messages) <= 12, s.key
        assert [m.role for m in s.messages][::2] == ["user"] * (len(s.messages) // 2)
        times = [m.at for m in s.messages]
        assert times == sorted(times)
        assert times[0] >= START and times[-1] <= NOW, s.key
        assert s.preview and len(s.preview) <= 120
        assert s.owner_email == OWNER or s.owner_email.endswith(".example")
    assert {s.topic_n % 4 for s in owner if s.topic == "story"} == {0, 1, 2, 3}
    text = " ".join(m.content for s in sessions for m in s.messages)
    for deal in ("DL-2041", "DL-2042", "DL-2043", "DL-2044"):
        assert deal in text


def test_team_chat_counts_senders_and_keys() -> None:
    groups = team_chats.build_groups(NOW)
    assert 10 <= len(groups) <= 12
    total = sum(len(g.messages) for g in groups)
    assert 1500 <= total <= 2500, total
    titles = [g.title for g in groups]
    assert len(set(titles)) == len(titles)
    for g in groups:
        assert g.provider_id == f"import:{g.id}"
        assert OWNER in g.readers or g.key in ("dispatch", "trading-desk", "procurement",
                                               "iot-dev", "maintenance")
        keys = [m.source_key for m in g.messages]
        assert len(set(keys)) == len(keys)
        assert all(re.fullmatch(r"wa1:[0-9a-f]{32}", k) for k in keys)
        assert g.messages[0].kind == "system"
        for m in g.messages:
            assert START <= m.sent_at <= NOW
            assert m.kind in ("text", "system")
            if m.sender_address is not None:
                assert WA_DIGITS.match(m.sender_address), m.sender_address
            assert "{" not in m.body and "}" not in m.body
            assert len(m.body) <= 65536 and (m.sender_label or "") == (m.sender_label or "")[:200]
        for r in g.readers:
            assert r == OWNER or r.endswith(".example")
    body = " ".join(m.body for g in groups for m in g.messages)
    for deal in ("DL-2041", "DL-2042", "DL-2043", "DL-2044"):
        assert deal in body


def test_whatsapp_counts_phones_and_statuses() -> None:
    accounts = whatsapp.build_accounts()
    assert [a.owner_kind for a in accounts] == ["member", "org", "org"]
    assert all(WA_PHONE.match(a.phone_number) for a in accounts)
    assert len({a.phone_number_id for a in accounts}) == 3
    assert accounts[0].user_id == OWNER and accounts[1].user_id is None
    chats = whatsapp.build_chats(NOW)
    assert 40 <= len(chats) <= 60
    total = sum(len(c.messages) for c in chats)
    assert 600 <= total <= 1000, total
    own = {a.key: a.phone_number[1:] for a in accounts}
    for key in own:
        nums = [c.digits for c in chats if c.account == key]
        assert len(set(nums)) == len(nums), "one chat for each phone of a number"
        assert own[key] not in nums
    for c in chats:
        assert WA_DIGITS.match(c.digits)
        times = [m.at for m in c.messages]
        assert all(x < y for x, y in pairwise(times))
        assert times[0] >= START and times[-1] <= NOW
        assert all("{" not in m.text for m in c.messages)
    statuses = Counter(c.status for c in chats if c.account == "owner")
    assert {"NEEDS_REPLY", "AWAITING", "DONE", "FYI"} <= set(statuses)
    assert all(c.status is None for c in chats if c.account != "owner")
    assert all(cat[3] == "never" for cat in whatsapp.CATEGORIES)
    assert sum(m.commit for c in chats for m in c.messages) > 0
    wamids = [m.wa_message_id for c in chats for m in c.messages]
    assert len(set(wamids)) == len(wamids)


def test_whatsapp_ties_every_hero_customer() -> None:
    chats = whatsapp.build_chats(NOW)
    names = " ".join(c.name for c in chats if c.account == "owner")
    for s in world.STORYLINES:
        assert world.customer(s.customer).contact.name in names


def test_whatsapp_times_never_pass_now_and_strictly_rise() -> None:
    """The +1 minute chain of one chat must stop at now, at any hour, and no
    two messages of one chat may share a time."""
    for hh, mm in ((9, 1), (9, 40), (12, 0), (15, 20), (18, 45), (20, 59)):
        now = datetime(2026, 12, 14, hh, mm, tzinfo=IST)
        for c in whatsapp.build_chats(now):
            times = [m.at for m in c.messages]
            assert times[-1] <= now, (hh, mm, c.key)
            assert all(a < b for a, b in pairwise(times)), (hh, mm, c.key)
            assert times[0] >= now - timedelta(days=whatsapp.WINDOW_DAYS)


def test_a_chat_claims_only_a_file_that_is_in_that_chat() -> None:
    files = artifacts.build_files(NOW)
    held = {(f.session_id, f.path.rsplit("/", 1)[1]) for f in files}
    claims = 0
    for s in chat.build_sessions(NOW):
        for m in s.messages:
            for name in re.findall(r"I saved it as \*\*([^*]+)\*\*", m.content):
                claims += 1
                assert (s.id, name) in held, (s.key, name)
    assert claims > 0


#: The words of an answer that claims an act the seed did not do.
CLAIMS = re.compile(
    r"\b(?:Noted|Added|Saved|Booked|Created|Done\W|has been|"
    r"I've|I (?:added|made|asked|prepared|also put|have|created|set|put|sent|"
    r"shared|told|updated|logged|scheduled|booked|saved))", re.IGNORECASE)
ALLOWED_SAVE = re.compile(r"I saved it as \*\*[^*]+\*\* in this chat")


def test_the_claim_fence_catches_each_phrase() -> None:
    """Mutation: drop a phrase from CLAIMS and its line here fails."""
    for bad in ("Noted on DL-2041.", "Added as item 5.", "Saved to your files.",
                "Booked the truck.", "Created a task.", "Done. It is in.", "Done!",
                "The task has been made.", "I have told him.", "I've sent it.",
                "I created a task.", "I set a reminder.", "I put a block.",
                "I sent the note.", "I shared the chat.", "I told Suresh.",
                "I updated the deal.", "I logged it.", "I scheduled a call.",
                "I booked the slot.", "I saved the summary."):
        assert CLAIMS.search(bad), bad
    assert CLAIMS.search(ALLOWED_SAVE.sub(
        "", "I saved it as **price-list-motors.csv** in this chat.")) is None


def test_no_answer_claims_an_action_that_the_seed_did_not_do() -> None:
    # "I saved it as **<file>**" is the one allowed claim. The test above
    # checks that the file is in that chat, so it is cut out first.
    for s in chat.build_sessions(NOW):
        for m in s.messages:
            if m.role == "assistant":
                text = ALLOWED_SAVE.sub("", m.content)
                hit = CLAIMS.search(text)
                assert hit is None, (s.key, hit.group(0) if hit else "", text[:80])


def test_registry_on_puts_the_settings_back_after_an_error() -> None:
    from acb_common import settings as acb_settings
    from acb_memory import artifacts as reg

    original = acb_settings.get_settings()
    off = original.model_copy(update={"artifact_registry_enabled": False})
    acb_settings.install_settings(off)
    try:
        with pytest.raises(RuntimeError, match="boom"), artifacts.registry_on():
            assert reg.enabled() is True
            raise RuntimeError("boom")
        assert reg.enabled() is False
        assert acb_settings.get_settings() is off
    finally:
        acb_settings.install_settings(original)


def test_files_counts_paths_and_kinds() -> None:
    from acb_memory import artifacts as reg

    files = artifacts.build_files(NOW)
    assert 25 <= len(files) <= 40
    assert len({f.path for f in files}) == len(files)
    sessions = {s.id: s for s in chat.build_sessions(NOW)}
    for f in files:
        assert f.path.split("/", 1)[0] == f.folder in ("inputs", "outputs")
        assert sessions[f.session_id].owner_email == OWNER
        assert reg.classify_kind(f.path, f.mime) in ("document", "data", "html")
        assert START <= f.at <= NOW
        assert not LINK.search(f.data.decode("utf-8"))
    by_key = {f.key: f for f in files}
    for cust in ("nilgiri", "deccan", "sahyadri", "tungabhadra"):
        s = sessions[by_key[f"q-{cust}"].session_id]
        assert world.customer(cust).name in s.title


def test_no_text_links_to_a_host_and_every_address_is_fictional() -> None:
    texts = [m.content for s in chat.build_sessions(NOW) for m in s.messages]
    texts += [m.body for g in team_chats.build_groups(NOW) for m in g.messages]
    texts += [m.text for c in whatsapp.build_chats(NOW) for m in c.messages]
    for t in texts:
        assert not LINK.search(t), t[:80]
    emails = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
    for t in texts:
        for e in emails.findall(t):
            assert e.lower() == OWNER or e.lower().endswith(".example"), e


def test_every_id_is_a_unique_uuid5() -> None:
    ids = [s.id for s in chat.build_sessions(NOW)]
    ids += [m.id for s in chat.build_sessions(NOW) for m in s.messages]
    groups = team_chats.build_groups(NOW)
    ids += [g.id for g in groups] + [g.import_id for g in groups]
    ids += [m.id for g in groups for m in g.messages]
    ids += [a.id for a in whatsapp.build_accounts()]
    chats = whatsapp.build_chats(NOW)
    ids += [c.id for c in chats] + [m.id for c in chats for m in c.messages]
    assert all(_is_uuid5(i) for i in ids)
    assert len(set(ids)) == len(ids)


# ==========================================================================
# R8: a real database, as the app role under FORCE RLS
# ==========================================================================

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, promoted  # noqa: E402,F401

MODULES = (chat, team_chats, whatsapp, artifacts)


@pytest.fixture(scope="module")
def kaveri(promoted):  # noqa: F811
    """The Kaveri org and its members in the promoted database, and a
    psycopg connection as the app role, bound to Kaveri."""
    import psycopg
    from sqlalchemy import text

    org = str(world.ORG_ID)
    with promoted.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        c.execute(text("INSERT INTO organization (id, slug, display_name, domain) "
                       "VALUES (:id, 'kaveri-demo', :n, :d) ON CONFLICT (id) DO NOTHING"),
                  {"id": org, "n": world.COMPANY.name, "d": world.COMPANY.domain})
        for p in (world.OWNER, *world.PEOPLE):
            c.execute(text("INSERT INTO app_user (email, display_name, role, status, "
                           "organization_id) VALUES (:e, :n, 'employee', 'active', :o)"),
                      {"e": p.email.lower(), "n": p.name, "o": org})
    dsn = promoted.app_url.set(drivername="postgresql").render_as_string(hide_password=False)
    conn = psycopg.connect(dsn, autocommit=True)
    ctx = Ctx(conn=conn, api=None, org_id=org, anchor=monday_of(TODAY), today=TODAY)
    ctx.bind()
    try:
        yield ctx
    finally:
        conn.close()


def _verify_all(ctx: Ctx) -> dict[str, int]:
    out: dict[str, int] = {}
    for mod in MODULES:
        out.update(mod.verify(ctx))
    return out


def _assert_nothing_can_send_or_call_a_model(ctx: Ctx) -> None:
    """The fences of the seeded rows: no send waits, no auto reply, and no
    chat is open to the summary job."""
    from gateway import assistant_summaries

    q = ctx.conn.execute
    accounts = whatsapp._account_ids()
    sessions = chat._ids(ctx)
    for table in ("wa_event", "wa_ai_drafts"):
        n = q(f"SELECT count(*) FROM {table} WHERE account_id = ANY(%s::uuid[])",
              (accounts,)).fetchone()[0]
        assert n == 0, table
    assert q("SELECT count(*) FROM whatsapp_pending_acts WHERE chat_session_id = ANY(%s)",
             (sessions,)).fetchone()[0] == 0
    policies = {r[0] for r in q(
        "SELECT DISTINCT auto_reply_policy FROM wa_categories "
        "WHERE account_id = ANY(%s::uuid[])", (accounts,)).fetchall()}
    assert policies == {"never"}
    out_states = {r[0] for r in q(
        "SELECT DISTINCT delivery_status FROM wa_messages "
        "WHERE account_id = ANY(%s::uuid[]) AND direction = 'out'", (accounts,)).fetchall()}
    assert out_states == {"read"}

    # Every seeded chat holds the summary guard `off`...
    off = q("SELECT count(*) FROM chat_session WHERE id = ANY(%s) "
            "AND member_summary = %s::jsonb", (sessions, chat.SUMMARY_OFF)).fetchone()[0]
    assert off == len(sessions)
    # ...so the job's own rule takes none of them. Mutation: take the guard off
    # one chat, and the same rule takes it (then roll back).
    eligible = (f"SELECT count(*) FROM chat_session s WHERE s.id = ANY(%s) AND "
                f"{assistant_summaries.ELIGIBLE_SQL.replace('%', '%%')}")
    assert q(eligible, (sessions,)).fetchone()[0] == 0
    with ctx.conn.transaction(force_rollback=True):
        q("UPDATE chat_session SET member_summary = NULL WHERE id = %s", (sessions[0],))
        assert q(eligible, (sessions,)).fetchone()[0] == 1


@_DB_GATE
def test_r8_seed_twice_then_reset(kaveri, promoted) -> None:  # noqa: F811
    for mod in MODULES:
        mod.seed(kaveri)
    first = _verify_all(kaveri)
    print(f"\nverify after seed: {first}")
    assert first["chat_session"] == 48 and first["chat_message"] >= 300
    assert first["team_channels"] == len(team_chats.GROUPS)
    assert 1500 <= first["team_channel_messages"] <= 2500
    assert first["team_channel_imports"] == len(team_chats.GROUPS)
    assert first["team_channel_readers"] > 100
    assert first["wa_accounts"] == 3 and 40 <= first["wa_chats"] <= 60
    assert 600 <= first["wa_messages"] <= 1000
    assert first["wa_chat_status"] > 0 and first["wa_commitments"] > 0
    assert first["artifacts"] == first["agent_blob"] == len(artifacts.FILES)
    _assert_nothing_can_send_or_call_a_model(kaveri)

    for mod in MODULES:
        mod.seed(kaveri)
    second = _verify_all(kaveri)
    print(f"verify after re-seed: {second}")
    assert second == first

    # The insight job finds nothing new: the cursor stands on the newest message.
    behind = kaveri.conn.execute(
        "SELECT count(*) FROM team_channels c WHERE c.id = ANY(%s::uuid[]) AND "
        "c.insight_seq IS DISTINCT FROM (SELECT max(seq) FROM team_channel_messages m "
        "WHERE m.channel_id = c.id)", (team_chats._ids(),)).fetchone()[0]
    assert behind == 0

    # Another org sees none of the rows (FORCE RLS on every table).
    kaveri.conn.execute("SELECT set_config('app.tenant_id', %s, false)", (promoted.org_b,))
    try:
        assert set(_verify_all(kaveri).values()) == {0}
    finally:
        kaveri.bind()

    for mod in MODULES:
        mod.reset(kaveri)
    after = _verify_all(kaveri)
    print(f"verify after reset: {after}")
    assert set(after.values()) == {0}
