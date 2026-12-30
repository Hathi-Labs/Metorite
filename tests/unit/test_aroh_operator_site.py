"""OPC-PK-2d (task 7042): the operator site of the Aroh Caddy file.

Spec: ``project-docs/specs/operator_passkey_signin.md`` §8.3 and §14.1, line 57.
The console app reads the address of the caller from ``X-Real-IP`` only. So the
operator site sets it to the address of the connection, as the api site does.

The Metorite file is the other half of the slice, and
``test_caddy_auth_gate.py`` guards it.
"""
from __future__ import annotations

from tests.unit.test_forms_host import CADDY_GCP, _caddy_site

LINE = "header_up X-Real-IP {remote_host}"
PROXY = "reverse_proxy 127.0.0.1:3002 127.0.0.1:13002 {"


def _block(lines: list[str], first: str) -> list[str]:
    """The lines of one block of a site, from its first line to its own brace."""
    out: list[str] = []
    depth = 0
    for line in lines[lines.index(first):]:
        depth += line.count("{") - line.count("}")
        out.append(line)
        if depth == 0:
            return out
    raise AssertionError(f"the block {first!r} has no end")


def test_the_operator_site_sets_the_address_of_the_caller() -> None:
    site = _caddy_site(CADDY_GCP, "operator.{{BASE}}")
    assert [ln for ln in site if "x-real-ip" in ln.lower()] == [LINE]
    # The line is inside the one proxy block, so each upstream gets it.
    assert [ln for ln in site if ln.startswith("reverse_proxy ")] == [PROXY]
    assert LINE in _block(site, PROXY)
