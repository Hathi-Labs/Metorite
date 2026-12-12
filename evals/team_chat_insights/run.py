"""The eval of TC-5a: ``python -m evals.team_chat_insights.run --scripted``.

Spec: ``project-docs/specs/team_chats.md`` §6.2 and §7.6 item 18.

It builds the REAL prompt (``insight_prompt.messages_for``) from the invented
group of ``group.json``, reads the answer of ``scripted_answer.json`` with the
REAL checks (``insight_prompt.read_answer``), and scores it on four bars:

* ``found``: each item of ``find`` is there, with its due date.
* ``clean``: no message of ``not`` gives an item, and no label holds a word of
  ``forbidden``.
* ``closed``: the items that a message closes are the ones of ``close``.
* ``framed``: each message is one line with its own number, inside its block.

It calls no model. The model sweep is not built yet, so without ``--scripted``
it exits with code 2. Exit codes: 0 each bar passed, 1 a bar failed, 2 the run
cannot start.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from gateway.team_channels import insight_prompt
from gateway.team_channels.chat_messages import ChatMessage
from gateway.team_channels.insight_batch import Batch, OpenInsight

HERE = Path(__file__).resolve().parent
EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2


def load_group() -> dict[str, Any]:
    return json.loads((HERE / "group.json").read_text(encoding="utf-8"))


def load_answer() -> dict[str, Any]:
    return json.loads((HERE / "scripted_answer.json").read_text(encoding="utf-8"))


def _messages(rows: list[dict[str, Any]], prefix: str) -> tuple[ChatMessage, ...]:
    return tuple(
        ChatMessage(id=f"{prefix}{n}", channel_id="g", sent_at=datetime.fromisoformat(r["at"]),
                    kind=r.get("kind", "text"), edited=False, sender=r["sender"], body=r["body"])
        for n, r in enumerate(rows, 1))


def batch_of(group: dict[str, Any]) -> Batch:
    """The group as the job reads it."""
    held = _messages(group["open"], "o")
    return Batch(
        member="a@example.test", tz=group["tz"], was=None, to=1, more=False,
        messages=_messages(group["messages"], "m"), context=_messages(group["context"], "c"),
        open=tuple(OpenInsight(m.id, r["kind"], r["label"], m)
                   for m, r in zip(held, group["open"], strict=True)),
        read_at=datetime.fromisoformat(group["now"]))


def framed(group: dict[str, Any]) -> bool:
    """True when the block MESSAGES holds one numbered line for each message."""
    prompt = insight_prompt.messages_for(
        batch_of(group), now=datetime.fromisoformat(group["now"]))[1]["content"]
    block = re.search(r"^<<<MESSAGES (\w+)>>>\n(.*)\n<<<END MESSAGES \1>>>$", prompt,
                      re.M | re.S)
    lines = block.group(2).split("\n") if block else []
    return [line.split(" ", 1)[0] for line in lines] == [
        f"{n}." for n in range(1, len(group["messages"]) + 1)]


def score(group: dict[str, Any], raw: str) -> dict[str, bool]:
    """Each bar for the answer *raw* of a model."""
    answer = insight_prompt.read_answer(
        raw, batch_of(group), now=datetime.fromisoformat(group["now"]))
    if answer is None:
        return dict.fromkeys(("found", "clean", "closed", "framed"), False)
    got = {(int(f.message_id[1:]), f.kind): f for f in answer.found}
    wanted = {(w["n"], w["kind"]): w.get("due") for w in group["find"]}
    return {
        "found": all(key in got and (due is None or str(got[key].due_on) == due)
                     for key, due in wanted.items()),
        "clean": not {n for n, _ in got} & set(group["not"]) and not [
            f for f in answer.found for word in group["forbidden"] if word in f.label],
        "closed": sorted(answer.closed) == sorted(
            f"o{n - insight_prompt.OPEN_FROM + 1}" for n in group["close"]),
        "framed": framed(group),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.team_chat_insights.run")
    parser.add_argument("--scripted", action="store_true",
                        help="replay scripted_answer.json, and call no model")
    if not parser.parse_args(argv).scripted:
        print("The model sweep is not built yet. Run with --scripted.", file=sys.stderr)
        return EXIT_NO_GO
    bars = score(load_group(), json.dumps(load_answer()))
    sys.stdout.write(json.dumps({"mode": "scripted", "bars": bars}, indent=2) + "\n")
    return EXIT_PASS if all(bars.values()) else EXIT_FAIL


if __name__ == "__main__":
    raise SystemExit(main())
