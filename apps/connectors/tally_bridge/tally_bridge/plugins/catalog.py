"""The table of the connector kinds (CONN-2, ``integrations_console.md`` §3.8.16.2).

Each record holds the kind, the label, the systems that offer it and the words
of the tray when the local system does not answer. The table is pure: it
imports nothing of the program, so ``settings.py`` checks the kind here with
no import cycle (CONN-D2). ``factories.py`` holds the parts that import a
reader or tools.

The systems are ``windows`` and ``macos``. :func:`this_system` reads
``sys.platform``. Any other platform, such as a dev box or a CI runner on
Linux, is ``dev``, and ``dev`` offers every kind, so the tests on Linux keep
working. The Business Central row is here, so the settings of BC-OP-2 stay
valid on Windows. BC-OP-4b (task 5609) adds its factories.

The kind ``UNSET`` ("") means "not chosen yet". Each system accepts it, and
``offered`` never lists it. :func:`default_kind` gives the kind of a new
install: ``tally`` on Windows and on a dev box, so an old Windows settings file
with no ``KIND`` stays Tally, and ``UNSET`` on macOS, where the person chooses
the kind on the setup page.

Fence: ``tests/unit/test_tally_bridge_fences.py`` (this file imports nothing of
the program) and ``tests/unit/test_connector_plugins.py``.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass

WINDOWS = "windows"
MACOS = "macos"
#: A dev box or a CI runner. It offers every kind of the table.
DEV = "dev"

#: The tray words when the status file names no kind, or a kind that the
#: table does not hold. They are the words of Tally, the first kind.
DEFAULT_CLOSED_WORDS = "TallyPrime is closed"


class PluginError(ValueError):
    """A kind that the table does not hold, or that this system does not offer."""


@dataclass(frozen=True)
class Plugin:
    kind: str
    label: str
    systems: frozenset[str]
    closed_words: str


PLUGINS: tuple[Plugin, ...] = (
    Plugin(
        kind="tally",
        label="TallyPrime",
        # CONN-D4: TallyPrime is a Windows program. macOS does not offer it.
        systems=frozenset({WINDOWS}),
        closed_words="TallyPrime is closed",
    ),
    Plugin(
        kind="business-central",
        label="Business Central (on-premises)",
        # CONN-D4 and BC-D4a: Business Central runs on Windows and on macOS.
        # Only the row is here. Its factories are BC-OP-4b's (task 5609), so
        # until then ``factories.for_kind`` refuses this kind with one sentence.
        systems=frozenset({WINDOWS, MACOS}),
        closed_words="Business Central does not answer",
    ),
)

#: "Not chosen yet". It is valid on each system. ``offered`` never lists it.
UNSET = ""
UNSET_PLUGIN = Plugin(
    kind=UNSET,
    label="Not chosen",
    systems=frozenset({WINDOWS, MACOS}),
    closed_words="No connector kind is chosen",
)

_BY_KIND = {p.kind: p for p in PLUGINS}
#: The kind of a new install on each system (CONN-D4). Any other system is UNSET.
_DEFAULT_KIND = {WINDOWS: "tally", DEV: "tally"}


def this_system(platform: str | None = None) -> str:
    """``windows`` on win32, ``macos`` on darwin, else ``dev``."""
    name = sys.platform if platform is None else platform
    if name == "win32":
        return WINDOWS
    if name == "darwin":
        return MACOS
    return DEV


def offered(system: str) -> tuple[str, ...]:
    """The kinds that *system* offers, in the order of the table. ``dev``
    offers each kind of the table."""
    return tuple(p.kind for p in PLUGINS if system == DEV or system in p.systems)


def default_kind(system: str) -> str:
    """The kind of a new install on *system*: ``tally`` on Windows and on a dev
    box, and ``UNSET`` on macOS."""
    return _DEFAULT_KIND.get(system, UNSET)


def get(kind: str, system: str) -> Plugin:
    """The record of *kind*. ``UNSET`` gives ``UNSET_PLUGIN`` on each system.
    Raises ``PluginError`` with one plain sentence when the table does not
    hold the kind, or *system* does not offer it."""
    if kind == UNSET:
        return UNSET_PLUGIN
    plugin = _BY_KIND.get(kind)
    if plugin is None or kind not in offered(system):
        raise PluginError(f"This computer does not offer the connector kind {kind!r}.")
    return plugin


def closed_words(kind: object) -> str:
    """The tray words of *kind* when its local system does not answer. A
    missing or unknown kind gives the words of Tally."""
    if kind == UNSET:
        return UNSET_PLUGIN.closed_words
    plugin = _BY_KIND.get(kind) if isinstance(kind, str) else None
    return plugin.closed_words if plugin is not None else DEFAULT_CLOSED_WORDS
