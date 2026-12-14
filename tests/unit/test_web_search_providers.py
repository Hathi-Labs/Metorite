"""WEB-4 fence — the search provider list (``web_research.md`` §3.3).

1. **Off is old.** An org off ``WEB_RESEARCH_ORGS`` keeps the SerpAPI/ddgs chain.
2. **Ready only.** A provider with a failed health check, or a fault in the last
   5 minutes, is skipped. A success clears the mark. After the TTL it is asked again.
3. **Stamp.** Each hit names its provider and a date.
4. **Merge.** Hits of one page from two providers meet by normal URL.
5. **Sources.** ``papers`` and ``wiki`` ask only the scholarly providers.
6. **Text.** Hit text loses tags and control characters, and a bad URL is dropped.
"""
from __future__ import annotations

import asyncio
import gzip
import itertools
import json
import threading
import time

import httpx
import pytest
from acb_common import get_settings
from acb_skills import web_search_providers as wsp
from acb_skills import web_tools
from acb_common import env_guard
from acb_common.settings import Settings

ORG = "org-web4"


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch):
    wsp.reset_health()
    monkeypatch.setattr(get_settings(), "web_research_orgs", ORG)
    monkeypatch.setattr(get_settings(), "searxng_url", "")
    monkeypatch.setattr(web_tools, "_run_org", lambda: ORG)
    monkeypatch.setattr(wsp, "_serpapi_key", lambda: "")
    yield
    wsp.reset_health()


def _hit(provider: str, url: str, title: str = "T", date: str = "") -> wsp.Hit:
    return wsp.Hit(title, url, "snippet", provider, date)


def _providers(monkeypatch, table: dict[str, object], *, searxng_ok: bool = True):
    """Patch the runners. A value is a list of Hit, or an Exception to raise."""
    calls: list[str] = []

    def _runner(name):
        async def run(query, n):
            calls.append(name)
            value = table[name]
            if isinstance(value, Exception):
                raise value
            return list(value)
        return run

    async def health():
        calls.append("searxng.health")
        return searxng_ok

    def build():
        return [
            wsp.Provider("searxng", "web", _runner("searxng"), health, lambda: "searxng" in table),
            wsp.Provider("serpapi", "web", _runner("serpapi"), None, lambda: "serpapi" in table),
            wsp.Provider("ddgs", "web", _runner("ddgs"), None, lambda: "ddgs" in table),
            wsp.Provider("openalex", "papers", _runner("openalex"), None, lambda: "openalex" in table),
            wsp.Provider("arxiv", "papers", _runner("arxiv"), None, lambda: "arxiv" in table),
            wsp.Provider("wikipedia", "wiki", _runner("wikipedia"), None, lambda: "wikipedia" in table),
        ]

    monkeypatch.setattr(wsp, "providers", build)
    return calls


# ── 1. Off is old ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_an_org_off_the_flag_keeps_the_old_chain(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "web_research_orgs", "")

    async def boom(*a, **k):
        raise AssertionError("the provider list must not run")

    monkeypatch.setattr(wsp, "search", boom)

    async def serp(query, n):
        return [{"title": "Old", "href": "https://old.example", "body": "b"}]

    monkeypatch.setattr(web_tools, "_serpapi_search", serp)
    out = await web_tools.web_search("q")
    assert "Old" in out and "Provider:" not in out


@pytest.mark.asyncio
async def test_an_org_on_the_flag_gets_the_list(monkeypatch) -> None:
    _providers(monkeypatch, {"ddgs": [_hit("ddgs", "https://a.example")]})
    out = await web_tools.web_search("q")
    assert "Provider: ddgs" in out


# ── 2. Ready only ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_a_failed_health_check_skips_the_provider(monkeypatch) -> None:
    calls = _providers(monkeypatch, {"searxng": [_hit("searxng", "https://s.example")],
                                     "ddgs": [_hit("ddgs", "https://d.example")]},
                       searxng_ok=False)
    out = await wsp.search("q")
    assert "searxng" not in calls[1:] and "Provider: ddgs" in out
    assert "Provider: searxng" not in out
    assert wsp.is_marked("searxng")


@pytest.mark.asyncio
async def test_an_unconfigured_provider_is_not_asked(monkeypatch) -> None:
    calls = _providers(monkeypatch, {"ddgs": [_hit("ddgs", "https://d.example")]})
    await wsp.search("q")
    assert calls == ["ddgs"]


@pytest.mark.asyncio
async def test_a_fault_marks_the_provider_and_the_next_one_answers(monkeypatch) -> None:
    calls = _providers(monkeypatch, {"serpapi": RuntimeError("boom"),
                                     "ddgs": [_hit("ddgs", "https://d.example")]})
    out = await wsp.search("q")
    assert "Provider: ddgs" in out and wsp.is_marked("serpapi")
    calls.clear()
    await wsp.search("q")
    assert "serpapi" not in calls  # marked: skipped


@pytest.mark.asyncio
async def test_the_mark_ends_after_the_ttl_and_a_success_clears_it(monkeypatch) -> None:
    clock = [1000.0]
    monkeypatch.setattr(wsp, "_now", lambda: clock[0])
    _providers(monkeypatch, {"serpapi": [_hit("serpapi", "https://s.example")]})
    wsp.mark_failed("serpapi")
    assert wsp.is_marked("serpapi")
    clock[0] += wsp.HEALTH_TTL_S - 1
    assert wsp.is_marked("serpapi")
    clock[0] += 2
    assert not wsp.is_marked("serpapi")
    wsp.mark_failed("serpapi")
    clock[0] += wsp.HEALTH_TTL_S + 1
    out = await wsp.search("q")
    assert "Provider: serpapi" in out and not wsp.is_marked("serpapi")


@pytest.mark.asyncio
async def test_every_provider_failing_names_each_one(monkeypatch) -> None:
    _providers(monkeypatch, {"serpapi": RuntimeError("x"), "ddgs": ValueError("y")})
    out = await wsp.search("q")
    assert out.startswith("web_search failed:")
    assert "serpapi: RuntimeError" in out and "ddgs: ValueError" in out


@pytest.mark.asyncio
async def test_no_ready_provider_and_no_fault_says_no_results(monkeypatch) -> None:
    _providers(monkeypatch, {})
    assert "No results found" in await wsp.search("q")


@pytest.mark.asyncio
async def test_a_full_answer_does_not_ask_the_next_provider(monkeypatch) -> None:
    hits = [_hit("serpapi", f"https://s.example/{i}") for i in range(3)]
    calls = _providers(monkeypatch, {"serpapi": hits, "ddgs": [_hit("ddgs", "https://d.example")]})
    await wsp.search("q", max_results=3)
    assert calls == ["serpapi"]


# ── 3 and 4. Stamp and merge ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_each_hit_names_its_provider_and_a_date(monkeypatch) -> None:
    _providers(monkeypatch, {"serpapi": [_hit("serpapi", "https://a.example", date="2026-10-01"),
                                         _hit("serpapi", "https://b.example")]})
    out = await wsp.search("q")
    assert "Provider: serpapi · Date: 2026-10-01" in out
    assert f"Date: retrieved {wsp._today()}" in out


@pytest.mark.asyncio
async def test_two_providers_merge_by_url(monkeypatch) -> None:
    _providers(monkeypatch, {
        "serpapi": [_hit("serpapi", "https://www.Example.com/page/?utm_source=x#top")],
        "ddgs": [_hit("ddgs", "http://example.com/page", date="2026-09-09"),
                 _hit("ddgs", "https://other.example")],
    })
    out = await wsp.search("q", max_results=5)
    assert out.lower().count("example.com/page") == 1
    assert "also ddgs" in out and "Date: 2026-09-09" in out
    assert "https://other.example" in out


def test_normal_url_keeps_a_real_query_and_drops_tracking() -> None:
    assert wsp.normal_url("https://a.com/p?id=2&utm_medium=x") == "https://a.com/p?id=2"
    assert wsp.normal_url("https://a.com:8443/p") != wsp.normal_url("https://a.com/p")
    assert wsp.normal_url("HTTP://A.com:80/p/") == wsp.normal_url("https://a.com/p")


# ── 5. Sources ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_papers_asks_only_the_scholarly_providers_and_merges(monkeypatch) -> None:
    calls = _providers(monkeypatch, {
        "ddgs": [_hit("ddgs", "https://web.example")],
        "openalex": [_hit("openalex", "https://doi.org/10.1/x", date="2025-01-02")],
        "arxiv": [_hit("arxiv", "https://doi.org/10.1/x"), _hit("arxiv", "https://arxiv.org/abs/1")],
        "wikipedia": [_hit("wikipedia", "https://en.wikipedia.org/wiki/X")],
    })
    out = await wsp.search("q", source="papers")
    assert set(calls) == {"openalex", "arxiv"}
    assert "web.example" not in out and "wikipedia" not in out
    assert out.count("10.1/x") == 1 and "also arxiv" in out


@pytest.mark.asyncio
async def test_wiki_asks_wikipedia_and_an_unknown_source_means_web(monkeypatch) -> None:
    calls = _providers(monkeypatch, {"ddgs": [_hit("ddgs", "https://d.example")],
                                     "wikipedia": [_hit("wikipedia", "https://en.wikipedia.org/wiki/X")]})
    await wsp.search("q", source="wiki")
    assert calls == ["wikipedia"]
    calls.clear()
    await wsp.search("q", source="nonsense")
    assert calls == ["ddgs"]


# ── 6. Text ──────────────────────────────────────────────────────────────────


def test_hit_text_is_one_clean_capped_line() -> None:
    hit = wsp._hit("ddgs", "<b>Ti</b>\x00tle\nx", "https://a.example", "a" * 900 + " b")
    assert hit.title == "Ti tle x"
    assert len(hit.snippet) <= wsp.SNIPPET_CHARS and "\n" not in hit.snippet


@pytest.mark.parametrize("url", ["", "javascript:alert(1)", "ftp://x.example", "/relative",
                                 "https://a.example/" + "p" * 600])
def test_a_bad_url_is_dropped(url) -> None:
    assert wsp._hit("ddgs", "t", url, "s") is None


def test_a_date_keeps_only_its_leading_day() -> None:
    assert wsp._day("2026-10-01T10:00:00Z") == "2026-10-01"
    assert wsp._day("Oct 1, 2026") == ""
    assert wsp._day(None) == ""


@pytest.mark.asyncio
async def test_arxiv_refuses_an_answer_with_a_dtd(monkeypatch) -> None:
    import httpx

    async def get(client, url, **kw):
        return httpx.Response(200, text='<!DOCTYPE x [<!ENTITY a "b">]><feed/>',
                              request=httpx.Request("GET", url))

    monkeypatch.setattr(wsp, "_get", get)
    with pytest.raises(ValueError):
        await wsp._arxiv("q", 3)


@pytest.mark.asyncio
async def test_arxiv_reads_an_atom_feed(monkeypatch) -> None:
    import httpx

    feed = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1</id>'
            '<title>A  paper</title><summary>Sum</summary><published>2026-01-02T00:00:00Z</published>'
            '</entry></feed>')

    async def get(client, url, **kw):
        return httpx.Response(200, text=feed, request=httpx.Request("GET", url))

    monkeypatch.setattr(wsp, "_get", get)
    [hit] = await wsp._arxiv("q", 3)
    assert (hit.provider, hit.title, hit.date) == ("arxiv", "A paper", "2026-01-02")


# ── 7. ddgs takes turns (task 4810) ──────────────────────────────────────────


class _FakeDdgs:
    """Stands in for ``ddgs.DDGS``. Each call takes the next fault of ``faults``."""

    def __init__(self, faults=(), *, hold: float = 0.02) -> None:
        self.faults = list(faults)
        self.hold = hold
        self.spans: list[tuple[float, float]] = []
        self.live = 0
        self.most_live = 0
        self._lock = threading.Lock()

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        return None

    def text(self, query, **kw):
        with self._lock:
            self.live += 1
            self.most_live = max(self.most_live, self.live)
            fault = self.faults.pop(0) if self.faults else None
        start = time.monotonic()
        time.sleep(self.hold)
        with self._lock:
            self.live -= 1
            self.spans.append((start, time.monotonic()))
        if fault is not None:
            raise fault
        return [{"title": query, "href": f"https://d.example/{query}", "body": "b"}]


@pytest.fixture
def ddgs_only(monkeypatch):
    """The real list and the real ``_ddgs`` runner, with a fake library."""
    import ddgs

    monkeypatch.setattr(wsp, "DDGS_SPACING_S", 0.03)
    monkeypatch.setattr(wsp, "DDGS_BACKOFF_S", 0.01)
    monkeypatch.setattr(wsp, "_ddgs_freed_at", float("-inf"))
    real = wsp.providers
    monkeypatch.setattr(wsp, "providers", lambda: [p for p in real() if p.name == "ddgs"])

    def install(fake: _FakeDdgs) -> _FakeDdgs:
        monkeypatch.setattr(ddgs, "DDGS", fake)
        return fake

    yield install
    assert not wsp._DDGS_LOCK.locked()


def _ratelimit():
    from ddgs.exceptions import RatelimitException

    return RatelimitException("202 Ratelimit")


def _refusals():
    from ddgs.exceptions import DDGSException

    return [_ratelimit(), DDGSException("No results found."),
            DDGSException(DDGSException("ConnectError: reset"))]


@pytest.mark.asyncio
@pytest.mark.parametrize("which", [0, 1, 2])
async def test_a_burst_runs_ddgs_serially_and_each_search_gets_hits(ddgs_only, which) -> None:
    fake = ddgs_only(_FakeDdgs([_refusals()[which]]))
    outs = await asyncio.gather(*[wsp.search(f"q{i}") for i in range(4)])
    assert all(f"https://d.example/q{i}" in out for i, out in enumerate(outs)), outs
    assert fake.most_live == 1 and len(fake.spans) == 5
    gaps = [b[0] - a[1] for a, b in itertools.pairwise(fake.spans)]
    if which != 1:  # an empty text runs pass two in the same turn: no backoff gap
        assert min(gaps) >= 0.008, gaps  # the backoff, then the spacing
        assert sorted(gaps)[1] >= 0.025, gaps
    assert not wsp.is_marked("ddgs")


@pytest.mark.asyncio
async def test_a_rate_limit_is_retried_once_only(ddgs_only) -> None:
    fake = ddgs_only(_FakeDdgs([_ratelimit(), _ratelimit()]))
    out = await wsp.search("q")
    assert out == "web_search failed: ddgs: RatelimitException"
    assert len(fake.spans) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("which", [0, 2])
async def test_the_bench_of_a_refusal_is_short_and_expires(
    ddgs_only, monkeypatch, which
) -> None:
    clock = [1000.0]
    monkeypatch.setattr(wsp, "_now", lambda: clock[0])
    fake = ddgs_only(_FakeDdgs([_refusals()[which], _refusals()[which]]))
    await wsp.search("q")
    assert 30 <= wsp.DDGS_REFUSED_TTL_S <= 60
    clock[0] += wsp.DDGS_REFUSED_TTL_S - 1
    assert wsp.is_marked("ddgs")
    await wsp.search("q")
    assert len(fake.spans) == 2  # benched: not asked
    clock[0] += 2
    assert "https://d.example/q" in await wsp.search("q")


@pytest.mark.asyncio
async def test_no_results_twice_is_empty_and_benches_nothing(ddgs_only) -> None:
    # Each try holds two passes (auto, then the fixed list): four calls.
    fake = ddgs_only(_FakeDdgs([_refusals()[1]] * 4))
    assert await wsp.search("q") == "No results found for: 'q'"
    assert len(fake.spans) == 4 and not wsp.is_marked("ddgs")


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["timeout", "other"])
async def test_another_fault_has_no_retry_and_keeps_the_long_bench(
    ddgs_only, monkeypatch, kind
) -> None:
    from ddgs.exceptions import TimeoutException

    clock = [1000.0]
    monkeypatch.setattr(wsp, "_now", lambda: clock[0])
    fault = TimeoutException("timed out") if kind == "timeout" else RuntimeError("boom")
    fake = ddgs_only(_FakeDdgs([fault]))
    await wsp.search("q")
    assert len(fake.spans) == 1
    clock[0] += wsp.HEALTH_TTL_S - 1
    assert wsp.is_marked("ddgs")


@pytest.mark.asyncio
async def test_a_queued_call_runs_after_a_bench_that_started_while_it_waited(ddgs_only) -> None:
    ddgs_only(_FakeDdgs([_ratelimit(), _ratelimit()]))
    first, second = await asyncio.gather(wsp.search("a"), wsp.search("b"))
    assert first.startswith("web_search failed:")
    assert "https://d.example/b" in second and not wsp.is_marked("ddgs")


@pytest.mark.asyncio
async def test_a_full_queue_fails_the_call_and_benches_nothing(ddgs_only, monkeypatch) -> None:
    fake = ddgs_only(_FakeDdgs())
    monkeypatch.setattr(wsp, "DDGS_QUEUE_WAIT_S", 0.1)
    assert wsp._DDGS_LOCK.acquire(blocking=False)
    try:
        out = await wsp.search("q")
    finally:
        wsp._DDGS_LOCK.release()
    assert out == "web_search failed: ddgs: DdgsBusy"
    assert not fake.spans and not wsp.is_marked("ddgs")


@pytest.mark.asyncio
async def test_a_waiting_call_can_be_cancelled_and_leaves_the_loop_free(ddgs_only) -> None:
    ddgs_only(_FakeDdgs())
    assert wsp._DDGS_LOCK.acquire(blocking=False)
    try:
        waiter = asyncio.create_task(wsp.search("q"))
        await asyncio.sleep(0.15)  # returns only when the waiter does not block
        assert not waiter.done()
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
    finally:
        wsp._DDGS_LOCK.release()


@pytest.mark.asyncio
async def test_a_hung_call_gives_up_its_turn_at_its_own_timeout(ddgs_only, monkeypatch) -> None:
    ddgs_only(_FakeDdgs(hold=0.4))
    monkeypatch.setattr(wsp, "DDGS_ATTEMPT_S", 0.05)
    assert await wsp.search("q") == "web_search failed: ddgs: TimeoutError"
    assert not wsp._DDGS_LOCK.locked()


@pytest.mark.asyncio
async def test_a_cancelled_holder_gives_up_its_turn(ddgs_only) -> None:
    fake = ddgs_only(_FakeDdgs(hold=0.2))
    holder = asyncio.create_task(wsp.search("a"))

    async def inside_the_call() -> None:
        while not fake.live:
            await asyncio.sleep(0.005)

    await asyncio.wait_for(inside_the_call(), 5)
    assert wsp._DDGS_LOCK.locked()
    holder.cancel()
    with pytest.raises(asyncio.CancelledError):
        await holder
    try:
        out = await asyncio.wait_for(wsp.search("b"), 3)
    finally:
        # A leaked lock must fail this test only, not each later one.
        leaked = wsp._DDGS_LOCK.locked()
        if leaked:
            wsp._DDGS_LOCK.release()
    assert "https://d.example/b" in out and not leaked


def test_the_turn_works_across_event_loops(ddgs_only) -> None:
    fake = ddgs_only(_FakeDdgs(hold=0.05))
    outs: list[str] = []

    def run(q: str) -> None:
        outs.append(asyncio.run(wsp.search(q)))

    threads = [threading.Thread(target=run, args=(f"t{i}",)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert len(outs) == 3 and all("https://d.example/" in o for o in outs), outs
    assert fake.most_live == 1


def test_the_outer_limit_of_ddgs_covers_the_queue_and_both_tries() -> None:
    [p] = [p for p in wsp.providers() if p.name == "ddgs"]
    assert p.timeout > wsp.DDGS_QUEUE_WAIT_S + 2 * wsp.DDGS_ATTEMPT_S + wsp.DDGS_BACKOFF_S


# ── 8. A compressed answer ───────────────────────────────────────────────────


class _Wire(httpx.AsyncByteStream):
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def __aiter__(self):
        yield self.data


@pytest.mark.asyncio
async def test_wikipedia_reads_a_gzip_answer(monkeypatch) -> None:
    wire = gzip.compress(json.dumps({"query": {"search": [
        {"title": "Solar cell", "snippet": "A <b>cell</b>",
         "timestamp": "2026-01-02T00:00:00Z"}]}}).encode())

    def answer(request: httpx.Request) -> httpx.Response:
        assert "gzip" in request.headers["accept-encoding"]
        return httpx.Response(200, stream=_Wire(wire), headers={
            "content-type": "application/json", "content-encoding": "gzip",
            "content-length": str(len(wire))})

    monkeypatch.setattr(wsp, "_client", lambda: httpx.AsyncClient(
        transport=httpx.MockTransport(answer)))
    out = await wsp.search("solar", source="wiki")
    assert "https://en.wikipedia.org/wiki/Solar_cell" in out, out
    assert "Provider: wikipedia" in out


# ── Settings ─────────────────────────────────────────────────────────────────


def test_searxng_url_is_off_by_default_and_owner_only() -> None:
    assert Settings.model_fields["searxng_url"].default == ""
    assert env_guard.is_platform_env("SEARXNG_URL")


@pytest.mark.parametrize(("value", "want"), [
    ("", ""), ("http://127.0.0.1:8888/", "http://127.0.0.1:8888"),
    ("file:///etc/passwd", ""), ("searx", ""),
])
def test_searxng_url_takes_only_http(monkeypatch, value, want) -> None:
    monkeypatch.setattr(get_settings(), "searxng_url", value)
    assert wsp.searxng_url() == want


def test_a_bad_port_never_raises_and_ref_does_not_merge_branches() -> None:
    assert wsp.normal_url("https://a.com:99999/x") == "https://a.com:99999/x"
    assert wsp._hit("ddgs", "t", "https://a.com:99999/x", "s") is None
    one = wsp.normal_url("https://github.com/o/r?ref=main")
    assert one != wsp.normal_url("https://github.com/o/r?ref=dev")


# ── task 6228: the second ddgs pass, the ad filter and the empty log ─────────


class _ScriptDdgs:
    """A fake ``DDGS`` that answers by backend. A value that is an exception is raised."""

    def __init__(self, by_backend: dict) -> None:
        self.by_backend = by_backend
        self.backends: list[str] = []

    def __call__(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a) -> None:
        return None

    def text(self, query, max_results=5, backend="auto", **kw):
        self.backends.append(backend)
        got = self.by_backend[backend]
        if isinstance(got, Exception):
            raise got
        return list(got)


_GOOD = [{"title": "Hotel A", "href": "https://hotel-a.example/x", "body": "b"}]


def test_empty_auto_then_the_second_pass_gives_hits() -> None:
    from ddgs.exceptions import DDGSException

    fake = _ScriptDdgs({"auto": DDGSException("No results found."),
                        wsp.DDGS_SECOND_BACKEND: _GOOD})
    assert wsp.ddgs_text(fake, "q", 5) == _GOOD
    assert fake.backends == ["auto", wsp.DDGS_SECOND_BACKEND]
    assert wsp.DDGS_SECOND_BACKEND == "brave,mojeek,duckduckgo"


def test_an_empty_list_in_pass_one_also_runs_pass_two() -> None:
    fake = _ScriptDdgs({"auto": [], wsp.DDGS_SECOND_BACKEND: _GOOD})
    assert wsp.ddgs_text(fake, "q", 5) == _GOOD


def test_a_real_fault_in_pass_one_skips_pass_two() -> None:
    fake = _ScriptDdgs({"auto": RuntimeError("boom")})
    with pytest.raises(RuntimeError):
        wsp.ddgs_text(fake, "q", 5)
    assert fake.backends == ["auto"]


@pytest.mark.asyncio
async def test_both_passes_empty_give_the_old_no_results_text(ddgs_only) -> None:
    fake = ddgs_only(_FakeDdgs([_refusals()[1]] * 4))
    assert await wsp.search("q") == "No results found for: 'q'"
    assert len(fake.spans) == 4


def test_ad_redirects_leave_the_rows() -> None:
    ads = [
        "https://www.bing.com/aclick?ld=abc",
        "https://www.bing.com/ck/a?!&&p=abc",
        "https://duckduckgo.com/y.js?ad_domain=x",
    ]
    rows = [{"title": "ad", "href": u, "body": "b"} for u in ads] + _GOOD
    fake = _ScriptDdgs({"auto": rows})
    assert wsp.ddgs_text(fake, "q", 10) == _GOOD
    assert wsp.is_ad_redirect("https://www.bing.com/search?q=x") is False
    assert wsp.is_ad_redirect("https://example.com/aclick") is False


def test_the_empty_log_line_names_the_provider_and_the_pass_and_no_query(monkeypatch) -> None:
    from ddgs.exceptions import DDGSException

    seen: list[tuple[str, dict]] = []
    monkeypatch.setattr(wsp._log, "info", lambda event, **kw: seen.append((event, kw)))
    both = _ScriptDdgs({"auto": DDGSException("No results found."),
                        wsp.DDGS_SECOND_BACKEND: []})
    with pytest.raises(DDGSException):
        wsp.ddgs_text(both, "a private query", 5)
    empties = [kw for ev, kw in seen if ev == "web_search.empty"]
    assert empties == [{"provider": "ddgs", "pass": "first"},
                       {"provider": "ddgs", "pass": "second"}]
    assert "private" not in repr(seen)
    seen.clear()
    one = _ScriptDdgs({"auto": [], wsp.DDGS_SECOND_BACKEND: _GOOD})
    wsp.ddgs_text(one, "q", 5)
    assert [kw["pass"] for ev, kw in seen if ev == "web_search.empty"] == ["first"]
