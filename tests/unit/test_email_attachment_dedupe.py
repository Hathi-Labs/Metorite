"""Attachment inserts must dedupe on a real key.

A bare ``ON CONFLICT DO NOTHING`` on email_attachments was dead code: the only
unique constraint was the primary key on a freshly generated ``id``, so it never
fired and every re-hydration re-inserted the same files. Migration 88 added
UNIQUE (message_id, provider_attachment_id).

Task 5779: that key never matched for Gmail, because Gmail gives a new
``attachmentId`` on each fetch. Migration 660 adds ``provider_part_id`` and
its partial unique index. Both insert sites now run the ONE upsert of
``email_ingestion.persist``, which keys on the part and adopts a legacy row.
``test_email_attachment_part_key_r8.py`` proves the behaviour on Postgres.
Here we guard the call sites, which is what regressed before.
"""
from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]

_INSERT_SITES = [
    _ROOT / "apps/services/email_ingestion/email_ingestion/persist.py",
    _ROOT / "apps/services/gateway/gateway/routes/email/transport/messages.py",
]


def _attachment_insert_blocks(src: str) -> list[str]:
    """Every `INSERT INTO email_attachments ... ` statement in a source file,
    up to the closing triple-quote of its SQL string."""
    return [m.group(0) for m in
            re.finditer(r"INSERT INTO email_attachments.*?\"\"\"", src, re.S)]


def test_one_attachment_insert_keyed_on_the_part() -> None:
    blocks = [b for p in _INSERT_SITES
              for b in _attachment_insert_blocks(p.read_text(encoding="utf-8"))]
    assert len(blocks) == 1, f"expected ONE attachment insert, found {len(blocks)}"
    block = blocks[0]
    assert "provider_part_id" in block
    assert "ON CONFLICT (message_id, provider_attachment_id)" not in block
    assert block.rstrip('"').rstrip().endswith("ON CONFLICT DO NOTHING")


def test_migration_88_creates_the_unique_index() -> None:
    mig = (_ROOT / "infra/postgres/88_email_attachments_dedupe.sql").read_text(
        encoding="utf-8"
    )
    assert "CREATE UNIQUE INDEX IF NOT EXISTS" in mig
    assert "email_attachments_message_provider_uq" in mig
    assert "(message_id, provider_attachment_id)" in mig
    # Must dedupe existing rows before adding the constraint, or the index build
    # fails on any account that already has duplicates.
    assert "DELETE FROM email_attachments" in mig
