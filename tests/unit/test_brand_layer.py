"""The brand layer (AROH-3, Metorite task 4240, epic 4236).

Fences:

1. With no ``BRAND`` setting, the brand is Metorite, and every word that it
   gives is the word Metorite used before this slice.
2. An unknown value is Metorite, so a typo never rebrands Metorite.
3. The two frontend copies of the table equal the master in
   ``acb_common.brand``.
4. The public screens of the list take the product name from the brand. No
   literal "Metorite" stays in their code, so with ``BRAND=aroh`` no
   "Metorite" reaches them.
5. With the default, no "Aroh" reaches a control-plane screen: only the brand
   table and the placeholder mark name it.
6. ``scripts/brand_site.py`` changes nothing for Metorite, and leaves no
   "Metorite" or "Hathi Labs" in the Aroh copy of the site.
"""
from __future__ import annotations

import dataclasses
import importlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from acb_common import brand as brand_mod
from acb_common.brand import BRANDS, brand_for, brand_key

ROOT = Path(__file__).resolve().parents[2]
CP = ROOT / "workbench" / "control_plane" / "src"
OC = ROOT / "workbench" / "operator_console" / "src"

COPIES = [CP / "lib" / "brand.ts", OC / "lib" / "brand.ts"]

#: The public screens of the AROH-3 list (task 4240, comment of 2026-11-28).
PUBLIC_FILES = [
    CP / "app" / "layout.tsx",
    CP / "app" / "manifest.ts",
    CP / "app" / "signin" / "SignInForm.tsx",
    CP / "app" / "signin" / "errorCopy.ts",
    CP / "app" / "signup" / "page.tsx",
    CP / "app" / "signup" / "SignUpForm.tsx",
    CP / "components" / "AccessGate.tsx",
    CP / "app" / "connect" / "authorize" / "page.tsx",
    CP / "app" / "connect" / "authorize" / "consent.ts",
    CP / "app" / "connect" / "authorize" / "ConsentScreen.tsx",
    CP / "app" / "oauth" / "approved" / "ApprovedCard.tsx",
    CP / "app" / "oauth" / "approved" / "view.ts",
    CP / "lib" / "shell" / "UpdateNotice.tsx",
    CP / "components" / "AccountSwitcher.tsx",
    CP / "app" / "chat" / "page.tsx",
    OC / "app" / "layout.tsx",
    OC / "app" / "login" / "page.tsx",
    OC / "app" / "login" / "InterimForm.tsx",
    OC / "app" / "ui" / "Sidebar.tsx",
    OC / "app" / "page.tsx",
    OC / "lib" / "format.ts",
    OC / "app" / "NewCustomer.tsx",
    OC / "app" / "customers" / "[slug]" / "page.tsx",
    OC / "app" / "customers" / "[slug]" / "HeadActs.tsx",
    OC / "app" / "customers" / "[slug]" / "People.tsx",
    OC / "app" / "forms" / "CloseForm.tsx",
    ROOT / "apps" / "services" / "orchestrator" / "orchestrator" / "declarative.py",
]

#: The Metorite words from before this slice. A change here is a change that
#: a Metorite customer sees, so it needs its own decision.
METORITE_BEFORE = {
    "product_name": "Metorite",
    "legal_name": "Hathi Labs",
    "description": "Metorite, the AI company operating system.",
    "console_name": "Metorite Operator Console",
    "mail_from_name": "Metorite",
    "app_host": "app.metorite.com",
    "mcp_host": "mcp.metorite.com",
    "forms_host": "forms.metorite.com",
    # The owner's decision of 2026-12-27 (HLP-1, task 673).
    "support_mail": "vjvarada@hathilabs.com",
}


def _table_of(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"// BRANDS-TABLE-START\n.*?= (\{.*?\n\});\n// BRANDS-TABLE-END", text, re.S)
    assert m, f"{path}: no BRANDS-TABLE markers"
    return json.loads(m.group(1))


def _code_only(text: str, *, python: bool) -> str:
    """Drop the comments, so a comment may still name Metorite."""
    if python:
        text = re.sub(r'"""[\s\S]*?"""', "", text)
        return "\n".join(line.split("#", 1)[0] for line in text.splitlines())
    text = re.sub(r"\{/\*[\s\S]*?\*/\}", "", text)
    text = re.sub(r"/\*[\s\S]*?\*/", "", text)
    return "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in text.splitlines())


def test_default_is_metorite_with_the_old_words():
    for raw in (None, "", "  ", "metorite", "METORITE"):
        assert brand_key(raw) == "metorite"
        got = dataclasses.asdict(brand_for(raw))
        got.pop("key")
        assert got == METORITE_BEFORE


def test_unknown_value_is_metorite():
    for raw in ("arohh", "dewin", "aroh-prod", "1"):
        assert brand_for(raw).product_name == "Metorite"


def test_aroh_values():
    b = brand_for(" Aroh ")
    assert (b.product_name, b.legal_name, b.mail_from_name) == ("Aroh", "Dewin", "Aroh")
    assert "Metorite" not in json.dumps(dataclasses.asdict(b))
    # Aroh has no support address yet. So its menu draws no "Contact us".
    assert b.support_mail == ""


def test_settings_default_is_metorite(monkeypatch):
    monkeypatch.delenv("BRAND", raising=False)
    from acb_common.settings import Settings

    assert Settings(_env_file=None).brand == "metorite"  # type: ignore[call-arg]


@pytest.mark.parametrize("path", COPIES, ids=lambda p: str(p.relative_to(ROOT)))
def test_frontend_copy_equals_master(path):
    master = {k: dataclasses.asdict(v) for k, v in BRANDS.items()}
    assert _table_of(path) == master


@pytest.mark.parametrize("path", COPIES, ids=lambda p: str(p.relative_to(ROOT)))
def test_frontend_copy_reads_next_public_brand_literally(path):
    # Next inlines only a whole `process.env.NEXT_PUBLIC_BRAND` read.
    assert "process.env.NEXT_PUBLIC_BRAND" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "path",
    [ROOT / "workbench" / "control_plane" / "next.config.ts", ROOT / "workbench" / "operator_console" / "next.config.mjs"],
    ids=lambda p: p.parent.name,
)
def test_next_config_copies_brand(path):
    assert re.search(r"NEXT_PUBLIC_BRAND:\s*process\.env\.BRAND", path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_public_screen_has_no_literal_metorite(path):
    code = _code_only(path.read_text(encoding="utf-8"), python=path.suffix == ".py")
    # Case-insensitive, so the host `app.metorite.com` counts too (verifier
    # finding, 2026-11-28). Identifiers are not words: `MetoriteMark`,
    # `METORITE_PERSONA`, `data-metorite-mark` and the brand key `"metorite"`.
    ident = re.compile(r"MetoriteMark|METORITE_\w+|data-metorite-\w+|[\"']metorite[\"']")
    hits = [line.strip() for line in code.splitlines() if re.search(r"metorite", ident.sub("", line), re.I)]
    assert hits == [], f"{path.name} names Metorite outside the brand: {hits}"


def test_default_brand_names_no_aroh_on_a_control_plane_screen():
    allowed = {CP / "lib" / "brand.ts", CP / "components" / "ProductMark.tsx"}
    holders = []
    for f in CP.rglob("*"):
        if f.suffix not in {".ts", ".tsx"} or ".test." in f.name or f in allowed:
            continue
        code = _code_only(f.read_text(encoding="utf-8"), python=False)
        if re.search(r"\bAroh\b", code):
            holders.append(str(f.relative_to(ROOT)))
    assert holders == []


def test_declarative_default_instructions_unchanged_for_metorite(monkeypatch):
    monkeypatch.setattr(brand_mod, "current_brand", lambda: BRANDS["metorite"])
    sys.path.insert(0, str(ROOT / "apps" / "services" / "orchestrator"))
    try:
        declarative = importlib.import_module("orchestrator.declarative")
        assert declarative._default_instructions() == (
            "You are a Metorite agent. Use the provided tools to answer the "
            "user's request accurately, and cite a source URL whenever one is available."
        )
        monkeypatch.setattr(brand_mod, "current_brand", lambda: BRANDS["aroh"])
        assert declarative._default_instructions().startswith("You are a Aroh agent.") is False
        assert declarative._default_instructions().startswith("You are an Aroh agent.")
    finally:
        sys.path.remove(str(ROOT / "apps" / "services" / "orchestrator"))


AROH_SITE_ARGS = ["--domain", "aroh.example", "--contact-email", "support@aroh.example", "--phone", "+91 00000 00000"]


def _run_site(tmp_path: Path, brand: str, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "brand_site.py"), "--brand", brand, "--out", str(tmp_path / brand), *(extra or [])],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_brand_site_metorite_is_a_byte_copy(tmp_path):
    assert _run_site(tmp_path, "metorite").returncode == 0
    out = tmp_path / "metorite"
    for src in (ROOT / "site").rglob("*"):
        if src.is_file() and src.name != "AGENTS.md":
            assert (out / src.relative_to(ROOT / "site")).read_bytes() == src.read_bytes(), src.name


def test_brand_site_aroh_refuses_without_contact_lines(tmp_path):
    # The Metorite contact page names a real person. Aroh must never inherit it.
    assert _run_site(tmp_path, "aroh").returncode != 0
    assert not (tmp_path / "aroh").exists()


def test_brand_site_aroh_names_no_metorite(tmp_path):
    assert _run_site(tmp_path, "aroh", AROH_SITE_ARGS).returncode == 0
    pages = list((tmp_path / "aroh").glob("*.html"))
    assert len(pages) >= 5
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert not re.search(r"metorite|hathi ?labs|9035061090|90350 61090", text, re.I), page.name
        assert "Aroh" in text, page.name


@pytest.mark.parametrize("path", [p for p in PUBLIC_FILES if p.suffix == ".tsx"], ids=lambda p: str(p.relative_to(ROOT)))
def test_no_brand_expression_runs_into_the_next_word(path):
    # JSX drops the line break after an expression, so `on {productName()}`
    # at a line end and `yet.` on the next line render "on Metoriteyet."
    # (reviewer finding, 2026-11-28).
    lines = path.read_text(encoding="utf-8").splitlines()
    bad = [
        f"{i + 1}: {line.strip()} / {lines[i + 1].strip()}"
        for i, line in enumerate(lines[:-1])
        # A prop (`displayName={productName()}`) is not text, so it is skipped.
        if re.search(r"(?<!=)\{(?:productName|signInPlace)\(\)\}\s*$", line)
        and re.match(r"\s*[\w.,;:!?]", lines[i + 1])
    ]
    assert bad == []


def test_brand_site_refuses_a_folder_it_did_not_write(tmp_path):
    keep = tmp_path / "metorite" / "keep.txt"
    keep.parent.mkdir()
    keep.write_text("mine", encoding="utf-8")
    assert _run_site(tmp_path, "metorite").returncode != 0
    assert keep.read_text(encoding="utf-8") == "mine"
    # A folder that the script wrote is fine to write again.
    keep.unlink()
    assert _run_site(tmp_path, "metorite").returncode == 0
    assert _run_site(tmp_path, "metorite").returncode == 0


def test_the_brand_table_names_one_org_word_only_as_a_legal_name():
    # test_crm_answer_consistency.py exempts brand.py from its one-org word
    # fence (BRAND_TABLE), so this test holds the rest of the file to it.
    from tests.unit.test_crm_answer_consistency import ORG_WORDS

    text = (ROOT / "packages" / "acb_common" / "acb_common" / "brand.py").read_text(encoding="utf-8")
    hits = [line.strip() for line in text.splitlines() if ORG_WORDS.search(line)]
    assert hits == ['legal_name="Dewin",']
