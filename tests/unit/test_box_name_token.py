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
    f"metorite home builder {TOKEN[:20]}\u200b{TOKEN[20:]}",  # zero-width split
    f"metorite home builder {TOKEN[:9]}\u202e{TOKEN[9:]}",    # bidi split
    f"metorite home builder {TOKEN[:30]}",                    # the start only
    f"metorite home builder {TOKEN.upper()}",                 # any case
]
#: Plain ids, so that no test id holds the token: the timing file
#: `.test_durations` stores each id, and the secret scan reads it (task 6200).
LEAKY_IDS = [f"leaky-{i}" for i in range(len(LEAKY_NAMES))]


def test_the_token_shape_is_public():
    """Item 5 of the 2026-12-05 comment: the shape has a public name."""
    assert BOX_TOKEN_RE.fullmatch(TOKEN)


@pytest.mark.parametrize("name", LEAKY_NAMES, ids=LEAKY_IDS)
def test_the_old_clean_shows_a_part_of_the_token(name):
    """Not vacuous: the old display path shows the secret for each name."""
    shown = agent_runs.clean_agent_place(name) or ""
    assert SECRET.lower() in shown.lower()


@pytest.mark.parametrize("name", LEAKY_NAMES, ids=LEAKY_IDS)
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


@pytest.mark.parametrize("name", LEAKY_NAMES, ids=LEAKY_IDS)
async def test_box_place_keeps_the_agents_host_when_the_name_holds_a_token(name):
    """The fence of the task: ``_box_place`` with a token after character 20."""
    place = await agent_runs._box_place(
        _Db(name), _box_user(), AgentPlace(host="reported-host", model="opus"))
    assert place.host == "reported-host"
    assert place.host_kind == agent_runs.BOX_HOST_KIND
    assert SECRET.lower() not in repr(place).lower()


async def test_box_place_shows_a_clean_box_name():
    place = await agent_runs._box_place(
        _Db("metorite\u200b-home"), _box_user(), AgentPlace(host="reported-host"))
    assert place.host == "metorite-home"


@pytest.mark.parametrize("host", LEAKY_NAMES, ids=LEAKY_IDS)
def test_a_stored_host_with_a_token_reads_none(host):
    """A run that a box claimed before BOX-ON-3 stored the cut name."""
    stored = agent_runs.clean_agent_place(host)
    assert agent_oauth.host_shown(stored) is None
    row = SimpleNamespace(
        id=uuid.uuid4(), parent_run_id=None, kind="agent", status="in_progress",
        agent_label=None, agent_host=stored, agent_model=None, agent_host_kind="server",
        created_at=None, started_at=None, ended_at=None, last_activity_at=None)
    assert agent_runs.child_run_out(row)["agent_host"] is None


@pytest.mark.parametrize("host", LEAKY_NAMES, ids=LEAKY_IDS)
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


# ── Review round 1 (Opus diff-reviewer): the stamp, and invisible splits ─────

#: Names that a browser draws as the whole token, though a plain regex sees
#: it split (review P1). A token that a visible space splits is two words,
#: the BOX-ON-2 rule (``test_whoami_box_name.py``).
INVISIBLE_SPLITS = [
    f"box {TOKEN[:11]}\u034f{TOKEN[11:34]}\u034f{TOKEN[34:]}",  # combining grapheme joiner
    f"box {TOKEN[:11]}\ufe0f{TOKEN[11:]}",                      # a variation selector
    f"box {TOKEN[:11]}\u3164{TOKEN[11:]}",                      # a Hangul filler
    "box \uff4d\uff42\uff54\uff3f" + TOKEN[4:],                # full-width "mbt_"
]


@pytest.mark.parametrize("name", INVISIBLE_SPLITS,
                         ids=[f"split-{i}" for i in range(len(INVISIBLE_SPLITS))])
def test_an_invisible_split_is_still_a_token(name):
    assert agent_oauth.holds_box_token(name)
    assert agent_oauth.box_name_mint_refused(name)
    assert agent_oauth.box_name_shown(name, agent_runs.AGENT_PLACE_MAX) is None


def _stamp(name: str) -> str:
    return agent_oauth.actor_via_for(
        None, client_id=None, credential=agent_oauth.BOX_CREDENTIAL,
        connection_id=str(uuid.UUID(int=7)), client_name=name)


@pytest.mark.parametrize("name", [TOKEN, f"prod box {TOKEN}", *INVISIBLE_SPLITS,
                                  f"box {TOKEN[:20]}\u200b{TOKEN[20:]}"],
                         ids=lambda _name: "token")
def test_a_name_with_a_token_gives_a_stamp_with_no_slug(name):
    """Review P0: the stamp ``mcp:box:<slug>-<8 hex>`` came from the name, and
    the map shows it as ``Box <slug>``."""
    stamp = _stamp(name)
    assert stamp == agent_oauth.BOX_STAMP_PREFIX + "00000000"
    assert agent_oauth.client_label(stamp) == "Box"


@pytest.mark.parametrize("name,slug", [
    ("metorite-home", "metorite-home"), ("CI runner 2", "ci-runner-2"),
    ("metorite-home-builder-lane-2", "metorite-home-builder-lane-2"),
    ("build box mbt", "build-box-mbt"),
])
def test_a_real_box_name_keeps_its_stamp(name, slug):
    """No live box of a real name changes its stamp, so no open run is lost."""
    assert _stamp(name) == f"{agent_oauth.BOX_STAMP_PREFIX}{slug}-00000000"


def test_an_old_stamp_with_a_token_slug_reads_box():
    """A stamp made before the fix: its stored runs keep it, and the label
    shows no part of the token."""
    old = agent_oauth.box_slug(TOKEN)
    assert old.startswith("mbt-")
    assert agent_oauth.client_label(f"{agent_oauth.BOX_STAMP_PREFIX}{old}-0a1b2c3d") == "Box"


@pytest.mark.parametrize("name", [
    "box " + TOKEN[4:],                     # a token body with no mbt_
    "x" * 43, "a-" * 22,
])
def test_the_mint_refuses_a_long_token_run(name):
    """Review P0, new rows: a run of 43 or more is a whole token body."""
    assert agent_oauth.box_name_mint_refused(name)


@pytest.mark.parametrize("name", [
    "metorite-home-builder-lane-2", "ubuntu-s-2vcpu-4gb-blr1-01", "x" * 42,
    "gke-prod-default-pool-1a2b3c4d-xyz9", "build-server-production-eu-west-1a",
    "VJ PC", "mbt_short",
])
def test_the_mint_keeps_a_real_name(name):
    assert not agent_oauth.box_name_mint_refused(name)
