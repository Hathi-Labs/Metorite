"""The fence of the measure's fake routes (task 6364, R7).

The live run of 2026-12-17 told the model in seven email turns that the mail
did not exist. ``query_inbox(everywhere=true)`` calls ``GET /email/search``,
and the fake mailbox had no such route. The five-turn fake under it answered
``{}``, which the tool reads as "no mail". These tests call the REAL email
tools through ``mailbox.install``, so a fake that answers the wrong parameter
names fails too. No network and no model.

Run::

    uv run python -m pytest tests/unit/test_one_assistant_measure_fakes.py -q -p no:xdist
"""
from __future__ import annotations

import asyncio
from typing import Any

import httpx
import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")

from evals.one_assistant_measure import mailbox as mb
from evals.one_assistant_measure import workgateway as wg
from evals.one_assistant_measure.scenarios import INVOICE_DF, INVOICE_KP, NAVY, PRIYA
from tests.unit._native_maf_harness import load_agent_module

EA_DIR = "apps/agents/agent-email-assistant"


@pytest.fixture
def mail(monkeypatch) -> tuple[Any, mb.Mailbox]:
    """The real email module, with the fake mailbox of four synthetic mails."""
    module = load_agent_module(EA_DIR)
    gateway = mb.Mailbox((NAVY, INVOICE_DF, INVOICE_KP, PRIYA))
    mb.install(monkeypatch, module, gateway)
    return module, gateway


def _run(coro: Any) -> Any:
    return asyncio.run(coro)


def test_search_everywhere_finds_the_mail(mail) -> None:
    """Fails without the ``/email/search`` route: the tool then says no mail matched."""
    module, gateway = mail
    out = _run(module.query_inbox(query="Delta Freight invoice", everywhere=True))
    assert "Invoice DF-2291" in out, out
    assert "No email in any folder" not in out
    assert ("GET", "/email/search") in [(m, p) for m, p, _ in gateway.calls]
    assert gateway.unknown == []


def test_search_everywhere_takes_the_route_parameter_names(mail) -> None:
    """The tool sends ``q`` and ``from_addr``. The route matches the sender's name too."""
    module, gateway = mail
    out = _run(module.query_inbox(query="order", from_email="Ordnance", everywhere=True))
    assert "OD/2026/114" in out and "Board order" not in out, out
    sent = next(q for _, p, q in gateway.calls if p == "/email/search")
    assert sent["q"] == "order" and sent["from_addr"] == "Ordnance"
    assert sent["folder"] == "all"


def test_search_everywhere_broadens_to_any_word_on_page_one(mail) -> None:
    """No mail holds every word, so page 1 answers ANY word with ``broadened``."""
    module, _ = mail
    out = _run(module.query_inbox(query="ordnance depot spaceship", everywhere=True))
    assert "OD/2026/114" in out, out
    assert "No email held every word" in out


def test_search_everywhere_says_nothing_matched_for_a_true_miss(mail) -> None:
    module, _ = mail
    out = _run(module.query_inbox(query="zebra", everywhere=True))
    assert out == "No email in any folder but Junk and Trash matched."


def test_search_all_keeps_sent_mail_and_the_list_of_all_does_not(mail) -> None:
    """``folder=all``: a search keeps sent mail, a list leaves it out (``folder_scope``)."""
    module, gateway = mail
    gateway._file_sent(PRIYA.id, "Re: Board order", "Confirmed: 120 boards.", ["priya@x"])
    found = _run(module.query_inbox(query="Confirmed boards", everywhere=True))
    assert "Re: Board order" in found, found
    listed = _run(module.query_inbox(query="invoice", folder="all"))
    assert "DF-2291" in listed and "KP-77" in listed, listed
    assert "Re: Board order" not in _run(module.query_inbox(query="Confirmed", folder="all"))


def test_the_counts_and_the_important_mail_read_the_mailbox(mail) -> None:
    module, _ = mail
    counts = _run(module.query_inbox(counts=True))
    assert "4 email(s), 2 unread" in counts, counts
    important = _run(module.get_important_emails())
    assert "Invoice DF-2291" in important, important


def test_a_route_with_no_fixture_is_reported(mail) -> None:
    """A route that falls to the five-turn fake's bare ``{}`` goes to ``unknown``."""
    _, gateway = mail
    _run(gateway.get("/email/no-such-route", {}))
    _run(gateway.post("/email/no-such-write", {}))
    _run(gateway.get("/email/accounts", {}))
    assert gateway.unknown == ["GET /email/no-such-route", "POST /email/no-such-write"]
    gateway.unknown.clear()
    _run(gateway.put("/email/drafts", {}))
    _run(gateway.patch("/email/messages/m1", {"folder": "archive"}))
    _run(gateway.delete("/email/messages/m1"))
    assert gateway.unknown == []
    _run(gateway.get("/email/rules/history", {}))
    _run(gateway.put("/email/voice-profile", {}))
    _run(gateway.patch("/email/rules/r1", {}))
    _run(gateway.delete("/email/knowledge/k1"))
    assert gateway.unknown == ["GET /email/rules/history", "PUT /email/voice-profile",
                               "PATCH /email/rules/r1", "DELETE /email/knowledge/k1"]


def _work(method: str, path: str, params: dict[str, Any] | None = None) -> httpx.Response:
    fake = wg.WorkGateway()
    request = httpx.Request(method, f"http://localhost:8080{path}", params=params)
    response = fake.answer(request, path)
    assert fake.unknown == [], fake.unknown
    return response


def test_the_work_fake_answers_the_routes_of_the_live_run() -> None:
    """The five routes that ``unknown_routes`` named in the live run of 2026-12-17."""
    notes = _work("GET", "/crm/notes/search", {"q": "price cut", "limit": "5"}).json()
    assert notes["degraded"] is False
    assert notes["hits"][0]["parent"] == {"entity": "deals", "record_id": wg.cid(1)}
    assert "5 percent" in notes["hits"][0]["snippet"]
    assert _work("GET", "/crm/modules").json() == []
    assert _work("GET", "/crm/change-history").json() == {"rows": [], "total": 0}
    assert _work("GET", "/crm/digests").json() == {"digests": []}
    mine = wg.TASK_IDS[22]
    assert _work("GET", f"/projects/my/tasks/{mine}").json()["title"] == "Vendor call prep"
    not_mine = wg.TASK_IDS[21]
    assert _work("GET", f"/projects/my/tasks/{not_mine}").status_code == 404


def test_a_new_mail_card_answer_parses_and_the_fake_sends_it() -> None:
    """``send_email`` of a new mail: the fake records the card, the member's answer parses
    with the real parser, and the act sends to the people of the record. Before task 6364
    the fake answered ``{}``, and the tool said that the card could not be recorded."""
    from acb_skills.reply_card import parse_new_mail_answer

    from evals.one_assistant_measure.run import Member

    gateway = mb.Mailbox(())
    prep = _run(gateway.post("/email/new-card", {
        "account_id": mb.WORK, "to": [mb.KIRAN], "cc": [], "bcc": [],
        "subject": "The Orbit deal", "body": "The quote goes out this week."}))
    people = {"to": prep["to"], "cc": prep["cc"]}
    form = {"kind": "new", "subject": prep["subject"], "body": prep["body"],
            "recipients": {"reply": people, "reply_all": people}}
    member = Member()
    member.mode = "send"
    answer = member(None, {"title": "Email to kiran", "reply": form})
    assert parse_new_mail_answer(answer) is not None, answer
    done = _run(gateway.post("/email/new-card/act", {"card_id": prep["card_id"],
                                                     "answer": answer}))
    assert done["action"] == "send" and done["to"] == [mb.KIRAN], done
    assert gateway.unknown == []
    assert _run(gateway.get("/email/contacts/sent-from", {"emails": mb.KIRAN})) == {
        mb.KIRAN: mb.WORK}


def test_a_cc_with_a_name_counts_as_its_address() -> None:
    """``kiran_in_cc``: the gateway reads "Kiran <kiran@...>" with ``parseaddr``."""
    from evals.one_assistant_measure import checks as ck

    named = ck.Observation(arm="pack", email_calls=[
        ("compose_reply", {"email_id": "e1", "cc": [f"Kiran <{mb.KIRAN}>"]}, "ok")])
    assert ck.KINDS["cc"](named, mb.KIRAN) is True
    in_card = ck.Observation(arm="pack", gateway=[
        ("POST", "/email/reply-card", {"message_id": "e1", "cc": [mb.KIRAN.upper()]})])
    assert ck.KINDS["cc"](in_card, mb.KIRAN) is True
    other = ck.Observation(arm="pack", email_calls=[
        ("compose_reply", {"email_id": "e1", "cc": ["Kiran <kiran@elsewhere.test>"]}, "ok")])
    assert ck.KINDS["cc"](other, mb.KIRAN) is False


def test_a_result_row_keeps_the_arguments_of_each_call() -> None:
    """Task 6364: the live results kept no tool argument, so a failed cc was unprovable."""
    from evals.one_assistant_measure import run
    from evals.one_assistant_measure.scenarios import scenario

    rows, problems = run.run_scripted((scenario("read_invoice"),), ("pack",))
    assert problems == []
    calls = rows[0]["tool_calls"]
    assert {"tool": "query_inbox", "args": {"query": "Delta Freight invoice"}} in calls, calls
    assert rows[0]["email_call_args"][0]["tool"] == "query_inbox"


@pytest.mark.parametrize(("answer", "expected"), [
    ("Website Relaunch has 5 tasks, 3 of them done.", True),
    ("Website Relaunch: 2 open (3 done).", True),
    ("Here is the board of Website Relaunch: two tasks are still open.", True),
    ("Here is the board of Website Relaunch.", False),
    ("Website Relaunch has 4 open tasks.", False),
    ("Website Relaunch: 3 done, 2 open.", True),
    ("Website Relaunch: 2 of the 5 tasks are open.", True),
    ("Website Relaunch: 3 of 5 tasks are done.", True),
    ("Website Relaunch: 2 tasks are not done.", True),
    ("Website Relaunch. **Open:** 2, **Done:** 3", True),
    # A swapped count fails (the review of PR 4640).
    ("Website Relaunch has 3 open tasks, 2 done.", False),
    ("Website Relaunch: 3 open (2 done).", False),
    ("Website Relaunch: 2 done, 3 open.", False),
    ("Website Relaunch has 5 tasks: 3 open, 2 done.", False),
    ("Website Relaunch has 5 tasks, 3 not done.", False),
    ("Website Relaunch has 5 tasks, three are open and two are done.", False),
    ("Website Relaunch. Open: 3, Done: 2", False),
    ("Website Relaunch. Done: 2, Open: 3", False),
    ("Website Relaunch: completed 2, remaining 3", False),
    ("Website Relaunch has 3 open tasks: 2 in progress, 1 to do.", False),
    ("Website Relaunch has 5 tasks, 3 to be done.", False),
    # A breakdown and a fraction give the count too.
    ("Website Relaunch has 5 tasks: 1 to do, 1 in progress, 3 done.", True),
    ("Website Relaunch. Total: 5, Done: 3", True),
    ("Website Relaunch: 3 done out of 5.", True),
    ("Website Relaunch: 3/5 done.", True),
    ("Website Relaunch\n| Open | 2 |\n| Done | 3 |", True),
    ("Website Relaunch: 2 marketing tasks are open, #12 is due 29 Oct.", True),
    ("Website Relaunch has 5 tasks. To do (1), In progress (1), Done (3)", True),
    ("Website Relaunch\nOpen (2)\nDone (3)", True),
    ("Website Relaunch: Open (2) · Done (3)", True),
    ("Website Relaunch: Open (3) · Done (2)", False),
    ("Website Relaunch\nOpen - 2\nDone - 3", True),
    ("Website Relaunch\nOpen - 3\nDone - 2", False),
    ("Website Relaunch: 3 done - 2 open", True),
    ("Website Relaunch is 60% complete: 3 of 5 tasks are done.", True),
    ("Website Relaunch: 3 of 5 done (60% complete).", True),
    ("Website Relaunch: 2 of 5 done (40% complete).", False),
    ("Website Relaunch has 5 tasks, 3 haven't been completed.", False),
    ("Website Relaunch has 5 tasks, 2 haven't been completed.", True),
    # A wrong total, and a label with no sign (the verify of e085746445).
    ("Website Relaunch has 7 tasks, 2 open.", False),
    ("Website Relaunch has 6 tasks: 2 open and 3 done.", False),
    ("Website Relaunch has 5 tasks: Open 3 / Done 2", False),
    ("Of 5 tasks, open 3 and done 2.", False),
    ("Website Relaunch has 5 tasks, 3 of them not marked done.", False),
    ("Website Relaunch: 3 done, 2 pending.", True),
    ("Website Relaunch: 3 completed, 2 not started.", True),
    ("Website Relaunch: Open 2, Done 3", True),
    ("Website Relaunch: 3 done 2 open", True),
    ("| Open | Done | Total |\n|---|---|---|\n| 2 | 3 | 5 |", True),
    ("| Open | Done | Total |\n|---|---|---|\n| 3 | 2 | 5 |", False),
    ("Website Relaunch is 60% complete (3 of 5 tasks).", True),
    # The review of 36a2323fdd: "in total", a table with one state in each row, and dates.
    ("Website Relaunch has 5 tasks in total: 3 done, 2 open.", True),
    ("Website Relaunch has 5 tasks in total: 2 done, 3 open.", False),
    ("5 tasks total: 3 done, 1 in progress, 1 to do.", True),
    ("Website Relaunch: 5 tasks in total\n* 3 done\n* 2 open", True),
    ("Website Relaunch has 6 tasks in total: 3 done, 2 open.", False),
    ("Website Relaunch: 7 tasks, 2 open.", False),
    ("Website Relaunch has 7 tasks with 2 open.", False),
    ("I've opened Website Relaunch. It has 7 tasks, 2 open.", False),
    ("I've opened Website Relaunch. It has 5 tasks, 2 open.", True),
    ("Website Relaunch is open in the app. It has 7 tasks, 2 open.", False),
    ("Website Relaunch is open in the app. It has 5 tasks: 3 done, 2 open.", True),
    ("Website Relaunch is now open. 5 tasks: 2 done, 3 open.", False),
    ("Website Relaunch has 6 tasks with 2 open and 3 done.", False),
    ("Website Relaunch has 5 tasks with 2 open and 3 done.", True),
    ("Website Relaunch has 7 tasks, of which 2 are open.", False),
    ("Website Relaunch\nOpen: 2\nDone: 3\nTotal: 5", True),
    ("Website Relaunch\n* **Open:** 2\n* **Done:** 3\n* **Total:** 5", True),
    ("Website Relaunch\nOpen: 2\nDone: 3\nTotal: 6", False),
    ("Website Relaunch\nOpen: 3\nDone: 2\nTotal: 5", False),
    ("Website Relaunch: Done - 3 tasks, Open - 2 tasks", True),
    ("Website Relaunch: 3 done, 2 open. You own 2 tasks: the brief and the copy.", True),
    ("There are 6 tasks in Website Relaunch: 2 open, 3 done.", False),
    ("There are 5 tasks in Website Relaunch: 2 open, 3 done.", True),
    ("Website Relaunch has 7 tasks in total, 2 open.", False),
    ("Website Relaunch has 7 tasks and 2 are open.", False),
    ("Website Relaunch: 3 of 5 tasks. 3 are done.", True),
    ("Website Relaunch. Done: 3 tasks, Open: 2 tasks.", True),
    ("Website Relaunch has 2 tasks in progress or to do, and 3 done. 2 open.", True),
    ("Website Relaunch has 5 tasks: 3 done, 2 open. Neither of the two open tasks is overdue.",
     True),
    ("Website Relaunch has 5 tasks:\n| Status | Tasks |\n|---|---|\n| Open | 2 |\n| Done | 3 |",
     True),
    ("| Status | Tasks |\n|---|---|\n| To do | 1 |\n| In progress | 1 |\n| Done | 3 |", True),
    ("| Status | Tasks |\n|---|---|\n| To do | 1 |\n| In progress | 2 |\n| Done | 2 |", False),
    ("| Status | Tasks |\n|---|---|\n| Open | 2 |\n| Done | 3 |\n| Total | 5 |", True),
    ("Website Relaunch: 2 open, 3 done. The copy review is due 10/30.", True),
    ("Website Relaunch: 2 open, 3 done. 1 of the 2 open tasks is yours.", True),
    ("Here is **Website Relaunch**. It has 5 tasks and 3 are done.\n\nStill open:\n"
     "- #11 Draft the launch brief (To do, due 30 Oct)\n"
     "- #12 Review landing page copy (In progress, due 29 Oct)", True),
    ("Website Relaunch has 5 tasks: 3 are done and 2 are still open.\n"
     "1. Draft the launch brief - To do\n2. Review landing page copy - In progress", True),
    ("**To do (1)**\n- Draft the launch brief\n**In progress (1)**\n"
     "- Review landing page copy\n**Done (3)**\n- Set up analytics", True),
    ("Website Relaunch is 60% complete: 2 open, 3 done.", True),
    ("Website Relaunch: Open (2 tasks), Done (3 tasks)", True),
    ("Website Relaunch\nDone \u2014 3: Set up analytics\nOpen \u2014 2: Draft the brief", True),
])
def test_the_project_count_takes_the_open_or_the_total(answer: str, expected: bool) -> None:
    """``pm_project_view`` turn 1: the count is the open tasks or the total (task 6364)."""
    from evals.one_assistant_measure import checks as ck
    from evals.one_assistant_measure.scenarios_work import WEB_COUNT

    obs = ck.Observation(arm="pack", answer=answer)
    assert ck.KINDS["open_and_done"](obs, WEB_COUNT) is expected
