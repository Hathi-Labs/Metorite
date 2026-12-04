"""The App Store bundle registry (MKT-1): versions, the lock file, presets and cycles.

Spec: ``project-docs/specs/app_marketplace.md`` section 5 (5.1 the files, 5.3 rules
1, 2, 3 and 5) and section 6.6 (a dependency cycle is a registry error). Code:
``acb_common/studio_templates/bundles.py``. The files sit in
``acb_common/studio_templates/store/``. ``test_studio_templates.py`` holds the
templates themselves.

Fence (R7). Each rule has a red case here, built in memory through the pure
``check_registry``. The test of the files on disk holds ``registry_errors()`` empty.

``RELEASED`` pins each released listing and version to a digest of its WHOLE lock
entry: the manifest hash, the component keys and the deprecated keys. The digest
is ``manifest_hash(entry)``. The lock must hold exactly these entries. So a
deleted or renamed old entry fails, and so does an edit of any part of an old
entry, such as a key added to its ``deprecated`` list. A new version needs one
new pin line and nothing else. What a review must still hold: a pull request
that edits both an old lock entry and its pin. Only a reviewer sees that case.

The store files are ``store/versions.lock.json``, ``store/presets.json`` and
``store/field_visits.json``. ``scripts/affected_tests.py`` reads these names here,
so a change of a store file alone selects this test. The selector uses a file
name only when it has 12 characters or more. So a new listing file with a short
name, such as ``hiring.json``, must be named here by its path
(``studio_templates/store/hiring.json``), or no test runs for it locally.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

import pytest
from acb_common import studio_templates as reg
from acb_common.studio_manifest import manifest_hash, validate_manifest
from acb_common.studio_templates import bundles

STORE = bundles.STORE_DIR
LISTINGS = [x["id"] for x in reg.list_listings()]
#: The names of the store files, for the test selector (see the docstring).
STORE_FILES = ("versions.lock.json", "presets.json", "field_visits.json")

#: Each released (listing, version) and the digest of its whole lock entry,
#: ``manifest_hash(entry)``. These are the only fixed values of the test. A released
#: line never changes and never goes (section 5.3 rule 1).
RELEASED: dict[tuple[str, str], str] = {
    ("field-visits", "1.0.0"): "7442ac58d8c72b29e77f90f53d94cdbf6904d0f4d63909aaca56d89c501ad49d",
}


def _listing(**over: Any) -> dict[str, Any]:
    base = {
        "version": "1.0.0", "publisher": "metorite", "category": "Test",
        "description": "A test app.", "support": "Metorite.", "data_statement": "Stays here.",
        "licence": "First party.", "locked": [], "deprecated": [], "standard": False,
    }
    return {**base, **over}


def _manifest(mid: str, *, fields: tuple[str, ...] = ("a", "b"), needs: list[str] | None = None,
              extends: str | None = None) -> dict:
    doc: dict[str, Any] = {
        "studio": 1, "id": mid, "name": mid, "purpose": "A test app.",
        "objects": [{"name": "thing", "fields": [{"key": k, "type": "text"} for k in fields]}],
    }
    if needs:
        doc["needs"] = [{"package": n} for n in needs]
    if extends:
        doc["extends"] = extends
    return doc


def _entry(doc: dict, deprecated: list[str] | None = None) -> dict:
    return {"manifest_hash": manifest_hash(doc), "components": bundles.component_keys(doc),
            "deprecated": sorted(deprecated or [])}


def _one(mid: str = "app-a", **kw: Any) -> tuple[dict, dict, dict]:
    doc = _manifest(mid, **kw)
    return {mid: _listing()}, {mid: doc}, {mid: {"1.0.0": _entry(doc)}}


# --- the files on disk ----------------------------------------------------


def test_the_store_files_hold_no_registry_error() -> None:
    assert bundles.registry_errors() == []


def _pin_errors(lock: dict, released: dict) -> list[str]:
    """Each released (listing, version) whose lock entry the pins do not hold."""
    held = {(lid, ver): manifest_hash(e) for lid, vers in lock.items() for ver, e in vers.items()}
    return sorted(f"{k}" for k in set(held) | set(released) if held.get(k) != released.get(k))


def test_the_lock_holds_exactly_the_pinned_releases() -> None:
    assert _pin_errors(bundles.load_lock(), RELEASED) == []


@pytest.mark.parametrize("edit", ["deprecated", "components"])
def test_an_edit_of_an_old_lock_list_breaks_its_pin(edit: str) -> None:
    # Rule 3 reads `deprecated` and `components` of the old entry. So a person who
    # adds a key to the old `deprecated`, or drops one from `components`, could
    # hide a removal. The pin covers the whole entry, so each edit fails.
    lock = copy.deepcopy(bundles.load_lock())
    lid, ver = next(iter(RELEASED))
    entry = lock[lid][ver]
    if edit == "deprecated":
        entry["deprecated"] = sorted([*entry["deprecated"], "top:team"])
    else:
        entry["components"] = [k for k in entry["components"] if k != "top:team"]
    assert _pin_errors(lock, RELEASED) == [str((lid, ver))]


def test_each_listing_serves_its_highest_pinned_version() -> None:
    assert "field-visits" in LISTINGS  # MKT-1 lists field-visits (section 5.1)
    assert set(LISTINGS) == {lid for lid, _ in RELEASED}
    for item in reg.list_listings():
        pinned = [v for lid, v in RELEASED if lid == item["id"]]
        assert item["version"] == max(pinned, key=bundles.parse_version)
        assert item["publisher"] == "metorite" and item["summary"]
        assert item["name"] == reg.get_template(item["id"])["name"]


def test_the_test_names_each_store_file() -> None:
    names = {p.name for p in STORE.glob("*.json")}
    assert names == set(STORE_FILES)


def _copy_store(tmp_path, monkeypatch) -> Any:
    import shutil

    shutil.copytree(STORE, tmp_path / "store", ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setattr(bundles, "STORE_DIR", tmp_path / "store")
    return tmp_path / "store"


def test_a_duplicate_key_in_a_store_file_is_refused(tmp_path, monkeypatch) -> None:
    store = _copy_store(tmp_path, monkeypatch)
    lock = (store / "versions.lock.json").read_text(encoding="utf-8")
    bogus = '"1.0.0": {"manifest_hash": "0", "components": [], "deprecated": []}, "1.0.0"'
    (store / "versions.lock.json").write_text(lock.replace('"1.0.0"', bogus, 1), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key"):
        bundles.registry_errors()


def test_a_duplicate_key_in_a_template_is_refused(tmp_path) -> None:
    path = tmp_path / "x.json"
    path.write_text('{"id": "a", "id": "b"}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate key"):
        bundles.read_json(path)


def test_a_listing_file_with_another_spelling_is_refused(tmp_path, monkeypatch) -> None:
    store = _copy_store(tmp_path, monkeypatch)
    (store / "field-visits.json").write_text((store / "field_visits.json").read_text(encoding="utf-8"),
                                             encoding="utf-8")
    errors = bundles.registry_errors()
    assert any("field-visits.json" in e and "field_visits.json" in e for e in errors), errors


def test_each_listing_has_a_version_and_a_lock_hash() -> None:
    lock = bundles.load_lock()
    assert set(lock) == set(LISTINGS)
    for item in reg.list_listings():
        entry = bundles.lock_entry(item["id"], item["version"])
        assert entry is not None, item["id"]
        assert entry["manifest_hash"] == manifest_hash(reg.get_template(item["id"]))
        assert re.fullmatch(r"[0-9a-f]{64}", entry["manifest_hash"])


def test_each_listing_file_names_a_template_and_the_store_holds_no_other_file() -> None:
    names = {p.name for p in STORE.iterdir() if p.name != "__pycache__"}
    listing_files = names - {bundles.PRESETS_FILE, bundles.LOCK_FILE}
    assert {bundles.PRESETS_FILE, bundles.LOCK_FILE} <= names
    assert all(n.endswith(".json") for n in names)
    assert {n[:-5].replace("_", "-") for n in listing_files} <= set(reg.TEMPLATE_IDS)
    assert {n[:-5].replace("_", "-") for n in listing_files} == set(LISTINGS)


def test_list_listings_is_plain_json_in_gallery_order_and_fresh() -> None:
    listed = reg.list_listings()
    order = [t for t in reg.TEMPLATE_IDS if t in LISTINGS]
    assert [x["id"] for x in listed] == order
    json.dumps(listed)
    before = copy.deepcopy(listed[0]["locked"])
    listed[0]["locked"].append("nav")
    assert reg.list_listings()[0]["locked"] == before
    assert bundles.lock_entry("nope", "1.0.0") is None
    assert bundles.lock_entry(None, "1.0.0") is None


def test_presets_is_a_list() -> None:
    assert isinstance(bundles.list_presets(), list)


# --- rule 5: the validator, the catalog and the scan --------------------------


@pytest.mark.parametrize("lid", LISTINGS)
def test_rule_5_each_listing_passes_the_validator_and_holds_no_colour_px_or_credential(lid: str) -> None:
    assert validate_manifest(reg.get_template(lid), catalog={}) == []
    for path in (STORE.parent / f"{lid.replace('-', '_')}.json", STORE / f"{lid.replace('-', '_')}.json"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b|\d\s*px\b|rgb\(|hsl\(", text), path.name
        assert not re.search(r"\b(color|colour|font|password|secret|token|api_?key)\b", text, re.I), path.name


# --- component keys (section 9.2) ---------------------------------------------


def test_component_keys_follow_section_9_2_and_read_the_raw_file() -> None:
    doc = {
        "studio": 1, "id": "x", "name": "X", "purpose": "P", "shell": {},
        "objects": [{"name": "o", "fields": [{"key": "f"}], "rules": [{"x": 1}]},
                    {"name": "p", "fields": [], "rules": []}],
        "actions": [{"id": "a"}], "views": [{"id": "v"}], "pages": [{"id": "pg"}],
        "workflows": [{"id": "w"}], "nav": [{"rows": []}], "skill": {"cards": []},
    }
    assert bundles.component_keys(doc) == sorted([
        "object:o", "field:o.f", "rules:o", "object:p", "action:a", "view:v", "page:pg",
        "workflow:w", "nav", "skill", "top:studio", "top:id", "top:name", "top:purpose", "top:shell",
    ])  # an empty rules list is no component
    assert "skill" not in bundles.component_keys({**doc, "skill": None})


# --- rule 1: a released version never changes ---------------------------------


def test_rule_1_a_changed_manifest_with_an_old_version_fails() -> None:
    listings, manifests, lock = _one()
    assert bundles.check_registry(listings, manifests, lock, []) == []
    manifests["app-a"]["purpose"] = "A changed purpose."
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any("the manifest changed" in e and "Raise the version" in e for e in errors), errors


def test_rule_1_a_listing_with_no_lock_entry_fails() -> None:
    listings, manifests, _ = _one()
    errors = bundles.check_registry(listings, manifests, {}, [])
    assert any("no entry for version 1.0.0" in e for e in errors), errors


def test_rule_1_the_lock_components_and_deprecated_keys_must_match() -> None:
    listings, manifests, lock = _one()
    lock["app-a"]["1.0.0"]["components"] = ["object:thing"]
    lock["app-a"]["1.0.0"]["deprecated"] = ["field:thing.a"]
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any("lock components" in e for e in errors), errors
    assert any("lock deprecated keys" in e for e in errors), errors


# --- rule 2: a version rises --------------------------------------------------


def test_rule_2_a_version_lower_than_a_released_one_fails() -> None:
    listings, manifests, lock = _one()
    lock["app-a"]["1.1.0"] = _entry(_manifest("app-a", fields=("a", "b", "c")))
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any("lower than the released 1.1.0" in e for e in errors), errors


@pytest.mark.parametrize("bad", ["1.0", "v1.0.0", "01.0.0", "1.0.0-beta", 1, "1.0.0\n", "1.0.1" + chr(0x0660)])
def test_rule_2_a_version_must_be_semantic(bad: object) -> None:
    listings, manifests, lock = _one()
    listings["app-a"]["version"] = bad
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any("not a semantic version" in e for e in errors), errors


def test_rule_2_versions_compare_as_numbers() -> None:
    assert bundles.parse_version("1.10.0") > bundles.parse_version("1.9.0")


# --- rule 3: deprecate before removal -----------------------------------------


def _two_versions(deprecated_in_1: list[str]) -> tuple[dict, dict, dict]:
    old, new = _manifest("app-a", fields=("a", "b")), _manifest("app-a", fields=("a",))
    lock = {"app-a": {"1.0.0": _entry(old, deprecated_in_1), "2.0.0": _entry(new)}}
    return {"app-a": _listing(version="2.0.0")}, {"app-a": new}, lock


def test_rule_3_a_removal_with_no_deprecation_fails() -> None:
    errors = bundles.check_registry(*_two_versions([]), [])
    assert any("removes ['field:thing.b']" in e for e in errors), errors


def test_rule_3_a_removal_after_a_deprecation_passes() -> None:
    assert bundles.check_registry(*_two_versions(["field:thing.b"]), []) == []


def test_rule_3_a_deprecated_or_locked_key_must_be_a_component() -> None:
    listings, manifests, lock = _one()
    listings["app-a"]["locked"] = ["view:nope"]
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any("`locked` names a key" in e for e in errors), errors


# --- section 6.6: a dependency cycle is a registry error -------------------------


def _pair(a_needs: list[str], b_needs: list[str]) -> tuple[dict, dict, dict]:
    a, b = _manifest("app-a", needs=a_needs), _manifest("app-b", needs=b_needs)
    return ({"app-a": _listing(), "app-b": _listing()}, {"app-a": a, "app-b": b},
            {"app-a": {"1.0.0": _entry(a)}, "app-b": {"1.0.0": _entry(b)}})


def test_a_dependency_cycle_fails() -> None:
    errors = bundles.check_registry(*_pair(["app-b"], ["app-a"]), [])
    assert any(e.startswith("A dependency cycle: app-a -> app-b -> app-a") for e in errors), errors


def test_a_self_need_is_a_cycle() -> None:
    errors = bundles.check_registry(*_one(needs=["app-a"]), [])
    assert any("A dependency cycle: app-a -> app-a" in e for e in errors), errors


def test_a_cycle_through_extends_fails() -> None:
    # package_host.md 8.2: `extends` adds a package need of the host.
    a = _manifest("app-a", extends="app-b")
    b = _manifest("app-b", needs=["app-a"])
    files = ({"app-a": _listing(), "app-b": _listing()}, {"app-a": a, "app-b": b},
             {"app-a": {"1.0.0": _entry(a)}, "app-b": {"1.0.0": _entry(b)}})
    errors = bundles.check_registry(*files, [])
    assert any(e.startswith("A dependency cycle: app-a -> app-b -> app-a") for e in errors), errors


def test_a_one_way_need_and_a_need_of_a_system_package_pass() -> None:
    assert bundles.check_registry(*_pair(["app-b", "crm"], []), []) == []


# --- presets (building_blocks.md 4.2) ------------------------------------------


def _preset(listings: list[str], **over: Any) -> dict:
    return {"id": "p", "name": "P", "purpose": "A test preset.", "listings": listings, **over}


def test_a_preset_installs_a_needed_listing_first() -> None:
    files = _pair(["app-b"], [])
    assert bundles.check_registry(*files, [_preset(["app-b", "app-a"])]) == []
    errors = bundles.check_registry(*files, [_preset(["app-a", "app-b"])])
    assert any("app-a needs ['app-b']" in e for e in errors), errors


@pytest.mark.parametrize("presets, words", [
    ({"p": []}, "must hold a list"),
    ([_preset(["nope"])], "unknown listings"),
    ([_preset(["app-a", "app-a"])], "more than once"),
    ([_preset([])], "one listing or more"),
    ([_preset([["app-a"]])], "must be listing ids"),
    ([_preset(["app-a"], name="")], "`name` must be text"),
    ([_preset(["app-a"]), _preset(["app-b"])], "not unique"),
])
def test_a_bad_preset_fails(presets: Any, words: str) -> None:
    errors = bundles.check_registry(*_pair([], []), presets)
    assert any(words in e for e in errors), errors


# --- the listing file ------------------------------------------------------------


@pytest.mark.parametrize("over, words", [
    ({"publisher": "someone"}, "publisher `metorite` only"),
    ({"standard": "no"}, "`standard` must be true or false"),
    ({"description": " "}, "`description` must be text"),
    ({"price": 10}, "listing keys differ"),
])
def test_a_bad_listing_file_fails(over: dict, words: str) -> None:
    listings, manifests, lock = _one()
    listings["app-a"] = {**listings["app-a"], **over}
    errors = bundles.check_registry(listings, manifests, lock, [])
    assert any(words in e for e in errors), errors


def test_a_listing_with_no_template_or_a_lock_with_no_listing_fails() -> None:
    listings, manifests, lock = _one()
    lock2 = {**copy.deepcopy(lock), "ghost": {}}
    assert any("no listing file" in e for e in bundles.check_registry(listings, manifests, lock2, []))
    assert any("no template" in e for e in bundles.check_registry(listings, {"app-a": None}, lock, []))
