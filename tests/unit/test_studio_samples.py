"""STU-CF-R3 (task 5554): an object may carry sample rows for the preview of the Studio IDE.

Code: ``acb_common/studio_manifest.py`` (``ObjectDef.samples``, ``_check_samples``). The rows travel in
``data/<object>.json`` through ``studio_folder``. Only the preview reads them: the live door reads the
object store, and publish copies no row.

R7 mutation note: drop ``_check_samples`` from ``_check_objects``, or the ``max_length`` of the field, and
a test below fails.
"""

from __future__ import annotations

import copy
import json
from typing import Any

from acb_common.studio_consent import FIELD_PARTS, NO_REACH
from acb_common.studio_folder import join_folder, split_folder
from acb_common.studio_manifest import (
    MAX_SAMPLE_BYTES,
    MAX_SAMPLE_ROWS,
    manifest_hash,
    validate_manifest,
)


def _manifest(samples: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    ticket: dict[str, Any] = {
        "name": "ticket",
        "fields": [{"key": "title", "type": "text", "required": True}, {"key": "status", "type": "text"}],
    }
    if samples is not None:
        ticket["samples"] = samples
    return {"studio": 1, "id": "helpdesk", "name": "Help desk", "purpose": "Track tickets.", "objects": [ticket]}


def _paths(m: dict[str, Any]) -> list[str]:
    return [e.path for e in validate_manifest(m)]


def test_a_manifest_with_good_samples_is_valid():
    assert validate_manifest(_manifest([{"title": "Printer jam", "status": "Open"}, {"title": "VPN down"}])) == []


def test_a_manifest_without_samples_hashes_as_before():
    assert "samples" not in json.dumps(_manifest())
    assert validate_manifest(_manifest()) == []


def test_a_sample_row_names_only_fields_of_its_object():
    assert _paths(_manifest([{"title": "A", "nickname": "x"}])) == ["$.objects[0].samples[0].nickname"]


def test_a_sample_row_takes_no_id():
    assert _paths(_manifest([{"id": "x", "title": "A"}])) == ["$.objects[0].samples[0].id"]


def test_at_most_eight_rows():
    assert MAX_SAMPLE_ROWS == 8
    assert _paths(_manifest([{"title": f"T{i}"} for i in range(8)])) == []
    assert _paths(_manifest([{"title": f"T{i}"} for i in range(9)])) != []


def test_the_rows_of_one_object_are_size_capped():
    big = [{"title": "x" * 1500} for _ in range(6)]
    assert sum(len(json.dumps(r)) for r in big) > MAX_SAMPLE_BYTES
    assert _paths(_manifest(big)) == ["$.objects[0].samples"]


def test_samples_round_trip_through_the_folder_and_change_the_hash():
    m = _manifest([{"title": "Printer jam"}])
    folder = split_folder(m, {})
    assert json.loads(folder["data/ticket.json"])["samples"] == [{"title": "Printer jam"}]
    joined, _, problems = join_folder(folder)
    assert problems == [] and joined is not None
    assert manifest_hash(joined) == manifest_hash(m)
    other = copy.deepcopy(m)
    other["objects"][0]["samples"][0]["title"] = "VPN down"
    assert manifest_hash(other) != manifest_hash(m)


def test_samples_give_no_reach():
    assert FIELD_PARTS["ObjectDef"]["samples"] == "none" and "ObjectDef.samples" in NO_REACH


def test_a_viewer_reads_the_installed_version_with_no_sample_rows():
    """STU-LAND review P2.6. A member who does not own the app reads the installed version (J2a), and never the
    sample rows of the owner's preview. The hash stays the hash of the version. Mutation: answer
    ``app.manifest`` as it is -> red."""
    from acb_common.studio_manifest import manifest_hash
    from gateway.package_host import viewer
    from gateway.routes.studio.packages import _viewer_out

    m = _manifest([{"title": "Printer jam"}])
    out = _viewer_out(viewer.InstalledApp(id="app-1", version=2, manifest=m))
    assert [o for o in out["manifest"]["objects"] if "samples" in o] == []
    assert out["manifest_hash"] == manifest_hash(m)
    assert m["objects"][0]["samples"] == [{"title": "Printer jam"}], "the read leaves the version as it is"
    plain = _manifest()
    assert _viewer_out(viewer.InstalledApp(id="app-2", version=1, manifest=plain))["manifest"] == plain


def test_a_sample_row_may_use_a_field_key_that_looks_like_style():
    m = _manifest()
    m["objects"][0]["fields"].append({"key": "colour", "type": "text"})
    m["objects"][0]["fields"].append({"key": "color", "type": "text"})
    m["objects"][0]["samples"] = [{"title": "Shirt", "colour": "red", "color": "navy"}]
    assert validate_manifest(m) == []
    # The same key outside a sample row is still refused, and so is a colour literal in a value.
    m["objects"][0]["fields"].append({"key": "ok", "type": "text", "colour": "red"})
    assert any("style choice" in e.message for e in validate_manifest(m))
    m2 = _manifest([{"title": "#ff0000"}])
    assert validate_manifest(m2) != []


# --- STU-CF-R4: a sample value meets the rule of its field type -----------------------------------


def _typed(rows: list[dict[str, Any]], *fields: dict[str, Any]) -> dict[str, Any]:
    m = _manifest()
    m["objects"] = [{"name": "candidate", "fields": list(fields), "samples": rows}]
    return m


def _messages(m: dict[str, Any]) -> list[str]:
    return [e.message for e in validate_manifest(m)]


def test_a_phone_with_spaces_is_refused_with_the_row_and_the_form():
    m = _typed([{"name": "A", "phone": "+91 98765 43210"}, {"name": "B", "phone": "+919876543210"}],
               {"key": "name", "type": "text"}, {"key": "phone", "type": "phone"})
    assert _messages(m) == [
        "samples of candidate, row 1, phone: use the international form with no spaces, such as +919876543210"]


def test_a_file_field_takes_no_sample_value():
    m = _typed([{"name": "A", "receipt": "receipt.pdf"}], {"key": "name", "type": "text"}, {"key": "receipt", "type": "file"})
    msgs = _messages(m)
    assert len(msgs) == 1 and "row 1, receipt: a file field takes no sample value" in msgs[0]
    assert "receipt.pdf" not in msgs[0]


def test_one_line_for_each_bad_value_and_a_missing_required_value():
    m = _typed([{"name": "A", "start": "tomorrow", "stage": "Gone"}, {"start": "2026-12-01"}],
               {"key": "name", "type": "text", "required": True}, {"key": "start", "type": "date"},
               {"key": "stage", "type": "select", "options": ["New", "Hired"]})
    assert len(_messages(m)) == 3
    assert any("row 2, name: this field is required" in x for x in _messages(m))


def test_good_typed_samples_pass():
    m = _typed([{"name": "A", "phone": "+919876543210", "fee": {"minor": 1500, "currency": "INR"}, "on": "2026-12-08"}],
               {"key": "name", "type": "text"}, {"key": "phone", "type": "phone"},
               {"key": "fee", "type": "money"}, {"key": "on", "type": "date"})
    assert validate_manifest(m) == []


def test_the_blank_rules_are_those_of_the_store_and_the_preview():
    """STU-CF-R4. `validate_record` skips None, fails a blank required value, and checks any other value, so
    an empty phone fails here as it fails in the preview. A required file field is no fault of a sample row.
    Mutation: skip every blank value -> the empty phone passes the save -> red."""
    m = _typed([{"name": "A", "phone": ""}, {"name": "B"}, {"name": "C", "phone": None}],
               {"key": "name", "type": "text"}, {"key": "phone", "type": "phone"},
               {"key": "receipt", "type": "file", "required": True})
    msgs = _messages(m)
    assert len(msgs) == 1 and "row 1, phone" in msgs[0], msgs
