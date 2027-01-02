"""The ONE rule of a ready place (FORGE-READY, task 7330, READY-1a).

Spec: ``project-docs/specs/metorite_forge.md`` §21.1 to §21.5.

:func:`place_ready` says if an agent can start on a machine now, for the
conditions 1 to 4 of §21.1. Five callers ask it, and none of them has a rule
of its own:

* the list, ``agent_places.make_places``;
* the press and the restart on another machine, ``agent_run_starts``;
* the take of a waiting start, ``agent_run_starts._take_orders``;
* the step of the setup dialog, :func:`setup_step` (task 7041).

**Pure.** It reads no database and no clock. The caller passes the facts, and
the caller holds condition 5 (the person, the task and the archived project).

**No decision reads what a CLI is.** The machine says what each CLI can do
(``takes_tasks``, ``signed_in`` and ``blocked`` of its report). So a CLI that
nobody made yet needs no change here. The key of a CLI is only compared with
the key that a start names. The names of :data:`_CLI_NAMES` are for the words.

**The words.** :func:`words` holds the one table of sentences and next steps
(§21.2). UX-5 binds them. ``fence: tests/unit/test_agent_place_ready.py``.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common.brand import branded
from acb_common.tool_refusals import ARCHIVED_PROJECT_REFUSAL

#: The codes of §21.1, by condition.
NOT_A_PLACE, NO_FOREMAN, OFFLINE = "not_a_place", "no_foreman", "offline"
FOREMAN_OLD, AGENT_MISSING, SIGNED_OUT = "foreman_old", "agent_missing", "signed_out"
NO_FOLDER = "no_folder"
ROOM, ACCOUNT, SIGN_IN = "room", "account", "sign_in"
NOT_YOUR_MACHINE, ARCHIVED = "not_your_machine", "archived"
#: The list could not read the machines (§21.5). Only ``agent_places`` gives
#: it. :func:`place_ready` never does, so no start and no order holds it.
NOT_CHECKED = "not_checked"

#: The words that a machine may send in ``blocked`` of a CLI (§21.3).
BLOCKED_WORDS: tuple[str, ...] = (ROOM, ACCOUNT, SIGN_IN)

#: The display names. They change no decision. Another CLI shows its key.
_CLI_NAMES = {
    "claude": "Claude Code", "codex": "Codex", "gemini": "Gemini CLI",
    "antigravity": "Google Antigravity CLI", "copilot": "GitHub Copilot CLI",
    "opencode": "OpenCode",
}

#: The closed list of the keys of the coding tools that Metorite knows.
CLI_KEYS: tuple[str, ...] = tuple(_CLI_NAMES)

#: The sentence and the next step of each code (§21.2).
_WORDS: dict[str, tuple[str, str | None]] = {
    OFFLINE: ("{machine} does not answer since {since}.",
              branded("Turn it on. If it is on, start Metorite on it again.")),
    NO_FOREMAN: ("{machine} is not set up to start agents.",
                 "Set it up in Integrations, AI agents."),
    FOREMAN_OLD: (branded("The Metorite program on {machine} is old."), "Update it there."),
    NO_FOLDER: ("{machine} has no folder for this project.", "Choose a folder on it."),
    AGENT_MISSING: ("No coding tool on {machine} can take a task.",
                    "Install one that can, and sign in."),
    SIGNED_OUT: ("{cli} is signed out on {machine}.", "Sign in to {cli} there."),
    SIGN_IN: ("The sign-in of {cli} on {machine} is not clear.", "Sign in to {cli} there."),
    ACCOUNT: ("The account of {cli} on {machine} is at its limit.",
              "Wait for the reset, or use another machine."),
    ROOM: ("{machine} is full.",
           "Wait until an agent there is done, or use another machine."),
    NOT_A_PLACE: (branded("Metorite cannot start an agent in this sign-in."),
                  "Pick a machine that is ready."),
    NOT_YOUR_MACHINE: ("You have no login on this machine.", "Pick a machine that is ready."),
    ARCHIVED: (ARCHIVED_PROJECT_REFUSAL, None),
    NOT_CHECKED: (branded("Metorite cannot check {machine} now."), "Try again in a minute."),
}

#: :data:`AGENT_MISSING` for a start that names a CLI, on a machine where
#: another CLI takes tasks. The sentence of the table is then false.
_OTHER_CLI_WORDS = ("{cli} on {machine} cannot take a task.",
                    "Start it with another tool, or use another machine.")


def pick_agent(wanted: str | None, agents: Sequence[Mapping[str, Any]]) -> tuple[str | None, str]:
    """``(the CLI of the start, "")``, or ``(None, why the order waits)``.

    *agents* are the rows of the report. An order that names a CLI gets that
    one, unless the machine does not have it or says that it is signed out.
    An order that names none gets the first CLI that is signed in, else the
    first that does not know. Only ``no`` refuses."""
    if wanted is None:
        first = next((a["agent"] for word in ("yes", "unknown") for a in agents
                      if a["signed_in"] == word), None)
        return first, "" if first else (SIGNED_OUT if agents else AGENT_MISSING)
    state = next((a["signed_in"] for a in agents if a["agent"] == wanted), None)
    if state is None:
        return None, AGENT_MISSING
    return (None, SIGNED_OUT) if state == "no" else (wanted, "")


@dataclass(frozen=True)
class Machine:
    """The facts of one connection of the member. *starts* is false for an
    editor sign-in. *foreman* is false for a machine that never reported one.
    *clis* are the rows of ``agents`` in the report, or ``None`` for a report
    with no list. *projects* are the projects with a folder there."""

    starts: bool = True
    foreman: bool = True
    silent: bool = False
    clis: Sequence[Mapping[str, Any]] | None = ()
    projects: Collection[str] = ()


@dataclass(frozen=True)
class Verdict:
    """*code* is ``None`` for a ready place, and *cli* is then the CLI of the
    start. Else *cli* is ``None``, and *about* is the CLI that the code is of.
    *other* is true for a named CLI that takes no task while another one does."""

    code: str | None
    cli: str | None = None
    about: str | None = None
    other: bool = False


@dataclass(frozen=True)
class Target:
    """The work that a start is for: its projects, the CLI that the start names,
    and if one of the projects is archived (condition 5). With no project, the
    folder is not tested."""

    projects: tuple[str, ...] = ()
    wanted: str | None = None
    archived: bool = False


def _row_code(row: Mapping[str, Any]) -> str | None:
    """Why this CLI cannot take the start: condition 2, then condition 4."""
    if row.get("takes_tasks") is not True:
        return AGENT_MISSING
    if row.get("signed_in") == "no":
        return SIGNED_OUT
    return row.get("blocked") or None


def place_ready(
    machine: Machine, projects: Collection[str] = (), wanted: str | None = None,
) -> Verdict:
    """The conditions 1 to 4 of §21.1 for each of *projects*. *wanted* is the
    CLI that the start names. More than one condition can fail. The code is
    then the first thing to do: 1, an old program, 3, 2, 4."""
    if not machine.starts:
        return Verdict(NOT_A_PLACE)
    if not machine.foreman:
        return Verdict(NO_FOREMAN)
    if machine.silent:
        return Verdict(OFFLINE)
    clis = machine.clis
    if clis is None or (clis and not any("takes_tasks" in row for row in clis)):
        return Verdict(FOREMAN_OLD)
    if any(project not in machine.projects for project in projects):
        return Verdict(NO_FOLDER)
    codes = [(_row_code(row), row) for row in clis
             if wanted is None or row["agent"] == wanted]
    cli, _ = pick_agent(wanted, [row for code, row in codes if code is None])
    if cli is not None:
        return Verdict(None, cli=cli)
    # The CLI that is nearest to ready: blocked, signed out, missing.
    far = {SIGNED_OUT: 1, AGENT_MISSING: 2}
    code, row = min(codes, key=lambda pair: far.get(pair[0] or "", 0),
                    default=(AGENT_MISSING, None))
    if code == AGENT_MISSING and wanted is not None and any(
            row.get("takes_tasks") is True for row in clis):
        return Verdict(code, about=wanted, other=True)
    return Verdict(code, about=None if row is None else row["agent"])


def setup_step(clis: Sequence[Mapping[str, Any]]) -> str | None:
    """Task 7041. The step that a person still has on a machine with *clis*:
    ``signed_out``, ``agent_missing``, or ``None``. It is the answer of
    :func:`place_ready`, so the setup dialog and a press agree. A sign-in that
    gave no answer needs a sign-in. A full account and no room pass with no
    step. A report of an older Foreman gives the word of :func:`pick_agent`."""
    code = place_ready(Machine(clis=clis)).code
    if code == FOREMAN_OLD:
        return pick_agent(None, clis)[1] or None
    return {AGENT_MISSING: AGENT_MISSING, SIGNED_OUT: SIGNED_OUT,
            SIGN_IN: SIGNED_OUT}.get(code or "")


def words(code: str, machine: str, *, cli: str | None = None,
          since: str | None = None, other: bool = False) -> dict[str, str | None]:
    """``code``, ``text`` and ``step`` of a place that is not ready. *machine*
    is its display name, *cli* the key of a CLI, and *since* a day such as
    ``29 Dec``. *other* is of the :class:`Verdict`."""
    sentence, step = _OTHER_CLI_WORDS if other else _WORDS[code]
    names = {"machine": machine, "since": since, "cli": _CLI_NAMES.get(cli or "", cli)}
    return {"code": code, "text": sentence.format(**names),
            "step": None if step is None else step.format(**names)}
