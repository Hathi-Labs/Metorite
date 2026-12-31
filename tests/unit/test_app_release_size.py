"""An app of the full size travels in an App Store release (STU-CAP-2, task 7360).

Code: the caps of ``packages/acb_common/acb_common/app_release.py``. Spec:
``app_store.md`` §5.1a.

1. The caps follow ``studio_limits.py`` and ``studio_paths.py``.
2. The table of the spec and the zip upload of Studio hold the same numbers.
3. A release with the most code files, one at the code size, and one at the
   code size with a manifest near its own cap each pass the unzip and the
   folder check.
4. The sentences of the refusals name the real numbers.

Mutation: put 1 MiB or 400 back in ``app_release.py``, or count the manifest
one time -> red.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from pathlib import Path

import pytest
from acb_common import app_release as ar
from acb_common.studio_folder import join_folder, split_folder
from acb_common.studio_limits import LIMITS, MIB
from acb_common.studio_paths import MAX_FILES_BYTES, MAX_MANIFEST_BYTES

from tests.unit import test_app_catalog_ingest as ingest

_ROOT = Path(__file__).resolve().parents[2]
_UPLOAD = _ROOT / "workbench/control_plane/src/lib/studio/folderUpload.ts"
_SPEC = _ROOT / "project-docs/specs/app_store.md"


def test_the_caps_follow_the_limits_of_a_studio_app() -> None:
    code = LIMITS["browser"]
    assert code["source_bytes"] == MAX_FILES_BYTES
    assert code["source_bytes"] + 2 * MAX_MANIFEST_BYTES == ar.MAX_UNPACKED_BYTES
    assert ar.MAX_ZIP_BYTES == ar.MAX_UNPACKED_BYTES
    assert code["source_files"] + 600 == ar.MAX_ENTRIES


def test_the_zip_upload_of_studio_holds_the_same_numbers() -> None:
    text = _UPLOAD.read_text(encoding="utf-8")

    def value(name: str) -> int:
        found = re.search(rf"export const {name} = ([0-9_* ]+);", text)
        assert found is not None, name
        out = 1
        for part in found.group(1).replace("_", "").split("*"):
            out *= int(part)
        return out

    assert value("MAX_UPLOAD_ZIP_BYTES") == ar.MAX_ZIP_BYTES
    assert value("MAX_UPLOAD_TOTAL_BYTES") == ar.MAX_UNPACKED_BYTES
    assert value("MAX_UPLOAD_ENTRIES") == ar.MAX_ENTRIES


def test_the_spec_table_holds_the_same_numbers() -> None:
    text = _SPEC.read_text(encoding="utf-8")
    assert ar.MAX_ZIP_BYTES % MIB == 0 and ar.MAX_UNPACKED_BYTES % MIB == 0
    for row in (
        f"| The zip | {ar.MAX_ZIP_BYTES // MIB} MiB |",
        f"| The entries of the zip | {ar.MAX_ENTRIES:,} |",
        "| The unpacked bytes, counted while the bytes are read | "
        f"{ar.MAX_UNPACKED_BYTES // MIB} MiB |",
    ):
        assert row in text, row


def test_the_refusals_name_the_real_numbers() -> None:
    assert f"{ar.MAX_ZIP_BYTES // MIB} MiB" in ar.REASONS["zip_too_large"]
    assert f"{ar.MAX_UNPACKED_BYTES // MIB} MiB" in ar.REASONS["zip_unpacked_too_large"]
    assert f"{ar.MAX_ENTRIES:,} entries" in ar.REASONS["zip_too_many_entries"]


#: The options of each field in the large manifest: they bring it near its cap.
OPTIONS = 14


def _passes(files: dict[str, bytes]) -> None:
    data = ingest._zip(sorted(files.items()))
    release = dataclasses.replace(
        ingest._release(), size=len(data), sha256=hashlib.sha256(data).hexdigest())
    ar.check_zip_bytes(release, data)
    folder = ar.check_folder(release, ar.read_zip(data), ingest._TODAY)
    assert folder.manifest["id"] == release.slug


def test_an_app_with_the_most_code_files_passes() -> None:
    files = ingest._golden_files()
    stored = ar.check_folder(ingest._release(), files, ingest._TODAY).files
    room = LIMITS["browser"]["source_files"] - len(stored)
    files.update({f"lib/f{i}.ts": b"export const a = 1;\n" for i in range(room)})
    _passes(files)
    files["lib/one_more.ts"] = b"export const a = 1;\n"
    with pytest.raises(ar.ReleaseRefused) as info:
        _passes(files)
    assert info.value.code == "files_too_large"


def test_an_app_at_the_code_size_passes() -> None:
    """The code file fills the draft store to its last byte."""
    files = ingest._golden_files()
    stored = dict(ar.check_folder(ingest._release(), files, ingest._TODAY).files)
    empty = json.dumps({**stored, "lib/big.ts": ""}, ensure_ascii=False)
    room = MAX_FILES_BYTES - len(empty.encode("utf-8"))
    files["lib/big.ts"] = b"// " + b"x" * (room - 3)
    _passes(files)
    files["lib/big.ts"] += b"x"
    with pytest.raises(ar.ReleaseRefused) as info:
        _passes(files)
    assert info.value.code == "files_too_large"


def test_an_app_at_both_caps_passes() -> None:
    """Full code with a manifest near its own cap. The manifest cap counts compact
    JSON, and Studio writes the folder with an indent of 2, so its files are larger."""
    files = ingest._golden_files()
    manifest, stored, problems = join_folder({p: b.decode() for p, b in files.items()})
    assert manifest is not None and not problems
    fields = [{"key": f"f{j}", "type": "select", "label": f"Field number {j}",
               "options": [f"Option number {k}" for k in range(OPTIONS)]} for j in range(60)]
    objects = [{"name": f"o{i}", "label": f"Object {i}", "fields": fields} for i in range(49)]
    manifest = {**manifest, "objects": [*manifest["objects"], *objects]}
    compact = len(json.dumps(manifest, ensure_ascii=False).encode("utf-8"))
    assert 0.9 * MAX_MANIFEST_BYTES < compact <= MAX_MANIFEST_BYTES

    empty = json.dumps({**stored, "lib/big.ts": ""}, ensure_ascii=False)
    room = MAX_FILES_BYTES - len(empty.encode("utf-8"))
    folder = split_folder(manifest, {**stored, "lib/big.ts": "// " + "x" * (room - 3)})
    whole = {path: text.encode("utf-8") for path, text in folder.items()}
    # One time the manifest cap is not enough for these files. The cap of now is.
    assert sum(map(len, whole.values())) > MAX_FILES_BYTES + MAX_MANIFEST_BYTES
    _passes(whole)
