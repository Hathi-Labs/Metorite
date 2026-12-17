"""WS-54 IN-9: the model of the result card after a connect (task 3172).

Code: ``packages/acb_common/acb_common/connector_result_card.py``. No database.
The card reads its rows from the connector list (IN-11), so the first test
walks the whole list and holds the one rule: the build offer is the opposite
of ``built_in_app_shows_data``.
"""

from __future__ import annotations

from pathlib import Path

from acb_common import connector_list as cl
from acb_common.connector_result_card import (
    MAX_APPS,
    MAX_NAME,
    MAX_TEMPLATES,
    chat_line,
    result_card,
)

_SRC = (
    Path(__file__).resolve().parents[2] / "packages/acb_common/acb_common/connector_result_card.py"
).read_text(encoding="utf-8")


def test_each_row_of_the_list_has_a_card_and_the_offer_follows_the_row() -> None:
    for row in cl.connector_rows():
        card = result_card(row["id"])
        assert card is not None and card["label"] == row["label"]
        # API-4: the chat reads an ``api:`` row, and no app reads it yet.
        offer = (cl.chat_reads(row) and not row["built_in_app_shows_data"]
                 and not row["id"].startswith("api:"))
        assert card["build_offer"] is offer, row["id"]
        assert card["chat_reads"] is cl.chat_reads(row), row["id"]
        assert card["works_now"]["unlocks"] == row["unlocks"]


def test_an_api_row_that_the_chat_reads_says_so_and_offers_no_build() -> None:
    """API-4 (``api_connections.md`` §2.4). The chat reads Zoho Books with the
    shared API tools, behind the same flag that shows the card. No app reads
    the connection yet (a Studio action comes with TOF-5a), so the card offers
    no build."""
    card = result_card("api:zoho_books")
    assert card is not None and card["chat_reads"] is True
    assert card["build_offer"] is False
    assert card["works_now"]["mira"] == "Mira can now use Zoho Books when you ask."
    line = chat_line(card)
    assert "Next step" not in line and "build an app" not in line
    assert line.startswith("Zoho Books is connected.")
    # Only an api: row carries the switch. Every other row reads as true.
    for row in cl.connector_rows():
        assert (cl.CHAT_READS in row) is row["id"].startswith("api:"), row["id"]


def test_a_row_that_the_chat_does_not_read_says_so_and_offers_no_build(monkeypatch) -> None:
    """API-5: a row whose ``chat_reads`` is false says so, and offers no app."""
    row = {**cl.connector("api:zoho_books"), cl.CHAT_READS: False}
    monkeypatch.setattr(cl, "connector", lambda pid: row if pid == "api:zoho_books" else None)
    card = result_card("api:zoho_books")
    assert card is not None and card["chat_reads"] is False and card["build_offer"] is False
    assert card["works_now"]["mira"] == "The chat cannot read Zoho Books yet. That comes in a later release."
    assert "Mira can now" not in chat_line(card)


def test_a_mailbox_connect_shows_no_build_offer() -> None:
    card = result_card("mailbox", apps=["Email"])
    assert card is not None and card["build_offer"] is False
    assert "build an app" not in chat_line(card)


def test_an_mcp_server_that_no_app_uses_shows_the_offer() -> None:
    card = result_card("mcp:tally")
    assert card is not None and card["build_offer"] is True and card["label"] == "tally"
    assert "build an app on tally" in chat_line(card)
    used = result_card("mcp:tally", apps=["Stock sheet"])
    assert used is not None and used["build_offer"] is False


def test_an_unknown_provider_has_no_card() -> None:
    for pid in ("nope", "", "mcp:", "mcp:UPPER", "mcp:a b", None, 5):
        assert result_card(pid) is None  # type: ignore[arg-type]


def test_the_lists_are_trimmed_capped_and_text_only() -> None:
    card = result_card(
        "github",
        apps=[" A ", "A", "", 7, *[f"app{i}" for i in range(20)]],  # type: ignore[list-item]
        templates=["t" * 500, *[f"t{i}" for i in range(9)]],
    )
    assert card is not None
    assert card["works_now"]["apps"][0] == "A" and len(card["works_now"]["apps"]) == MAX_APPS
    assert len(card["templates"]) == MAX_TEMPLATES and len(card["templates"][0]) == MAX_NAME


def test_chat_line_gives_one_next_step_and_a_template_beats_a_build() -> None:
    both = result_card("github", templates=["Pull request digest"])
    assert both is not None and both["build_offer"] is True
    line = chat_line(both)
    assert line.count("Next step") == 1 and "template Pull request digest" in line
    assert "build an app" not in line
    only = result_card("github")
    assert only is not None and "Next step: build an app on GitHub" in chat_line(only)
    none = result_card("mailbox")
    assert none is not None and "Next step" not in chat_line(none)


def test_the_module_is_pure() -> None:
    body = _SRC.split('"""', 2)[2]
    for banned in ("import os", "requests", "httpx", "open(", "execute(", "secret", "token"):
        assert banned not in body, banned


def test_a_bare_string_or_none_is_no_list() -> None:
    card = result_card("mcp:x", apps="abc", templates=None)  # type: ignore[arg-type]
    assert card is not None and card["works_now"]["apps"] == [] and card["build_offer"] is True
    assert card["templates"] == []
    both = result_card("mcp:x", apps=["a" * 100, "a" * 90])
    assert both is not None and len(both["works_now"]["apps"]) == 1
