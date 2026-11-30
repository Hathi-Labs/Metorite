"""Shared facts of migration 550, the acb_definer lookups (AROH-1c, task 4416).

Migration 550 moves the 9 cross-tenant SECURITY DEFINER lookups to the NOLOGIN
role ``acb_definer``, and gives that role one ``USING (true)`` SELECT policy on
each table they read. So the lookups work where no role has BYPASSRLS (Cloud
SQL), with FORCE RLS still on.

Two things in other suites need this module:

* A suite that finds "its" migration by CONTENT (``FUNCTION public.<fn>``)
  now finds two files, its own and 550. :func:`is_definer_migration` lets it
  skip 550.
* A suite that replays its old migration puts the old guard back on a
  function that ``acb_definer`` owns. The lookup then answers NULL, as on a
  box with no bypass. :func:`reapply` runs 550 again after the replay, as the
  ladder order does.

Fences: ``tests/unit/test_definer_lookups.py`` (hermetic) and
``tests/unit/test_definer_lookups_r8.py`` (R8).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

_LADDER = Path(__file__).resolve().parents[2] / "infra" / "postgres"

#: The text that only migration 550 holds. Found by content, never by number (R1).
MARKER = "CREATE ROLE acb_definer"

ROLE = "acb_definer"

#: The 9 lookups, each with the tables that it reads through its policy.
LOOKUPS: dict[str, tuple[str, ...]] = {
    "chat_session_exists(text)": ("chat_session",),
    "wa_account_for_phone_number_id(text)": ("wa_accounts",),
    "whatsapp_member_links_for_phone(text)": ("whatsapp_member_links",),
    "whatsapp_member_link_for_code(text,text)": ("whatsapp_member_links",),
    "github_installation_org(bigint)": ("integration_connections",),
    "email_gmail_grant_shared(text,uuid)": ("email_accounts", "integration_connections"),
    "kb_google_drive_grant_shared(text,uuid)": ("integration_connections",),
    "notes_meeting_org(uuid)": ("meeting",),
    "failure_org_band(text)": ("failure_org_days",),
}

#: The tables with a ``<table>_definer_read`` policy.
POLICY_TABLES: tuple[str, ...] = tuple(sorted({t for ts in LOOKUPS.values() for t in ts}))

#: The tables that acb_definer may SELECT: the policy tables, and
#: failure_config, which failure_org_band reads and which has no RLS.
SELECT_TABLES: tuple[str, ...] = (*POLICY_TABLES, "failure_config")


def is_definer_migration(path: Path) -> bool:
    """True for migration 550."""
    return MARKER in path.read_text(encoding="utf-8")


def definer_migration() -> Path:
    """Migration 550, found by content."""
    hits = [p for p in sorted(_LADDER.glob("*.sql")) if is_definer_migration(p)]
    assert len(hits) == 1, f"expected one acb_definer migration, found {hits}"
    return hits[0]


def reapply(admin_engine: Any) -> None:
    """Run migration 550 again on *admin_engine*, as the ladder would after an
    older file. Each statement is idempotent."""
    with admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(definer_migration().read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()
