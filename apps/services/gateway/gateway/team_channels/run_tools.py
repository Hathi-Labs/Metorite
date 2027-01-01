"""The named tool list of a team channel run, and the run itself (CH-TEAM-1b).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 CH-TEAM-1,
step 1 "On read" and "The run". ``front_office_apps.md`` §2.7 rule 4a
(limit (c)). Task 5124.

* :data:`CHANNEL_RUN_TOOLS` is the ONE named list. A channel run calls only
  these tools.
* :data:`ROW_FILTERS` names the filter for each row of each listed tool. A
  tool joins the list only with an entry here and a test of its filter
  (``TESTED_FILTERS`` in the fence).
* :func:`channel_tool_guard` gives the pair of ``acb_skills.tool_guard``.
  ``WithholdTools`` takes each other tool out of each model request, and
  ``RefuseTools`` answers a call to one with the channel error. There is no
  third copy of the pair.
* :class:`ChannelPin` is the pin that ``acb_skills.team_channel`` holds for
  the tools. It asks the scope of ``read_scope.channel_read_scope`` about
  each row, and it keeps the id and the kind of each row that passes. The
  send check reads those typed references again (D-CHT-3).
* :func:`open_channel_run` opens a run. It answers None while
  ``flags.channel_open`` does not open the channel, so the run path stays dark.
  The run has its own thread, made from the channel. It holds no line of
  the asker's 1:1 thread with the bot, no personal memory and no private
  mail.
* :func:`open_tag_run` opens the run of a tag (FO-43c, ``front_office_apps.md``
  §2.7 rule 7). Only a live participant who maps to an active member of the
  channel's org may ask. The map is ``audience.channel_audience``, the ONE
  map of the package. A paused channel opens no run (Q6). The run carries
  the asker in :attr:`ChannelRun.asker`. A workflow post has no asker.
* :data:`CHANNEL_WRITE_TOOLS` is the gated list of the write tools
  (FO-43c-2a, Q-H). It is apart from :data:`CHANNEL_RUN_TOOLS`, so no tool of
  that list is a write. :func:`write_tool_admitted` admits a write tool only
  when the run has an asker AND the policy names its action. A workflow post
  never gets one. :func:`open_tag_run` binds each admitted tool on the run
  (:attr:`ChannelRun.write_tools`). The write does not go through the pin,
  because each method of the pin is pure.
* :func:`create_task_for_asker` is the one write tool. It parks the write for
  the asker through ``acts.park_act``, and it makes no task itself.

Fences: ``tests/unit/test_team_channel_read_scope_r8.py`` and
``tests/unit/test_team_channel_outsider_pause_r8.py`` (the tag rule).
"""

from __future__ import annotations

import contextlib
import dataclasses
import uuid
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from acb_skills.team_channel import channel_refusal, pin_channel_run
from acb_skills.tool_guard import RefuseTools, WithholdTools, tool_name

from gateway.team_channels import answers, wa_link
from gateway.team_channels.audience import channel_audience
from gateway.team_channels.flags import channel_open
from gateway.team_channels.read_scope import (
    TASK_KIND,
    ChannelReadScope,
    channel_read_scope,
)
from gateway.team_channels.store import (
    TeamChannel,
    TeamChannelError,
    normalise_address,
    resolve_channel,
)

if TYPE_CHECKING:
    from gateway.team_channels.acts import ParkedAct

#: The ONE named list (limit (c)). Each tool returns rows, and each row is
#: one record with its id. ``read_earlier_group_messages`` joins by D250: it
#: reads only the messages of the channel's own group (FO-74).
CHANNEL_RUN_TOOLS: tuple[str, ...] = (
    "crm_get_record",
    "crm_list_records",
    "crm_deal_contacts",
    "list_tasks",
    "read_earlier_group_messages",
)

#: Tools that never join the list: an aggregate or a count, a snippet or a
#: retrieval passage, a search, or a context block. Mira could repeat their
#: content in her own words, and no filter of a row can stop that.
NEVER_CHANNEL_TOOLS: tuple[str, ...] = (
    "crm_aggregate",
    "crm_report",
    "crm_stage_dwell",
    "crm_search_notes",
    "search_company",
    "crm_facts_block_for_run",
)

#: The filter for each row of each listed tool.
#:
#: * ``crm_row``: ``ChannelPin.crm_row``. The row passes ``channel_read_scope``
#:   and keeps only its id, its title and the named fields.
#: * ``task_row``: ``ChannelPin.task_row``. The task's project must pass.
#: * ``own_group``: ``routes/whatsapp_channel/readback._own``. Each message
#:   is of the one org and the one group of the run (FO-74).
ROW_FILTERS: dict[str, str] = {
    "crm_get_record": "crm_row",
    "crm_list_records": "crm_row",
    "crm_deal_contacts": "crm_row",
    "list_tasks": "task_row",
    "read_earlier_group_messages": "own_group",
}

#: The gated list of the write tools (FO-43c-2a, Q-H). Each name maps to the
#: policy action that admits it. A name here is never on
#: :data:`CHANNEL_RUN_TOOLS`, and the pin never allows it.
CHANNEL_WRITE_TOOLS: dict[str, str] = {
    "create_task_for_asker": "create_task",
}

#: What the write tool tells the model when it parks the write.
PARKED_TEXT = ("The task waits for the asker. It is a card in their My Day, and "
               "nothing is made until they answer Yes there.")
#: The most cards of one run. Each one adds a line to the answer in the group.
MAX_PARKED = 5
#: What the write tool tells the model when it parks nothing.
NOT_PARKED_TEXT = "No task can be asked for here. Nothing was made."

#: The namespace of the thread of a channel run.
_CHANNEL_THREAD_NS = uuid.UUID("6a0f3f1e-6c5b-5d55-9a4e-2f3c1d7b8e90")


def is_channel_tool(tool: Any) -> bool:
    """True when *tool* is on :data:`CHANNEL_RUN_TOOLS`."""
    return tool_name(tool) in CHANNEL_RUN_TOOLS


def write_tool_admitted(run: Any, name: str) -> bool:
    """True when the run may call the write tool *name* (Q-H).

    Only a run with an asker, whose scope reads (no reason) and whose policy
    names the action of the tool. A workflow post has no asker, so it never
    gets a write tool. The reader's rights add nothing: the scope takes its
    actions from the policy only.
    """
    action = CHANNEL_WRITE_TOOLS.get(name)
    if action is None or run is None or not getattr(run, "asker", None):
        return False
    scope = getattr(run, "scope", None)
    if scope is None or getattr(scope, "reason", None) is not None:
        return False
    return action in (getattr(scope, "actions", None) or frozenset())


def _off_list_for(run: Any) -> Callable[[Any], bool]:
    def _off(tool: Any) -> bool:
        name = tool_name(tool)
        return name not in CHANNEL_RUN_TOOLS and not write_tool_admitted(run, name)

    return _off


def channel_tool_guard(run: Any = None) -> list[Any]:
    """The middleware pair of a channel run: withhold, then refuse.

    Each tool that is not on :data:`CHANNEL_RUN_TOOLS` leaves each model
    request, unless :func:`write_tool_admitted` admits it for *run*. A call
    to one anyway gets the channel error, and the tool never runs. With no
    run, no write tool passes.
    """
    off = _off_list_for(run)
    return [WithholdTools(off), RefuseTools(off, channel_refusal)]


@dataclass
class ChannelPin:
    """The pin of one channel run. ``acb_skills.team_channel`` holds it.

    ``returned`` maps the id of each row that passed to its kind. Those are
    the typed references of the run (D-CHT-3).
    """

    scope: ChannelReadScope
    returned: dict[str, str] = field(default_factory=dict)

    def allows(self, tool: str) -> bool:
        return tool in CHANNEL_RUN_TOOLS

    def reads_crm(self, kind: str) -> bool:
        return self.scope.reads_crm(kind)

    def crm_fields(self, kind: str) -> frozenset[str]:
        if not self.scope.reads_crm(kind):
            return frozenset()
        return frozenset(self.scope.fields.get(kind, frozenset()))

    def task_projects(self) -> tuple[str, ...]:
        if self.scope.reason is not None:
            return ()
        return tuple(sorted(self.scope.projects))

    def crm_row(self, kind: str, row: Mapping[str, Any]) -> dict[str, Any] | None:
        out = self.scope.crm_row(kind, row)
        if out is not None:
            self.returned[str(out["id"])] = kind
        return out

    def task_row(self, row: Mapping[str, Any]) -> dict[str, Any] | None:
        out = self.scope.task_row(row)
        if out is not None:
            self.returned[str(uuid.UUID(str(out["id"])))] = TASK_KIND
        return out


def channel_thread_id(organization_id: str, channel_id: str) -> str:
    """The thread of the runs of one channel. It is made from the channel
    only, so it can never be the 1:1 thread of a member with the bot."""
    return str(uuid.uuid5(_CHANNEL_THREAD_NS, f"team-channel|{organization_id}|{channel_id}"))


@dataclass
class ChannelRun:
    """One run for a team channel. It acts as *reader* (D-CHT-2).

    ``history`` is empty: the run holds no line of the asker's 1:1 thread.
    ``started_version`` is the ``participants_version`` at the start, for the
    compare of the send check.

    ``asker`` is the member who tagged the bot. Only :func:`open_tag_run`
    sets it. It is None for a workflow post, and then the hand-off of
    ``handoff.py`` is empty (rule 3b).

    ``write_tools`` maps the name of each admitted write tool to the tool,
    bound to this run. Only :func:`open_tag_run` fills it. The caller opens
    ``tenant_session`` for the org of the run, binds the tenant, and calls
    a tool with that session and the model arguments.
    """

    channel_id: str
    organization_id: str
    reader: str
    thread_id: str
    started_version: int
    pin: ChannelPin
    history: tuple[str, ...] = ()
    asker: str | None = None
    #: The address that named *asker*, as (kind, address). The send check reads its
    #: member again. Only :func:`open_tag_run` sets it.
    asked_as: tuple[str, str] | None = None
    #: The claim of ``answers.claim`` for the one answer of this run in a linked
    #: WhatsApp group. Only ``routes/team_chats/answer.py`` sets it.
    answer: str | None = None
    #: Each act that this run parked. ``send_check`` adds one line for each to the
    #: answer in a linked group (FO-76). Only :func:`create_task_for_asker` adds one.
    parked: list[ParkedAct] = field(default_factory=list)
    #: The places of ``parked`` that are taken, also by a call that still runs.
    parking: int = 0
    write_tools: Mapping[str, Callable[..., Awaitable[str]]] = field(default_factory=dict)

    @property
    def scope(self) -> ChannelReadScope:
        return self.pin.scope

    @contextlib.contextmanager
    def pinned(self) -> Iterator[ChannelPin]:
        """Pin this run on the tools until the block ends."""
        with pin_channel_run(self.pin) as pin:
            yield pin


async def is_open(db: Any, channel: TeamChannel) -> bool:
    """True when a run may open in *channel*. A WhatsApp group opens none when its
    link ended, or while its admin has the answers of Mira off."""
    linked = await wa_link.is_linked(db, channel)
    if linked is None or not channel_open(channel.organization_id, linked):
        return False
    return not linked or await answers.is_on(db, channel.id)


async def open_channel_run(db: Any, channel_id: Any, reader: str) -> ChannelRun | None:
    """Open a run of *channel_id* in the bound org, as *reader*. None when
    the channel does not resolve, or while the flag does not hold the org."""
    channel = await resolve_channel(db, channel_id)
    if channel is None or not await is_open(db, channel):
        return None
    scope = await channel_read_scope(db, channel.id, reader)
    return ChannelRun(
        channel_id=channel.id,
        organization_id=channel.organization_id,
        reader=scope.reader,
        thread_id=channel_thread_id(channel.organization_id, channel.id),
        started_version=scope.participants_version,
        pin=ChannelPin(scope=scope),
    )


async def open_tag_run(db: Any, channel_id: Any, address_kind: str,
                       address: str) -> ChannelRun | None:
    """Open the run of a tag in *channel_id*, as the member who tagged.

    *address_kind* and *address* name the participant who tagged the bot.
    The caller takes them from the provider event, never from a model.

    It answers None, and so the tag gets no answer, when:

    * the channel does not resolve in the bound org, or the flag
      of ``flags.channel_open`` does not hold the org;
    * the address is not a live participant of the channel;
    * the participant maps to no active member of the channel's org: an
      unlinked or revoked ``wa_id``, a suspended member or a member of
      another org (``audience.channel_audience``);
    * the channel is paused (Q6: no run in a paused channel).

    The org check reads the member again with ``resolve_organization_id``,
    the read that ``resolve_visibility_for`` makes first. It does not hang
    on the order of the checks of ``channel_read_scope``, which stops at a
    missing policy before it reads the reader.

    It reads no ``feature:chat`` grant. The package has no seam for that
    read in the caller's session, so FO-43c adds none.
    """
    channel = await resolve_channel(db, channel_id)
    if channel is None or not await is_open(db, channel):
        return None
    try:
        stored = normalise_address(address_kind, address)
    except TeamChannelError:
        return None
    audience = await channel_audience(db, channel.id)
    if audience is None or audience.paused:
        return None
    member = audience.member_of(address_kind, stored)
    if not member:
        return None
    # Inside the function: `routes/projects` imports the admin routes, and
    # those import this package.
    from gateway.routes.projects.core import resolve_organization_id

    if await resolve_organization_id(db, member) != channel.organization_id:
        return None
    run = await open_channel_run(db, channel.id, member)
    if run is None or run.scope.paused:
        return None
    tagged = dataclasses.replace(run, asker=member, asked_as=(address_kind, stored))
    tagged.write_tools = bind_write_tools(tagged)
    return tagged


def _bound_create_task(run: ChannelRun) -> Callable[..., Awaitable[str]]:
    """:func:`create_task_for_asker`, bound to *run*. The bound tool takes
    ``db``, ``title`` and ``description`` and nothing more, so a call cannot
    name another run: ``run=`` at call time raises ``TypeError``."""

    async def create_task_for_asker_bound(db: Any, *, title: Any,
                                          description: Any = "") -> str:
        return await create_task_for_asker(db, run=run, title=title,
                                           description=description)

    # The guard reads the name of a tool from ``__name__``
    # (``acb_skills.tool_guard.tool_name``), so the bound tool carries the
    # name on ``CHANNEL_WRITE_TOOLS``. The inner ``def`` keeps its own name,
    # or its body would call itself.
    create_task_for_asker_bound.__name__ = "create_task_for_asker"
    create_task_for_asker_bound.__qualname__ = "create_task_for_asker"
    return create_task_for_asker_bound


def bind_write_tools(run: ChannelRun) -> dict[str, Callable[..., Awaitable[str]]]:
    """Each write tool that :func:`write_tool_admitted` admits for *run*,
    bound to *run*. The model gives only the arguments of the task.

    Duties of the caller that runs a bound tool:

    * Open ``tenant_session`` for the org of the run, and bind the tenant of
      the context to the same org (``ask_decision`` reads it).
    * Pass ``title`` and ``description`` by name, each read from the model
      call. Never splat the model arguments: any other key raises
      ``TypeError``, and the tool writes nothing.
    * Commit, then call ``shell.cache.bump_member_safe`` for the asker. The
      subject task sends no event, so no sink moves My Day
      (``park.bump_owner_my_day`` is the precedent).
    """
    entries: dict[str, Callable[[ChannelRun], Callable[..., Awaitable[str]]]] = {
        "create_task_for_asker": _bound_create_task,
    }
    return {name: entries[name](run)
            for name in CHANNEL_WRITE_TOOLS if write_tool_admitted(run, name)}


async def create_task_for_asker(db: Any, *, run: ChannelRun, title: Any,
                                description: Any = "") -> str:
    """The write tool: ask for a task in the asker's personal project.

    *db* is the caller's tenant session of the org of the run. *run* comes
    from the binding of :func:`open_tag_run`, never from the model. The
    model gives *title* and *description* only.

    It parks the write as a My Day decision of the asker
    (``acts.park_act``). It makes no task, and it answers the model with a
    short text. A refusal writes nothing.

    It does not commit. The caller commits the session, and then calls
    ``shell.cache.bump_member_safe`` for ``run.asker``, as the workflow park
    does after its commit (``park.bump_owner_my_day``). Call the bound tool
    of :func:`bind_write_tools`, never this function with a run from model
    input.
    """
    from gateway.routes.projects.decisions import DecisionRefused
    from gateway.team_channels.acts import ActRefused, park_act

    if run.parking >= MAX_PARKED or not write_tool_admitted(run, "create_task_for_asker"):
        return NOT_PARKED_TEXT
    # Before the first await: one step of the model can call this several times.
    run.parking += 1
    parked = None
    try:
        parked = await park_act(db, run, title=title, description=description)
    except (ActRefused, DecisionRefused):
        return NOT_PARKED_TEXT
    finally:
        if parked is None:
            run.parking -= 1
    if parked is None:
        return NOT_PARKED_TEXT
    run.parked.append(parked)
    return PARKED_TEXT
