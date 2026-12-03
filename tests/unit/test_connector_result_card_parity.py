"""WS-54 IN-9b: the Python model and the browser model make the same card.

The cases are in ``tests/fixtures/connector_result_card_cases.json``. The
vitest ``connectResult.parity.test.ts`` reads the same file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from acb_common.connector_result_card import chat_line, result_card

_CASES = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/connector_result_card_cases.json").read_text(
        encoding="utf-8"
    )
)["cases"]


@pytest.mark.parametrize("case", _CASES, ids=[c["name"] for c in _CASES])
def test_the_card_matches_the_shared_case(case: dict) -> None:
    card = result_card(case["provider"], apps=case["apps"], templates=case["templates"])
    want = case["expect"]
    if want == "null":
        assert card is None
        return
    assert card is not None
    assert card["label"] == want["label"]
    assert card["works_now"]["apps"] == want["apps"]
    assert card["templates"] == want["templates"]
    assert card["works_now"]["mira"] == want["mira"]
    assert card["build_offer"] is want["build_offer"]
    # P3: the chat line never says that no chat tool uses it.
    assert "No app or chat tool" not in chat_line(card)
