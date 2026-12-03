"""SF-2b (task 4381): the email capture's "you may already have this" list.

Spec: ``project-docs/specs/software_factory.md`` §3.2 (SF-2b).

The email capture is live and has no flag. SF-2b moved its similarity check
from ``routes/tasks/capture_email.py`` into ``routes/projects/similar.py``.
This file pins the answer of the two callers, the capture preview and the
reply-commitment detect route, so the move changes no row, order, reason,
score or cap. It ran green on the code before the move, unchanged.

It drives each route through its public function. The one task seam is
swapped at its arm (``item_lens.PM_ITEMS``), which ``item_source()`` reads
at each call. So the same test holds before and after the move, and it
records each read of the seam. The scope is "mine": a read of the member's
own lens only, with the same arguments as before.

The flag ``SIMILAR_TASKS_ORGS`` gates the company read and not this list.
The answer is the same with the flag off and on, and no embed call happens.
"""
from __future__ import annotations

import contextlib
import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.projects import flags as pm_flags
from gateway.routes.projects import item_lens
from gateway.routes.tasks import capture_email as ce
from gateway.routes.tasks import people as tasks_people
from gateway.routes.tasks import projects_decide
from gateway.routes.tasks import settings as tasks_settings

UID = "member@x.test"
THIS_EMAIL = "e-this"
THREAD = "thread-1"


def _id(n: int) -> str:
    return str(uuid.UUID(int=n))


def _row(n: int, title: str, origin: dict[str, Any] | None = None,
         disposition: str | None = "NEXT") -> SimpleNamespace:
    """One row of the member's lens, shaped by the real arm (``_pm_item``)."""
    raw = SimpleNamespace(
        id=_id(n), title=title, description="", project_id="p-root",
        parent_task_id=None, status_id="st-1", status_category="backlog",
        due_at=None, completed_at=None,
        created_at=datetime(2026, 9, 1, tzinfo=UTC),
        updated_at=datetime(2026, 9, 2, tzinfo=UTC), archived_at=None,
        origin=json.dumps(origin) if origin is not None else None,
        workflow_stage="Inbox", subtask_count=0, assignee_count=1, is_mine=True,
        p_disposition=disposition, p_next_action=None, p_context=None,
        p_energy=None, p_time_estimate_mins=None, p_is_two_minute=False,
        p_defer_until=None, p_clarified_at=None, p_scheduled_start=None,
        p_scheduled_end=None, p_flexible=None, p_is_hard_date=None,
        p_actual_start=None, p_actual_end=None, p_important=None,
        p_leveraged=None, p_deep_work=None, p_kept_mine=None, p_sort_key=None,
        p_waiting_on=None, p_delegated_at=None, p_expected_by=None,
        p_last_nudged_at=None,
    )
    return item_lens._pm_item(raw)


class _Lens:
    """The member's own lens. It answers the two reads as the SQL of the arm
    does, and it records each call. ``rows`` is the newest-first order of
    ``open_items``."""

    def __init__(self, rows: list[SimpleNamespace]) -> None:
        self.rows = rows
        self.calls: list[tuple[Any, ...]] = []

    async def items_by_origin(self, db, uid, key, value, *, commitment=False,
                              exclude_email_id=None, limit=None):
        self.calls.append(("items_by_origin", uid, key, value,
                           commitment, exclude_email_id, limit))
        out = [r for r in self.rows if (r.origin or {}).get(key) == str(value)]
        if exclude_email_id is not None:
            # coalesce(t.origin->>'email_id', '') <> :eid
            out = [r for r in out
                   if str((r.origin or {}).get("email_id") or "") != exclude_email_id]
        return out[:limit] if limit is not None else out

    async def open_items(self, db, uid, limit):
        self.calls.append(("open_items", uid, limit))
        return self.rows[:limit]

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__"):
            raise AttributeError(name)
        raise AssertionError(f"the similar list read the seam's {name}")


@pytest.fixture(params=["off", "on"])
def flag(request, monkeypatch) -> Any:
    """The answer is the same with ``SIMILAR_TASKS_ORGS`` off and on, and the
    list makes no embed call. The stub of the door records each call and
    returns no vector, so a caller that catches an error cannot hide a call.
    The check runs after each test."""
    orgs = "*" if request.param == "on" else ""
    monkeypatch.setattr(pm_flags, "get_settings", lambda: SimpleNamespace(
        similar_tasks_orgs=orgs, task_vectors_orgs=orgs, focus_log_orgs=""))
    from gateway.kb_index import embed as embed_door

    embeds: list[Any] = []

    async def no_embed(*a: Any, **k: Any) -> list[Any]:
        embeds.append((a, k))
        return []

    monkeypatch.setattr(embed_door, "embed", no_embed)
    yield request.param
    assert embeds == [], "the email capture made an embed call"


def _lens(monkeypatch, rows: list[SimpleNamespace]) -> _Lens:
    lens = _Lens(rows)
    monkeypatch.setattr(item_lens, "PM_ITEMS", lens)
    return lens


async def _preview(monkeypatch, *, thread_id: str | None,
                   subject: str = "Vendor quote approval") -> list[tuple]:
    email = SimpleNamespace(
        id=THIS_EMAIL, subject=subject, snippet="", thread_id=thread_id,
        from_address=json.dumps({"name": "Priya", "email": "priya@x.test"}))

    async def load(*_a: Any) -> Any:
        return email

    async def none(*_a: Any) -> Any:
        return None

    monkeypatch.setattr(ce, "_tenant_session", contextlib.nullcontext)
    monkeypatch.setattr(ce, "_load_email", load)
    monkeypatch.setattr(ce, "_find_existing_capture", none)
    out = await ce.preview_capture_from_email(
        ce.CaptureFromEmailRequest(account_id="a1", email_id=THIS_EMAIL),
        user=SimpleNamespace(email=UID))
    return [(s.id, s.title, s.disposition, s.reason, s.score) for s in out.similar]


async def _detect(monkeypatch, *, thread_id: str, title: str) -> list[tuple]:
    @contextlib.asynccontextmanager
    async def session() -> Any:
        yield object()

    async def none(*_a: Any, **_k: Any) -> Any:
        return None

    async def owner(*_a: Any, **_k: Any) -> tuple[str, str]:
        return "Member", UID

    async def people(_db: Any) -> list[Any]:
        return []

    async def models(_db: Any, _uid: str) -> dict[str, str]:
        return {"email_capture": "m"}

    async def commitment(**_kw: Any) -> dict[str, Any]:
        return {"is_commitment": True, "title": title}

    monkeypatch.setattr(ce, "_tenant_session", session)
    monkeypatch.setattr(ce, "_account_owner", owner)
    monkeypatch.setattr(ce, "_find_existing_commitment", none)
    monkeypatch.setattr(tasks_people, "fetch_people_for_clarify", people)
    monkeypatch.setattr(tasks_settings, "task_models", models)
    monkeypatch.setattr(projects_decide, "commitment", commitment)
    out = await ce.detect_commitment_from_reply(
        ce.DetectCommitmentRequest(account_id="a1", thread_id=thread_id,
                                   body="I will send it."),
        user=SimpleNamespace(email=UID))
    assert out.is_commitment is True
    return [(s.id, s.title, s.disposition, s.reason, s.score) for s in out.similar]


# ── The capture preview ─────────────────────────────────────────────────────
#
# The draft title of the preview is "Email from Priya: Vendor quote approval".
# Its words are {priya, vendor, quote, approval}: "email" and "from" are
# stop words.


def _thread_rows() -> list[SimpleNamespace]:
    return [
        # A thread hit whose title also matches: it shows once, as a thread hit.
        _row(1, "Vendor quote approval from Priya",
             {"thread_id": THREAD, "email_id": "e1"}),                      # 1.0
        _row(2, "This very email", {"thread_id": THREAD, "email_id": THIS_EMAIL}),
        _row(3, "Book the hall", {"thread_id": THREAD, "email_id": "e3"},
             disposition="WAITING"),
        _row(4, "Ask for the invoice", {"thread_id": THREAD, "email_id": "e4"}),
        _row(5, "Chase the courier", {"thread_id": THREAD}),
        # A fifth thread hit after the exclusion: the cap of 4 drops it.
        _row(6, "Fifth thread row", {"thread_id": THREAD, "email_id": "e6"}),
        _row(7, "Another thread", {"thread_id": "thread-2", "email_id": "e7"}),
    ]


def _title_rows() -> list[SimpleNamespace]:
    return [
        _row(20, "Vendor quote approval"),               # 3/4 = 0.75
        _row(21, "Priya vendor quote"),                  # 3/4 = 0.75, same score
        _row(22, "Vendor quote"),                        # 2/4 = 0.5, at the floor
        _row(23, "Vendor approval for Priya", disposition="SOMEDAY"),  # 0.75
        _row(24, "Quote approval Priya vendor extra"),   # 4/5 = 0.8
        _row(25, "Vendor lunch"),                        # 1/5 = 0.2
        _row(26, "Vendor quote list"),                   # 2/5 = 0.4
    ]


async def test_the_preview_list_is_unchanged(monkeypatch, flag) -> None:
    lens = _lens(monkeypatch, _thread_rows() + _title_rows())
    got = await _preview(monkeypatch, thread_id=THREAD)
    assert got == [
        # The thread hits first, in the order of the seam, score 1.0. The
        # email of the capture is out, and the cap of 4 holds.
        (_id(1), "Vendor quote approval from Priya", "NEXT", "same-thread", 1.0),
        (_id(3), "Book the hall", "WAITING", "same-thread", 1.0),
        (_id(4), "Ask for the invoice", "NEXT", "same-thread", 1.0),
        (_id(5), "Chase the courier", "NEXT", "same-thread", 1.0),
        # Then the title hits, the best first. A tie keeps the seam order.
        # The cap of 4 drops "Vendor quote" (0.5). Row 1 (1.0) shows once.
        (_id(24), "Quote approval Priya vendor extra", "NEXT", "similar-title", 0.8),
        (_id(20), "Vendor quote approval", "NEXT", "similar-title", 0.75),
        (_id(21), "Priya vendor quote", "NEXT", "similar-title", 0.75),
        (_id(23), "Vendor approval for Priya", "SOMEDAY", "similar-title", 0.75),
    ]
    # "Mine" and nothing more: two reads of the member's own lens.
    assert lens.calls == [
        ("items_by_origin", UID, "thread_id", THREAD, False, THIS_EMAIL, 4),
        ("open_items", UID, 400),
    ]


async def test_a_preview_with_no_thread_reads_titles_only(monkeypatch, flag) -> None:
    lens = _lens(monkeypatch, _thread_rows() + _title_rows())
    got = await _preview(monkeypatch, thread_id=None)
    assert got == [
        (_id(1), "Vendor quote approval from Priya", "NEXT", "similar-title", 1.0),
        (_id(24), "Quote approval Priya vendor extra", "NEXT", "similar-title", 0.8),
        (_id(20), "Vendor quote approval", "NEXT", "similar-title", 0.75),
        (_id(21), "Priya vendor quote", "NEXT", "similar-title", 0.75),
    ]
    assert lens.calls == [("open_items", UID, 400)]


async def test_the_title_floor_is_one_half(monkeypatch, flag) -> None:
    rows = [_row(22, "Vendor quote"), _row(26, "Vendor quote list"),
            _row(25, "Vendor lunch")]
    _lens(monkeypatch, rows)
    got = await _preview(monkeypatch, thread_id=None)
    assert got == [(_id(22), "Vendor quote", "NEXT", "similar-title", 0.5)]


async def test_the_open_items_read_is_capped_at_400(monkeypatch, flag) -> None:
    rows = [_row(1000 + n, f"Filler {n}") for n in range(400)]
    rows.append(_row(9999, "Vendor quote approval"))
    _lens(monkeypatch, rows)
    assert await _preview(monkeypatch, thread_id=None) == []


# ── The reply-commitment detect route ───────────────────────────────────────
#
# The draft title is "Send the vendor quote": {send, vendor, quote}.


async def test_the_detect_list_is_unchanged(monkeypatch, flag) -> None:
    rows = [
        _row(1, "Send the vendor quote", {"thread_id": THREAD, "email_id": "e1"}),
        # No email id: the detect route excludes "", so this row is out.
        _row(5, "Chase the courier", {"thread_id": THREAD}),
        _row(30, "Send vendor quote today"),             # 3/4 = 0.75
        _row(31, "Vendor quote"),                        # 2/3 = 0.67
        _row(32, "Quote"),                               # 1/3
    ]
    lens = _lens(monkeypatch, rows)
    got = await _detect(monkeypatch, thread_id=THREAD, title="Send the vendor quote")
    assert got == [
        (_id(1), "Send the vendor quote", "NEXT", "same-thread", 1.0),
        (_id(30), "Send vendor quote today", "NEXT", "similar-title", 0.75),
        (_id(31), "Vendor quote", "NEXT", "similar-title", 0.67),
    ]
    assert lens.calls == [
        ("items_by_origin", UID, "thread_id", THREAD, False, "", 4),
        ("open_items", UID, 400),
    ]


async def test_an_empty_title_gives_thread_hits_only(monkeypatch, flag) -> None:
    rows = [
        _row(1, "Send the vendor quote", {"thread_id": THREAD, "email_id": "e1"}),
        _row(30, ""),
        _row(31, "Send vendor quote today"),
    ]
    lens = _lens(monkeypatch, rows)
    got = await _detect(monkeypatch, thread_id=THREAD, title="")
    assert got == [(_id(1), "Send the vendor quote", "NEXT", "same-thread", 1.0)]
    assert [c[0] for c in lens.calls] == ["items_by_origin", "open_items"]


async def test_an_empty_thread_id_makes_no_thread_read(monkeypatch, flag) -> None:
    rows = [
        _row(1, "Send the vendor quote", {"thread_id": "", "email_id": "e1"}),
        _row(30, "Send vendor quote today"),
    ]
    lens = _lens(monkeypatch, rows)
    got = await _detect(monkeypatch, thread_id="", title="Send the vendor quote")
    assert got == [
        (_id(1), "Send the vendor quote", "NEXT", "similar-title", 1.0),
        (_id(30), "Send vendor quote today", "NEXT", "similar-title", 0.75),
    ]
    assert lens.calls == [("open_items", UID, 400)]
