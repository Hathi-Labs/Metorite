"""Shared facts of migration 550, the acb_definer lookups (AROH-1c, task 4416).

Migration 550 moves the 9 cross-tenant SECURITY DEFINER lookups to the NOLOGIN
role ``acb_definer``, and gives that role one ``USING (true)`` SELECT policy on
each table they read. So the lookups work where no role has BYPASSRLS (Cloud
SQL), with FORCE RLS still on.

Two things in other suites need this module:

* A suite that finds "its" migration by CONTENT (``FUNCTION public.<fn>``)
  now finds two files, its own and 550. :func:`is_definer_migration` lets it
  skip 550, and each later file that replaces a lookup.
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

#: The cross-tenant lookups that a LATER migration adds in the steps of 550,
#: each with the tables that it reads through a policy of 550. A new one joins
#: this list, or ``test_definer_lookups.py`` fails. Its file holds
#: ``SET ROLE acb_definer`` and is found by content, never by number (R1).
LATER_LOOKUPS: dict[str, tuple[str, ...]] = {
    # WS-WB WB-1b (task 4634): the verified org numbers of a WhatsApp
    # Business Account, for an account event of the webhook.
    "wa_org_accounts_for_waba_id(text)": ("wa_accounts",),
    # STU-O1 (task 1506): the live public door of a token hash, for the
    # public door of the gateway. Its table is new, so its file adds the
    # policy too (LATER_POLICY_TABLES).
    "public_door_for_token(text)": ("public_doors",),
}

#: The lookups of 550 that a LATER file replaces as ``acb_definer``. A replay of
#: 550 puts the old body back, so :func:`reapply` runs that file after it.
REPLACED_LOOKUPS: tuple[str, ...] = (
    # WN-10 (task 7171): the bot sees no link of the number of a company.
    "whatsapp_member_links_for_phone(text)",
    "whatsapp_member_link_for_code(text,text)",
)

#: The tables whose ``<table>_definer_read`` policy and ``SELECT`` grant a
#: LATER lookup file adds, in the shape of 550 step 4 and step 5. A table of
#: 550 never joins this list.
LATER_POLICY_TABLES: tuple[str, ...] = ("public_doors",)

#: Every lookup that ``acb_definer`` owns.
ALL_LOOKUPS: dict[str, tuple[str, ...]] = {**LOOKUPS, **LATER_LOOKUPS}

#: The tables with a ``<table>_definer_read`` policy.
POLICY_TABLES: tuple[str, ...] = tuple(sorted({t for ts in LOOKUPS.values() for t in ts}))

#: The tables that acb_definer may SELECT: the policy tables, and
#: failure_config, which failure_org_band reads and which has no RLS.
SELECT_TABLES: tuple[str, ...] = (*POLICY_TABLES, "failure_config")

#: Every table with a ``<table>_definer_read`` policy in the catalog: those of
#: 550 and those of a later file.
ALL_POLICY_TABLES: tuple[str, ...] = tuple(sorted({*POLICY_TABLES, *LATER_POLICY_TABLES}))

#: Every table that acb_definer may SELECT in the catalog.
ALL_SELECT_TABLES: tuple[str, ...] = (*SELECT_TABLES, *LATER_POLICY_TABLES)


def is_definer_migration(path: Path) -> bool:
    """True for migration 550, and for a later file that replaces a lookup of it."""
    return MARKER in path.read_text(encoding="utf-8") or path in later_migrations()


def definer_migration() -> Path:
    """Migration 550, found by content."""
    hits = [p for p in sorted(_LADDER.glob("*.sql")) if MARKER in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, f"expected one acb_definer migration, found {hits}"
    return hits[0]


def later_migrations() -> list[Path]:
    """The files after 550 that create a lookup of :data:`LATER_LOOKUPS`, or replace
    one of :data:`REPLACED_LOOKUPS`, in ladder order. Found by content."""
    names = [sig.split("(", 1)[0] for sig in (*LATER_LOOKUPS, *REPLACED_LOOKUPS)]
    hits = []
    for p in sorted(_LADDER.glob("*.sql"), key=lambda q: int(q.name.split("_", 1)[0])
                    if q.name.split("_", 1)[0].isdigit() else -1):
        sql = p.read_text(encoding="utf-8")
        if "SET ROLE acb_definer" in sql and MARKER not in sql and any(
                f"FUNCTION public.{n}(" in sql for n in names):
            hits.append(p)
    return hits


def reapply(admin_engine: Any) -> None:
    """Run migration 550 again on *admin_engine*, and then each later lookup
    file, as the ladder would after an older file. Each statement is
    idempotent."""
    with admin_engine.connect() as c:
        with c.connection.dbapi_connection.cursor() as cur:
            for path in (definer_migration(), *later_migrations()):
                cur.execute(path.read_text(encoding="utf-8"))
        c.connection.dbapi_connection.commit()
