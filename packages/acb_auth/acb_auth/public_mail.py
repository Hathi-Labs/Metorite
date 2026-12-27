"""The ONE list of public mail domains, and the ONE rule of the domain of an address.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.7 (SGN-3, task 6616).

Nobody owns ``gmail.com``, so no company can claim it, and an address there
matches no company. :data:`PUBLIC_MAIL_DOMAINS` holds the free and disposable
mail domains of ``public_mail_domains.txt``, a copied public list. The head of
that file names its source, its licence and its date.

The match is on the exact domain. A subdomain does not match its parent.

A missing or a short file raises at import, on purpose. With an empty list, an
owner with a ``gmail.com`` address could open a company to each Gmail user.

Fence: ``tests/unit/test_public_mail_domains.py``.
"""
from __future__ import annotations

import datetime
import re
from importlib import resources

__all__ = ["COPIED_ON", "PUBLIC_MAIL_DOMAINS", "domain_of", "is_public_mail_domain"]

_FILE = "public_mail_domains.txt"
#: Fewer hosts than this is a truncated file, never a real list.
_FEWEST = 10_000

#: ASCII labels, and at least one dot. A name in other letters is refused, so
#: a look-alike of a public domain never passes as a new one.
_DOMAIN = re.compile(
    r"(?=.{4,253}\Z)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])\Z"
)


def _load() -> tuple[frozenset[str], datetime.date]:
    lines = resources.files("acb_auth").joinpath(_FILE).read_text(encoding="utf-8").splitlines()
    copied = next(ln.split(":", 1)[1].strip() for ln in lines if ln.startswith("# Copied:"))
    hosts = frozenset(ln for ln in lines if ln and not ln.startswith("#"))
    if len(hosts) < _FEWEST:
        raise RuntimeError(f"{_FILE} holds only {len(hosts)} hosts: the file is not whole")
    return hosts, datetime.date.fromisoformat(copied)


PUBLIC_MAIL_DOMAINS, COPIED_ON = _load()


def domain_of(email: str | None) -> str | None:
    """The mail domain of an address in lower case, or ``None`` when it has none.

    One dot at the end goes, so ``gmail.com.`` reads as ``gmail.com``.
    """
    domain = (email or "").rpartition("@")[2].strip().lower().removesuffix(".")
    return domain if "@" in (email or "") and _DOMAIN.match(domain) else None


def is_public_mail_domain(domain: str) -> bool:
    """True for a free or a disposable mail domain. The match is exact."""
    return domain.strip().lower().removesuffix(".") in PUBLIC_MAIL_DOMAINS
