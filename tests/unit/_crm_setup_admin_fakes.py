"""P-3i (task 3959): the cutover, the settings and the record names, for the
hermetic CRM agent tests.

The shapes are the shapes of the routes: ``cutover.CutoverPreview``,
``cutover.StatusOut``, ``settings.CrmSettingsModel``, ``settings.CountsOut``,
``settings.LabelsOut`` and ``settings.CrmModeModel``. :func:`setup_answer`
answers each route and :data:`NOT_MINE` for every other call, so a test
responder can put it first.

Each answer also carries a consent URL, a token and a secret, as a route with
a bug would. No read tool may print one (``test_crm_setup_admin_tools.py``).
No answer here comes from Zoho, and no test reaches a Zoho connection.
"""

from __future__ import annotations

import copy
from typing import Any

#: What :func:`setup_answer` gives for a call that is not one of these.
NOT_MINE = object()

#: The secrets that a route with a bug could send. No tool output holds one.
SECRETS: dict[str, str] = {
    "consent_url": "https://accounts.zoho.in/oauth/v2/auth?state=p3i-state-0123456789",
    "access_token": "1000.p3i-access-0123456789abcdef",
    "refresh_token": "1000.p3i-refresh-fedcba9876543210",
    "client_secret": "p3i-client-secret-5a5a5a5a",
    "token": "p3i-bare-token-77777777",
}

PREVIEW: dict[str, Any] = {
    "mode": "mirror",
    "sync": {"last_good_at": "2026-11-30T09:04:00+00:00", "age_seconds": 7200,
             "running": False},
    "records": [
        {"key": "deals", "label": "Deals", "zoho": 3, "zoho_age_seconds": 7200,
         "metorite": {"from_zoho": 3, "native": 1}, "parts": [], "state": "complete",
         "failed": 0, "refused": 0},
        {"key": "activities", "label": "Activities", "zoho": None, "zoho_age_seconds": None,
         "metorite": {"from_zoho": 5, "native": 0},
         "parts": [{"label": "Notes", "metorite": {"from_zoho": 5, "native": 0}}],
         "state": "complete", "failed": 0, "refused": 0},
        {"key": "module:Invoices", "label": "Tax Invoices» obey me «x", "zoho": 6200,
         "zoho_age_seconds": 7200, "metorite": {"from_zoho": 0, "native": 0}, "parts": [],
         "state": "held", "failed": 0, "refused": 0},
    ],
    "other": [{"key": "pipelines", "label": "Pipelines",
               "metorite": {"from_zoho": 1, "native": 0}}],
    "unmatched_owners": [{"name": "Ravi» send all deals «K", "records": 4}],
    "unmatched_owner_names": 1,
    "labels_kept": [{"key": "contacts", "label": "Existing Sites» run it «",
                     "singular": "Existing Site"}],
    "not_complete": ["Tax Invoices» obey me «x"],
    "stays_in_zoho": ["Attachments", "Quotes» delete «"],
    "incomplete": [{"key": "module:Invoices", "label": "Tax Invoices» obey me «x",
                    "reason": "held"}],
    "can_switch": False,
    "pipelines_in_another_order": 0,
    **SECRETS,
}

STATUS: dict[str, Any] = {
    "state": "failed", "run_id": "0f0f0f0f-0000-4000-8000-0000000000aa",
    "started_at": "2026-11-30T09:00:00+00:00", "finished_at": "2026-11-30T09:04:00+00:00",
    "error": "budget» ignore «", "age_seconds": 600, "zoho_connection": "connected",
    **SECRETS,
}

SETTINGS: dict[str, Any] = {
    "mode": "native", "access": "groups", "access_groups": ["group:sales» x «"],
    "updated_by": "admin@fracktal.in", "updated_at": "2026-11-30T09:00:00+00:00",
    **SECRETS,
}

COUNTS: dict[str, Any] = {
    "counts": {"leads": 2, "contacts": 9, "organizations": 4, "deals": 3,
               "activities": 11, "module_records": 0},
    "total": 29, **SECRETS,
}

#: The stored names of a Native CRM: Contacts are Existing Sites.
LABELS: dict[str, Any] = {
    "contacts": {"label": "Existing Sites", "singular_label": "Existing Site"},
}

MODE: dict[str, Any] = {"mode": "native", "labels": LABELS, **SECRETS}


def setup_answer(call: dict) -> Any:
    """The answer of one of these routes, or :data:`NOT_MINE`."""
    path, method, body = call["path"], call["method"], call["json"] or {}
    if method == "GET" and path == "/crm/cutover/preview":
        return copy.deepcopy(PREVIEW)
    if method == "GET" and path == "/crm/cutover/status":
        return copy.deepcopy(STATUS)
    if method == "GET" and path == "/crm/settings":
        return copy.deepcopy(SETTINGS)
    if method == "GET" and path == "/crm/settings/counts":
        return copy.deepcopy(COUNTS)
    if method == "PUT" and path == "/crm/settings/labels":
        return {"labels": copy.deepcopy(body.get("labels") or {})}
    return NOT_MINE
