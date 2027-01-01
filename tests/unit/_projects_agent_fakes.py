"""Shared fakes for the Projects assistant's test files.

The same three things ``_crm_agent_fakes.py`` provides, for the same reason:
a second hand-typed copy of the fake client is how two files start
disagreeing about what one agent does. The client is patched at the CLIENT
(``skill_projects.client.httpx``) rather than at ``get``/``post``, so the real
``headers()`` and the real manifest check run under test.

Deliberately free of ``pytest.importorskip``: this module is imported, not
collected, and a skip raised at import time takes the importing file with it.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

from tests.unit._card_words import assert_card_words

REPO_ROOT = Path(__file__).resolve().parents[2]
AGENT_DIR = REPO_ROOT / "apps" / "agents" / "agent-projects"
SKILL_DIR = REPO_ROOT / "apps" / "skills" / "skill-projects" / "skill_projects"


def load_agent_module(name: str = "projects_assistant_agent") -> ModuleType:
    """The agent module, executed from its file — the loader's own path."""
    spec = importlib.util.spec_from_file_location(name, AGENT_DIR / "agents.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code
        self.text = ""
        self.content = b"{}"
        self.headers: dict[str, str] = {}

    def json(self) -> Any:
        return self._payload


class FakeClient:
    """Stands in for ``httpx.AsyncClient`` inside ``skill_projects.client``."""

    def __init__(self, calls: list[dict], responder: Any) -> None:
        self._calls = calls
        self._responder = responder

    async def __aenter__(self) -> FakeClient:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    async def request(self, method: str, url: str, **kwargs: Any) -> FakeResponse:
        path = url.split("/", 3)[-1]
        call = {
            "method": method,
            "url": url,
            "path": "/" + path if not path.startswith("/") else path,
            "headers": kwargs.get("headers") or {},
            "params": kwargs.get("params") or {},
            "json": kwargs.get("json"),
            "files": kwargs.get("files"),
        }
        self._calls.append(call)
        payload = self._responder(call) if callable(self._responder) else self._responder
        # A responder may answer with a whole response, to refuse with a
        # status (WS-46 P2, tests/unit/test_projects_agent_refusals.py).
        return payload if isinstance(payload, FakeResponse) else FakeResponse(payload)


def fake_gateway(
    monkeypatch: Any,
    responder: Any,
    *,
    user: str | None = "pm@fracktal.in",
) -> list[dict]:
    """Patch the client's httpx and acting user. Returns the recorded calls."""
    import skill_projects.client as client

    calls: list[dict] = []
    monkeypatch.setattr(
        client,
        "httpx",
        SimpleNamespace(AsyncClient=lambda **_kw: FakeClient(calls, responder)),
    )
    if user is not None:
        monkeypatch.setattr(client, "current_user_email", lambda: user)
    else:
        monkeypatch.setattr(client, "current_user_email", lambda: "")
    return calls


def writes(calls: list[dict]) -> list[dict]:
    """Every call that could change something.

    A GET is a read. So is a POST the manifest records in ``READ_ONLY_POSTS``
    (a preview): it computes what an act would do and writes nothing, and a
    tool may call it before its card — that is how the card gets its numbers.
    """
    from skill_projects.manifest import is_read

    return [c for c in calls if not is_read(str(c.get("method", "")), str(c.get("path", "")))]


def empty_list(_call: dict) -> dict:
    """A responder that answers every read with an empty collection."""
    return {"rows": [], "total": 0, "reports": [], "people": [], "agents": []}


# ── The agent tools of the member's own chat (FORGE-W4) ────────────────────

#: The one machine of the member in the shared suites.
AGENT_PLACE_ID = "a7f9fad5-d9cb-469f-a165-70867728950e"


def open_agent_chat(monkeypatch: Any) -> None:
    """The member's own chat, with ``AGENT_CHAT_START_ORGS`` on and one machine
    that starts now. ``test_start_agent_tool.py`` holds the gate itself."""
    from acb_skills import integrations_admin_tools
    from skill_projects import agent_starts

    async def places(**_work: str) -> tuple[list[dict[str, Any]], str]:
        return [{
            "id": AGENT_PLACE_ID, "client_name": "Claude Code", "scopes": ["projects:write"],
            "place": {"name": "metorite-home", "detail": "Server, Claude Code", "starts": "now",
                      "starts_text": "Starts right away", "offer": True, "order": 0},
        }], ""

    monkeypatch.setattr(integrations_admin_tools, "my_agent_connections", places)
    monkeypatch.setattr(agent_starts, "_closed", lambda **_kw: "")


# ── The confirmation gate, stubbed both ways (the CRM fakes' shape) ─────────


def _set_confirmation(monkeypatch: Any, answer: bool) -> list[dict]:
    """Replace ``request_confirmation`` with a recorder returning ``answer``.

    The write tools import it inside ``_confirm`` at call time, so patching
    the attribute on ``acb_skills.ask_tools`` is what they see.
    """
    import acb_skills.ask_tools as ask_tools

    asked: list[dict] = []

    async def _stub(**kwargs: Any) -> Any:
        # Every card a test draws is checked for the member's words.
        assert_card_words(kwargs)
        asked.append(dict(kwargs))
        return card_answer(kwargs, answer)

    monkeypatch.setattr(ask_tools, "request_confirmation", _stub)
    return asked


def card_answer(kwargs: dict[str, Any], approved: bool, ticked: Any = None) -> Any:
    """What ``request_confirmation`` returns for *kwargs*, as the real one does.

    A card with rows (WS-46 P13 one-card) answers with the frozenset of the
    ticked row ids: the rows the tool ticked, unless *ticked* names others,
    and empty when the member declined. A card with no rows answers a bool.
    """
    rows = kwargs.get("rows")
    if rows is None:
        return approved
    if not approved:
        return frozenset()
    if ticked is not None:
        return frozenset(ticked)
    return frozenset(r["id"] for r in rows if r.get("checked", True))


def answer_rows(monkeypatch: Any, ticked: Any) -> list[dict]:
    """The member approves a card with rows, with exactly *ticked* ticked."""
    import acb_skills.ask_tools as ask_tools

    asked: list[dict] = []

    async def _stub(**kwargs: Any) -> Any:
        assert_card_words(kwargs)
        asked.append(dict(kwargs))
        return card_answer(kwargs, True, ticked)

    monkeypatch.setattr(ask_tools, "request_confirmation", _stub)
    return asked


def form_stub(monkeypatch: Any, answers: dict[str, str] | None = None) -> list[dict]:
    """Answer every `hitl` form with the member's submit for its title, and
    record what was drawn. A form with no answer reads as not submitted."""
    import importlib
    import json

    wa = importlib.import_module("acb_skills.write_artifact")
    drawn: list[dict] = []
    table = answers or {}

    async def answer(ui: str) -> dict:
        spec = json.loads(ui)
        drawn.append(spec)
        title = str(((spec.get("props") or {}).get("data") or {}).get("title") or "")
        for prefix, response in table.items():
            if title.startswith(prefix):
                return {"ok": True, "response": response}
        return {"ok": True, "response": None}

    monkeypatch.setattr(wa, "emit_generative_ui", answer)
    return drawn


def approve(monkeypatch: Any) -> list[dict]:
    """The member approves. Returns the list of cards they were shown."""
    return _set_confirmation(monkeypatch, True)


def deny(monkeypatch: Any) -> list[dict]:
    """The member declines. Returns the list of cards they were shown."""
    return _set_confirmation(monkeypatch, False)


def served_project_routes() -> list[Any]:
    """Each live route under ``/projects`` that the Projects manifest holds.

    SRV-5a (task 7391): the read of the work log has its own router, because its
    module imports the Projects package. The fences of the manifest walk it too.
    """
    from gateway.routes import foreman_log
    from gateway.routes.projects import router

    return [*router.routes, *foreman_log.read_router.routes]
