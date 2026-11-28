"""Write a branded copy of the static site ``site/`` (AROH-3, task 4240).

``site/`` is plain HTML with no build step, so a runtime setting cannot reach
it. This script writes a copy of it for one brand into ``--out``. It never
edits ``site/``.

- ``--brand metorite`` (the default) writes a byte copy. Metorite does not
  change.
- ``--brand aroh`` swaps the product name, the legal name, the domain and the
  contact lines. It needs ``--domain``, ``--contact-email`` and ``--phone``,
  because Aroh has no domain yet, and the Metorite contact lines name a real
  person. It refuses to run without them. It never guesses.

⚠️ The Aroh copy of ``privacy.html``, ``terms.html`` and ``refunds.html`` is a
text swap only. Dewin must review that legal text before anyone publishes it.

Usage::

    python scripts/brand_site.py --brand aroh --out build/site-aroh \\
        --domain aroh.example --contact-email support@aroh.example --phone "+91 00000 00000"

Fence: ``tests/unit/test_brand_layer.py``.
"""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
sys.path.insert(0, str(ROOT / "packages" / "acb_common"))

from acb_common.brand import brand_for  # noqa: E402

#: The file that marks an output folder as written by this script.
_MARKER = ".brand_site"

#: The Metorite contact lines in ``site/contact.html`` that name a person.
_PERSON_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@hathilabs\.com")
_PHONE_HREF = re.compile(r'href="tel:\+?[0-9]+"')
_PHONE_TEXT = re.compile(r"\+91 90350 61090")


def brand_html(text: str, *, domain: str, contact_email: str, phone: str) -> str:
    """The Aroh text of one Metorite page."""
    b = brand_for("aroh")
    text = _PERSON_MAIL.sub(contact_email, text)
    text = _PHONE_HREF.sub('href="tel:' + re.sub(r"[^0-9+]", "", phone) + '"', text)
    text = _PHONE_TEXT.sub(phone, text)
    text = text.replace("app.metorite.com", f"app.{domain}")
    text = text.replace("@metorite.com", f"@{domain}")
    text = text.replace("metorite.com", domain)
    text = text.replace("Hathi Labs LLP", b.legal_name)
    text = text.replace("HathiLabs", b.legal_name)
    text = text.replace("Hathi Labs", b.legal_name)
    text = text.replace("Metorite", b.product_name)
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--brand", default="metorite")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--domain")
    ap.add_argument("--contact-email")
    ap.add_argument("--phone")
    args = ap.parse_args(argv)

    out: Path = args.out.resolve()
    if out == SITE.resolve() or SITE.resolve() in out.parents:
        ap.error("--out must be outside site/")
    # The script deletes --out before it writes. It deletes only a folder that
    # it wrote itself (the marker file), or an empty one. So `--out .` or
    # `--out ~` refuses and deletes nothing.
    if out.exists() and any(out.iterdir()) and not (out / _MARKER).is_file():
        ap.error(f"--out {out} is not empty and was not written by this script")
    key = brand_for(args.brand).key
    if key == "aroh" and not (args.domain and args.contact_email and args.phone):
        ap.error("--brand aroh needs --domain, --contact-email and --phone")

    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(SITE, out, ignore=shutil.ignore_patterns("AGENTS.md"))
    (out / _MARKER).write_text(f"brand_site.py --brand {key}\n", encoding="utf-8")
    if key == "metorite":
        return 0
    for page in out.rglob("*.html"):
        page.write_text(
            brand_html(
                page.read_text(encoding="utf-8"),
                domain=args.domain,
                contact_email=args.contact_email,
                phone=args.phone,
            ),
            encoding="utf-8",
        )
    print(f"wrote the {key} site to {out}. Dewin must review the legal pages before they go public.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
