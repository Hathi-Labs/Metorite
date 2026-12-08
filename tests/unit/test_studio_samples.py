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
