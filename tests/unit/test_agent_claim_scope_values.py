"""SW-45: the odd values of ``AGENT_CLAIM_SCOPE_MODES``, one row each.

``agent_oauth.claim_scope_mode`` shares its parser with
``page_org_check.mode_for``. This table holds the answer of each odd value as a
literal, so a change for the other flag cannot move the claim scope.

Mutations. Each one turns a row red: the first pair of an organization wins,
``*`` wins over an exact id, an id with no dashes counts, a mode outside the
list counts, or the parser stops at an entry that it does not know.
"""
from __future__ import annotations

from typing import Any

import pytest
from acb_auth.agent_oauth import claim_scope_mode
from acb_common import get_settings

ORG = "aaaaaaaa-1111-4111-8111-111111111111"
OTHER = "bbbbbbbb-2222-4222-8222-222222222222"

#: The value of the flag, the organization that asks, and the answer.
ROWS: dict[str, tuple[Any, Any, str]] = {
    "empty": ("", ORG, "off"),
    "None": (None, ORG, "off"),
    "only spaces": ("   ", ORG, "off"),
    "only commas": (" , ,, ", ORG, "off"),
    "an unknown state": (f"{ORG}=block", ORG, "off"),
    "a state of the other flag": (f"{ORG}=log", ORG, "off"),
    "an unknown state falls to the star": (f"{ORG}=block,*=warn", ORG, "warn"),
    "an empty state": (f"{ORG}=", ORG, "off"),
    "a star alone": ("*", ORG, "off"),
    "a star with a state": ("*=refuse", ORG, "refuse"),
    "a star two times": ("*=refuse,*=warn", ORG, "warn"),
    "one organization two times": (f"{ORG}=refuse,{ORG}=warn", ORG, "warn"),
    "the second state is unknown": (f"{ORG}=refuse,{ORG}=block", ORG, "refuse"),
    "an exact id before the star": (f"{ORG}=warn,*=refuse", ORG, "warn"),
    "an exact id after the star": (f"*=refuse,{ORG}=warn", ORG, "warn"),
    "an exact off under the star": (f"*=refuse,{ORG}=off", ORG, "off"),
    "the star for each other one": (f"{ORG}=warn,*=refuse", OTHER, "refuse"),
    "another organization": (f"{OTHER}=refuse", ORG, "off"),
    "capitals in the value": (f"{ORG.upper()}=REFUSE", ORG, "refuse"),
    "capitals in the question": (f"{ORG}=refuse", ORG.upper(), "refuse"),
    "spaces around each part": (f"  {ORG}  =  warn  ,  *  =  refuse  ", ORG, "warn"),
    "spaces around the question": (f"{ORG}=warn", f"  {ORG} ", "warn"),
    "no equals sign": (ORG, ORG, "off"),
    "a colon": (f"{ORG}:refuse", ORG, "off"),
    "two equals signs": (f"{ORG}=warn=refuse", ORG, "off"),
    "two equals signs together": (f"{ORG}==refuse", ORG, "off"),
    "empty parts": (f",,{ORG}=refuse,,", ORG, "refuse"),
    "no organization": ("=refuse", ORG, "off"),
    "a bad part before a good one": (f"acme=warn,nonsense,{ORG}=refuse", ORG, "refuse"),
    "a name and no UUID": ("acme=refuse", "acme", "off"),
    "an id with no dashes": (f"{ORG.replace('-', '')}=refuse", ORG, "off"),
    "an id in braces": (f"{{{ORG}}}=refuse", ORG, "off"),
    "no one asks": ("*=refuse", None, "off"),
    "an empty question": ("*=refuse", "", "off"),
    "a question that is no UUID": ("*=refuse", "acme", "off"),
    "a number asks": ("*=refuse", 7, "off"),
}


@pytest.mark.parametrize("row", ROWS)
def test_an_odd_value_has_one_answer(monkeypatch: pytest.MonkeyPatch, row: str) -> None:
    value, organization, answer = ROWS[row]
    monkeypatch.setattr(get_settings(), "agent_claim_scope_modes", value, raising=False)
    assert claim_scope_mode(organization) == answer
