"""AROH-API-CONNECT (task 6361): Aroh renders the Zoho hosts of zoho.in.

Dewin's Zoho account is on zoho.in (Ishaan, 2026-12-16). The Aroh gateway env
holds the in hosts, and each one is on the allowlist of the Zoho source, so a
call to it is not refused as an untrusted host.
"""
from __future__ import annotations

import re
from pathlib import Path

from acb_common.settings import Settings
from gateway.crm_sources.zoho import auth

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "deploy" / "gcp" / "env" / "app.env.template"


def _lines() -> dict[str, str]:
    """The KEY=value lines of the template, with the comments left out."""
    out: dict[str, str] = {}
    for line in TEMPLATE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([A-Z][A-Z0-9_]*)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def test_the_template_holds_the_zoho_in_hosts():
    env = _lines()
    assert env["ZOHO_ACCOUNTS_URL"] == "https://accounts.zoho.in"
    assert env["ZOHO_API_DOMAIN"] == "https://www.zohoapis.in"
    assert env["ZOHO_REGION"] == "in"


def test_each_in_host_is_on_the_allowlist_of_the_zoho_source():
    env = _lines()
    # Neither call raises UntrustedHost.
    assert auth.check_accounts_server(env["ZOHO_ACCOUNTS_URL"])
    assert auth.check_api_domain(env["ZOHO_API_DOMAIN"])


def test_the_three_names_are_settings_fields_that_the_gateway_reads():
    fields = set(Settings.model_fields)
    assert {"zoho_accounts_url", "zoho_api_domain", "zoho_region"} <= fields


def test_the_zoho_client_names_stay_the_crm_names():
    env = _lines()
    assert env["CRM_ZOHO_CLIENT_ID"] == "{{secret?:zoho-client-id}}"
    assert env["CRM_ZOHO_CLIENT_SECRET"] == "{{secret?:zoho-client-secret}}"
