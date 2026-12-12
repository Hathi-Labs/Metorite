"""CAL-UX-4: the wire of an entry carries ``calendar``, and still no sync column."""
from __future__ import annotations

from types import SimpleNamespace

from gateway.routes.tasks.entries import EntryModel, _out


def _row(**over):
    base = {name: None for name in EntryModel.model_fields}
    base.update(
        id="e1", kind="external", source="google", owner_email="me@x.io", title="T",
        status="confirmed", busy=True, start_date=None,
        starts_at="2026-12-10T05:00:00+00:00", ends_at="2026-12-10T06:00:00+00:00",
    )
    base.update(over)
    return SimpleNamespace(**base)


def test_a_synced_entry_names_its_calendar() -> None:
    out = _out(_row(connection_id="c-1", external_calendar_id="team"), "me@x.io")
    assert out["calendar"] == "c-1:team"


def test_an_entry_of_metorite_has_no_calendar_key() -> None:
    assert _out(_row(), "me@x.io")["calendar"] is None


def test_the_sync_columns_stay_off_the_wire() -> None:
    out = _out(_row(connection_id="c-1", external_calendar_id="team"), "me@x.io")
    assert "connection_id" not in out and "external_id" not in out and "etag" not in out
