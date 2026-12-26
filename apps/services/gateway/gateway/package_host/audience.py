"""Who can use a Studio app, for its owner (WS-STU SHARE-3a-1, task 6699).

Spec: ``project-docs/specs/ai_studio_rows/SHARE-3a-1.md``. The route is
``GET /studio/packages/{id}/audience`` of ``routes/studio/packages.py``. The
control on the app page (SHARE-3a-2) and the chat (SHARE-3a-3) read the same
answer and the same words.

This module is pure. It takes the rows of ``store.read_audience`` and gives
the answer. It holds no rule of its own about an install:

* ``resolve.INSTALL_LIVE_FROM_SQL`` decides which install shows
  (``AudienceInstall.live``).
* ``resolve.widest_per_app``, by ``resolve.order_key``, decides which install
  wins in front of one person.

⚠️ **The answer follows the sidebar and the open route**, for a tool too. A
tool RUN can differ: ``packages_store.runnable_tool_files`` lets a repair pin
beat a wider install.

**The right to AI Studio.** A person also needs ``feature:studio`` to open an
app. The route reads that right for the people of the page, one statement after
the installs, so it can be newer by one statement. A person without it has
``can_use`` false and the reason :data:`NO_STUDIO`. The answer does not read it
for the counts in ``not_checked``.

**A pin is no share.** A colleague can hold a private install as a repair pin,
which the owner never shared. It decides the version of that person. It is
never in ``installs``, and it makes nobody a row of ``people``. A person of a
share who uses a pin has the ``through`` value :data:`COPY`. The
``private_copies`` count holds the people who use the app through it alone.

**The words** are plain sentences. The ones about the teams and the company are
the same on each page. The ones about people cover the page only, and one
sentence counts the people of the other pages. A sentence never holds a slug, an id, an enum or an address. It names
at most :data:`NAMES_IN_A_SENTENCE` teams or people, then a count of the rest. A
name comes from another person, so :func:`_name` puts it on one line and cuts
it. A name that holds an address counts as no name. A reader that gives the
words to a model must treat them as text that other people wrote.

**The privacy rules.** A ``removed`` person never comes out of the store. A
person whose account is not active shows only in ``people_without_access``.

Fences: ``tests/unit/test_studio_package_audience.py`` and, on a real
database, ``tests/unit/test_studio_package_audience_r8.py``. Its parity case
compares the answer with ``resolve.visible_installs`` and with the open route.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from gateway.package_host.resolve import InstallRow, order_key, widest_per_app
from gateway.package_host.store import (
    AudienceInstall,
    AudiencePerson,
    AudienceRows,
    RolePerson,
)

#: The most installs of one answer. A count holds the rest. The people come in
#: pages of ``store.AUDIENCE_PAGE``.
MAX_INSTALLS_SHOWN = 100
#: The counts of people for which the answer does not read the right to AI Studio.
NOT_CHECKED = ("people_more", "private_copies")
#: The most names in one sentence.
NAMES_IN_A_SENTENCE = 5
#: The longest name, in characters.
MAX_NAME_CHARS = 80

EVERYONE = "Everyone in the company"

#: Why an install does not show now.
APP_PAUSED = "app_paused"
INSTALL_PAUSED = "install_paused"
ENDED = "ended"
TEAM_GONE = "team_gone"
IN_FRONT = "another_install_in_front"
NOT_PUBLISHED = "not_published"
NOT_LIVE = "not_live"
NO_STUDIO = "no_studio"
#: The ``through`` of a person who uses a private copy of their own.
COPY = "copy"

#: The end of a sentence about an install that does not show now.
_BECAUSE = {
    INSTALL_PAUSED: "because it is paused",
    ENDED: "because its end date passed",
    NOT_PUBLISHED: "because the app is not published yet",
    NOT_LIVE: "because it is not active",
}


#: Why an install or a share sits behind the org install.
IN_FRONT_OF_ALL = "because everyone in the company who has AI Studio has the app"


def _name(raw: str | None) -> str | None:
    """*raw* on one line and at most :data:`MAX_NAME_CHARS` long. None for an
    empty name and for a name that holds an address. A cut ends before a joiner
    (U+200C, U+200D), because a joiner at an end is a hidden character."""
    clean = " ".join((raw or "").split())
    if not clean or "@" in clean:
        return None
    return clean if len(clean) <= MAX_NAME_CHARS else clean[:MAX_NAME_CHARS].rstrip(" \u200c\u200d")


def _cap(sentence: str) -> str:
    """*sentence* with a capital. Only for a start in our own words, because a
    name such as "de Vries" keeps its form."""
    return sentence[:1].upper() + sentence[1:]


def _join(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def _phrase(names: Sequence[str | None], one: str, many: str) -> str:
    """*names* as a phrase: ``A``, ``A and B``, ``A, B and 3 more people``, or
    ``A and a person with no name``. The people with a name come first."""
    named = [n for n in names if n is not None]
    shown = named[:NAMES_IN_A_SENTENCE]
    more = len(names) - len(shown)
    if len(named) > len(shown):
        shown.append(f"{more} more {one if more == 1 else many}")
    elif more:
        shown.append(f"a {one} with no name" if more == 1 else f"{more} {many} with no name")
    return _join(shown)


def _people(names: Sequence[str | None]) -> str:
    return _phrase(names, "person", "people")


def _people_first(names: Sequence[str | None]) -> str:
    """:func:`_people` at the start of a sentence. The people with a name come
    first, so the phrase starts in our own words only when no person has one."""
    phrase = _people(names)
    return phrase if any(n is not None for n in names) else _cap(phrase)


def _teams(
    installs: Sequence[AudienceInstall], note: Callable[[AudienceInstall], str] | None = None
) -> str:
    """``the team A``, ``the teams A, B and 3 more teams``, or ``a team with no
    name``. *note* adds a text to each name."""
    names = [_name(i.team) for i in installs]
    if note is not None:
        names = [
            f"{n or 'a team with no name'} ({note(i)})"
            for n, i in zip(names, installs, strict=True)
        ]
        return _phrase(names, "team", "teams")
    named = sum(n is not None for n in names)
    start = "" if not named else "the team " if named == 1 else "the teams "
    return start + _phrase(names, "team", "teams")


def _row(install: AudienceInstall) -> InstallRow:
    """*install* as the resolve orders it. Each install is of one app."""
    return InstallRow(
        id=install.id,
        app_id="",
        scope_kind=install.scope_kind,
        scope_subject=install.scope_subject,
        created_at=install.created_at,
        manifest=None,
        version=install.version,
    )


def _first(installs: Iterable[AudienceInstall]) -> str | None:
    """The id of the install that wins, or None. ``resolve`` holds the rule."""
    kept = widest_per_app(_row(i) for i in installs)
    return kept[0].id if kept else None


class _Audience:
    """The rows of one app, with the winner for each install and person."""

    def __init__(self, rows: AudienceRows, owner: str, studio: Collection[str]) -> None:
        self.rows = rows
        self.owner = owner
        self.installs = sorted(rows.installs, key=lambda i: order_key(_row(i)))
        self.by_id = {i.id: i for i in self.installs}
        self.open = {i.id for i in self.installs if i.live}
        self.org = next((i for i in self.installs if i.scope_kind == "org"), None)
        self.everyone = self.org is not None and self.org.id in self.open
        self.reach: dict[str, list[AudiencePerson]] = defaultdict(list)
        for person in rows.people:
            if person.status == "active":
                self.reach[person.email].append(person)
        #: The active people of a share, and never the owner or a mere pin.
        self.shared = {
            e for e, found in self.reach.items() if e != owner and any(p.shared for p in found)
        }
        #: The people of the page, by address, and the ones with no AI Studio.
        self.page = sorted(self.shared & rows.page_emails())
        self.no_studio = {e for e in self.page if e not in studio}
        self.no_access = len(
            {p.email for p in rows.people if p.shared and p.status != "active"} - {owner}
        )
        #: The active people that each private install runs for.
        self.reached_by: dict[str, list[str]] = defaultdict(list)
        for email, found in self.reach.items():
            for person in found:
                if self._runs_for(person):
                    self.reached_by[person.install_id].append(email)
        #: The install that wins for each active person, or None.
        self.picked = {email: self._pick(found) for email, found in self.reach.items()}
        self.reasons = {i.id: self._reason(i) for i in self.installs}
        #: The people who use the app through a pin alone.
        self.copies = sum(
            1
            for e, picked in self.picked.items()
            if e != owner
            and e not in self.shared
            and picked is not None
            and self.by_id[picked].scope_kind == "private"
        )

    def _runs_for(self, person: AudiencePerson) -> bool:
        """A draft install shows to its holder only, as in ``INSTALLS_SQL``."""
        return not (person.shared and self.by_id[person.install_id].version is None)

    def _pick(
        self, found: Sequence[AudiencePerson], *, unshared: bool = False, plus: str | None = None
    ) -> str | None:
        """The install that wins for one person. With *unshared*, the share of
        the owner is gone already. *plus* is one more install that reaches the
        person: the one that a share is about to give."""
        ids = {
            p.install_id
            for p in found
            if p.install_id in self.by_id
            and self._runs_for(p)
            and not (unshared and p.shared and self.yours(self.by_id[p.install_id]))
        }
        ids |= {team for p in found for team in p.teams}
        if self.org is not None:
            ids.add(self.org.id)
        if plus in self.by_id:
            ids.add(str(plus))
        return _first(self.by_id[i] for i in ids if i in self.open)

    def off(self, install: AudienceInstall) -> str | None:
        """Why *install* shows to nobody now, or None."""
        if install.scope_kind == "group" and install.team is None:
            return TEAM_GONE
        if self.rows.paused:
            return APP_PAUSED
        if install.ended:
            return ENDED
        if install.state != "active":
            return INSTALL_PAUSED
        return NOT_LIVE if install.id not in self.open else None

    def behind_org(self, install: AudienceInstall) -> bool:
        """True when the org install sits in front of the open *install*."""
        rivals = [install] if self.org is None or not self.everyone else [install, self.org]
        return _first(rivals) != install.id

    def _reason(self, install: AudienceInstall) -> str | None:
        """Why *install* does not show now, or None when it shows."""
        if off := self.off(install):
            return off
        if install.scope_kind == "private":
            emails = self.reached_by[install.id]
            hidden = bool(emails) and all(self.picked[e] != install.id for e in emails)
        else:
            hidden = self.behind_org(install)
        return IN_FRONT if hidden else None

    def wins(self, email: str, *, unshared: bool = False, plus: str | None = None
             ) -> AudienceInstall | None:
        """The install that an active person uses, by :meth:`_pick`, or None."""
        found = self.reach.get(email)
        picked = self._pick(found, unshared=unshared, plus=plus) if found else None
        return None if picked is None else self.by_id[picked]

    def yours(self, install: AudienceInstall) -> bool:
        return install.scope_kind == "private" and install.scope_subject == self.owner

    def older(self, install: AudienceInstall) -> bool:
        live = self.rows.live_version
        return install.version is not None and live is not None and install.version < live

    def person_name(self, email: str) -> str | None:
        return _name(self.reach[email][0].name)

    def person_reason(self, email: str) -> str | None:
        """Why the person cannot use the app now, or None."""
        if self.picked[email] is not None:
            return NO_STUDIO if email in self.no_studio else None
        found = self.reach[email]
        first = _first(self.by_id[p.install_id] for p in found if p.shared)
        # An open install that does not run for the person is a draft.
        return NOT_PUBLISHED if first is None or first in self.open else self.reasons[first]

    def uses(self, email: str) -> AudienceInstall | None:
        """The install that a person of the page uses, or None."""
        picked = self.picked[email]
        return None if picked is None or email in self.no_studio else self.by_id[picked]

    def through(self, used: AudienceInstall) -> str | None:
        """How a person gets *used*: ``org``, ``group``, :data:`COPY` for a
        private install of their own, or None for the share of the owner."""
        if used.scope_kind != "private":
            return used.scope_kind
        return None if self.yours(used) else COPY

    def share_hidden(self, email: str) -> bool:
        """True when an open share of the person sits behind the org install."""
        used = self.uses(email)
        return (
            used is not None
            and used.scope_kind == "org"
            and any(
                p.shared and p.install_id in self.open and self._runs_for(p)
                for p in self.reach[email]
            )
        )


def person_label(raw: str | None) -> str | None:
    """The name of a person as each answer about an audience shows it."""
    return _name(raw)


#: The ``through`` of a person who uses the share of the owner, in a card.
SHARED = "share"
#: The ``through`` of a person who gets the app in a way that the owner did not
#: give, in a card. It says no more, because the owner never sees whose it is.
OTHER = "other"


@dataclass(frozen=True)
class Reached:
    """How one named person gets the app, before and after an act (SHARE-3a-3a).

    ``now`` and ``after`` are ``{through, team, version}``, or None for a person
    who does not get it. ``through`` is ``org``, ``group``, :data:`OTHER` or
    :data:`SHARED`. ``now_id`` and ``after_id`` are the installs."""

    now: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    now_id: str | None = None
    after_id: str | None = None


def reached(
    rows: AudienceRows | None, owner: str, emails: Sequence[str], *, share: str | None = None
) -> dict[str, Reached]:
    """How each person of *emails* gets the app, now and after an act. *rows* is
    ``store.read_audience`` with ``only=emails``, so it holds each of them.

    *share* is the private install that a share gives. Without it, the act takes
    the share of the owner back. ``_Audience`` picks the install, so the card and
    the audience have one rule. The answer does not read the right to AI Studio.

    A paused app shows to nobody, so each value is then None. The caller says
    that the app is paused.

    A share can name each colleague, so :data:`OTHER` then has no version. An
    unshare names only the people that the owner shared with."""
    if rows is None:
        return dict.fromkeys(emails, Reached())
    who = _Audience(rows, owner.strip().lower(), ())

    def way(install: AudienceInstall | None) -> dict[str, Any] | None:
        if install is None:
            return None
        through = who.through(install) or SHARED
        other = through == COPY
        return {
            "through": OTHER if other else through,
            "team": _install_name(who, install) if install.scope_kind == "group" else None,
            "version": None if other and share is not None else install.version,
        }

    out = {}
    for email in emails:
        now = who.wins(email)
        after = who.wins(email, unshared=share is None, plus=share)
        out[email] = Reached(way(now), way(after), now and now.id, after and after.id)
    return out


#: Why a subject of a role map does not get the role now (SHARE-1g-1), beside the
#: reasons of an install above.
NOT_ACTIVE = "not_active"
NO_SHARE = "no_share"
NOT_IN_TEAM = "not_in_team"
IS_OWNER = "owner"
NO_PEOPLE = "no_people"


def in_front(
    rows: AudienceRows | None, owner: str, install_id: str
) -> tuple[AudienceInstall | None, list[AudienceInstall]]:
    """The install *install_id* while it is open, and each open install that wins
    against it for a person whom both reach, by ``resolve.order_key``. None and an
    empty list when the install shows to nobody."""
    if rows is None:
        return None, []
    who = _Audience(rows, owner.strip().lower(), ())
    install = who.by_id.get(install_id)
    if install is None or who.off(install):
        return None, []
    ahead = who.installs[: who.installs.index(install)]
    return install, [i for i in ahead if i.id in who.open]


@dataclass(frozen=True)
class Crowd:
    """The active people of a team or of the org, and never the owner (SHARE-1g-1).

    ``gets`` counts the ones who open the app through the install of the map.
    ``front`` counts the ones with another install in front, and ``shut`` the ones
    whom the install reaches first and who have no AI Studio."""

    people: int = 0
    gets: int = 0
    front: int = 0
    shut: int = 0


def crowds(
    people: Iterable[RolePerson], teams: Sequence[str], studio: Collection[str]
) -> dict[str, Crowd]:
    """The :class:`Crowd` of each of *teams* and of ``org``. *people* is
    ``store.read_role_people`` with the same *teams*. Pure. It counts each kind of
    person once, so the cost follows the kinds."""
    kinds = Counter(
        (p.asked, p.front, p.mine and not p.front, p.email in studio) for p in people
    )
    found: dict[str, Counter[str]] = defaultdict(Counter)
    for (asked, front, first, opens), n in kinds.items():
        mine = {"org", *(teams[int(place) - 1] for place in asked.split())}
        for subject in mine:
            found[subject]["people"] += n
            found[subject]["gets"] += n if first and opens else 0
            found[subject]["shut"] += n if first and not opens else 0
            found[subject]["front"] += n if front else 0
    return {s: Crowd(**{k: found[s][k] for k in ("people", "gets", "front", "shut")})
            for s in (*teams, "org")}


def role_reach(
    rows: AudienceRows | None,
    owner: str,
    install_id: str,
    subjects: Iterable[str],
    teams: Mapping[str, str | None],
    studio: Collection[str],
    crowd: Mapping[str, Crowd],
) -> dict[str, dict[str, Any]]:
    """If each of *subjects* gets its role from the install *install_id*
    (SHARE-1g-1), as ``{subject: {name, opens, reason, ..}}``. Pure.

    *rows* is ``store.read_audience`` with ``only`` the people of *subjects*,
    *teams* is ``store.group_names``, *studio* holds the people with AI Studio, and
    *crowd* is :func:`crowds`. :func:`reached` picks the install of each person, so
    this holds no rule of who sees the app.

    ``opens`` of a person is true when that person opens the app through THIS
    install, because no other install gives its roles. The owner opens it as the
    owner, so a role changes nothing (:data:`IS_OWNER`). A person with a wider or
    an older install in front gets :data:`IN_FRONT`, also when they have no share,
    because a share does not help them. ``studio`` stands beside the reason, because
    a person without AI Studio needs that too, whatever the reason is. It is None for
    a person with no active account.

    A team and ``org`` have ``gets`` and ``people`` in place of ``studio``: how many
    of the active ``people`` open the app through THIS install. The owner is in
    neither. ``opens`` is true when ``gets`` is over zero. At zero, the reason is the
    one of the most people. ``no_studio`` comes first, because then the install
    reaches somebody."""
    me = owner.strip().lower()
    who = None if rows is None else _Audience(rows, me, studio)
    install = None if who is None else who.by_id.get(install_id)
    asked = sorted(subjects)
    ways = reached(rows, me, [s for s in asked if "@" in s], share=install_id)
    named = {} if rows is None else {p.email: p.name for p in rows.people}
    # An archived install is in no row of the audience.
    off = NOT_LIVE if who is None or install is None else who.off(install)
    outside = NO_SHARE if install and install.scope_kind == "private" else NOT_IN_TEAM

    def wide(subject: str, found: Crowd) -> str | None:
        if subject != "org" and subject not in teams:
            return TEAM_GONE
        if off or found.gets:
            return off
        if not found.people:
            return NO_PEOPLE
        if found.shut:
            return NO_STUDIO
        return IN_FRONT if 2 * found.front >= found.people else outside

    def person(email: str) -> str | None:
        if email == me:
            return IS_OWNER
        if who is None or email not in who.reach:
            return NOT_ACTIVE
        if off or install is None:
            return off
        way = ways[email]
        if way.after_id != install.id:
            return IN_FRONT
        if way.now_id != install.id:
            return outside
        return None if email in studio else NO_STUDIO

    out: dict[str, dict[str, Any]] = {}
    for s in asked:
        if "@" in s:
            reason, name = person(s), named.get(s)
            more: dict[str, Any] = {"studio": None if reason == NOT_ACTIVE else s in studio}
        else:
            found = crowd.get(s, Crowd())
            reason, name = wide(s, found), teams.get(s)
            more = {"gets": 0 if reason else found.gets, "people": found.people}
        out[s] = {"name": _name(name), "opens": reason is None, "reason": reason, **more}
    return out


def _install_name(who: _Audience, install: AudienceInstall) -> str | None:
    if install.scope_kind == "org":
        return EVERYONE
    if install.scope_kind == "group":
        return "A team that is gone" if install.team is None else _name(install.team)
    return "You" if who.yours(install) else None


def _install_out(who: _Audience, install: AudienceInstall) -> dict[str, Any]:
    reason = who.reasons[install.id]
    return {
        "scope_kind": install.scope_kind,
        "scope": "private" if install.scope_kind == "private" else install.scope_subject,
        "name": _install_name(who, install),
        "yours": who.yours(install),
        "version": install.version,
        "older_version": who.older(install),
        "state": install.state,
        "ends_at": None if install.ends_at is None else install.ends_at.isoformat(),
        "shows_now": reason is None,
        "hidden_reason": reason,
    }


def _person_out(who: _Audience, email: str) -> dict[str, Any]:
    install = who.uses(email)
    return {
        "user_id": who.reach[email][0].user_id,
        "email": email,
        "name": who.person_name(email),
        "shared_by_you": any(
            p.shared and who.yours(who.by_id[p.install_id]) for p in who.reach[email]
        ),
        "can_use": install is not None,
        "version": None if install is None else install.version,
        "through": None if install is None else who.through(install),
        "through_team": (
            _install_name(who, install)
            if install is not None and install.scope_kind == "group"
            else None
        ),
        "hidden_reason": who.person_reason(email),
    }


def _version_words(who: _Audience, teams: Sequence[AudienceInstall]) -> list[str]:
    """The sentence about each install that stays on an older version."""
    newest = f"The newest version is {who.rows.live_version}."
    if who.everyone and who.org is not None:
        return (
            [f"Everyone stays on version {who.org.version}. {newest}"] if who.older(who.org) else []
        )
    old = [t for t in teams if who.older(t)]
    if not old:
        return []
    if len(old) == 1:
        return [_cap(f"{_teams(old)} stays on version {old[0].version}. {newest}")]
    names = _teams(old, lambda t: f"version {t.version}")
    return [f"These teams stay on an older version: {names}. {newest}"]


def _team_words(who: _Audience, teams: Sequence[AudienceInstall]) -> list[str]:
    out = []
    shown = [t for t in teams if who.reasons[t.id] is None]
    if shown:
        out.append(f"Members of {_teams(shown)} who have AI Studio can use this app.")
    out += _version_words(who, shown)
    hidden = [t for t in teams if who.reasons[t.id] == IN_FRONT]
    if hidden:
        verb, it = (
            ("has its own install", "it is")
            if len(hidden) == 1
            else ("have their own installs", "they are")
        )
        out.append(_cap(f"{_teams(hidden)} {verb}, but {it} hidden, {IN_FRONT_OF_ALL}."))
    return out


def _people_words(who: _Audience, emails: Sequence[str]) -> list[str]:
    """The sentences about the people of the shares, in the order of *emails*."""

    def names(kind: str | None) -> list[str | None]:
        return [
            who.person_name(e)
            for e in emails
            if (used := who.uses(e)) is not None and who.through(used) == kind
        ]

    out = []
    if own := names(None):
        out.append(f"{_people_first(own)} can use this app.")
    if team := names("group"):
        verb = "gets" if len(team) == 1 else "get"
        out.append(
            f"{_people_first(team)} {verb} this app through a team, at the version of that team."
        )
    if copy := names(COPY):
        verb = "uses" if len(copy) == 1 else "use"
        out.append(
            f"{_people_first(copy)} {verb} a private copy of this app, and not the one that "
            "you shared."
        )
    if org := [who.person_name(e) for e in emails if who.share_hidden(e)]:
        verb = "has" if len(org) == 1 else "have"
        out.append(
            f"{_people_first(org)} also {verb} a personal share, but it is hidden, {IN_FRONT_OF_ALL}."
        )
    for reason, because in _BECAUSE.items():
        if off := [who.person_name(e) for e in emails if who.person_reason(e) == reason]:
            out.append(f"The share with {_people(off)} does not work now, {because}.")
    if shut := [who.person_name(e) for e in emails if who.person_reason(e) == NO_STUDIO]:
        verb = "has" if len(shut) == 1 else "have"
        out.append(f"{_people_first(shut)} {verb} a share, but cannot open it without AI Studio.")
    return out


def _other_words(who: _Audience) -> list[str]:
    """The people of the other pages. It says only that they have a share."""
    more = len(who.shared) - len(who.page)
    if not more:
        return []
    return [
        "1 other person has a share, and is not on this page."
        if more == 1
        else f"{more} other people have a share, and are not on this page."
    ]


def _closed_words(who: _Audience, teams: Sequence[AudienceInstall]) -> list[str]:
    """The sentences about the installs that ended or are paused."""
    out = []
    for reason, because in _BECAUSE.items():
        if who.org is not None and who.reasons[who.org.id] == reason:
            out.append(f"The install for everyone in the company does not show now, {because}.")
        if off := [t for t in teams if who.reasons[t.id] == reason]:
            out.append(f"The install for {_teams(off)} does not show now, {because}.")
        if any(who.yours(i) and who.reasons[i.id] == reason for i in who.installs):
            out.append(f"Your own install does not show now, {because}.")
    return out


def _paused_words(
    who: _Audience, teams: Sequence[AudienceInstall], emails: Sequence[str]
) -> list[str]:
    """A paused app: nobody uses it, and the sentence still names who has it."""
    out = ["This app is paused, so nobody can use it now."]
    kept = [t for t in teams if not t.ended]
    if who.org is not None and not who.org.ended:
        out.append("It is shared with everyone in the company.")
    elif kept:
        out.append(f"It is shared with {_teams(kept)}.")
    held = [
        who.person_name(e)
        for e in emails
        if any(p.shared and not who.by_id[p.install_id].ended for p in who.reach[e])
    ]
    if held:
        out.append(
            f"It is also shared with {_people(held)}."
            if len(out) > 1
            else f"It is shared with {_people(held)}."
        )
    return out + _other_words(who)


def _words(who: _Audience, emails: Sequence[str]) -> list[str]:
    teams = [i for i in who.installs if i.scope_kind == "group" and i.team is not None]
    if who.rows.paused:
        out = _paused_words(who, teams, emails)
    else:
        out = [f"{EVERYONE} who has AI Studio can use this app."] if who.everyone else []
        out += _team_words(who, teams)
        out += _people_words(who, emails)
        out += _other_words(who)
        shown = any(who.reasons[t.id] is None for t in teams)
        if who.copies:
            out.append(
                "1 person keeps a private copy of this app, which you did not share."
                if who.copies == 1
                else f"{who.copies} people keep a private copy of this app, which you did not share."
            )
        used = any(who.uses(e) for e in emails) or any(
            who.picked[e] for e in who.shared.difference(who.page)
        )
        if not (who.everyone or shown or who.copies or used):
            out.insert(
                0,
                "Nobody else can use this app."
                if who.rows.live_version is not None
                else "This app is not published yet, so nobody else can use it.",
            )
        out += _closed_words(who, teams)
    if gone := sum(r == TEAM_GONE for r in who.reasons.values()):
        out.append(
            "1 install was for a team that is gone, so nobody uses it."
            if gone == 1
            else f"{gone} installs were for teams that are gone, so nobody uses them."
        )
    if who.no_access:
        out.append(
            "1 person has a share but no access, because the account is not active."
            if who.no_access == 1
            else f"{who.no_access} people have a share but no access, because their "
            "accounts are not active."
        )
    return out


def audience_out(rows: AudienceRows, owner: str, studio: Collection[str]) -> dict[str, Any]:
    """The answer of the route for *owner*, the session member who owns the app.
    *studio* holds the addresses of the page whose member has AI Studio.

    ``installs`` holds the org install and the install of the owner first, then
    the teams in the order of the resolve. The install of another person is a
    repair pin, so it is not in the list. ``people`` holds one page of the
    active people of a share, by address, and never the owner. ``next_after``
    asks for the page after it, and ``people_more`` counts the people after it.
    The installs are the same on each page. The words name people of the page."""
    who = _Audience(rows, owner.strip().lower(), studio)
    page = who.page
    more = sum(e > page[-1] for e in who.shared) if page else 0
    named = sorted(page, key=lambda e: ((who.person_name(e) or "").casefold(), e))
    listed = [i for i in who.installs if i.scope_kind != "private" or who.yours(i)]
    listed.sort(key=lambda i: not (i.scope_kind == "org" or who.yours(i)))
    return {
        "live_version": rows.live_version,
        "paused": rows.paused,
        "words": _words(who, named),
        "not_checked": list(NOT_CHECKED),
        "installs": [_install_out(who, i) for i in listed[:MAX_INSTALLS_SHOWN]],
        "installs_more": max(0, len(listed) - MAX_INSTALLS_SHOWN),
        "people": [_person_out(who, e) for e in page],
        "people_more": more,
        "next_after": who.reach[page[-1]][0].user_id if more else None,
        "people_without_access": who.no_access,
        "private_copies": who.copies,
    }
