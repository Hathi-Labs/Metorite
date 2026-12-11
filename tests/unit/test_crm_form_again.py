"""CRM-FORMS UX-1b2 — the hermetic half (tasks 5568, 5567 and 6096).

Spec: ``project-docs/specs/crm_conversational.md`` "UX-1b2". The R8 half is
``tests/unit/test_crm_form_again_r8.py``.

It holds the flag, the gates of the route, and the page that sends a post again
after a 503 (run in node).

Mutations, each killed here: drop the flag dependency of the route; read the
admin after the session; let the flag act with no forms flag; give the new
script to every org; send again after a 429 or a network fault; send again with
no key; send three times more; make a new body for the second send; wait 0 s.
"""

from __future__ import annotations

import inspect
import json
import shutil
import subprocess
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from gateway.routes.crm import flags, form_again, form_page, router

PATH = "/crm/forms/{form_id}/submissions/{submission_id}/retry"


def test_the_route_carries_both_flags_and_checks_the_admin_before_a_session() -> None:
    (route,) = [r for r in router.routes if getattr(r, "path", "") == PATH]
    calls = [d.dependency for d in route.dependencies]
    assert calls.index(flags.require_crm_forms) < calls.index(flags.require_form_retry)
    src = inspect.getsource(form_again.retry_submission)
    order = ["_require_admin(user)", "_tenant_session()", "_refuse_mirror(db)", "lock=True",
             "retry_one(", "emit_form_submitted("]
    at = [src.index(part) for part in order]
    assert at == sorted(at)
    # The event goes out after the commit: out of the session block.
    assert "\n    if not tried.day_old:" in src and "\n        await core_events.emit_form_submitted(" in src


def test_the_flag_needs_the_forms_flag_and_the_mode_names_it(monkeypatch) -> None:
    from acb_common import flag_registry, get_settings
    from gateway.routes.crm import settings as crm_settings

    s = get_settings()
    monkeypatch.setattr(s, "crm_enabled", True, raising=False)
    monkeypatch.setattr(s, "crm_orgs", "acme,globex", raising=False)
    monkeypatch.setattr(s, "crm_forms_orgs", "acme", raising=False)
    monkeypatch.setattr(s, "crm_form_retry_orgs", "", raising=False)
    assert not flags.form_retry_allowed("acme"), "empty lets no org in"
    monkeypatch.setattr(s, "crm_form_retry_orgs", "acme,globex", raising=False)
    assert flags.form_retry_allowed("acme")
    assert not flags.form_retry_allowed("globex"), "globex has no forms"
    assert not flags.form_retry_allowed(None)
    assert "crm_form_retry_orgs" in flag_registry.OWNER_ONLY_FLAGS
    assert flag_registry.FlagRegistry.model_fields["crm_form_retry_orgs"].default == ""
    src = inspect.getsource(crm_settings.get_crm_mode)
    assert 'form_retry=True if mode == "native" and form_retry_allowed(org) else None' in src


# ── The page that sends a post again (task 6096, part 1) ────────────────────

#: A browser in node. ``argv[1]`` is the list of answers, one for each post: a
#: status, and the JSON of the body or null for a network fault. It prints each
#: body, each wait, the words of the button at each post, and the last words.
_HARNESS = r"""
const src = require('fs').readFileSync(0, 'utf8');
const answers = JSON.parse(process.argv[1]), noKey = process.argv[2] === 'nokey';
const bodies = [], waits = [], words = [];
let submit = null, n = 0;
const made = {};
const el = (id) => made[id] || (made[id] = { hidden: false, disabled: false, textContent: '', value: '', checked: false,
  setAttribute() {}, removeAttribute() {}, focus() {},
  addEventListener(t, fn) { if (t === 'submit') submit = fn; } });
const document = { getElementById: el, querySelector: () => null };
const window = noKey ? {} : { crypto: require('crypto').webcrypto };
window.parent = window;
const location = { pathname: '/f/TOKEN_A' };
const later = (fn, ms) => { waits.push(ms); setImmediate(fn); };
const fetch = (url, opt) => {
  bodies.push(opt.body); words.push(el('send').textContent);
  const a = answers[n++];
  return a === null ? Promise.reject(new TypeError('network'))
    : Promise.resolve({ status: a[0], json: () => Promise.resolve(a[1]) });
};
new Function('document', 'window', 'location', 'fetch', 'setTimeout', src)(document, window, location, fetch, later);
submit({ preventDefault() {} });
setTimeout(() => process.stdout.write(JSON.stringify({ bodies, waits, words,
  status: el('status').textContent, off: el('send').disabled, hidden: el('form').hidden })), 60);
"""

BUSY = [503, {"error": "unavailable"}]
DONE = [200, {"ok": True, "message": "Thanks"}]


def _run(answers: list[Any], *, again: bool = True, key: bool = True) -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    config: dict[str, Any] = {"fields": [], "ft": "1.x", "tag": None, "context": {}, "pm": None,
                              "t": form_page.TEXTS, "nv": "v1:x",
                              "codes": {"too_many": "Too many posts.", "form_full": "Full today."}}
    if again:
        config["again"] = True
    page = form_page.render_form("Contact", [], "n0nce", config).decode("utf-8")
    script = page.split('<script nonce="n0nce">', 1)[1].rsplit("</script>", 1)[0]
    out = subprocess.run([node, "-e", _HARNESS, json.dumps(answers), "key" if key else "nokey"],
                         input=script, capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_a_503_sends_the_same_body_again_and_shows_sending() -> None:
    out = _run([BUSY, DONE])
    assert len(out["bodies"]) == 2 and len(set(out["bodies"])) == 1, "one body, one key"
    assert json.loads(out["bodies"][0])["idem"]
    assert out["words"] == ["Sending", "Sending"]
    assert (out["status"], out["hidden"]) == ("Thanks", True)
    (wait,) = out["waits"]
    assert 1000 <= wait <= 3000


def test_the_wait_is_random() -> None:
    pairs = [_run([BUSY, BUSY, DONE])["waits"] for _ in range(4)]
    assert len({w for p in pairs for w in p}) > 2
    assert all(1000 <= a <= 3000 <= b <= 8000 for a, b in pairs)


def test_a_429_to_a_second_post_says_try_again_and_a_full_form_says_so() -> None:
    out = _run([BUSY, [429, {"error": "too_many"}]])
    assert (out["status"], len(out["bodies"])) == (form_page.TEXTS["error"], 2)
    assert _run([[429, {"error": "too_many"}]])["status"] == "Too many posts."
    assert _run([BUSY, [429, {"error": "form_full"}]])["status"] == "Full today."


def test_it_stops_after_two_more_posts_and_then_says_so() -> None:
    out = _run([BUSY, BUSY, BUSY, DONE])
    assert len(out["bodies"]) == 3
    assert (out["status"], out["off"]) == (form_page.TEXTS["error"], False)


@pytest.mark.parametrize("answer", [
    None, [429, {"error": "rate_limited"}], [503, {}], [500, {"error": "unavailable"}],
    [400, {"error": "invalid", "fields": {}}],
])
def test_no_other_answer_sends_again(answer: Any) -> None:
    out = _run([answer, DONE])
    assert len(out["bodies"]) == 1 and out["waits"] == []


def test_a_page_with_no_key_never_sends_twice() -> None:
    out = _run([BUSY, DONE], key=False)
    assert len(out["bodies"]) == 1 and "idem" not in json.loads(out["bodies"][0])


def test_the_page_of_each_other_org_keeps_its_script() -> None:
    """``test_crm_form_landing.py`` holds the bytes. Here: the old script sends once."""
    out = _run([BUSY, DONE], again=False)
    assert len(out["bodies"]) == 1 and out["status"] == form_page.TEXTS["error"]
    assert form_page._SCRIPT in form_page.script_tag("n", {"t": {}})
    assert form_page._SCRIPT_AGAIN not in form_page.script_tag("n", {"t": {}})
    assert "Math.random" not in form_page._SCRIPT_AGAIN
    assert form_page._SCRIPT_AGAIN != form_page._SCRIPT
