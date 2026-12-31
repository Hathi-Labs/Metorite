"""DIG-6 (task 5257): each synced store has an entry in the health check.

Spec: ``project-docs/specs/email_app_master_plan.md`` §24.5 and §24.8. Code:
``gateway/mail_health.STORES``, the one registry of the DIG-2 job.

* :data:`SYNCED` is the closed list of synced stores, each with the code that
  fills it. A new synced store adds a line here.
* :data:`PENDING` holds a store that a later slice of task 5257 registers. A
  store must be in exactly one of ``STORES`` and ``PENDING``.
* The scan reads each module name of ``apps/services`` that holds ``sync`` or
  ``mirror``. Each one must map to a store of :data:`SYNCED`, or to a reason
  in :data:`NOT_A_STORE`. So a new sync module with no entry fails.

R7: delete ``CRM`` from ``STORES`` and ``test_each_synced_store_is_registered_or_pending``
fails. Add ``"crm"`` to ``PENDING`` and ``test_pending_holds_no_registered_store``
fails. Add ``gateway/gateway/foo_sync.py`` and ``test_each_sync_module_maps_to_a_store``
fails. Hermetic: no database.
"""

from __future__ import annotations

from pathlib import Path

from gateway import mail_health as mh

_SERVICES = Path(__file__).resolve().parents[2] / "apps" / "services"

#: The closed list of synced stores: the key, then the paths under
#: ``apps/services`` of the code that fills the store.
SYNCED: dict[str, tuple[str, ...]] = {
    "mail": ("email_ingestion/email_ingestion/post_sync.py",
             # The Hard resync empties the store and starts its fill again.
             "email_ingestion/email_ingestion/hard_resync.py",
             "gateway/gateway/routes/email/transport/sync.py"),
    "crm": ("gateway/gateway/crm_sync", "gateway/gateway/routes/crm/sync.py",
            "gateway/gateway/routes/crm/sync_zoho.py"),
    "calendar": ("gateway/gateway/calendar_sync",),
    "zoho_books": ("gateway/gateway/connections/api/zoho_books.py",
                   "gateway/gateway/datasets/fetch.py"),
    "salesforce": ("gateway/gateway/crm_sync/salesforce_mirror.py",
                   "gateway/gateway/crm_sync/salesforce_mirror_read.py",
                   "gateway/gateway/routes/integrations_salesforce_mirror.py"),
}

#: A store that a later slice of task 5257 registers. Delete its line in the
#: slice that adds it to ``STORES``.
PENDING: dict[str, str] = {}

#: A module whose name holds ``sync`` or ``mirror`` and that fills no store of
#: :data:`SYNCED`, with the reason.
NOT_A_STORE: dict[str, str] = {
    "gateway/gateway/kb_sync": (
        "The Knowledge sync copies the file tree and the access of a file source, "
        "not records with fields. Section 24.7 does not name it for DIG-6. A spec "
        "decision adds it to SYNCED."),
    "gateway/gateway/github_sync.py": (
        "It writes the facts of a pull request onto a task reference. Section 24.7 "
        "does not name GitHub for DIG-6. A spec decision adds it to SYNCED."),
    "gateway/gateway/failures/sync.py": (
        "It makes board tasks from the failure store of Metorite. It copies no "
        "outside source."),
    "whatsapp_ingestion/whatsapp_ingestion/post_sync.py": (
        "A hook list of the WhatsApp receiver. Section 24.7 does not name WhatsApp "
        "for DIG-6. A spec decision adds it to SYNCED."),
    "orchestrator/orchestrator/mirror_tools.py": (
        "The chat tools that read the Salesforce copy. They write no row."),
    "gateway/gateway/routes/foreman_sync.py": (
        "The call of the Foreman (FORGE-4). A machine reports its own state and takes "
        "its start orders. It copies no outside source."),
}


def _sync_modules() -> set[str]:
    """Each package or module under ``apps/services`` whose name holds
    ``sync`` or ``mirror``. A file inside a package that maps counts as its
    package, unless it maps by its own path."""
    known = {p for paths in SYNCED.values() for p in paths} | set(NOT_A_STORE)
    out: set[str] = set()
    for path in _SERVICES.rglob("*"):
        rel = path.relative_to(_SERVICES).as_posix()
        parts = rel.split("/")
        if "tests" in parts or "__pycache__" in parts or "node_modules" in parts:
            continue
        name = path.stem if path.suffix == ".py" else path.name
        if not (path.is_dir() or path.suffix == ".py"):
            continue
        if "sync" not in name and "mirror" not in name:
            continue
        if rel in known or not any(rel.startswith(k + "/") for k in known):
            out.add(rel)
    return out


def test_each_synced_store_is_registered_or_pending() -> None:
    for store in SYNCED:
        assert (store in mh.STORES) != (store in PENDING), (
            f"{store}: add it to mail_health.STORES, or to PENDING with its slice")


def test_pending_holds_no_registered_store() -> None:
    both = set(PENDING) & set(mh.STORES)
    assert not both, f"{both} is registered: delete its PENDING line"
    assert set(PENDING) <= set(SYNCED)
    assert all("task 5257" in why for why in PENDING.values())


def test_each_registered_store_is_a_synced_store() -> None:
    assert set(mh.STORES) <= set(SYNCED)
    for key, store in mh.STORES.items():
        assert store.key == key
        assert [k for k, _ in store.checks()] == list(store.rules())


def test_each_sync_module_maps_to_a_store() -> None:
    known = {p for paths in SYNCED.values() for p in paths} | set(NOT_A_STORE)
    unmapped = sorted(_sync_modules() - known)
    assert not unmapped, (
        f"{unmapped}: map each one to a store of SYNCED, or give a reason in NOT_A_STORE")


def test_each_mapped_path_exists() -> None:
    for rel in [p for paths in SYNCED.values() for p in paths] + list(NOT_A_STORE):
        assert (_SERVICES / rel).exists(), f"{rel} is gone: repair the map"


def test_the_crm_store_reads_the_source_of_the_sync_engine() -> None:
    from gateway.crm_sync import engine

    assert set(mh.CRM_ID_FORMS) == {engine.EXT_SOURCE}


def test_the_calendar_store_reads_the_rows_and_providers_of_the_sync() -> None:
    from gateway.calendar_sync import connections, provider

    assert set(mh.CAL_ID_FORMS) == set(connections.SOURCES.values())
    assert mh._cal_extra()["untitled"] == provider.UNTITLED


def test_the_salesforce_store_reads_the_source_and_the_id_form_of_the_mirror() -> None:
    import re

    from gateway.crm_sources.salesforce import soql
    from gateway.crm_sync import salesforce_mirror as sm

    assert mh.SALESFORCE == sm.EXT_SOURCE
    for ok in ("001A00000000000000", "001A00000000000"):
        assert re.match(mh.SF_ID_FORM, ok) and soql.RECORD_ID.fullmatch(ok)
    assert not re.match(mh.SF_ID_FORM, "001A0000000000000")
    assert mh._sf_run_extra()["lock"] == sm.LOCK_KEY
