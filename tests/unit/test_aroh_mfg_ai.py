"""AROH-DEMO S6 (task 6285): the demo prompts and the AI answer check.

Hermetic: no network, no database. A fake gateway client plays the SSE stream.
"""

from __future__ import annotations

import argparse
import json
from types import SimpleNamespace

import pytest

from scripts.demo_seed.aroh_mfg import check_ai, guard, world
from scripts.demo_seed.aroh_mfg.check_ai import BadReference, Prompt, resolve

RAW = json.loads(check_ai.PROMPTS_PATH.read_text(encoding="utf-8"))["prompts"]

# ── Fakes ────────────────────────────────────────────────────────────────


def sse(*events):
    """The lines of an SSE stream, one blank line after each event."""
    lines = []
    for e in events:
        lines += [f"data: {json.dumps(e)}", ""]
    return lines


def text(s):
    return {"type": "TEXT_MESSAGE_CONTENT", "messageId": "m1", "delta": s}


FINISHED = {"type": "RUN_FINISHED"}


class FakeResponse:
    def __init__(self, lines, status_code=200, on_line=None):
        self.lines = lines
        self.status_code = status_code
        self.text = "refused"
        self.on_line = on_line
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.closed = True

    def read(self):
        return b""

    def iter_lines(self):
        for line in self.lines:
            if self.on_line:
                self.on_line()
            yield line


class FakeHttp:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def stream(self, method, path, **kw):
        self.calls.append((method, path, kw))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def request(self, *a, **kw):  # any non-stream call is a test failure
        raise AssertionError(f"unexpected request {a}")

    def close(self):
        pass


def fake_api(*responses):
    return check_ai.Api("http://127.0.0.1:8011", "t", http=FakeHttp(responses))


PROMPT = Prompt("p1", "crm", "read", "What is blocking the Nilgiri order?",
                ("Nilgiri", "PPAP"))

# ── prompts.json ─────────────────────────────────────────────────────────


def test_prompts_load_with_ten_unique_ids():
    prompts = check_ai.load_prompts()
    assert len(prompts) == 10
    assert len({p.id for p in prompts}) == 10
    assert len(RAW) == 10


def test_every_reference_resolves_in_world():
    for entry in RAW:
        refs = [*(entry.get("slots") or {}).values(), *entry["expect"]]
        assert entry["expect"], entry["id"]
        for ref in refs:
            value = resolve(ref)
            assert value.strip(), (entry["id"], ref)


def test_resolved_names_match_world_exactly():
    assert resolve({"customer": "nilgiri"}) == world.customer("nilgiri").name.split()[0]
    assert resolve({"supplier": "orbit-bearings"}) == "Orbit"
    assert resolve({"person": "vikram", "attr": "first"}) == "Vikram"
    assert resolve({"approval": "PO-7731"}) == "PO-7731"
    assert resolve({"product": "TRD-BR-302", "attr": "name"}) == \
        world.product("TRD-BR-302").name


@pytest.mark.parametrize("ref", [
    {"customer": "no-such"},
    {"approval": "PO-0000"},
    {"customer": "nilgiri", "part": "Kaveri"},
    {"customer": "nilgiri", "attr": "contacts"},
    {"customer": "nilgiri", "person": "vikram"},
    {"planet": "mars"},
])
def test_a_bad_reference_raises(ref):
    with pytest.raises(BadReference):
        resolve(ref)


def test_every_prompt_is_read_only_or_a_draft():
    for p in check_ai.load_prompts():
        assert check_ai.unsafe_words(p.text) == [], p.id
        assert p.app in check_ai.APPS
        assert p.mode in ("read", "draft")
        if p.mode == "draft":
            assert "draft" in p.text.lower()
        assert "{" not in p.text and "}" not in p.text, p.id


def test_an_acting_prompt_is_refused():
    entry = {"id": "x", "app": "email", "mode": "draft",
             "prompt": "Draft and send a reply to {c}.",
             "slots": {"c": {"customer": "nilgiri"}},
             "expect": [{"customer": "nilgiri"}]}
    with pytest.raises(ValueError, match="send"):
        check_ai.build_prompt(entry)
    for word in ("Approve the PO", "Pay the invoice", "Message Vikram"):
        assert check_ai.unsafe_words(word)


# ── The guard ────────────────────────────────────────────────────────────


def _args(**kw):
    base = {"local": True, "only": None, "json": False, "deadline": 5.0}
    base.update(kw)
    return argparse.Namespace(**base)


def test_refuses_when_the_env_guard_refuses(monkeypatch):
    def refuse(*a, **kw):
        raise guard.GuardRefused("not a demo stack")

    monkeypatch.setattr(guard, "check_env", refuse)
    made = []
    with pytest.raises(guard.GuardRefused):
        check_ai.run(_args(), {}, [PROMPT],
                     open_conn=lambda dsn: pytest.fail("connected"),
                     api_factory=lambda *a: made.append(a))
    assert made == []


def test_refuses_when_the_db_guard_refuses(monkeypatch):
    monkeypatch.setattr(guard, "check_env", lambda *a, **kw: None)

    def refuse(conn):
        raise guard.GuardRefused("Kite missing")

    monkeypatch.setattr(guard, "check_db", refuse)
    made = []
    with pytest.raises(guard.GuardRefused):
        check_ai.run(_args(), {}, [PROMPT], open_conn=lambda dsn: SimpleNamespace(),
                     api_factory=lambda *a: made.append(a))
    assert made == []


def test_main_exits_non_zero_and_calls_nothing_on_refusal(monkeypatch, capsys):
    def refuse(*a, **kw):
        raise guard.GuardRefused("AROH_DEMO_STACK is ''")

    monkeypatch.setattr(guard, "check_env", refuse)
    monkeypatch.setattr(check_ai, "Api", lambda *a, **kw: pytest.fail("api built"))
    assert check_ai.main([]) == 1
    assert "REFUSED" in capsys.readouterr().err


def test_the_real_guard_refuses_a_remote_gateway():
    env = {"DEMO_GATEWAY_URL": "http://10.0.0.5:8011",
           "DEMO_DATABASE_URL": "postgresql://a:b@127.0.0.1:5436/x"}
    with pytest.raises(guard.GuardRefused):
        check_ai.run(_args(), env, [PROMPT],
                     open_conn=lambda dsn: pytest.fail("connected"),
                     api_factory=lambda *a: pytest.fail("api built"),
                     health=lambda url: pytest.fail("health read"))


# ── One answer ───────────────────────────────────────────────────────────


def test_a_matching_answer_passes_and_the_call_is_the_chat_door():
    api = fake_api(FakeResponse(sse(
        {"type": "RUN_STARTED"}, text("The nilgiri order waits on the "),
        text("ppap samples."), FINISHED)))
    r = check_ai.ask(api, PROMPT)
    assert r.ok, r
    assert r.missing == []
    (method, path, kw), = api.http.calls
    assert (method, path) == ("POST", "/agent/run/stream")
    assert kw["json"]["agent"] == "orchestrator"
    assert kw["json"]["payload"]["message"] == PROMPT.text
    assert kw["headers"]["X-User-Email"] == world.OWNER.email
    assert kw["headers"]["X-User-Role"] == "executive"


def test_a_missing_entity_fails():
    api = fake_api(FakeResponse(sse(text("Nilgiri waits on samples."), FINISHED)))
    r = check_ai.ask(api, PROMPT)
    assert not r.ok
    assert r.missing == ["PPAP"]


@pytest.mark.parametrize("name", [
    "confirmation_requested", "user_input_requested", "elicitation_requested"])
def test_a_card_fails_and_is_never_answered(name):
    resp = FakeResponse(sse(
        text("Nilgiri PPAP: "),
        {"type": "CUSTOM", "name": name, "value": {"request_id": "a" * 32}},
        text("more Nilgiri PPAP"), FINISHED))
    api = fake_api(resp)
    r = check_ai.ask(api, PROMPT)
    assert not r.ok
    assert "not approved" in r.reason
    assert len(api.http.calls) == 1  # no answer call
    assert resp.closed


def test_a_blocking_generative_ui_card_fails():
    api = fake_api(FakeResponse(sse(
        {"type": "CUSTOM", "name": "generative_ui", "value": {"request_id": "b" * 32}},
        FINISHED)))
    assert not check_ai.ask(api, PROMPT).ok


def test_the_deadline_fails():
    now = [0.0]

    def tick():
        now[0] += 4.0

    api = fake_api(FakeResponse(sse(text("Nilgiri"), text("PPAP"), FINISHED), on_line=tick))
    r = check_ai.ask(api, PROMPT, deadline_s=5.0, clock=lambda: now[0])
    assert not r.ok
    assert "timeout" in r.reason


def test_a_stream_of_pings_meets_the_total_deadline():
    # Only SSE comments and frames that are not JSON: no event ever reaches
    # the loop, so the deadline must be read on each raw line.
    now = [0.0]

    def tick():
        now[0] += 4.0

    lines = [": ping", "", "data: not json", ""] * 50
    api = fake_api(FakeResponse(lines, on_line=tick))
    r = check_ai.ask(api, PROMPT, deadline_s=5.0, clock=lambda: now[0])
    assert not r.ok
    assert "timeout" in r.reason
    assert now[0] < 20.0  # it stopped soon after the deadline


def test_no_prompt_passes_on_an_echo_of_itself():
    # An answer that only repeats the question must not name every entity.
    for p in check_ai.load_prompts():
        assert check_ai.missing_entities(p.text, p.expect), p.id


def test_a_transport_timeout_fails():
    class ReadTimeout(Exception):
        pass

    r = check_ai.ask(fake_api(ReadTimeout("read")), PROMPT)
    assert not r.ok
    assert "timeout" in r.reason


def test_a_run_error_an_early_end_and_an_http_error_fail():
    assert not check_ai.ask(fake_api(FakeResponse(sse(
        text("Nilgiri PPAP"), {"type": "RUN_ERROR", "message": "boom"}))), PROMPT).ok
    early = check_ai.ask(fake_api(FakeResponse(sse(text("Nilgiri PPAP")))), PROMPT)
    assert not early.ok and "RUN_FINISHED" in early.reason
    assert not check_ai.ask(fake_api(FakeResponse([], status_code=403)), PROMPT).ok


# ── The whole run and the exit code ──────────────────────────────────────


def _run_with(monkeypatch, responses, prompts, **kw):
    monkeypatch.setattr(guard, "check_env", lambda *a, **k: None)
    monkeypatch.setattr(guard, "check_db", lambda conn: None)
    api = fake_api(*responses)
    results = check_ai.run(_args(**kw), {}, prompts,
                           open_conn=lambda dsn: SimpleNamespace(close=lambda: None),
                           api_factory=lambda *a: api)
    return results, api


def test_exit_code_follows_the_results(monkeypatch):
    p2 = Prompt("p2", "crm", "read", "Who leads Deccan?", ("Vikram",))
    good = FakeResponse(sse(text("Nilgiri PPAP"), FINISHED))
    bad = FakeResponse(sse(text("nobody"), FINISHED))
    results, _ = _run_with(monkeypatch, [good, bad], [PROMPT, p2])
    lines = []
    assert check_ai.report(results, False, lines.append) == 1
    assert lines[0].startswith("PASS p1")
    assert lines[1].startswith("FAIL p2") and "missing: Vikram" in lines[1]
    assert lines[-1] == "1/2 passed"

    good2 = FakeResponse(sse(text("Nilgiri PPAP"), FINISHED))
    results, _ = _run_with(monkeypatch, [good2], [PROMPT])
    out = []
    assert check_ai.report(results, True, out.append) == 0
    assert json.loads(out[0])["passed"] == 1


def test_only_asks_the_named_prompt(monkeypatch):
    p2 = Prompt("p2", "crm", "read", "Who leads Deccan?", ("Vikram",))
    results, api = _run_with(
        monkeypatch, [FakeResponse(sse(text("Vikram"), FINISHED))], [PROMPT, p2],
        only=["p2"])
    assert [r.id for r in results] == ["p2"]
    assert len(api.http.calls) == 1


def test_no_results_is_a_failure():
    assert check_ai.report([], False, lambda s: None) == 1


def test_import_reads_no_ai_key():
    with open(check_ai.__file__, encoding="utf-8") as fh:
        body = fh.read()
    for key in ("API_KEY", "OPENAI", "ANTHROPIC", "GEMINI", "LITELLM"):
        assert key not in body
