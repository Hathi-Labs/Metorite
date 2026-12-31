"""The Studio limits and error codes are golden (STU-L6a, spec 19.10 rule 17).

Python, the golden file and the two TypeScript twins hold the same data.
The numbers are proposed. Only the source size has an enforcement point
today. The manifest cap ``MAX_DOC_BYTES`` and the store cap
``MAX_MANIFEST_BYTES`` must equal the table, so the caps and the table
cannot drift. PUB-2a moved the store cap to ``acb_common/studio_paths.py``,
and the gateway ``packages_store.py`` imports it from there.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from acb_common.studio_contract import CONTRACT_UNSUPPORTED
from acb_common.studio_limits import ERROR_CODES, LIMITS, check_source_size
from acb_common.studio_manifest import MAX_DOC_BYTES
from acb_common.studio_paths import MAX_FILES_BYTES

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests/unit/golden/studio_code_errors.json"
TS_DIR = ROOT / "workbench/control_plane/src/lib/studio"
STORE = ROOT / "packages/acb_common/acb_common/studio_paths.py"

CODES = [
    "compile_failed",
    "build_failed",
    "limit_exceeded",
    "timeout",
    "door_refused",
    "not_approved",
    "code_off",
    "code_paused",
    "runtime_busy",
    "bad_output",
    "contract_unsupported",
]


def _plain() -> dict:
    return {
        "codes": dict(ERROR_CODES),
        "limits": {k: dict(v) for k, v in LIMITS.items()},
    }


def test_golden_file_equals_python():
    text = GOLDEN.read_text(encoding="utf-8")
    assert json.loads(text) == _plain()
    assert text == json.dumps(_plain(), indent=2, sort_keys=True) + "\n"


def test_the_set_is_the_eleven_codes():
    assert set(ERROR_CODES) == set(CODES)
    assert len(ERROR_CODES) == 11


def test_contract_unsupported_has_one_definition():
    assert CONTRACT_UNSUPPORTED == "contract_unsupported"
    assert CONTRACT_UNSUPPORTED in ERROR_CODES


def test_runtime_busy_keeps_the_spec_text():
    assert ERROR_CODES["runtime_busy"] == "Try again in a few seconds."


@pytest.mark.parametrize("code", CODES)
def test_each_sentence_is_one_short_sentence(code):
    s = ERROR_CODES[code]
    assert s.endswith(".")
    assert ";" not in s
    assert s.count(".") == 1
    assert len(s.split()) <= 20
    assert not re.search(r"\d|/|\\", s)


def test_typescript_codes_equal_python():
    src = (TS_DIR / "codeErrors.ts").read_text(encoding="utf-8")
    body = re.search(r"STUDIO_CODE_ERRORS = \{(.*?)\n\} as const", src, re.S)
    assert body, "STUDIO_CODE_ERRORS is missing"
    pairs = dict(re.findall(r'^  (\w+): "([^"]*)",$', body.group(1), re.M))
    assert pairs == dict(ERROR_CODES)


def test_typescript_limits_equal_python():
    src = (TS_DIR / "limits.ts").read_text(encoding="utf-8")
    body = re.search(r"STUDIO_LIMITS = \{(.*?)\n\} as const", src, re.S)
    assert body, "STUDIO_LIMITS is missing"
    got = {}
    for kind, inner in re.findall(r"^  (\w+): \{\n(.*?)\n  \},$", body.group(1), re.M | re.S):
        got[kind] = {k: int(v) for k, v in re.findall(r"^    (\w+): (\d+),$", inner, re.M)}
    assert got == {k: dict(v) for k, v in LIMITS.items()}


@pytest.mark.parametrize("kind", ["browser", "server"])
def test_check_source_size(kind):
    nbytes = LIMITS[kind]["source_bytes"]
    nfiles = LIMITS[kind]["source_files"]
    assert check_source_size(nbytes, nfiles, kind) is None
    assert check_source_size(nbytes + 1, 1, kind) == "limit_exceeded"
    assert check_source_size(1, nfiles + 1, kind) == "limit_exceeded"


def test_check_source_size_defaults_to_server():
    assert check_source_size(LIMITS["server"]["source_bytes"] + 1, 1) == "limit_exceeded"


def test_the_file_cap_equals_the_table_and_the_two_manifest_caps_are_one():
    """STU-CAP-1 (task 7349). The files have their own cap, larger than the cap of the manifest."""
    assert LIMITS["server"]["source_bytes"] == LIMITS["browser"]["source_bytes"] == MAX_FILES_BYTES
    assert MAX_FILES_BYTES > MAX_DOC_BYTES
    if STORE.exists():
        m = re.search(r"^MAX_MANIFEST_BYTES = (\d+)$", STORE.read_text(encoding="utf-8"), re.M)
        assert m, "MAX_MANIFEST_BYTES is missing"
        assert int(m.group(1)) == MAX_DOC_BYTES


def test_the_upload_cap_of_a_pick_equals_the_cap_of_the_route():
    """STU-FILE Q5 and Q6 (task 5775). The parent refuses a picked file past ``upload_bytes``
    before it reads it. The upload route takes at most ``MAX_CAPTURE_UPLOAD_BYTES`` (D24a).
    So the two caps are one number. Mutation: set ``upload_bytes`` to 16 MiB -> red."""
    from gateway import signature_image

    assert LIMITS["browser"]["upload_bytes"] == signature_image.MAX_CAPTURE_UPLOAD_BYTES
    assert LIMITS["browser"]["pick_seconds"] == 300
    assert LIMITS["browser"]["uploads_per_mount"] == 20
