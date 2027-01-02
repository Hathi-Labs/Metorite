"""The send check of a team channel run (CH-TEAM-1b, D-CHT-3, task 5124).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
step 2 "On send", "Fresh participants" and §19.1b (D-CHT-3).

Before a send, :func:`send_check` does three things:

1. It reads the scope again through ``read_scope.channel_read_scope``. That
   read holds the audience, so a new outsider or an archived channel pauses
   the post. The check compares ``participants_version`` with its value at
   the start of the run, and it says when the list changed. A scope with
   any reason sends nothing: a pause, no channel, no policy, no group, or a
   reader who is no longer an active member of the org.
2. It finds each typed reference of the message. A typed reference is a
   record id that a channel tool returned in this run, with its kind, or a
   Metorite record URL in the text. A CRM link is the link that
   ``retrieval/sources.crm_href`` builds. A task link is
   ``/projects?task=<id>``. Any other uuid in the text is a reference of
   no known kind, and it fails. So the id or the link of a mail thread never
   passes.
3. It reads each reference again through ``read_scope.reads_record``. A
   reference that fails comes out of the message: each line that holds it
   goes.

Only this module makes a :class:`CheckedMessage`. An adapter of
``adapters.py`` takes only a :class:`CheckedMessage`, so an adapter has no
path out that skips the check.

Fence: ``tests/unit/test_team_channel_read_scope_r8.py``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from gateway.retrieval.sources import CRM_KINDS as _LINK_KINDS
from gateway.retrieval.sources import crm_href
from gateway.team_channels.acts import read_act, waiting_line
from gateway.team_channels.answers import MAX_TEXT
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.chat_admin import names_of
from gateway.team_channels.policy import CRM_KINDS
from gateway.team_channels.read_scope import (
    TASK_KIND,
    channel_read_scope,
    reads_record,
)

#: The kind of a uuid that the check cannot type. It always fails.
UNKNOWN_KIND = "unknown"

_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_ANY_UUID = re.compile(_UUID)
#: An id in the text, with the words of a tool around it: ``(id=...)``, ``full_id: ...``.
#: A bracket goes only as a pair, and an id inside a link stays.
_ID_WORDS = r"(?:(?<![?&/\w-])(?:full_)?id[ \t]*[=:][ \t]*|(?<![/=\w-]))" + _UUID
_BARE_ID = re.compile(rf"[ \t]*\([ \t]*{_ID_WORDS}[ \t]*\)|[ \t]*{_ID_WORDS}", re.IGNORECASE)
#: A stand-in id. Each CRM link comes from ``retrieval/sources.crm_href``,
#: the ONE builder of the link, so this module writes no copy of its shape
#: (fence: ``TestOneLinkBuilder`` in ``test_feed_crm_kinds.py``).
_MARK = "0" * 32
#: The start of the link of each kind of ``policy.CRM_KINDS``, to that kind.
_CRM_LINK_STARTS: dict[str, str] = {
    crm_href(key, _MARK).removesuffix(_MARK): tab
    for key, (_noun, _fields, tab, _param) in _LINK_KINDS.items()
    if tab in CRM_KINDS
}
_CRM_URL = re.compile(
    "(?P<start>" + "|".join(re.escape(s) for s in sorted(_CRM_LINK_STARTS)) + ")"
    "(?P<id>" + _UUID + ")")
#: The link of a task: ``/projects?task=<id>``.
_TASK_URL = re.compile(r"/projects\?task=(?P<id>" + _UUID + ")")

#: A guest came after the run opened, so the whole post stops.
GUEST_JOINED = "guest_joined"

#: Only this module holds the seal. ``CheckedMessage`` refuses any other.
_SEAL = object()


#: The person who tagged Mira is not the member of the run now (FO-71b).
ASKER_CHANGED = "asker_changed"

#: The run read a record that the channel may not read now (FO-71b).
RECORD_CHANGED = "record_changed"

#: An answer in a linked group says this in place of a piece that was removed.
NOT_HERE = "I cannot share that here. Ask me in the app."


class SendRefused(RuntimeError):
    """A send that skipped the send check."""


@dataclass(frozen=True)
class TypedRef:
    """One typed reference of a message: a kind and a record id."""

    kind: str
    id: str


class CheckedMessage:
    """A message that passed :func:`send_check`. Only the check makes one."""

    __slots__ = ("changed", "channel_id", "participants_version", "removed", "text")

    def __init__(self, *, seal: object, channel_id: str, text: str,
                 removed: tuple[TypedRef, ...], participants_version: int,
                 changed: bool) -> None:
        if seal is not _SEAL:
            raise SendRefused("Only the send check makes a checked message.")
        self.channel_id = channel_id
        self.text = text
        self.removed = removed
        self.participants_version = participants_version
        self.changed = changed


def is_checked(message: Any) -> bool:
    """True when *message* came from :func:`send_check`."""
    return isinstance(message, CheckedMessage)


@dataclass(frozen=True)
class SendVerdict:
    """The answer of :func:`send_check`.

    ``message`` is None when nothing may go: a paused channel, a channel
    that does not resolve, or a text that is empty after the check.
    """

    message: CheckedMessage | None
    reason: str | None
    removed: tuple[TypedRef, ...]
    participants_version: int
    changed: bool

    @property
    def paused(self) -> bool:
        return self.reason is not None and self.reason.startswith("paused:")


def typed_references(text: str, returned: dict[str, str]) -> list[tuple[int, TypedRef]]:
    """Each typed reference of *text*, with the index of its line.

    *returned* maps the id of each row that a channel tool returned in this
    run to its kind. A URL names its own kind. Any other uuid is a reference
    of :data:`UNKNOWN_KIND`.
    """
    found: list[tuple[int, TypedRef]] = []
    for index, line in enumerate(text.splitlines()):
        typed: dict[tuple[int, int], TypedRef] = {}
        for match in _CRM_URL.finditer(line):
            kind = _CRM_LINK_STARTS[match["start"]]
            typed[match.span("id")] = TypedRef(kind, match["id"].lower())
        for match in _TASK_URL.finditer(line):
            typed[match.span("id")] = TypedRef(TASK_KIND, match["id"].lower())
        for match in _ANY_UUID.finditer(line):
            span = match.span()
            if span in typed:
                continue
            rid = match.group().lower()
            typed[span] = TypedRef(returned.get(rid, UNKNOWN_KIND), rid)
        found.extend((index, ref) for _span, ref in sorted(typed.items()))
    return found


async def _with_waiting(db: Any, run: Any, kept: str) -> str:
    """*kept* with one line for each act that the run parked (FO-76). The server
    writes the line after the check, because the check removes a link to a
    private task from the words of the model. The words give way to the link."""
    # A rollback after the park took the act, and its card is not there.
    acts = [act for act in run.parked if await read_act(db, act.act_id) is not None]
    if not acts:
        return kept
    name = (await names_of(db, [run.asker])).get(run.asker.lower(), "")
    lines = "\n".join(waiting_line(name, act, run.organization_id) for act in acts)
    room = MAX_TEXT - len(lines) - 2
    return f"{kept[:max(room, 0)].rstrip()}\n\n{lines}".strip()


async def _same_asker(db: Any, run: Any) -> bool:
    audience = await channel_audience(db, run.channel_id)
    return bool(audience is not None and run.asker and run.asked_as
                and audience.member_of(*run.asked_as) == run.asker)


async def _still_reads(db: Any, scope: Any, returned: dict[str, str]) -> bool:
    """True when the scope of now reads each record that the run read. A sentence
    of Mira can hold a record with no reference to it."""
    for record_id, kind in tuple(returned.items()):
        if not await reads_record(db, scope, kind, record_id):
            return False
    return True


def _lost_a_detail(before: Any, now: Any, returned: dict[str, str]) -> bool:
    """True when an admin took away a detail of a kind that the run read. A phone
    number in a sentence holds no reference, so no later step finds it."""
    return any(frozenset(before.fields.get(kind, ())) - frozenset(now.fields.get(kind, ()))
               for kind in set(returned.values()))


async def send_check(db: Any, run: Any, text: str) -> SendVerdict:
    """Check *text* of the channel run *run* before a send.

    *run* is a ``run_tools.ChannelRun``. The check runs in the caller's
    tenant session, and it reads the channel, the policy and each record
    again.
    """
    scope = await channel_read_scope(db, run.channel_id, run.reader)
    version = scope.participants_version
    changed = version != run.started_version
    if scope.reason is not None:
        # Fail closed: a pause, no channel, no policy, no group and a reader
        # who left the org each stop the whole post (CH-TEAM-1b fix round).
        return SendVerdict(None, scope.reason, (), version, changed)
    if scope.guest and not run.scope.guest:
        # The run could read records before the guest came, and a sentence of
        # Mira can hold one with no reference. So nothing goes (FO-77).
        return SendVerdict(None, GUEST_JOINED, (), version, changed)
    if run.answer is not None and not await _same_asker(db, run):
        # The person is no longer that member: a new match, a new verified phone,
        # or a person who left. The answer holds what the member may read.
        return SendVerdict(None, ASKER_CHANGED, (), version, changed)
    if run.answer is not None and (
            _lost_a_detail(run.scope, scope, run.pin.returned)
            or not await _still_reads(db, scope, run.pin.returned)):
        return SendVerdict(None, RECORD_CHANGED, (), version, changed)
    refs = typed_references(text, run.pin.returned)
    failed: set[TypedRef] = set()
    seen: dict[TypedRef, bool] = {}
    for _index, ref in refs:
        if ref not in seen:
            known = ref.kind in CRM_KINDS or ref.kind == TASK_KIND
            seen[ref] = known and await reads_record(db, scope, ref.kind, ref.id)
        if not seen[ref]:
            failed.add(ref)
    dropped = {index for index, ref in refs if ref in failed}
    kept = "\n".join(
        line for index, line in enumerate(text.splitlines()) if index not in dropped
    ).strip()
    removed = tuple(sorted(failed, key=lambda r: (r.kind, r.id)))
    if run.answer is not None:
        # An id of ours says nothing to a person in WhatsApp. A link keeps its id.
        kept = _BARE_ID.sub("", kept).strip()
    if removed and run.answer is not None:
        kept = f"{kept}\n\n{NOT_HERE}".strip()
    if run.answer:
        kept = await _with_waiting(db, run, kept)
    if not kept:
        return SendVerdict(None, "empty", removed, version, changed)
    message = CheckedMessage(
        seal=_SEAL, channel_id=run.channel_id, text=kept, removed=removed,
        participants_version=version, changed=changed,
    )
    return SendVerdict(message, None, removed, version, changed)
