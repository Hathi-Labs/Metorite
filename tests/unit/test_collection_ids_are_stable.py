"""CIV-4e-2 (task 4499): a test id never holds a random value.

pytest-xdist makes each worker collect the tree, and the workers must find the
same ids. PR 3176 stopped four shards with "Different tests were collected
between gw1 and gw0": 19 files made parametrize ids from uuid4() at import.

``tests/conftest.py`` records the values of uuid1, uuid4, token_hex and
token_urlsafe during a collection, and fails the collection when an id holds
one. It runs without
xdist, so a local run and the serial PC lane catch the id too. This file runs
a real pytest, with no xdist, on a small tree that uses those two hooks.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

from tests import conftest as conf

_ROOT = Path(__file__).resolve().parents[2]

_HOOKS = ("from tests.conftest import pytest_collection, pytest_collection_modifyitems, "
          "pytest_runtest_makereport\n")


def _collect(tmp_path: Path, body: str) -> subprocess.CompletedProcess:
    (tmp_path / "conftest.py").write_text(_HOOKS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_ids.py").write_text(textwrap.dedent(body), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(_ROOT), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    env.pop("PYTEST_XDIST_WORKER", None)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=180,
    )


def test_a_uuid4_value_in_an_id_fails_the_collection(tmp_path: Path) -> None:
    out = _collect(tmp_path, """
        import uuid
        import pytest

        ORG = str(uuid.uuid4())

        @pytest.mark.parametrize("org", [ORG, "*"])
        def test_x(org):
            pass
    """)
    assert out.returncode != 0, out.stdout
    text = out.stdout + out.stderr
    assert "hold a random value" in text, text
    assert "test_ids.py::test_x[" in text


def test_a_short_uuid4_hex_in_explicit_ids_fails_too(tmp_path: Path) -> None:
    """`from uuid import uuid4` binds the function at import, and `ids=` skips
    pytest's id hook. Both shapes broke PR 3176."""
    out = _collect(tmp_path, """
        from uuid import uuid4
        import pytest

        TAG = uuid4().hex[:8]
        ROWS = [(f"org-{TAG}", 1), ("plain", 2)]

        @pytest.mark.parametrize(("org", "n"), ROWS, ids=[f"{o} {n}" for o, n in ROWS])
        def test_x(org, n):
            pass
    """)
    assert out.returncode != 0, out.stdout
    assert "hold a random value" in out.stdout + out.stderr


def test_a_token_hex_value_in_an_id_fails_too(tmp_path: Path) -> None:
    out = _collect(tmp_path, """
        import secrets
        import pytest

        @pytest.mark.parametrize("key", [secrets.token_hex(8)])
        def test_x(key):
            pass
    """)
    assert out.returncode != 0, out.stdout
    assert "hold a random value" in out.stdout + out.stderr


def test_a_token_urlsafe_value_in_an_id_fails_too(tmp_path: Path) -> None:
    """The tally bridge tests of PR 3176 made a key with token_urlsafe."""
    out = _collect(tmp_path, """
        import secrets
        import pytest

        KEY = secrets.token_urlsafe(32)

        @pytest.mark.parametrize("key", ["x" + KEY, KEY])
        def test_x(key):
            pass
    """)
    assert out.returncode != 0, out.stdout
    assert "2 test id(s) hold a random value" in out.stdout + out.stderr


def test_a_fixed_uuid_and_a_random_value_outside_the_id_pass(tmp_path: Path) -> None:
    """The check reads ids only. A constant UUID is the same in each worker, and
    a random value in a parameter with a fixed id is fine."""
    out = _collect(tmp_path, """
        import uuid
        import pytest

        FIXED = "6f1c0a52-9b8e-4c1d-a6f2-3e9d8b7c5a41"
        RANDOM = str(uuid.uuid4())

        @pytest.mark.parametrize("org", [FIXED, "*"])
        def test_fixed(org):
            pass

        @pytest.mark.parametrize("org", [RANDOM], ids=["random-org"])
        def test_named(org):
            pass
    """)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "3 tests collected" in out.stdout


def _prefixes(value: uuid.UUID) -> set[str]:
    return {value.hex[:k] for k in range(conf.RANDOM_ID_MIN, 33)}


def test_a_uuid_matches_in_upper_case_with_dashes_and_beside_other_hex() -> None:
    value = uuid.UUID("2de04344-f043-41fa-aecb-aa4b076ae459")
    known = _prefixes(value)
    assert conf.random_text_in_id(f"t.py::x[{str(value).upper()}, *]", known)
    assert conf.random_text_in_id(f"t.py::x[{value}-find-no_org]", known)
    assert conf.random_text_in_id(f"t.py::x[ned.{value.hex[:8]}@b6a.test]", known)
    assert conf.random_text_in_id("t.py::x[*]", known) is None
    assert conf.random_text_in_id("t.py::test_no_params", known) is None


def test_eight_characters_from_the_middle_of_a_value_do_not_match() -> None:
    """Ids hold many fixed hashes. Only a whole value or a prefix matches, so
    a chance match of 8 hex characters cannot fail a good run."""
    value = uuid.UUID("2de04344-f043-41fa-aecb-aa4b076ae459")
    assert conf.random_text_in_id("t.py::x[sha-f04341fa]", _prefixes(value)) is None


def test_a_random_value_written_in_the_source_is_a_fixed_value(tmp_path: Path) -> None:
    source = tmp_path / "test_x.py"
    source.write_text('ORG = "2DE04344-F043-41FA-AECB-AA4B076AE459"\n', encoding="utf-8")
    assert conf._literal_in_source(source, "2de04344f04341faaecbaa4b076ae459", {})
    assert not conf._literal_in_source(source, "5ee8a6de", {})


def test_the_wrappers_return_the_value_and_record_nothing_after_collection() -> None:
    before = set(conf._random_hex)
    got = uuid.uuid4()
    assert isinstance(got, uuid.UUID) and got.version == 4
    assert getattr(uuid.uuid4, "_acb_records_random", False)
    assert conf._random_hex == before


def test_both_lanes_fix_the_hash_seed() -> None:
    """A set of strings must have one order in each xdist worker. pr-check sets
    the seed on the pytest command of the unit step, not in its env (that env
    holds SHARD_ names only, test_ci_unit_guard.py). The PC lane renders the
    same command."""
    import yaml

    sys.path.insert(0, str(_ROOT / "scripts" / "ci_pc"))
    import steps

    wf = yaml.safe_load((_ROOT / ".github/workflows/pr-check.yml").read_text(encoding="utf-8"))
    step = next(s for s in wf["jobs"]["test"]["steps"]
                if s.get("name") == "Run unit tests (this shard)")
    assert "PYTHONHASHSEED=0 uv run python -m pytest " in step["run"]
    ctx = {"matrix.shard": "1", "needs.changes.result": "success",
           "needs.changes.outputs.full": "true", "needs.changes.outputs.files": "",
           "steps.pick.outputs.mode": "full", "steps.pick.outputs.paths": "",
           "steps.pick.outputs.splits": "6", "github.workspace": "/w",
           "github.event_name": "pull_request", "github.token": "",
           "github.event.pull_request.number": "", "runner.os": "Linux"}
    out = steps.render("test", ctx, {}, {"-n 4 --dist loadfile": "-n 0"})
    assert "PYTHONHASHSEED=0 uv run python -m pytest " in out.split("== Run unit tests")[1]


def test_recording_starts_at_the_import_of_the_conftest() -> None:
    src = (_ROOT / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert "\n_recording_random = True\n" in src
    assert src.index("\n_recording_random = True\n") < src.index("uuid.uuid4 = _recorded(")


_WA_SHAPE = r"""
import uuid
import pytest

CHAT = str(uuid.uuid4())

@pytest.mark.parametrize("chat_id", [
    "1; DROP", None,
    f"urn:uuid:{CHAT}", "{" + CHAT + "}", CHAT.replace("-", ""),
    f" {CHAT}", f"{CHAT}\x00", CHAT[:-1] + "\ud800",
])
def test_x(chat_id):
    pass
"""


def test_each_form_of_a_uuid_in_an_id_fails_a_serial_run(tmp_path: Path) -> None:
    """test_wa_send_function.py (pr-check run 46686432616): a urn, braces, no
    dashes, a leading space, a trailing NUL, and a lone surrogate in place of
    the last character. Each of the six forms must count."""
    out = _collect(tmp_path, _WA_SHAPE)
    assert out.returncode != 0, out.stdout
    assert "6 test id(s) hold a random value" in out.stdout + out.stderr


def test_under_xdist_a_random_id_fails_by_name_and_not_as_a_mismatch(tmp_path: Path) -> None:
    """A raise in a worker never reached the log: pytest still sent each
    worker's ids, and xdist reported "Different tests were collected". Now
    each worker names the random ids ``[random-id-n]`` and fails them."""
    (tmp_path / "conftest.py").write_text(_HOOKS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_ids.py").write_text(textwrap.dedent(_WA_SHAPE), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(_ROOT), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    env.pop("PYTEST_XDIST_WORKER", None)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rf", "-p", "xdist.plugin", "-n", "2",
         "--dist", "loadfile", "-p", "no:cacheprovider"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=900,
    )
    text = out.stdout + out.stderr
    assert out.returncode != 0, text
    assert "Different tests were collected" not in text, text[-3000:]
    assert "test_x[random-id-5]" in text, text[-3000:]
    assert "6 failed, 2 passed" in text, text[-3000:]
    assert "hold a random value" in text


_MARKED_SHAPE = r"""
import uuid
import pytest

KEY = str(uuid.uuid4())

@pytest.fixture
def skips_in_setup():
    pytest.skip("a fixture skips")

@pytest.mark.skip(reason="skip")
@pytest.mark.parametrize("v", [KEY])
def test_skip(v):
    pass

@pytest.mark.skipif(True, reason="skipif")
@pytest.mark.parametrize("v", [KEY])
def test_skipif(v):
    pass

@pytest.mark.xfail(reason="xfail")
@pytest.mark.parametrize("v", [KEY])
def test_xfail(v):
    pass

@pytest.mark.xfail(strict=True, reason="strict")
@pytest.mark.parametrize("v", [KEY])
def test_xfail_strict(v):
    pass

@pytest.mark.xfail(run=False, reason="not run")
@pytest.mark.parametrize("v", [KEY])
def test_xfail_not_run(v):
    pass

@pytest.mark.parametrize("v", [KEY])
def test_fixture_skips(v, skips_in_setup):
    pass

def test_plain():
    pass
"""


def test_under_xdist_a_marker_cannot_turn_a_random_id_into_a_pass(tmp_path: Path) -> None:
    """The verifier of PR 3176: a swap of ``runtest`` alone left a skip, an
    xfail or a skip in a fixture in charge, and the shard exited 0. Each of
    the six marked tests with a random id must fail."""
    (tmp_path / "conftest.py").write_text(_HOOKS, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (tmp_path / "test_ids.py").write_text(textwrap.dedent(_MARKED_SHAPE), encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(_ROOT), "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1"}
    env.pop("PYTEST_XDIST_WORKER", None)
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-rfsx", "-p", "xdist.plugin", "-n", "2",
         "--dist", "loadfile", "-p", "no:cacheprovider"],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8", timeout=900,
    )
    text = out.stdout + out.stderr
    assert out.returncode != 0, text[-3000:]
    summary = text.strip().splitlines()[-1]
    # A skip in setup fails in setup, which pytest counts as an error.
    counts = {word: int(n) for n, word in re.findall(r"(\d+) (failed|errors?|passed)", summary)}
    assert counts.get("failed", 0) + counts.get("errors", 0) + counts.get("error", 0) == 6, summary
    assert counts.get("passed") == 1, summary
    assert "skipped" not in summary and "xfailed" not in summary and "xpassed" not in summary, summary
