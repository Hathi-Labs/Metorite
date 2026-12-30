"""WN-1, database-free: the fences of consent that need no Postgres
(``proactive_reach.md`` §20.3, task 7152). ``test_reach_consent_r8.py`` runs the SQL.

* ``reach-own-act-one-door``: only ``POST /reach/brief`` says ``own_act=True``,
  and each send function reads False by default. So a new nudge needs a yes.
* ``reach-consent-one-writer``: no other module writes the two columns.
"""

from __future__ import annotations

import inspect
from pathlib import Path

from gateway.reach import consent, loop
from gateway.reach import whatsapp as channel

GATEWAY = Path(loop.__file__).parent.parent


def _files_with(word: str) -> list[str]:
    return sorted(str(f.relative_to(GATEWAY)).replace("\\", "/")
                  for f in GATEWAY.rglob("*.py") if word in f.read_text(encoding="utf-8"))


def test_only_the_brief_route_says_own_act() -> None:
    assert _files_with("own_act=True") == ["reach/routes.py"]
    source = (GATEWAY / "reach" / "routes.py").read_text(encoding="utf-8")
    assert source.count("own_act=True") == 1


def test_each_send_reads_as_a_nudge_by_default() -> None:
    for fn in (channel.deliver, loop.send_brief, loop._send, loop._send_now):
        assert inspect.signature(fn).parameters["own_act"].default is False, fn.__name__


def test_one_module_writes_the_yes_and_the_no() -> None:
    for column in ("SET opted_in_at", "SET stopped_at"):
        assert _files_with(column) == ["reach/consent.py"]


def test_the_test_of_a_yes_takes_an_alias() -> None:
    assert consent.yes_sql("l") == (
        "(l.opted_in_at IS NOT NULL AND (l.stopped_at IS NULL "
        "OR l.stopped_at < l.opted_in_at))")
