#!/usr/bin/env python3
"""Write ``acb_auth/public_mail_domains.txt`` from two copied public lists.

Spec: ``project-docs/specs/signin_and_joining.md`` §3.7 (SGN-3, task 6616, and
SGN-5b, task 7232).

- The free mail hosts: ``domains.json`` of
  github.com/microlinkhq/free-email-domains (MIT).
- The throwaway hosts: ``disposable_email_blocklist.conf`` of
  github.com/disposable-email-domains/disposable-email-domains (CC0).

The downloads are untrusted data, so put them in a new empty folder and run this
script with ``-I``. It reads each file as text and keeps only host names::

    FREE=<the commit of the first list>
    GONE=<the commit of the second list>
    curl -sSfL -o <dir>/domains.json \\
        https://raw.githubusercontent.com/microlinkhq/free-email-domains/$FREE/domains.json
    curl -sSfL -o <dir>/disposable.conf \\
        https://raw.githubusercontent.com/disposable-email-domains/disposable-email-domains/$GONE/disposable_email_blocklist.conf
    python3 -I scripts/refresh_public_mail_domains.py \\
        <dir>/domains.json $FREE <dir>/disposable.conf $GONE

:data:`ADDED` holds each host that the public lists lack and that Metorite
knows. Check that no licence changed before you copy again, and look at the
diff: a company domain on the list cannot turn the join on.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "packages/acb_auth/acb_auth/public_mail_domains.txt"
HOST = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9-]{2,63}")

#: The hosts that the public lists lack. The first block is of SGN-3: the list of
#: 25 in ``access.py``, ``CONSUMER_DOMAINS`` of the email app, and what a
#: reviewer found. The other blocks are of SGN-5b. Each of those took mail by its
#: MX record on 2026-12-29, or its provider once sold it to the public.
#: ⚠️ A host that a company also uses for its own staff stays out: ``bsnl.co.in``,
#: ``mtnl.in``, ``tele2.se``, ``comhem.se``, ``r7.com``, ``india.com``.
ADDED = """
10minutemail.com aleeas.com bsnl.in hey.com hotmail.co.id hotmail.com.ar hotmail.com.hk hotmail.com.vn
hotmail.ie hotmail.in hotmail.pt live.co.in mozmail.com outlook.com.ar passport.com
simplelogin.com slmail.me vsnl.net yahoo.com.pe yahoo.com.ua yahoo.com.ve yandex.in
zohomail.eu zohomail.in

privaterelay.appleid.com private.icloud.com relay.firefox.com
4wrd.cc addy.io addy.to addymail.com anonaddy.com anonaddy.me erine.email mailer.me
8alias.com 8shield.net dralias.com passinbox.com passmail.com silomails.com
simplelogin.co slmails.com

atomicmail.io disroot.org e.email heyhey.com hush.ai inbox.eu internet.ru kolabnow.com mailbox.org
mailo.com murena.io onmail.com purelymail.com skiff.com startmail.com vivaldi.net zohomail.com.au
hotmail.com.tw live.com.my yahoo.cl acm.org ieee.org

fastmail.de fastmail.fr fastmail.org fastmail.uk foobox.com foobox.net immerbox.com immermail.com
lifetimeaddress.com mailzone.com onepost.net penguinmail.com permanentmail.com pobox.com
siemprebox.com siempremail.com veribox.net

airtelmail.in dataone.in eth.net in.com mtnl.net.in sancharnet.in satyam.net.in vsnl.com vsnl.in

a1.net batelco.com.bh bbox.fr bredband.net chello.at cyber.net.pk eim.ae emirates.net.ae globo.com
globomail.com hinet.net hispeed.ch hol.gr iafrica.com kabelmail.de mweb.co.za netvigator.com
ntc.net.np oi.com.br otenet.gr pacific.net.sg pchome.com.tw proximus.be qatar.net.qa scarlet.be
seed.net.tw slingshot.co.nz sltnet.lk streamyx.com sunrise.ch swissonline.ch talktalk.net tdcadsl.dk
telia.com telkomsa.net vip.163.com vodafonemail.de vodamail.co.za wlink.com.np wo.cn
""".split()  # noqa: SIM905 (one string on purpose, as the lists of flag_registry.py)


def _hosts(names: list[str], fewest: int, known: str) -> set[str]:
    """The host names of one public list. A short or a strange file stops the script."""
    kept = {h for h in (n.strip().lower() for n in names) if HOST.fullmatch(h)}
    if len(kept) < fewest or known not in kept:
        raise SystemExit(f"only {len(kept)} hosts, or no {known}: this is not the list")
    return kept


def main() -> int:
    free_file, free_sha, gone_file, gone_sha = sys.argv[1:]
    for sha in (free_sha, gone_sha):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise SystemExit("give the 40-character commit id after each list")
    raw = json.loads(Path(free_file).read_text(encoding="utf-8"))
    free = _hosts([h for h in raw if isinstance(h, str)], 10_000, "gmail.com")
    gone = _hosts(Path(gone_file).read_text(encoding="utf-8").splitlines(), 5_000, "mailinator.com")
    kept = free | gone | set(ADDED)
    head = [
        "# Free and disposable mail domains: nobody can own one, so none of them can",
        "# claim a company (signin_and_joining.md §3.7). acb_auth/public_mail.py reads it.",
        "# Source: https://github.com/microlinkhq/free-email-domains (domains.json)",
        f"# Commit: {free_sha}",
        "# Licence: MIT, Copyright (c) 2017 Microlink. See THIRD_PARTY_NOTICES.md.",
        "# Source: https://github.com/disposable-email-domains/disposable-email-domains",
        f"# Commit: {gone_sha}",
        "# Licence: CC0 1.0. See THIRD_PARTY_NOTICES.md.",
        f"# Copied: {datetime.datetime.now(datetime.UTC).date().isoformat()}",
        f"# Added by Metorite: {' '.join(sorted(ADDED))}",
        "# GENERATED by scripts/refresh_public_mail_domains.py. Do not edit it by hand.",
    ]
    OUT.write_text("\n".join([*head, *sorted(kept)]) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(kept)} hosts: {len(free)} free, {len(gone - free)} more disposable, "
          f"{len(set(ADDED) - free - gone)} of ours")
    return 0


if __name__ == "__main__":
    sys.exit(main())
