"""LOOK-4b. The shared fixture of the browser layout report, read by the Python model.

The vitest src/lib/studio/layoutReport.test.ts builds the same report from the fixture page.
Mutation: rename a key of `report` in the fixture. Both this test and the vitest turn red.
"""
from __future__ import annotations

import json
from pathlib import Path

from acb_common.studio_look import LayoutReport, check_look

ROOT = Path(__file__).resolve().parents[1]
FX = json.loads((ROOT / "fixtures" / "studio_look_layout.json").read_text(encoding="utf-8"))
MANIFEST = json.loads(
    (ROOT / "unit" / "fixtures" / "studio_look" / "check5_fail.json").read_text(encoding="utf-8")
)["manifest"]


def test_fixture_report_parses_as_the_model() -> None:
    LayoutReport.model_validate(FX["report"])


def test_fixture_page_fails_checks_2_and_5() -> None:
    v = check_look(MANIFEST, LayoutReport.model_validate(FX["report"]))
    assert v.failed == FX["expect_failed"] == [2, 5]
