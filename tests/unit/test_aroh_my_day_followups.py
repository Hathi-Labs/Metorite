"""Task 6420: the follow-up cards of My Day are on for Aroh.

Ishaan decided it on 2026-12-21. The Aroh gateway env lists the gated source
``email_followups`` in ``MY_DAY_PROVIDERS`` (``deploy/gcp/env/app.env.template``).
The source shows the cards ``no_answer``, ``promise_due`` and
``followup_offer`` (``my_day_feed.md`` §5.9 item 12). The run line of each
provider (``needs._log_run``) leaves the VM through the ops log filter
(``deploy/gcp/ops_logs.py``), so the p95 rule of §5.9 item 7 can read it.

The fences:

1. The template holds the line, with ``email_followups``.
2. Each listed id is a registered gated source.
3. No parity overlay takes ``email_followups`` out. The real merge of
   ``render_env.sh`` keeps it.
4. Metorite does not change: the default of the settings field stays empty.
5. A real run line of ``_log_run`` passes the ops filter, and the filter
   keeps only the fixed words and the numbers.
6. The wait default that the template names is the one of the code.
"""
from __future__ import annotations

import importlib.util
import logging
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
TEMPLATE = GCP / "env" / "app.env.template"
OVERLAYS = (GCP / "parity" / "metorite_flags.env", GCP / "parity" / "decide.env")
NAME = "MY_DAY_PROVIDERS"
SOURCE = "email_followups"

LINE = re.compile(r"^([A-Z][A-Z0-9_]*)=(.*)$")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _values(text: str, name: str) -> list[str]:
    """Each value of NAME in an env text, in file order."""
    out: list[str] = []
    for line in text.splitlines():
        m = LINE.match(line)
        if m and m.group(1) == name:
            out.append(m.group(2))
    return out


def _ids(value: str) -> set[str]:
    """The ids of a list, as ``needs.listed_sources`` reads them."""
    return {p.strip().lower() for p in value.split(",") if p.strip()}


@pytest.fixture(scope="module")
def ops_logs():
    old = sys.dont_write_bytecode
    # Write no deploy/gcp/__pycache__ (see test_aroh_release_agent.py).
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location("ops_logs_6420", GCP / "ops_logs.py")
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        sys.dont_write_bytecode = old
    return mod


@pytest.fixture(scope="module")
def registry():
    # The feed module registers the feed-only providers in needs.REGISTRY.
    from gateway.routes.shell import (
        feed,  # noqa: F401
        needs,
    )

    return needs.REGISTRY


# ── 1. The template holds the line ───────────────────────────────────────────

def test_the_template_lists_email_followups():
    values = _values(_read(TEMPLATE), NAME)
    assert len(values) == 1, f"app.env.template must hold one {NAME} line, not {values}"
    assert SOURCE in _ids(values[0])


# ── 2. Each listed id is a registered gated source ──────────────────────────

def test_each_listed_id_is_a_registered_gated_source(registry):
    (value,) = _values(_read(TEMPLATE), NAME)
    for source in _ids(value):
        provider = registry.get(source)
        assert provider is not None, f"{source} is no registered source"
        assert provider.gated, f"{source} is not gated, so the list does not turn it on"
        assert not provider.needs, f"{source} is a needs provider"


def test_email_followups_shows_the_three_cards(registry):
    assert set(registry[SOURCE].kinds) == {"no_answer", "promise_due", "followup_offer"}


# ── 3. No parity overlay takes the source out ───────────────────────────────

@pytest.mark.parametrize("overlay", OVERLAYS, ids=lambda p: p.name)
def test_no_overlay_drops_email_followups(overlay: Path):
    for value in _values(_read(overlay), NAME):
        assert SOURCE in _ids(value), f"{overlay.name} sets {NAME}={value}"


def test_the_rendered_gateway_env_keeps_email_followups(tmp_path: Path):
    """The real ``overlay`` of render_env.sh merges each overlay after the
    template, so an overlay line wins. The merged env must keep the id."""
    text = _read(GCP / "render_env.sh")
    m = re.search(r"^overlay\(\) \{\n.*?^\}\n", text, re.M | re.S)
    assert m, "render_env.sh has no overlay function"
    out = tmp_path / "out"
    out.write_text(_read(TEMPLATE), encoding="utf-8")
    calls = "".join(f"overlay {out.as_posix()} {p.as_posix()}\n" for p in OVERLAYS)
    script = tmp_path / "merge.sh"
    script.write_text(
        "set -euo pipefail\n"
        f"AROH_RUN={tmp_path.as_posix()}\n"
        'fail() { echo "FAIL: $*" >&2; exit 1; }\n'
        + m.group(0) + calls + f"cat {out.as_posix()}\n",
        encoding="utf-8",
    )
    r = subprocess.run(["bash", script.as_posix()], capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    assert r.returncode == 0, r.stderr
    values = _values(r.stdout, NAME)
    assert len(values) == 1 and SOURCE in _ids(values[0]), values


# ── 4. Metorite does not change ──────────────────────────────────────────────

def test_the_metorite_default_stays_empty():
    from acb_common import get_settings

    assert type(get_settings()).model_fields["my_day_providers"].default == ""


# ── 5. The run line leaves through the ops log filter ───────────────────────

RUNS = (
    ((logging.INFO, "shell.feed", "answered", SOURCE, 812), {"outcome": "ok"},
     "- shell.feed run=answered provider=email_followups outcome=ok elapsed_ms=812"),
    ((logging.INFO, "shell.feed", "answered", SOURCE, 4), {"outcome": "absent"},
     "- shell.feed run=answered provider=email_followups outcome=absent elapsed_ms=4"),
    ((logging.INFO, "shell.feed", "timed out", SOURCE, 760), {},
     "- shell.feed run=timed_out provider=email_followups elapsed_ms=760"),
    ((logging.WARNING, "shell.feed", "failed", SOURCE, 40), {"error": "OperationalError"},
     "- shell.feed run=failed provider=email_followups error_type=OperationalError elapsed_ms=40"),
    ((logging.INFO, "shell.feed", "passed the ceiling", SOURCE, 2300), {"started": "yes"},
     "- shell.feed run=passed_ceiling provider=email_followups started=yes elapsed_ms=2300"),
)


@pytest.mark.parametrize(("args", "fields", "kept"), RUNS, ids=lambda v: str(v)[:24])
def test_a_real_run_line_passes_the_filter(args, fields, kept, ops_logs, caplog):
    from gateway.routes.shell import needs

    with caplog.at_level(logging.DEBUG, logger=needs.logger.name):
        needs._log_run(*args, **fields)
    # The gateway's stdlib handler prints %(message)s alone
    # (acb_common._log.configure_logging), so getMessage() is the journal line.
    (record,) = [r for r in caplog.records if r.name == needs.logger.name]
    assert ops_logs.parse(record.getMessage()) == kept


def test_a_real_error_class_name_leaves(ops_logs, caplog):
    from gateway.routes.shell import needs

    with caplog.at_level(logging.DEBUG, logger=needs.logger.name):
        needs._log_run(logging.WARNING, needs.FEED_EVENT, "failed", SOURCE, 40,
                       error=TimeoutError.__name__)
    (record,) = [r for r in caplog.records if r.name == needs.logger.name]
    assert ops_logs.parse(record.getMessage()) == (
        "- shell.feed run=failed provider=email_followups error_type=TimeoutError elapsed_ms=40")


def test_the_event_word_opens_no_structlog_path(ops_logs):
    """FEED_RUN alone reads the run line. The event word on EVENTS would also
    let a structlog `shell.feed` event send its text fields off the VM."""
    from gateway.routes.shell import needs

    assert needs.FEED_EVENT not in ops_logs.EVENTS


def test_the_filter_lists_each_gated_source(registry, ops_logs):
    """A gated source missing from FEED_SOURCES would lose its run lines. An
    ungated one there would fill the line cap on each poll."""
    gated = {p.source for p in registry.values() if p.gated}
    assert gated == ops_logs.FEED_SOURCES


@pytest.mark.parametrize("error", (
    "jo@x.com",
    "6f1c2b9e-4d1a-4c55-9f0e-1a2b3c4d5e6f",
    "org_7f3a",
    "connection refused for jo",
))
def test_no_error_text_but_a_class_name_leaves(error: str, ops_logs):
    line = f"shell.feed provider failed provider={SOURCE} error={error} elapsed_ms=40"
    out = ops_logs.parse(line)
    assert out is None or ("error" not in out and "jo" not in out and "7f3a" not in out), out


# ── 6. The wait default of the template comment ─────────────────────────────

def test_the_template_names_the_wait_default_of_the_code():
    from gateway.routes.email import digest

    text = re.sub(r"\n# ", " ", _read(TEMPLATE))
    assert f"the wait is {digest.NO_ANSWER_DEFAULT_DAYS} business days" in text
