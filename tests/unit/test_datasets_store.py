"""The dataset store, the hermetic half (WS-DATA DATA-2a, task 5408).

Spec: ``project-docs/specs/datasets.md`` §5 and §11.2. Module:
``gateway/datasets/store.py``. The R8 half is ``test_datasets_r8.py``.

1. Only the store runs SQL on ``data_sets`` and ``data_set_rows``. Mutation:
   name a table in a SQL string of another module, and this test names it.
2. The bounds: one home, the owner's floor of 100,000 rows for a set, and the
   numbers of §11.2. No other module copies a number.
3. The flag: registered and empty. With the org off, each write refuses with
   ``off`` and opens no session, and each read gives None with no session.
4. The fixed texts: one "not found" text, and the mail refusal names email.
5. A handle is ``dset_<32 hex>``, never the ``ds_`` of the data engine.
6. The life of a set reads ``DATASET_TTL_HOURS``, and a value below 1 reads 1.
"""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_STORE = _GATEWAY / "datasets" / "store.py"
_SQL_RE = re.compile(r"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+(?:data_sets|data_set_rows)\b", re.I)


class _Caller:
    def __init__(self, org: str = "00000000-0000-0000-0000-0000000000aa",
                 email: str = "alice@data.test") -> None:
        self.organization_id = org
        self.email = email

    def has_permission(self, _perm: str) -> bool:
        return True


# ── 1. The one module ───────────────────────────────────────────────────────


def test_only_the_store_runs_sql_on_the_two_tables() -> None:
    hits = []
    for base in ("apps", "packages"):
        for path in (_ROOT / base).rglob("*.py"):
            if "__pycache__" in path.parts or path.resolve() == _STORE.resolve():
                continue
            if _SQL_RE.search(path.read_text(encoding="utf-8", errors="ignore")):
                hits.append(path.relative_to(_ROOT).as_posix())
    assert hits == [], f"only gateway/datasets/store.py runs SQL on the dataset tables: {hits}"
    assert _SQL_RE.search(_STORE.read_text(encoding="utf-8"))


# ── 2. The bounds ───────────────────────────────────────────────────────────


def test_the_bounds_hold_the_numbers_of_section_11_2() -> None:
    from gateway.datasets import bounds

    assert bounds.MAX_ROWS_PER_SET == 200_000
    assert bounds.MAX_ROWS_PER_SET >= 100_000, "the owner's floor (2026-12-06)"
    assert bounds.MAX_BYTES_PER_SET == 100_000_000
    assert bounds.MAX_LIVE_SETS_PER_MEMBER == 20
    assert bounds.MAX_BYTES_PER_ORG == 1_000_000_000
    assert bounds.SWEEP_BATCH_ROWS == 50_000
    spec = (_ROOT / "project-docs" / "specs" / "datasets.md").read_text(encoding="utf-8")
    assert "| A fetch | 200,000 rows, 100 MB of row JSON, 120 seconds |" in spec
    assert "| Live sets | 20 for a member, 1 GB of row JSON for an org |" in spec


def test_no_other_module_copies_a_bound() -> None:
    """The store and the sweep read the numbers from ``bounds.py``."""
    for name in ("store.py", "sweep.py"):
        src = (_GATEWAY / "datasets" / name).read_text(encoding="utf-8")
        for number in ("200_000", "200000", "50_000", "100_000_000", "1000 * 1000"):
            assert number not in src, (name, number)


def test_the_life_of_a_set_reads_the_setting(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import bounds

    assert get_settings().dataset_ttl_hours == 24
    assert bounds.set_life() == timedelta(hours=24)
    monkeypatch.setattr(get_settings(), "dataset_ttl_hours", 0, raising=False)
    assert bounds.set_life() == timedelta(hours=1)


# ── 3. The flag ─────────────────────────────────────────────────────────────


def test_the_flag_is_registered_and_empty() -> None:
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["datasets_orgs"].default == ""


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", "org-a", False), ("org-b", "org-a", False), ("ORG-A", "org-a", True),
    ("*", "org-a", True), ("*", "", False), ("org-a, org-b", "org-b", True),
])
def test_the_one_reader_of_the_flag(monkeypatch, raw: str, org: str, on: bool) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    monkeypatch.setattr(get_settings(), "datasets_orgs", raw, raising=False)
    assert store.datasets_allowed(org) is on


@pytest.fixture
def off(monkeypatch):
    """The flag off, and a session that fails the test if any code opens it."""
    from acb_common import get_settings
    from gateway.datasets import store

    monkeypatch.setattr(get_settings(), "datasets_orgs", "", raising=False)

    def _no_session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the store opened a session with the flag off")

    monkeypatch.setattr(store, "tenant_session", _no_session)
    return store


async def test_with_the_flag_off_each_write_refuses_off_with_no_session(off) -> None:
    store = off
    handle = "dset_" + "0" * 32
    calls = (
        store.create_data_set(_Caller(), store.RunRef("orchestrator", "t-1"),
                              source_kind="file", connection_id=None, op=None),
        store.append_rows(_Caller(), handle, [{"a": 1}]),
        store.finish_set(_Caller(), handle, "ready"),
        store.drop_set(_Caller(), handle),
    )
    for call in calls:
        with pytest.raises(store.DataSetRefused) as err:
            await call
        assert (err.value.reason, err.value.text) == ("off", store.OFF_TEXT)


async def test_with_the_flag_off_each_read_gives_none_with_no_session(off) -> None:
    store = off
    handle = "dset_" + "0" * 32
    assert await store.read_set(_Caller(), handle) is None
    assert await store.read_rows(_Caller(), handle) is None


async def test_a_bad_handle_reads_none_with_no_session(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)

    def _no_session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a bad handle opened a session")

    monkeypatch.setattr(store, "tenant_session", _no_session)
    for bad in ("ds_" + "0" * 32, "dset_" + "0" * 31, "dset_" + "G" * 32, "", None):
        assert await store.read_rows(_Caller(), bad) is None  # type: ignore[arg-type]
    with pytest.raises(store.DataSetNotFound) as err:
        await store.append_rows(_Caller(), "dset_x", [{"a": 1}])
    assert err.value.text == store.NOT_FOUND


async def test_a_run_with_no_session_is_refused_before_any_session(monkeypatch) -> None:
    """§4.4: an unknown mark counts as mail. A run with no chat session has
    no mark to read, so it gets the refusal and the store opens nothing."""
    from acb_common import get_settings
    from gateway.datasets import store

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)

    def _no_session(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("a mail refusal opened a session")

    monkeypatch.setattr(store, "tenant_session", _no_session)
    for run in (None, store.RunRef("orchestrator", None), store.RunRef("email-assistant", "t-1")):
        with pytest.raises(store.DataSetRefused) as err:
            await store.create_data_set(_Caller(), run, source_kind="file",
                                        connection_id=None, op=None)
        assert (err.value.reason, err.value.text) == ("mail", store.MAIL_REFUSED)


async def test_bad_input_is_refused(monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.datasets import store

    monkeypatch.setattr(get_settings(), "datasets_orgs", "*", raising=False)
    run = store.RunRef("orchestrator", "t-1")
    for kind, cid in (("sheet", None), ("api", None), ("file", "x")):
        with pytest.raises(store.DataSetRefused) as err:
            await store.create_data_set(_Caller(), run, source_kind=kind,
                                        connection_id=cid, op=None)
        assert err.value.reason == "bad_input"
    with pytest.raises(store.DataSetRefused):
        await store.create_data_set(_Caller(), run, source_kind="file", connection_id=None,
                                    op=None, args={"x": float("nan")})


# ── 4. The texts ────────────────────────────────────────────────────────────


def test_the_fixed_texts() -> None:
    from gateway.datasets import store

    assert store.NOT_FOUND == "Dataset not found."
    assert "email" in store.MAIL_REFUSED and "dataset" in store.MAIL_REFUSED
    assert store.quota_text(20, "dset_" + "a" * 32) == (
        "You have 20 datasets. The oldest is dset_" + "a" * 32
        + ". Drop it, or wait until it expires.")


# ── 5. The handle ───────────────────────────────────────────────────────────


def test_the_handle_differs_from_the_data_engine_ids() -> None:
    from gateway.datasets import store

    assert store.HANDLE_PREFIX == "dset_"
    assert store.is_handle("dset_" + "0123456789abcdef" * 2)
    assert not store.is_handle("ds_" + "0123456789abcdef" * 2)
    engine = (_ROOT / "apps" / "services" / "orchestrator" / "sandbox" / "data_engine.py")
    assert "ds_" in engine.read_text(encoding="utf-8")


def test_the_clean_step_takes_out_nul() -> None:
    from gateway.datasets import store

    assert store._clean({"a\x00": ["b\x00", {"c": "d\x00"}], "n": 1}) == {
        "a": ["b", {"c": "d"}], "n": 1}
