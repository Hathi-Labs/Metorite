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
#: reviewer found. The other blocks are of SGN-5b, checked on 2026-12-29:
#: relays, private and member mail, Fastmail, India, the world, and the big brands.
#:
#: The last block is a sweep. It is each ``<brand>.<country>`` whose MX record names
#: the mail servers of that brand, for 14 brands. Only the brand can own one.
#:
#: ⚠️ A host is here when strangers can hold an address there, also when the
#: provider uses it for its staff. A leak costs more than a refused switch.
#: A host that we know only as a staff domain stays out: ``bsnl.co.in``, ``mtnl.in``.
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

012.net.il adinet.com.uy aliceadsl.fr alum.mit.edu alumni.stanford.edu amis.net asianetindia.com
belgacom.net bezeqint.net blu.it bol.net.in cantv.net cegetel.net chariot.net.au clicknet.ro
club-internet.fr comhem.se computer.org countermail.com digikabel.hu dismail.de email.de etb.net.co
eunet.rs ewetel.net f2s.com fastwebnet.it fibertel.com.ar firemail.de firemail.eu giga.net.tw go2.pl
hkbn.net i-cable.com ihug.co.nz india.com inet.fi inet.hr infinito.it internet.is invitel.hu
ix.netcom.com kabelbw.de ksts.seed.net.tw lineone.net mac.hush.com macau.ctm.net madasafish.com
magenta.de mediacombb.net mi.cl mnet-online.de mts.net mts.rs mymts.net nbnet.nb.ca ndf.vsnl.net.in
neostrada.pl net.hr netcologne.de netcom.com netscape.com netvision.net.il nl.rogers.com nordnet.fr
numericable.fr onetel.com orange.net orcon.net.nz osnanet.de paradise.net.nz post.harvard.edu r7.com
rdslink.ro saudi.net.sa saunalahti.fi sbb.rs sdf.org simnet.is simplelogin.fr simplelogin.io siol.net
so-net.net.tw soverin.net speedy.com.ar stofanet.dk supanet.com superig.com.br superonline.com
systemli.org t-2.net teksavvy.com tele2.se telia.no tim.it tiscalinet.it tpgi.com.au ttmail.com
une.net.co utanet.at vodafone.it volny.cz vsnl.net.in vtr.net welho.com wmconnect.com xmail.ru
xplornet.com yahoo.ne.jp zoznam.sk

aol.asia aol.at aol.be aol.ch aol.cl aol.co.nz aol.com.ar aol.com.au aol.com.br aol.com.co aol.com.mx
aol.com.tr aol.com.ve aol.cz aol.dk aol.es aol.fi aol.hk aol.in aol.it aol.jp aol.kr aol.nl aol.pl
aol.ru aol.se aol.tw fastmail.ae fastmail.au fastmail.biz fastmail.co.in fastmail.gg fastmail.io
fastmail.nz fastmail.so gmx.ac gmx.ad gmx.ag gmx.ax gmx.az gmx.biz gmx.bz gmx.cn gmx.co gmx.co.at
gmx.co.il gmx.co.in gmx.co.za gmx.com.bo gmx.com.br gmx.com.es gmx.com.im gmx.com.my gmx.com.ng
gmx.com.py gmx.com.tr gmx.do gmx.eu gmx.gd gmx.hn gmx.info gmx.it gmx.jp gmx.lc gmx.lu gmx.mx gmx.org
gmx.ph gmx.re gmx.ru gmx.sc gmx.se gmx.sx gmx.tm gmx.vn gmx.wf hotmail.ac hotmail.as hotmail.at
hotmail.ba hotmail.bb hotmail.bs hotmail.cl hotmail.co.at hotmail.co.pn hotmail.co.ug hotmail.co.ve
hotmail.com.bo hotmail.com.do hotmail.com.ly hotmail.com.my hotmail.com.ph hotmail.com.pl hotmail.com.ru
hotmail.com.sg hotmail.com.tt hotmail.com.uz hotmail.com.ve hotmail.ee hotmail.hk hotmail.info
hotmail.la hotmail.lt hotmail.lu hotmail.lv hotmail.ly hotmail.mn hotmail.mw hotmail.pn hotmail.rs
hotmail.sh hotmail.sk hotmail.ua hotmail.vu hushmail.ai hushmail.at hushmail.biz hushmail.co.uk
hushmail.im hushmail.info hushmail.me hushmail.org hushmail.uk hushmail.us hushmail.ws live.ch
live.com.co live.com.pe live.com.ph live.com.pk live.com.ve live.fi live.ph mail.com.ru outlook.bg
outlook.bz outlook.cm outlook.co outlook.co.cr outlook.com.es outlook.com.hr outlook.com.py
outlook.com.ua outlook.ec outlook.hn outlook.ht outlook.la outlook.mx outlook.pa outlook.pk outlook.ro
outlook.si outlook.uy yahoo.ar yahoo.bg yahoo.co.cz yahoo.co.nl yahoo.com.hr yahoo.ee yahoo.lt yahoo.lv
yahoo.sk yandex.al yandex.az yandex.ba yandex.co.il yandex.com.am yandex.com.ge yandex.com.tr yandex.ee
yandex.fi yandex.fr yandex.is yandex.kg yandex.lt yandex.lv yandex.md yandex.net yandex.se yandex.tj
yandex.tm yandex.ug yandex.uz zohomail.ae zohomail.ca zohomail.cn zohomail.com.cn zohomail.jp
zohomail.ru zohomail.sa zohomail.sg
""".split()  # noqa: SIM905 (one string on purpose, as the lists of flag_registry.py)


#: A new copy that loses more than this share of the hosts of today stops.
MOST_LOST = 0.01


def _hosts(names: list[str], fewest: int, known: str) -> set[str]:
    """The host names of one public list. A short or a strange file stops the script."""
    kept = {h for h in (n.strip().lower() for n in names) if HOST.fullmatch(h)}
    if len(kept) < fewest or known not in kept:
        raise SystemExit(f"only {len(kept)} hosts, or no {known}: this is not the list")
    return kept


def _stop_on_a_loss(kept: set[str]) -> None:
    """A half download is a valid list that is short. The hosts of today show it."""
    today = {ln for ln in OUT.read_text(encoding="utf-8").splitlines() if ln and ln[0] != "#"}
    lost = today - kept
    if len(lost) > len(today) * MOST_LOST:
        raise SystemExit(f"{len(lost)} hosts of today are gone, such as {min(lost)}: a file is not "
                         "whole. When the public list really dropped them, raise MOST_LOST.")


def main() -> int:
    free_file, free_sha, gone_file, gone_sha = sys.argv[1:]
    for sha in (free_sha, gone_sha):
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise SystemExit("give the 40-character commit id after each list")
    raw = json.loads(Path(free_file).read_text(encoding="utf-8"))
    free = _hosts([h for h in raw if isinstance(h, str)], 10_000, "gmail.com")
    gone = _hosts(Path(gone_file).read_text(encoding="utf-8").splitlines(), 5_000, "mailinator.com")
    kept = free | gone | set(ADDED)
    _stop_on_a_loss(kept)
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
