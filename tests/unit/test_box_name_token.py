"""BOX-ON-3 (task 5302): a box name that holds a box token never shows it.

A member can name a box with a box token, by a paste into the wrong field.
Before this fence, ``agent_runs._box_place`` cleaned the name with
``clean_agent_place`` and cut it to 60 characters with no token check. The
clean drops a zero-width or a bidi character, so it put a split token back
together, and the cut showed the start of the secret to every member who read
the Agents map.

The one rule is ``agent_oauth.box_name_shown``: clean with no cut, check, then
cut. The edge (``tools.box_connection_name``), ``_box_place`` and the ``box``
of a run use it. ``agent_oauth.host_shown`` checks a stored ``agent_host`` at
read time, so a run that a box claimed before the fix shows no token either.

Each case with a token after character 20 fails on the old code, which
showed ``clean_agent_place(name)``.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import agent_oauth
from acb_common import BOX_TOKEN_RE
from gateway.routes.projects import agent_runs, agent_summary
from gateway.routes.projects.agent_runs import AgentPlace

#: A token of the real shape (``mbt_`` and 43 URL-safe characters).
TOKEN = "mbt_" + "Zq9-_x7W" * 5 + "abc"
#: The part of the token that must never show.
SECRET = TOKEN[4:12]

#: Names that hide the token from a check that runs after the cut, or before
#: the clean. Each has the token after character 20.
LEAKY_NAMES = [
    f"the build box of the second floor {TOKEN}",            # cut mid-token
    f"metorite home builder {TOKEN[:20]}​{TOKEN[20:]}",  # zero-width split
    f"metorite home builder {TOKEN[:9]}‮{TOKEN[9:]}",    # bidi split
    f"metorite home builder {TOKEN[:30]}",                    # the start only
    f"metorite home builder {TOKEN.upper()}",                 # any case
]


def test_the_token_shape_is_public():
    """Item 5 of the 2026-12-05 comment: the shape has a public name."""
    assert BOX_TOKEN_RE.fullmatch(TOKEN)


@pytest.mark.parametrize("name", LEAKY_NAMES)
def test_the_old_clean_shows_a_part_of_the_token(name):
    """Not vacuous: the old display path shows the secret for each name."""
    shown = agent_runs.clean_agent_place(name) or ""
    assert SECRET.lower() in shown.lower()


@pytest.mark.parametrize("name", LEAKY_NAMES)
def test_a_box_name_with_a_token_shows_no_name(name):
    assert agent_oauth.box_name_shown(name, agent_runs.AGENT_PLACE_MAX) is None
    assert agent_runs.box_place_name(name) is None


@pytest.mark.parametrize("name", [
    "metorite-home", "VJ PC", "build box mbt", "mbt_short",
    "a name of more than sixty characters that is cut at the cap, and no token at all",
])
def test_a_box_name_with_no_token_shows_cleaned_and_cut(name):
    assert agent_runs.box_place_name(name) == agent_runs.clean_agent_place(name)


def test_a_long_token_run_hides_the_name_as_the_edge_does():
    """The same rule as ``whoami`` (BOX-ON-2 fix round 2): a run of 24 or
    more token characters can be a token body with no ``mbt_``."""
    assert agent_runs.box_place_name("box " + TOKEN[4:]) is None
    assert agent_runs.box_place_name("metorite-home-builder-lane-2") is None


class _Db:
    def __init__(self, client_name: str) -> None:
        self.row = SimpleNamespace(client_name=client_name,
                                   credential=agent_oauth.BOX_CREDENTIAL)

    async def execute(self, *_a, **_k):
        return SimpleNamespace(fetchone=lambda: self.row)


def _box_user() -> SimpleNamespace:
    agent = SimpleNamespace(actor_via=agent_oauth.BOX_STAMP_PREFIX + "x",
                            connection_id=uuid.uuid4())
    return SimpleNamespace(agent=agent)


@pytest.mark.parametrize("name", LEAKY_NAMES)
async def test_box_place_keeps_the_agents_host_when_the_name_holds_a_token(name):
    """The fence of the task: ``_box_place`` with a token after character 20."""
    place = await agent_runs._box_place(
        _Db(name), _box_user(), AgentPlace(host="reported-host", model="opus"))
    assert place.host == "reported-host"
    assert place.host_kind == agent_runs.BOX_HOST_KIND
    assert SECRET.lower() not in repr(place).lower()


async def test_box_place_shows_a_clean_box_name():
    place = await agent_runs._box_place(
        _Db("metorite​-home"), _box_user(), AgentPlace(host="reported-host"))
    assert place.host == "metorite-home"


@pytest.mark.parametrize("host", LEAKY_NAMES)
def test_a_stored_host_with_a_token_reads_none(host):
    """A run that a box claimed before BOX-ON-3 stored the cut name."""
    stored = agent_runs.clean_agent_place(host)
    assert agent_oauth.host_shown(stored) is None
    row = SimpleNamespace(
        id=uuid.uuid4(), parent_run_id=None, kind="agent", status="in_progress",
        agent_label=None, agent_host=stored, agent_model=None, agent_host_kind="server",
        created_at=None, started_at=None, ended_at=None, last_activity_at=None)
    assert agent_runs.child_run_out(row)["agent_host"] is None


@pytest.mark.parametrize("host", LEAKY_NAMES)
def test_the_map_node_shows_no_stored_token(host):
    row = SimpleNamespace(agent_host=agent_runs.clean_agent_place(host),
                          agent_host_kind="server", box_checked=True, agent_model=None)
    place = agent_summary._place_of(row)
    assert place["host"] is None


@pytest.mark.parametrize("host", [
    "ubuntu-s-2vcpu-4gb-blr1-01-and-a-long-name", "VJ laptop", None])
def test_an_agents_own_long_host_still_shows(host):
    """The long-run rule hides only a BOX name. An agent's own host stays."""
    assert agent_oauth.host_shown(host) == host
