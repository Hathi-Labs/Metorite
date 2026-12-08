"""The brand layer for signed-in screens (AROH-3b, Metorite task 4244).

``tests/unit/brand_files/<app>.txt`` lists the control-plane files whose words
a signed-in member reads, one path under ``workbench/control_plane/src`` per
line. One list per app, so two branches do not edit one list.

Fences:

1. A listed file has no literal word "Metorite" in its code, so with
   ``BRAND=aroh`` no "Metorite" comes from it. A comment and an identifier
   (``switch-to-metorite``) may keep the word.
2. A brand expression at the end of a JSX line does not run into the next word.
3. A listed path exists, so a rename cannot empty the fence.

What the default renders is fenced by ``src/lib/brandInApp.test.ts``.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.unit.test_brand_layer import CP, ROOT, _code_only

LISTS = ROOT / "tests" / "unit" / "brand_files"

FILES = sorted(
    CP.parent / line.strip()
    for listing in LISTS.glob("*.txt")
    for line in listing.read_text(encoding="utf-8").splitlines()
    if line.strip()
)


def _id(path: Path) -> str:
    return str(path.relative_to(CP.parent))


def test_the_lists_are_not_empty():
    assert FILES


@pytest.mark.parametrize("path", FILES, ids=_id)
def test_listed_file_has_no_literal_metorite(path):
    code = _code_only(path.read_text(encoding="utf-8"), python=False)
    hits = [line.strip() for line in code.splitlines() if re.search(r"\bMetorite\b", line)]
    assert hits == [], f"{path.name} names Metorite outside the brand: {hits}"


@pytest.mark.parametrize("path", [p for p in FILES if p.suffix == ".tsx"], ids=_id)
def test_no_brand_expression_runs_into_the_next_word(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    bad = [
        f"{i + 1}: {line.strip()} / {lines[i + 1].strip()}"
        for i, line in enumerate(lines[:-1])
        if re.search(r"(?<!=)\{productName\(\)\}\s*$", line) and re.match(r"\s*[\w.,;:!?]", lines[i + 1])
    ]
    assert bad == []


@pytest.mark.parametrize("path", FILES, ids=_id)
def test_no_fixed_article_before_the_brand(path):
    # "a {productName()}" reads "a Aroh". Use `aProduct()` of `lib/brandArticle`.
    code = _code_only(path.read_text(encoding="utf-8"), python=False)
    assert re.findall(r"\b[Aa] ['\"]?\$?\{productName\(\)\}", code) == []


@pytest.mark.parametrize("path", [p for p in FILES if p.suffix == ".tsx"], ids=_id)
def test_no_jsx_entity_text_right_after_a_brand_expression(path):
    # Next's compiler (SWC) drops the space before JSX text that holds an
    # entity: "{aProduct()} workspace you&apos;re" renders "Metoriteworkspace".
    # Write the space as {" "}.
    code = _code_only(path.read_text(encoding="utf-8"), python=False)
    assert re.findall(r"(?:productName|aProduct)\(\)\} [^<{}`]*&[a-z]+;", code) == []


# AROH-3b (task 4244): the fence over the whole tree. A new file that names
# the product in code fails here without a line in a list. A kept file needs
# a reason on this table.
_TREE_KEPT = {
    "lib/brand.ts": "the brand table: the master of the names",
    "lib/machineHealthNames.ts": "the install folder and task names that machine_health_report.py reads on every brand (MCAP-5a)",
    "lib/emailOtp.ts": "the sender default; an Aroh deployment sets EMAIL_OTP_FROM",
    "lib/ownerTurn.fixture.ts": "a test fixture for a prompt of the backend",
}


def _tree_files():
    for path in sorted(CP.rglob("*")):
        name = path.name
        if path.suffix not in (".ts", ".tsx") or name.endswith(".d.ts"):
            continue
        if re.search(r"\.(test|spec)\.", name) or "__tests__" in path.parts:
            continue
        yield path


def test_whole_tree_has_no_literal_metorite():
    found = {}
    for path in _tree_files():
        rel = path.relative_to(CP).as_posix()
        if rel in _TREE_KEPT:
            continue
        code = _code_only(path.read_text(encoding="utf-8"), python=False)
        hits = [ln.strip() for ln in code.splitlines() if re.search(r"\bMetorite\b", ln)]
        if hits:
            found[rel] = hits[:2]
    assert found == {}, f"name the product through lib/brand.ts, or keep the file with a reason: {found}"


def test_kept_tree_files_exist():
    assert all((CP / rel).exists() for rel in _TREE_KEPT)
