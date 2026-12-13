"""FORGE-W10 (task 6154): the ``accounts`` list that the Foreman sends (hermetic).

Spec: ``project-docs/specs/metorite_forge.md`` §4.2 and §14.2 FORGE-W10. The Foreman builds the list in
``apps/connectors/foreman/src/accountwire.mjs``. Metorite already takes and stores it (FLEET-8:
``BoxHealthIn.accounts``), so this slice adds no column and no flag. This file runs the JS builder and
feeds its output to the gateway model, so the two halves cannot drift.

**The mutations (R7).** ``J`` is ``accountwire.mjs``.

* A1. ``J`` adds a ``name`` key to the item. ``test_the_item_is_accepted_and_holds_no_name``.
* A2. ``J`` puts the full address in the id. ``test_the_item_is_accepted_and_holds_no_name``.
* A3. ``J`` stops mapping a signed-out CLI to an empty list. ``test_signed_out_is_an_empty_list``.
* A4. FORGE-W10b: ``J`` sends two characters, the upper case or ``@`` as ``initial``.
  ``test_the_initial_is_one_character_and_the_gateway_takes_it``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_auth import agent_oauth
from gateway.routes import foreman_sync

_REPO = Path(__file__).resolve().parents[2]
_FOREMAN = _REPO / "apps" / "connectors" / "foreman"
_NODE = shutil.which("node")

pytestmark = pytest.mark.skipif(_NODE is None, reason="node is not installed")

_GOOD = {
    "instance": "0123456789abcdef", "machine": "0123456789abcdef" * 2, "foreman_version": "0.4.0",
    "agents": [], "folders": [{"label": "Work", "project_id": str(uuid.uuid4())}], "jobs": [],
}
#: A synthetic person: no real name in a test.
_LOCAL = "quillon"
_ADDRESS = f"{_LOCAL}.example@private-company.example"


def _build(account: dict[str, Any] | None) -> Any:
    script = ("import { accountsOf } from './src/accountwire.mjs';"
              "process.stdout.write(JSON.stringify(accountsOf(JSON.parse(process.argv[1]))));")
    done = subprocess.run(
        [_NODE, "--input-type=module", "-e", script, json.dumps(account)],
        cwd=_FOREMAN, capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)


def _signed(**over: Any) -> dict[str, Any]:
    return {"found": True, "signedIn": "yes", "name": _ADDRESS, "plan": "max", **over}


def test_the_item_is_accepted_and_holds_no_name() -> None:
    usage = {"fiveHour": {"percent": 12.5, "resetsAt": "2026-12-13T10:00:00Z"},
             "weekly": {"percent": 47, "resetsAt": "2026-12-18T00:00:00Z"}}
    for account in (_signed(), _signed(usage=usage), _signed(plan=None, name=None)):
        accounts = _build(account)
        assert isinstance(accounts, list) and len(accounts) == 1
        assert agent_oauth.box_accounts_ok(accounts)
        body = foreman_sync.ForemanSyncIn(**_GOOD, accounts=accounts)
        assert body.accounts is not None and body.accounts[0].live is True
        text = json.dumps(accounts)
        assert set(accounts[0]) == set(agent_oauth.BOX_ACCOUNT_KEYS)
        for secret in (_LOCAL, "private-company", "@"):
            assert secret not in text
    assert _build(_signed(usage=usage))[0]["weekly_pct"] == 47


def test_signed_out_is_an_empty_list() -> None:
    assert _build(_signed(signedIn="no")) == []
    assert agent_oauth.box_accounts_ok([])


def test_an_unknown_state_sends_no_list() -> None:
    assert _build(_signed(signedIn="unknown")) is None
    assert _build({"found": False, "signedIn": "unknown"}) is None
    assert _build(None) is None


def test_the_initial_is_one_character_and_the_gateway_takes_it() -> None:
    """FORGE-W10b (task 6154). ``initial`` is the first character of the
    address in lower case, one letter or digit, else null. The gateway model
    and the one rule take each value that the builder makes."""
    cases = {_ADDRESS: "q", "Zed@x.example": "z", "9lives@x.example": "9",
             "@x.example": None, "_a@x.example": None, "\u00c9l@x.example": None}
    for name, want in cases.items():
        accounts = _build(_signed(name=name))
        assert accounts[0]["initial"] == want, name
        assert agent_oauth.box_accounts_ok(accounts)
        body = foreman_sync.ForemanSyncIn(**_GOOD, accounts=accounts)
        assert body.accounts is not None and body.accounts[0].initial == want
        for secret in (_LOCAL, "private-company", "x.example", "@"):
            assert secret not in json.dumps(accounts), (name, secret)
