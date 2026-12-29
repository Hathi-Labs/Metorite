"""The vendor feed (014): upstream facts land, drift shows, nothing bills.

Owner directive 2026-08-30: model facts and vendor prices flow from
upstream — the operator clicks, never transcribes an HTML pricing page.

🔴 **What this suite exists to prove.**

* The parser turns litellm's per-token floats into EXACT per-million
  Decimals — float-first maths would manufacture ``0.27999…`` and a phantom
  drift warning against every hand-typed profile.
* The mapping speaks this system's real vocabulary: every task the feed can
  emit exists in ``task_catalog``, every invocation in
  ``catalog.KNOWN_INVOCATIONS`` — checked against the live seed, so a rename
  there breaks HERE first.
* The catalog splits feed facts into ``rows`` (declared models — the drift
  surface) and ``available`` (connected vendors only — a model we hold no
  key for is a brochure, not an offer).
* Sync writes its own evidence (``feed_sync_log``) and the packaged litellm
  snapshot really is inside the installed package — the offline fallback is
  load-bearing, so a litellm rename must fail these tests, not production.

⚠️ Fixture idiom follows ``test_customer_console_pricing_truth.py``: real
Postgres (R8), per-test vendor slugs, seed rows never touched.
"""
from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest

pytest.importorskip("fastapi")
from customer_console import (
    catalog,
    feed,
)
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    apply_ladder,
    callable_test_vendors,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}


# ── Pure parsing — no database, no network ──────────────────────────────────

def test_the_packaged_snapshot_parses_and_speaks_our_grammar():
    """The offline fallback is real: bundled file present, rows plentiful,
    and the one model we serve today mapped into our words."""
    rows = feed.parse_feed(feed.packaged_feed())
    assert len(rows) > 500
    by_model = {r.model: r for r in rows}
    ds = by_model["deepseek/deepseek-chat"]
    assert ds.provider == "deepseek"
    assert ds.task == "chat"
    assert ds.invocation == "acompletion"
    assert ds.input_per_1m is not None and ds.input_per_1m > 0
    assert ds.output_per_1m is not None and ds.output_per_1m > 0
    assert ds.context_window is not None and ds.context_window > 10_000


def test_per_token_floats_become_exact_per_million():
    # 🔴 The whole reason for Decimal(str(v)): 2.8e-07 times 1e6 in float is
    # 0.27999999999999997, and that number would drift-warn against every
    # correctly typed $0.28 profile forever.
    rows = feed.parse_feed({
        "m": {"litellm_provider": "x", "mode": "chat",
              "input_cost_per_token": 2.8e-07,
              "output_cost_per_token": 4.2e-07,
              "cache_read_input_token_cost": 7e-08},
    })
    (r,) = rows
    assert r.input_per_1m == Decimal("0.280000")
    assert r.output_per_1m == Decimal("0.420000")
    assert r.cached_per_1m == Decimal("0.070000")


def test_bare_keys_gain_their_vendor_prefix():
    rows = feed.parse_feed({
        "gpt-x": {"litellm_provider": "openai", "mode": "chat"},
        "openai/gpt-y": {"litellm_provider": "openai", "mode": "chat"},
    })
    assert {r.model for r in rows} == {"openai/gpt-x", "openai/gpt-y"}


def test_sample_spec_and_ownerless_entries_are_skipped():
    rows = feed.parse_feed({
        "sample_spec": {"litellm_provider": "x", "mode": "chat"},
        "orphan": {"mode": "chat"},
        "modeless": {"litellm_provider": "x"},
        "notadict": 3,
        "keeper": {"litellm_provider": "x", "mode": "chat"},
    })
    assert [r.model for r in rows] == ["x/keeper"]


def test_max_tokens_backs_up_output_and_never_the_window():
    # ⚠️ `max_tokens` is litellm's LEGACY name for max OUTPUT. Read it as a
    # window and every older entry claims a context 30x too small.
    rows = feed.parse_feed({
        "old": {"litellm_provider": "x", "mode": "chat", "max_tokens": 4096},
    })
    (r,) = rows
    assert r.context_window is None
    assert r.max_output == 4096


def test_an_unmapped_mode_lands_without_a_task():
    rows = feed.parse_feed({
        "r": {"litellm_provider": "x", "mode": "rerank",
              "input_cost_per_token": 1e-07},
    })
    (r,) = rows
    assert r.mode == "rerank"
    assert r.task is None and r.invocation is None
    assert r.input_per_1m == Decimal("0.100000")


def test_garbage_prices_become_unknown_not_zero():
    rows = feed.parse_feed({
        "neg": {"litellm_provider": "x", "mode": "chat",
                "input_cost_per_token": -1},
        "txt": {"litellm_provider": "x", "mode": "chat",
                "input_cost_per_token": "cheap"},
    })
    by = {r.model: r for r in rows}
    assert by["x/neg"].input_per_1m is None
    assert by["x/txt"].input_per_1m is None


# ── The per-unit prices (H-78, §6A.11a) ─────────────────────────────────────
#
# 🔴 An image, transcribe or speak job had NO cost source: the feed stored
# per-million-token prices alone, so the operator typed the vendor's dollar
# price by hand. These parse the vendor's own unit, verbatim.


def test_transcribe_reads_the_input_second_field_and_never_sums():
    """🔴 whisper-1 sets input AND output per second to the same 0.0001, so a
    sum charges twice. assemblyai/best sets the output field to 0.0, so a sum
    is right for one vendor and wrong for the other. One field holds for
    both. The two entries are litellm's real numbers."""
    rows = feed.parse_feed({
        "whisper-1": {"litellm_provider": "openai",
                      "mode": "audio_transcription",
                      "input_cost_per_second": 0.0001,
                      "output_cost_per_second": 0.0001},
        "assemblyai/best": {"litellm_provider": "assemblyai",
                            "mode": "audio_transcription",
                            "input_cost_per_second": 3.333e-05,
                            "output_cost_per_second": 0.0},
    })
    by = {r.model: r for r in rows}
    assert by["openai/whisper-1"].per_second == Decimal("0.0001")
    assert by["openai/whisper-1"].per_second != Decimal("0.0002")
    assert by["assemblyai/best"].per_second == Decimal("0.00003333")


def test_the_packaged_snapshot_carries_the_same_two_per_second_prices():
    """The rule against the REAL file, not against a hand-built pair — the
    day litellm re-prices whisper-1 this fails here, not in production."""
    by = {r.model: r for r in feed.parse_feed(feed.packaged_feed())}
    assert by["openai/whisper-1"].per_second == Decimal("0.0001")
    assert by["assemblyai/best"].per_second == Decimal("0.00003333")
    # And the vendor's own unit stays SECONDS in the feed. task_catalog
    # prices transcribe per minute, and the x60 belongs to the FEED-READ
    # projection alone (§6A.11a clauses 5 to 7 build it). This named "the
    # declare-and-prefill seam" until 2026-08-31, and no such seam exists.
    assert by["openai/whisper-1"].per_second < Decimal("0.001")


def test_speak_reads_the_per_character_price():
    rows = feed.parse_feed({
        "tts-1": {"litellm_provider": "openai", "mode": "audio_speech",
                  "input_cost_per_character": 1.5e-05},
    })
    (r,) = rows
    assert r.task == "speak"
    assert r.per_character == Decimal("0.000015")
    assert r.per_second is None and r.per_image is None


def test_an_image_entry_prefers_the_output_field():
    """Output first, then input. A fallback, never a sum."""
    rows = feed.parse_feed({
        "both": {"litellm_provider": "x", "mode": "image_generation",
                 "output_cost_per_image": 0.08,
                 "input_cost_per_image": 0.04},
        "dall-e-3": {"litellm_provider": "openai", "mode": "image_generation",
                     "input_cost_per_image": 0.04},
    })
    by = {r.model: r for r in rows}
    assert by["x/both"].per_image == Decimal("0.08")
    # dall-e-3 carries the INPUT field alone in litellm's real map.
    assert by["openai/dall-e-3"].per_image == Decimal("0.04")


def test_a_pixel_priced_image_model_declares_no_cost():
    """⚠️ Named non-goal. A pixel or token price needs an image size before
    it becomes a price per image, and the feed holds no size. The row lands,
    the column stays NULL, and the console draws a dash. These are
    azure/gpt-image-1's real fields."""
    rows = feed.parse_feed({
        "azure/gpt-image-1": {"litellm_provider": "azure",
                              "mode": "image_generation",
                              "input_cost_per_image_token": 1e-05,
                              "output_cost_per_image_token": 4e-05,
                              "input_cost_per_token": 5e-06},
        "pixels": {"litellm_provider": "x", "mode": "image_generation",
                   "input_cost_per_pixel": 1e-09,
                   "output_cost_per_pixel": 2e-09},
    })
    by = {r.model: r for r in rows}
    assert by["azure/gpt-image-1"].per_image is None
    assert by["x/pixels"].per_image is None
    # The row still LANDS — prices inform even when they cannot declare.
    assert by["x/pixels"].task == "image"


def test_a_task_reads_only_its_own_unit():
    """⚠️ Several Vertex chat models price per character. An ungated read
    would give a chat row a speak model's column."""
    rows = feed.parse_feed({
        "wordy": {"litellm_provider": "vertex_ai", "mode": "chat",
                  "input_cost_per_character": 2.5e-07,
                  "input_cost_per_second": 0.0455},
    })
    (r,) = rows
    assert r.task == "chat"
    assert r.per_character is None
    assert r.per_second is None
    assert r.per_image is None


def test_per_unit_garbage_becomes_unknown_not_zero():
    """`_per_1m`'s rule, unchanged: a negative, a NaN, an Infinity or a
    non-number leaves the field NULL. Zero is never the answer, because zero
    reads as free."""
    rows = feed.parse_feed({
        "neg": {"litellm_provider": "x", "mode": "audio_transcription",
                "input_cost_per_second": -1},
        "nan": {"litellm_provider": "x", "mode": "audio_speech",
                "input_cost_per_character": float("nan")},
        "inf": {"litellm_provider": "x", "mode": "image_generation",
                "output_cost_per_image": float("inf")},
        "txt": {"litellm_provider": "x", "mode": "image_generation",
                "output_cost_per_image": "cheap"},
    })
    by = {r.model: r for r in rows}
    assert by["x/neg"].per_second is None
    assert by["x/nan"].per_character is None
    assert by["x/inf"].per_image is None
    assert by["x/txt"].per_image is None


def test_a_zero_per_unit_price_survives_as_zero():
    # ⚠️ Unlike garbage. A free model is a fact upstream claims, and the
    # CHECK admits it. Only NULL means "nobody has told us".
    rows = feed.parse_feed({
        "free": {"litellm_provider": "x", "mode": "audio_transcription",
                 "input_cost_per_second": 0},
    })
    (r,) = rows
    assert r.per_second == Decimal(0)


def test_an_absurd_per_unit_price_is_unknown_not_stored():
    """🔴 NUMERIC(18, 10) holds eight digits in front of the point, so 1e9
    does not fit. `_UPSERT` is ONE executemany, so the overflow Postgres
    raises discards every row in the batch — 3,000 good models lost to one
    poisoned entry, which is exactly what the is_finite check exists to
    stop. The guard belongs in the parser, where one field can fail alone."""
    rows = feed.parse_feed({
        "huge": {"litellm_provider": "x", "mode": "image_generation",
                 "output_cost_per_image": 1e9},
        "edge": {"litellm_provider": "x", "mode": "image_generation",
                 "output_cost_per_image": 99_999_999.5},
    })
    by = {r.model: r for r in rows}
    assert by["x/huge"].per_image is None
    # And the widest value that DOES fit still lands.
    assert by["x/edge"].per_image == Decimal("99999999.5")


def test_a_price_too_small_to_store_is_unknown_never_free():
    """🔴 §9's fence: an unknown measurement is never zero. A nonzero price
    below 5e-11 quantizes to `Decimal('0E-10')`, and a stored zero reads as
    FREE — `019`'s own header says so. Unknown is the honest answer.

    ⚠️ A source of EXACTLY zero is different, and it survives as zero. A
    vendor can publish a free model. Only a real price that collapses to
    zero is a lie."""
    rows = feed.parse_feed({
        "tiny": {"litellm_provider": "x", "mode": "audio_speech",
                 "input_cost_per_character": 4e-11},
        "free": {"litellm_provider": "x", "mode": "audio_speech",
                 "input_cost_per_character": 0.0},
        "small": {"litellm_provider": "x", "mode": "audio_speech",
                  "input_cost_per_character": 6e-11},
    })
    by = {r.model: r for r in rows}
    assert by["x/tiny"].per_character is None
    assert by["x/free"].per_character == Decimal(0)
    # Just above the rounding floor, so it keeps a real value.
    assert by["x/small"].per_character == Decimal("0.0000000001")


def test_every_invocation_the_feed_can_emit_is_one_we_know():
    for _task, invocation in feed.MODE_MAP.values():
        assert invocation in catalog.KNOWN_INVOCATIONS


def test_fetch_falls_back_to_the_packaged_snapshot():
    def _down():
        raise OSError("no route to host")

    raw, source = feed.fetch_feed(fetcher=_down)
    assert source == "packaged:litellm"
    assert len(raw) > 500


def test_the_autosync_flag_never_crashes_the_app(monkeypatch):
    from customer_console.main import _FEED_SYNC_HOURS_VAR, _feed_sync_hours

    monkeypatch.delenv(_FEED_SYNC_HOURS_VAR, raising=False)
    assert _feed_sync_hours() == 0.0
    monkeypatch.setenv(_FEED_SYNC_HOURS_VAR, "24")
    assert _feed_sync_hours() == 24.0
    monkeypatch.setenv(_FEED_SYNC_HOURS_VAR, "banana")
    assert _feed_sync_hours() == 0.0
    monkeypatch.setenv(_FEED_SYNC_HOURS_VAR, "-3")
    assert _feed_sync_hours() == 0.0


# ── Against the real database (R8) ──────────────────────────────────────────

pytestmark_db = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)


def _row(vendor: str, name: str, **over) -> feed.FeedRow:
    base = feed.FeedRow(
        model=f"{vendor}/{name}", provider=vendor, mode="chat",
        task="chat", invocation="acompletion",
        context_window=131_072, max_output=8_192,
        input_per_1m=Decimal("0.280000"), output_per_1m=Decimal("0.420000"),
        cached_per_1m=Decimal("0.070000"),
        reads_images=False, thinks_first=False, deprecated_on=None,
    )
    return base._replace(**over)


@pytest.fixture(scope="module", autouse=True)
def _schema():
    if not _URL:
        yield
        return
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        ensure_deployment(conn)
    eng.dispose()
    yield


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    # MS-2 refuses a provider the Router cannot call (rule H2). The vendors
    # here are made up per run (`vf<run>`), and no call reaches them.
    callable_test_vendors(monkeypatch, starts=("vf",))
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    from customer_console.main import app
    return TestClient(app)


@pytest.fixture
def vendor():
    """A vendor slug OWNED by this test — never the shared seed vendors."""
    return f"vf{uuid.uuid4().hex[:8]}"


@pytestmark_db
def test_sync_upserts_idempotently_and_writes_its_evidence(db, vendor):
    started = datetime.now(UTC)
    rows = [_row(vendor, "alpha"), _row(vendor, "beta")]
    with db.begin() as conn:
        feed.sync(conn, rows, "github", started)
        feed.sync(conn, [
            _row(vendor, "alpha", input_per_1m=Decimal("0.300000")),
            _row(vendor, "beta"),
        ], "packaged:litellm", started)

    with db.begin() as conn:
        n = conn.execute(text(
            "SELECT COUNT(*) FROM vendor_price_feed WHERE provider = :v"),
            {"v": vendor}).scalar()
        assert n == 2  # upsert, not append
        price = conn.execute(text(
            "SELECT vendor_input_per_1m_usd FROM vendor_price_feed "
            "WHERE model = :m"), {"m": f"{vendor}/alpha"}).scalar()
        assert price == Decimal("0.300000")  # the second sync WON
        logs = conn.execute(text(
            "SELECT source, models_seen FROM feed_sync_log "
            "ORDER BY id DESC LIMIT 2")).fetchall()
        assert [tuple(r) for r in logs] == [
            ("packaged:litellm", 2), ("github", 2)]


@pytestmark_db
def test_the_per_unit_prices_round_trip_decimal_exact(db, vendor):
    """🔴 The 019 columns are NUMERIC(18, 10) because a per-unit price is
    tiny. OpenAI text-to-speech charges 0.000015 per character today, and the
    feed's six-decimal token columns would round a cheaper future model to
    zero. The number that goes in comes back out."""
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "tts",
            per_second=Decimal("0.0001"),
            per_character=Decimal("0.000015"),
            per_image=Decimal("0.04"),
        )], "github", datetime.now(UTC))

    with db.begin() as conn:
        got = conn.execute(text(
            "SELECT vendor_per_second_usd, vendor_per_character_usd, "
            "vendor_per_image_usd FROM vendor_price_feed WHERE model = :m"),
            {"m": f"{vendor}/tts"}).fetchone()
    assert got is not None
    assert got[0] == Decimal("0.0001")
    assert got[1] == Decimal("0.000015")
    assert got[2] == Decimal("0.04")


@pytestmark_db
def test_an_unknown_per_unit_price_lands_as_NULL(db, vendor):
    # NULL means litellm does not know, and it is never zero (012's rule).
    with db.begin() as conn:
        feed.sync(conn, [_row(vendor, "chatty")], "github",
                  datetime.now(UTC))
        got = conn.execute(text(
            "SELECT vendor_per_second_usd, vendor_per_character_usd, "
            "vendor_per_image_usd FROM vendor_price_feed WHERE model = :m"),
            {"m": f"{vendor}/chatty"}).fetchone()
    assert got is not None
    assert list(got) == [None, None, None]


@pytestmark_db
def test_a_negative_per_unit_price_is_REFUSED_by_the_database(db, vendor):
    """The guard sits in the schema rather than in whichever caller happens
    to be careful. The parser already answers NULL for a negative, so a row
    that reaches here with one arrived by another door."""
    # ⚠️ The `raises` sits OUTSIDE the transaction block, so the failed
    # INSERT rolls back before the assertion reads it.
    def _insert() -> None:
        with db.begin() as conn:
            conn.execute(text(
                "INSERT INTO vendor_price_feed (model, provider, mode, "
                "vendor_per_second_usd) "
                "VALUES (:m, :v, 'audio_transcription', -1)"
            ), {"m": f"{vendor}/bad", "v": vendor})

    with pytest.raises(Exception) as exc:
        _insert()
    assert "vendor_price_feed_sane" in str(exc.value)


@pytestmark_db
def test_one_absurd_price_never_rolls_the_whole_batch_back(db, vendor):
    """🔴 The magnitude guard earns its place against a REAL Postgres. Take
    the guard out and this test reports NumericValueOutOfRange, with the
    healthy row missing too — because `_UPSERT` is one executemany and the
    server discards the batch whole. R8: a hermetic fake would agree with
    whatever SQL it was handed and never show this."""
    rows = feed.parse_feed({
        "absurd": {"litellm_provider": vendor, "mode": "image_generation",
                   "output_cost_per_image": 1e9},
        "sane": {"litellm_provider": vendor, "mode": "image_generation",
                 "output_cost_per_image": 0.04},
    })
    with db.begin() as conn:
        feed.sync(conn, rows, "github", datetime.now(UTC))

    with db.begin() as conn:
        got = dict(conn.execute(text(
            "SELECT model, vendor_per_image_usd FROM vendor_price_feed "
            "WHERE provider = :v"), {"v": vendor}).fetchall())
    # The healthy row survived, which is the whole point.
    assert got[f"{vendor}/sane"] == Decimal("0.04")
    # And the poisoned one landed as unknown rather than as a number.
    assert got[f"{vendor}/absurd"] is None


@pytestmark_db
def test_a_dropped_per_unit_field_overwrites_the_old_price_with_NULL(
        db, vendor):
    """🔴 The feed is a CACHE OF UPSTREAM CLAIMS, so it must forget on
    command. A model litellm still ships, minus a price it used to carry,
    reads NULL here — never the stale number.

    ⚠️ This is the LIMIT of `sync`'s upsert-never-delete rule. That rule
    protects a model litellm DROPS. It must not preserve a FIELD litellm
    drops, because a price nobody publishes any more is not a fact."""
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "tts",
            per_second=Decimal("0.0001"),
            per_character=Decimal("0.000015"),
        )], "github", datetime.now(UTC))
        before = conn.execute(text(
            "SELECT vendor_per_character_usd FROM vendor_price_feed "
            "WHERE model = :m"), {"m": f"{vendor}/tts"}).scalar()
    assert before == Decimal("0.000015")

    # The same model comes back, and upstream no longer prices it.
    with db.begin() as conn:
        feed.sync(conn, [_row(vendor, "tts", per_second=Decimal("0.0001"))],
                  "github", datetime.now(UTC))
        after = conn.execute(text(
            "SELECT vendor_per_character_usd, vendor_per_second_usd "
            "FROM vendor_price_feed WHERE model = :m"),
            {"m": f"{vendor}/tts"}).fetchone()
    assert after[0] is None, "a dropped field must not keep a stale price"
    # The field upstream still carries is untouched.
    assert after[1] == Decimal("0.0001")


@pytestmark_db
def test_the_entire_real_snapshot_lands_without_a_check_refusing(db):
    """Sync the WHOLE packaged feed — every real price, window and date
    litellm ships — so the table's CHECKs are proven against the world as it
    is, not three hand-built rows. This is the test that catches 'some
    vendor lists a zero-token window' the day litellm records one."""
    rows = feed.parse_feed(feed.packaged_feed())
    with db.begin() as conn:
        counts = feed.sync(conn, rows, "packaged:litellm", datetime.now(UTC))
        n = conn.execute(
            text("SELECT COUNT(*) FROM vendor_price_feed")).scalar()
    assert counts["rows_upserted"] == len(rows)
    assert n >= len(rows)


@pytestmark_db
def test_every_task_the_feed_can_emit_exists_in_task_catalog(db):
    # The DB half of the vocabulary fence: MODE_MAP's words against the
    # REAL seed, not a copy of it.
    with db.begin() as conn:
        seeded = {r[0] for r in conn.execute(
            text("SELECT slug FROM task_catalog"))}
    for task, _invocation in feed.MODE_MAP.values():
        assert task in seeded


@pytestmark_db
def test_the_endpoint_pulls_lands_and_reports(client, db, vendor, monkeypatch):
    raw = {
        "alpha": {"litellm_provider": vendor, "mode": "chat",
                  "input_cost_per_token": 2.8e-07,
                  "output_cost_per_token": 4.2e-07,
                  "max_input_tokens": 131072},
    }
    monkeypatch.setattr(feed, "fetch_feed", lambda fetcher=None: (raw, "github"))

    out = client.post("/catalog/feed/sync", headers=OP)
    assert out.status_code == 200, out.text
    assert out.json() == {
        "source": "github", "models_seen": 1, "rows_upserted": 1}

    with db.begin() as conn:
        got = conn.execute(text(
            "SELECT vendor_input_per_1m_usd, context_window "
            "FROM vendor_price_feed WHERE model = :m"),
            {"m": f"{vendor}/alpha"}).fetchone()
    assert got is not None
    assert got[0] == Decimal("0.280000")
    assert got[1] == 131072


@pytestmark_db
def test_the_endpoint_refuses_anonymous_callers(client):
    assert client.post("/catalog/feed/sync").status_code in (401, 403)


@pytestmark_db
def test_catalog_splits_declared_drift_from_connected_available(
        client, db, vendor):
    """The read model: declared → ``rows`` (drift surface), undeclared but
    connected → ``available``, keyless vendor → neither."""
    ghost = f"vg{uuid.uuid4().hex[:8]}"  # a vendor we hold NO key for
    started = datetime.now(UTC)
    with db.begin() as conn:
        # A live PLATFORM key for `vendor` only.
        conn.execute(text(
            "INSERT INTO provider_credential (provider, secret_enc, label) "
            "VALUES (:v, 'enc', 'platform')"), {"v": vendor})
        feed.sync(conn, [
            _row(vendor, "declared"),
            _row(vendor, "undeclared"),
            _row(ghost, "elsewhere"),
        ], "github", started)

    # Declare one of the two — through the real endpoint, not SQL.
    ok = client.post("/catalog/capabilities", headers=OP, json={
        "model": f"{vendor}/declared", "task": "chat",
        "invocation": "acompletion", "streams": True})
    assert ok.status_code == 200, ok.text

    got = client.get("/catalog/models", headers=OP).json()["feed"]
    assert got["synced_at"] is not None
    assert got["models"] >= 3
    row_models = {r["model"] for r in got["rows"]}
    avail_models = {r["model"] for r in got["available"]}
    assert f"{vendor}/declared" in row_models
    assert f"{vendor}/declared" not in avail_models
    assert f"{vendor}/undeclared" in avail_models
    assert f"{vendor}/undeclared" not in row_models
    # No key, no offer — the ghost vendor reaches neither list.
    assert f"{ghost}/elsewhere" not in row_models | avail_models
    # ⚠️ Money as strings on the wire, exact.
    undeclared = next(
        r for r in got["available"] if r["model"] == f"{vendor}/undeclared")
    assert undeclared["vendor_input_per_1m_usd"] == "0.280000"
    assert undeclared["task"] == "chat"
    assert undeclared["invocation"] == "acompletion"


# ── AROH-4c (task 4812): the machine's identity offers Vertex chat ─────────


#: REAL rows of the litellm price list (review P2-b), by their feed id.
_VERTEX_FEED = {
    # A GA model: litellm files it under `vertex_ai-language-models`.
    "ga": "vertex_ai-language-models/gemini-2.5-flash",
    # One model under both providers. One offer must stay.
    "native": "vertex_ai/gemini-3.5-flash",
    "twin": "vertex_ai-language-models/gemini-3.5-flash",
    # A speech model on Vertex. The Router does not serve it.
    "speech": "vertex_ai/gemini-2.5-flash-tts",
}


@pytest.fixture
def vertex_rows(db):
    """Land the real price-list rows above, as the sync would. Only the rows
    this fixture added are removed afterwards."""
    import litellm

    wanted = set(_VERTEX_FEED.values())
    rows = [r for r in feed.parse_feed(litellm.model_cost) if r.model in wanted]
    assert {r.model for r in rows} == wanted, "the price list moved; pick real rows again"
    with db.begin() as conn:
        before = {m for (m,) in conn.execute(
            text("SELECT model FROM vendor_price_feed WHERE model = ANY(:m)"),
            {"m": list(wanted)})}
        declared = {m for (m,) in conn.execute(text(
            "SELECT model FROM model_capability WHERE model LIKE 'vertex_ai/%'"))}
        assert not declared & {"vertex_ai/gemini-2.5-flash", "vertex_ai/gemini-3.5-flash"}
        feed.sync(conn, rows, "github", datetime.now(UTC))
    yield _VERTEX_FEED
    with db.begin() as conn:
        conn.execute(text("DELETE FROM vendor_price_feed WHERE model = ANY(:m)"),
                     {"m": sorted(wanted - before)})


@pytestmark_db
def test_with_the_setting_off_the_catalog_offers_no_vertex_and_adds_no_key(
        client, vertex_rows, monkeypatch):
    """Metorite sets nothing. The read runs no new query and sends no new key."""
    from customer_console import main as console_main
    from customer_console import vertex_identity

    monkeypatch.delenv(vertex_identity.PROJECT_ENV, raising=False)

    def _never(*a, **k):
        raise AssertionError("the off state ran the machine-identity read")

    monkeypatch.setattr(console_main, "_with_signed_offers", _never)
    body = client.get("/catalog/models", headers=OP).json()
    assert "machine_identity_vendors" not in body
    offered = {r["model"] for r in body["feed"]["available"]}
    assert not offered & {"vertex_ai/gemini-2.5-flash", "vertex_ai/gemini-3.5-flash"}


@pytestmark_db
def test_with_the_setting_on_the_catalog_offers_vertex_gemini_chat_only(
        client, vertex_rows, monkeypatch):
    from customer_console import vertex_identity

    monkeypatch.setenv(vertex_identity.PROJECT_ENV, "aroh-test-project")
    body = client.get("/catalog/models", headers=OP).json()
    assert body["machine_identity_vendors"] == ["vertex_ai"]
    vx = [r for r in body["feed"]["available"] if r["provider"] == "vertex_ai"]
    ids = [r["model"] for r in vx]
    # The GA row arrives under the Router's id, and the twins become one offer.
    assert "vertex_ai/gemini-2.5-flash" in ids
    assert ids.count("vertex_ai/gemini-3.5-flash") == 1
    assert "vertex_ai/gemini-2.5-flash-tts" not in ids
    assert not any(m.startswith("vertex_ai-language-models/") for m in ids)
    assert all(not r["provider"].startswith("vertex_ai-") for r in body["feed"]["available"])
    for r in vx:
        assert vertex_identity.serves(r["model"], r["invocation"]), r["model"]


def test_every_vertex_feed_id_maps_to_the_router_id():
    from customer_console import vertex_identity as v

    assert v.feed_router_model("vertex_ai-language-models/gemini-2.5-flash") == (
        "vertex_ai/gemini-2.5-flash")
    assert v.feed_router_model("vertex_ai-language-models/vertex_ai/gemini-3.1-flash-lite") == (
        "vertex_ai/gemini-3.1-flash-lite")
    assert v.feed_router_model("vertex_ai/gemini-3.5-flash") == "vertex_ai/gemini-3.5-flash"
    assert v.feed_router_model("gemini/gemini-2.5-flash") is None


def test_a_poisoned_entry_is_skipped_never_fatal():
    """json.loads admits bare Infinity/NaN; a Decimal NaN COMPARISON raises
    and int(inf) overflows — one poisoned entry among 3,000 used to 500
    the whole sync, packaged fallback included."""
    rows = feed.parse_feed({
        "deepseek/ok": {"litellm_provider": "deepseek", "mode": "chat",
                        "input_cost_per_token": 1e-7},
        "bad/inf": {"litellm_provider": "bad", "mode": "chat",
                    "input_cost_per_token": float("inf"),
                    "max_input_tokens": float("inf")},
        "bad/nan": {"litellm_provider": "bad", "mode": "chat",
                    "output_cost_per_token": float("nan")},
    })
    by = {r.model: r for r in rows}
    assert by["deepseek/ok"].input_per_1m is not None
    assert by["bad/inf"].input_per_1m is None
    assert by["bad/inf"].context_window is None
    assert by["bad/nan"].output_per_1m is None


# ── The FEED READ is the only x60 (§6A.11a clause 5) ────────────────────────
#
# 🔴 **The trap this section exists for.** litellm prices transcription per
# SECOND. `task_catalog` (010) prices `transcribe` per MINUTE. The two tables
# hold the same price in different units ON PURPOSE, and exactly one piece of
# code is allowed to know it — the feed-read projection in `_feed_wire`.
#
# ⚠️ R8 earns its keep here. The conversion runs on a value psycopg read out
# of a NUMERIC(18, 10) column, and a hermetic fake would hand the projection
# a float and then agree with whatever came back.


def _declare(conn, model: str, task: str, invocation: str) -> None:
    """`feed.rows` covers DECLARED models only, so a fixture row needs a
    capability before the read will show it."""
    conn.execute(text(
        "INSERT INTO model_capability (model, task, invocation, streams) "
        "VALUES (:m, :t, :i, false) ON CONFLICT DO NOTHING"),
        {"m": model, "t": task, "i": invocation})


def _feed_row_for(client, model: str) -> dict:
    body = client.get("/catalog/models", headers=OP)
    assert body.status_code == 200, body.text
    return next(r for r in body.json()["feed"]["rows"] if r["model"] == model)


@pytestmark_db
def test_the_feed_read_serves_transcription_PER_MINUTE(client, db, vendor):
    """A per-second 0.0001 in the table reads as 0.006 on the wire.

    Drop the ``* Decimal(60)`` in ``_feed_wire`` and this test reports
    0.0001000000 against 0.006.
    """
    model = f"{vendor}/whisper"
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "whisper", mode="audio_transcription", task="transcribe",
            invocation="atranscription", per_second=Decimal("0.0001"),
            input_per_1m=None, output_per_1m=None, cached_per_1m=None,
        )], "github", datetime.now(UTC))
        _declare(conn, model, "transcribe", "atranscription")

    try:
        row = _feed_row_for(client, model)
    finally:
        with db.begin() as conn:
            conn.execute(text(
                "DELETE FROM model_capability WHERE model = :m"), {"m": model})

    # Decimal-exact: 0.0001 x 60 is 0.006, never 0.005999999999999999.
    assert Decimal(row["vendor_per_minute_usd"]) == Decimal("0.006")
    assert Decimal(row["vendor_per_minute_usd"]) == (
        Decimal("0.0001") * Decimal(60))
    # ⚠️ The per-SECOND number never crosses the wire. A browser that saw
    # both would have to choose, and the one it chose would be wrong.
    assert "vendor_per_second_usd" not in row


@pytestmark_db
def test_the_other_two_per_unit_prices_cross_VERBATIM(client, db, vendor):
    """`speak` and `image` already speak the task's own unit, so the read
    copies them. A x60 on either would be a plain error."""
    model = f"{vendor}/tts"
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "tts", mode="audio_speech", task="speak",
            invocation="aspeech", per_character=Decimal("0.000015"),
            per_image=Decimal("0.04"),
            input_per_1m=None, output_per_1m=None, cached_per_1m=None,
        )], "github", datetime.now(UTC))
        _declare(conn, model, "speak", "aspeech")

    try:
        row = _feed_row_for(client, model)
    finally:
        with db.begin() as conn:
            conn.execute(text(
                "DELETE FROM model_capability WHERE model = :m"), {"m": model})

    assert Decimal(row["vendor_per_character_usd"]) == Decimal("0.000015")
    assert Decimal(row["vendor_per_image_usd"]) == Decimal("0.04")
    assert row["vendor_per_minute_usd"] is None


@pytestmark_db
def test_an_unpriced_feed_row_serves_null_and_never_zero(client, db, vendor):
    """NULL means litellm does not know. A zero on this wire reads as "this
    vendor charges nothing", and somebody would price against it."""
    model = f"{vendor}/chatty"
    with db.begin() as conn:
        feed.sync(conn, [_row(vendor, "chatty")], "github", datetime.now(UTC))
        _declare(conn, model, "chat", "acompletion")

    try:
        row = _feed_row_for(client, model)
    finally:
        with db.begin() as conn:
            conn.execute(text(
                "DELETE FROM model_capability WHERE model = :m"), {"m": model})

    assert row["vendor_per_minute_usd"] is None
    assert row["vendor_per_character_usd"] is None
    assert row["vendor_per_image_usd"] is None


@pytestmark_db
def test_a_per_second_price_that_x60_CANNOT_FIT_serves_null(client, db, vendor):
    """🔴 The copy button must never be able to answer 500.

    `feed._per_unit` admits anything below 1E8 per second, so x60 reaches
    6E9 — and `model_profile.vendor_per_minute_usd` is NUMERIC(18, 10),
    which holds eight digits in front of the point. Serving the number
    anyway hands the console a value whose only use is the copy, and the
    copy would POST it and take an unhandled psycopg DataError.

    Unknown beats poisoned, which is the rule the parser already applies on
    the way in. The read applies the same rule on the way out.
    """
    model = f"{vendor}/absurd"
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "absurd", mode="audio_transcription", task="transcribe",
            invocation="atranscription",
            # Legal in the feed (below 1E8), fatal in the profile after x60.
            per_second=Decimal("99000000"),
            input_per_1m=None, output_per_1m=None, cached_per_1m=None,
        )], "github", datetime.now(UTC))
        _declare(conn, model, "transcribe", "atranscription")

    try:
        row = _feed_row_for(client, model)
    finally:
        with db.begin() as conn:
            conn.execute(text(
                "DELETE FROM model_capability WHERE model = :m"), {"m": model})

    assert row["vendor_per_minute_usd"] is None, (
        "a price the profile column cannot hold must read as unknown")

    # And the whole point: the copy the console would make is now harmless.
    body = {"model": model, "vendor_per_minute_usd":
            row["vendor_per_minute_usd"]}
    r = client.post("/catalog/profiles", headers=OP, json=body)
    assert r.status_code == 200, r.text
    with db.begin() as conn:
        conn.execute(text(
            "DELETE FROM model_profile WHERE model = :m"), {"m": model})


@pytestmark_db
def test_a_tiny_per_unit_price_crosses_as_FIXED_POINT(client, db, vendor):
    """🔴 `str(Decimal)` goes scientific below 1e-6, and `6.0E-9` is not a
    number an operator can read in a form box.

    These columns are NUMERIC(18, 10) precisely so a cheap model fits, so
    the small value is the expected case rather than the odd one. The
    console copies this string into the box and POSTs it back unchanged, so
    E-notation here would also be what we store.
    """
    model = f"{vendor}/tiny"
    with db.begin() as conn:
        feed.sync(conn, [_row(
            vendor, "tiny", mode="audio_speech", task="speak",
            invocation="aspeech",
            per_second=Decimal("0.0000000001"),
            per_character=Decimal("0.0000000060"),
            input_per_1m=None, output_per_1m=None, cached_per_1m=None,
        )], "github", datetime.now(UTC))
        _declare(conn, model, "speak", "aspeech")

    try:
        row = _feed_row_for(client, model)
    finally:
        with db.begin() as conn:
            conn.execute(text(
                "DELETE FROM model_capability WHERE model = :m"), {"m": model})

    for field in ("vendor_per_minute_usd", "vendor_per_character_usd"):
        assert "E" not in row[field].upper(), (
            f"{field} rendered as E-notation: {row[field]}")
    # Exact, and still the right number after the x60.
    assert Decimal(row["vendor_per_minute_usd"]) == Decimal("0.000000006")
    assert row["vendor_per_character_usd"] == "0.0000000060"


#: Every SPELLING of a literal sixty that could convert a unit.
#:
#: ⚠️ **A reviewer smuggled three conversions past the first version of this
#: fence**, which matched the exact text ``Decimal(60)`` alone:
#: ``Decimal("60") * x``, ``x * 60`` and ``x / 60`` all read green. Each
#: pattern below exists because one of those got through.
_SIXTY_SPELLINGS = (
    r"Decimal\(\s*[\"']?60[\"']?\s*\)",   # Decimal(60), Decimal("60")
    r"[*/]\s*60\b",                       # x * 60, x*60, x / 60, x/60
    r"\b60\s*\*",                         # 60 * x
)


def _sixty_sites(src: str) -> list[str]:
    """Code lines that spell a literal sixty, comments stripped.

    ⚠️ Comment stripping is naive — it cuts at the first ``#``, so a ``#``
    inside a string literal would truncate that line. That costs a false
    NEGATIVE on one line and never a false positive, and no line in this
    package puts a conversion after a quoted hash.
    """
    import re

    out = []
    for raw in src.splitlines():
        code = raw.split("#", 1)[0]
        if any(re.search(p, code) for p in _SIXTY_SPELLINGS):
            out.append(code.strip())
    return out


def test_the_sixty_fence_catches_every_spelling_it_claims_to():
    """The fence's own fence. A scan that silently stops matching is worse
    than no scan, because it reports green while the rule rots."""
    for smuggled in (
        'x = Decimal("60") * price',
        "x = Decimal('60')*price",
        "x = Decimal( 60 ) * price",
        "x = price * 60",
        "x = price*60",
        "x = price / 60",
        "x = price/60",
        "x = 60 * price",
    ):
        assert _sixty_sites(smuggled), f"the scan missed {smuggled!r}"

    # And it does not fire on innocent text.
    for innocent in (
        "context_window = 60000",
        "x = price * 600",
        "timeout = 3600",
        "# multiply the per-second price by 60 here",
    ):
        assert not _sixty_sites(innocent), f"false positive on {innocent!r}"


def test_only_the_feed_read_multiplies_a_PRICE_by_sixty():
    """🔴 The source-text half of "the x60 happens ONCE".

    A second conversion is the failure §6A.11a exists to prevent, and it is
    invisible in behaviour until a transcription bill is 60 or 3600 times the
    right number. Behaviour cannot show the ABSENCE of a conversion, so this
    names every site instead.

    ⚠️ **The Console holds TWO sixties, and they convert different things.**
    `_per_minute_wire` converts a PRICE (USD per second to USD per minute),
    which is §6A.11a's subject. `_SECONDS_PER_MINUTE` on the transcribe route
    converts a QUANTITY (seconds of audio to minutes billed), which §6A.10a
    owns and which this slice does not touch. Both are legitimate. A third is
    the bug.

    ⚠️ **This fence bounds SPELLINGS, not semantics, and says so on purpose.**
    A conversion hidden behind a name — ``SIXTY = 60`` and then ``x * SIXTY``
    — still passes, because the operand carries no literal. Nothing
    source-scanned can close that, and claiming otherwise would make the
    fence lie about its own reach. It catches the spellings a person actually
    writes, which is every one the reviewer tried.
    """
    import pathlib

    import customer_console

    #: Every legal sixty in the package, and what each one converts. A new
    #: entry needs a reason on this list, which is the point: the reason is
    #: what a reviewer checks, and "it is a price" is the one that fails.
    legal = {
        # The PRICE conversion (§6A.11a clause 5) — the feed read, once.
        "main.py": [
            "minutes = Decimal(per_second) * Decimal(60)",
            # The QUANTITY conversion (§6A.10a) — audio seconds to billed
            # minutes, on the transcribe route. A different number entirely.
            "_SECONDS_PER_MINUTE = Decimal(60)",
        ],
        # Minutes in twelve hours — a session TTL, and no money anywhere
        # near it. Found by widening this scan, and kept because it is
        # correct rather than because it was already there.
        "operator_sessions.py": [
            "DEFAULT_ABSOLUTE_TTL_MINUTES = 12 * 60",
        ],
        # Minutes to seconds, two times: the life of a sign-in code and the
        # life of a set-up ticket (OPC-PK-1b, task 7028). The rule values are
        # in minutes, and the row functions take seconds. No money is near.
        "operator_code.py": [
            "life_s=_CODE_LIFE_MINUTES * 60,",
            "life_s=_TICKET_LIFE_MINUTES * 60,",
        ],
    }

    pkg = pathlib.Path(customer_console.__file__).parent
    found = {
        path.name: sites
        for path in sorted(pkg.glob("*.py"))
        if (sites := _sixty_sites(path.read_text(encoding="utf-8")))
    }
    assert found == legal
