"""Shared fixtures for the tests/ tree (CI runs `pytest tests/unit/`)."""
from __future__ import annotations

import functools
import os
import re
import secrets
import signal
import time
import uuid

import pytest

from tests import _route_cache
from tests._kept_fakes import KeptFakes

# Task 6763: a full memory limit must kill a test run first, and not the systemd manager of
# the user or a lane. The workers of xdist inherit it. A job of heavy.sh (HEAVY_JOB) has
# 300 and keeps it. A service of the user manager starts at 200, so 0 is not the only start.
OOM_SCORE_ADJ = 500


def die_first_when_memory_is_full(path: str = "/proc/self/oom_score_adj") -> None:
    if os.environ.get("HEAVY_JOB"):
        return
    try:
        with open(path, "r+", encoding="ascii") as f:
            if int(f.read()) < OOM_SCORE_ADJ:
                f.seek(0)
                f.write(str(OOM_SCORE_ADJ))
    except (OSError, ValueError):
        pass  # not Linux, or a sandbox that refuses it


die_first_when_memory_is_full()

# Task 5747: a second test app reuses the routes that the first one built.
_route_cache.install()

# ── CIV-4e-2 (task 4499): a test id never holds a random value ──────────────
#
# Under pytest-xdist each worker collects the tree, and every worker must find
# the same test ids. An id made from a uuid4() at import differs in each
# worker, and the shard stops with "Different tests were collected between
# gw1 and gw0" (PR 3176, 2026-11-30). A serial run cannot see that.
#
# So the run records the values that uuid.uuid1, uuid.uuid4,
# secrets.token_hex and secrets.token_urlsafe return from the import of this
# file to the end of the collection. After the collection, it fails when a
# test id holds such a value.
#
# * A hex value matches as a whole or as a prefix of 8 or more characters
#   (`uuid4().hex[:8]`), without case and without dashes. The match is exact
#   on a run of hex text in the id, never on any 8 characters. Ids hold many
#   fixed hashes, and a loose match would fail a good run by chance.
# * A token_urlsafe value matches on any 8 characters of it, with case.
# * A match that is literal text in the test file is a fixed value, not a
#   random one, and passes.
#
# The check runs in a serial run too, so a local run and the PC lane (`-n 0`)
# catch the id before pr-check does. Repair: give the parameter fixed values,
# or an `ids=` list that holds no random text. The wrappers stay for the whole
# process, because `from uuid import uuid4` keeps the function it found.
# After the collection they only pass the value on.
#
# ADVISORY (R7), not fenced: an id made from `random`, `os.urandom`, the
# clock or a set order. The workers see a different value, and this check
# does not. pr-check puts PYTHONHASHSEED=0 on its pytest command, so a set
# or dict of strings has the same order in each worker. A value from `random` or the
# clock still fails the run with "Different tests were collected".
# Fence: tests/unit/test_collection_ids_are_stable.py.

#: The shortest prefix of a hex value that counts as a match.
RANDOM_ID_MIN = 8
#: Each recorded hex value and each prefix of it, lower case, with no dashes.
_random_hex: set[str] = set()
#: Each 8-character window of each token_urlsafe value, as made.
_random_text_windows: set[str] = set()
#: On from the import of this file. pytest_collection turns it off at its end.
_recording_random = True
_HEX_RUN = re.compile(r"[0-9a-f]+(?:-[0-9a-f]+)*")


def _record_hex(text: str) -> None:
    if _recording_random:
        value = text.lower().replace("-", "")
        _random_hex.update(value[:k] for k in range(RANDOM_ID_MIN, len(value) + 1))


def _record_text(text: str) -> None:
    if _recording_random:
        _random_text_windows.update(
            text[i:i + RANDOM_ID_MIN] for i in range(len(text) - RANDOM_ID_MIN + 1))


def _recorded(fn, record, as_text):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        value = fn(*args, **kwargs)
        record(as_text(value))
        return value

    wrapper._acb_records_random = True  # type: ignore[attr-defined]
    return wrapper


if not getattr(uuid.uuid4, "_acb_records_random", False):
    uuid.uuid4 = _recorded(uuid.uuid4, _record_hex, lambda u: u.hex)
    uuid.uuid1 = _recorded(uuid.uuid1, _record_hex, lambda u: u.hex)
    secrets.token_hex = _recorded(secrets.token_hex, _record_hex, str)
    secrets.token_urlsafe = _recorded(secrets.token_urlsafe, _record_text, str)


def random_text_in_id(nodeid: str, hex_values=None, text_windows=None) -> str | None:
    """The recorded random text that the parameters of *nodeid* hold, or None.

    A hex match is a span of whole dash-separated parts of a hex run, so the
    five parts of a uuid match after "-find" joins the run.
    """
    hex_values = _random_hex if hex_values is None else hex_values
    text_windows = _random_text_windows if text_windows is None else text_windows
    at = nodeid.find("[")
    if at < 0:
        return None
    params = nodeid[at:]
    for run in _HEX_RUN.findall(params.lower()):
        parts = run.split("-")
        for i in range(len(parts)):
            span = ""
            for part in parts[i:]:
                span += part
                if len(span) > 64:
                    break
                if len(span) >= RANDOM_ID_MIN and span in hex_values:
                    return span
    if text_windows:
        for i in range(len(params) - RANDOM_ID_MIN + 1):
            if params[i:i + RANDOM_ID_MIN] in text_windows:
                return params[i:i + RANDOM_ID_MIN]
    return None


def _literal_in_source(path, text: str, cache: dict) -> bool:
    """True when *text* is written in the file at *path*: a fixed value."""
    if path not in cache:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                source = fh.read()
        except OSError:
            source = ""
        cache[path] = (source, source.lower().replace("-", ""))
    raw, flat = cache[path]
    return text in raw or text in flat


@pytest.hookimpl(wrapper=True)
def pytest_collection(session):
    """Record the random values that the collection makes."""
    global _recording_random
    _recording_random = True
    try:
        return (yield)
    finally:
        _recording_random = False


@pytest.hookimpl(wrapper=True)
def pytest_collection_modifyitems(session, config, items):
    """Fail the collection on a test id that holds a random value.

    A wrapper, so it sees every item before pytest-split deselects any.
    """
    cache: dict = {}
    random_ids = []
    for item in items:
        text = random_text_in_id(item.nodeid)
        if text and not _literal_in_source(item.path, text, cache):
            random_ids.append(item.nodeid)
    if random_ids:
        shown = "\n  ".join(random_ids)
        message = (
            f"{len(random_ids)} test id(s) hold a random value (uuid1, uuid4, "
            "token_hex or token_urlsafe, made at collection). pytest-xdist "
            "workers would collect different ids. Give each parameter fixed "
            f"values or a fixed `ids=` (CIV-4e-2):\n  {shown}"
        )
        if not os.environ.get("PYTEST_XDIST_WORKER"):
            raise pytest.UsageError(message)
        _fail_random_ids_in_a_worker(items, set(random_ids), message)
    return (yield)


def _fail_random_ids_in_a_worker(items, random_ids: set[str], message: str) -> None:
    """Under pytest-xdist, give each random id a fixed name and make it fail.

    A raise here does not reach the log in a worker. pytest still sends the
    worker's ids to the controller (collection_finish runs in a finally), the
    random ids differ, and "Different tests were collected" hid this message
    (pr-check run 46686432616). So the worker names the n-th random id
    ``[random-id-n]``, which is the same in each worker, and the test fails with
    the message when it runs. ``pytest_runtest_makereport`` below makes the
    failure win over a skip, a skipif, an xfail and a skip in a fixture.
    """
    n = 0
    for item in items:
        if item.nodeid not in random_ids:
            continue
        base = item.nodeid[:item.nodeid.index("[")]
        item._nodeid = f"{base}[random-id-{n}]"
        item._acb_random_id_message = message
        n += 1

        def _refuse(*_args, **_kwargs) -> None:
            pytest.fail(message, pytrace=False)

        item.runtest = _refuse


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    """A renamed random id fails in setup or call, whatever its markers say.

    The skipping plugin turns a skip, a skipif, an xfail (strict or not, or
    run=False) and a ``pytest.skip()`` in a fixture into "skipped" around the
    call, so a swap of ``runtest`` alone let such a test pass the shard. This
    wrapper runs outside that plugin and turns each skipped outcome into a
    failure. A setup that passed stays passed, so the call runs and fails.
    """
    report = yield
    message = getattr(item, "_acb_random_id_message", None)
    if message and report.when in ("setup", "call") and report.outcome == "skipped":
        report.outcome = "failed"
        report.longrepr = message
        if hasattr(report, "wasxfail"):
            del report.wasxfail
    return report


# ── CIV-4e-2 (task 4499): one database pair for each pytest-xdist worker ────
#
# pr-check runs each unit shard under pytest-xdist (`-n 4 --dist loadfile`).
# The R8 suites build their schema in the databases of
# TENANT_LADDER_DATABASE_URL and CUSTOMER_CONSOLE_DATABASE_URL, and the files
# share those two databases one after the other. Four workers on ONE pair
# would run four files at once on the same rows, and a session sweep of one
# worker would delete the organizations of another.
#
# So each worker gets its own pair on the same server: the database name plus
# `_<worker id>`, for example `acb_tenant_gw0`. `loadfile` keeps each file on
# one worker, so a worker sees what a serial run of its own files sees. A
# dedicated database of a suite takes its name from the worker database, so it
# is private to the worker too.
#
# The rewrite runs at import, before the launch snapshots below and before any
# test module reads a DSN. A run with no worker, or with no DSN, changes
# nothing. A failed CREATE stops the worker: a worker that quietly kept the
# shared pair would race the other workers.
# Fence: tests/unit/test_xdist_worker_databases.py.

#: The ids that pytest-xdist gives its workers. Anything else is refused,
#: because the id becomes part of a database name.
_XDIST_WORKER_ID = re.compile(r"^gw\d{1,3}$")
#: The R8 variables that get a database for each worker.
XDIST_DATABASE_VARS = ("TENANT_LADDER_DATABASE_URL", "CUSTOMER_CONSOLE_DATABASE_URL")
#: Set to the worker id after the rewrite. A second import of this file, or a
#: pytest that a test starts in a subprocess, then keeps the worker's pair and
#: does not add a second suffix.
XDIST_DONE = "_ACB_XDIST_WORKER_DATABASES"
#: SQLSTATE 42P04 and 55006.
_DUPLICATE_DATABASE = "42P04"
_OBJECT_IN_USE = "55006"


def worker_database_urls(environ) -> dict[str, str]:
    """The DSN of each R8 variable for this pytest-xdist worker.

    Empty outside a worker, after the rewrite, and for each variable that is
    unset. The server, the user and the driver stay. Only the name changes.
    """
    worker = environ.get("PYTEST_XDIST_WORKER", "").strip()
    if not worker or environ.get(XDIST_DONE, "") == worker:
        return {}
    if not _XDIST_WORKER_ID.match(worker):
        raise RuntimeError(
            f"PYTEST_XDIST_WORKER is {worker!r}, not a pytest-xdist id like 'gw0'. "
            "The id names a database, so the R8 setup refuses it (CIV-4e-2)."
        )
    from sqlalchemy.engine import make_url

    urls: dict[str, str] = {}
    for var in XDIST_DATABASE_VARS:
        dsn = environ.get(var, "").strip()
        if not dsn:
            continue
        url = make_url(dsn)
        if not url.database or '"' in url.database:
            raise RuntimeError(f"{var} names no usable database (CIV-4e-2)")
        urls[var] = url.set(database=f"{url.database}_{worker}").render_as_string(
            hide_password=False
        )
    return urls


def create_worker_database(base_dsn: str, dsn: str, *, tries: int = 5) -> None:
    """CREATE the database of *dsn* on the server of *base_dsn*, if it is missing.

    It connects to the base database, which exists. A database that is already
    there stays, as the base database stays between two local runs. Another
    run that creates the same name first is not an error. "template1 is in
    use" (55006) gets another try after one second.
    """
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import DBAPIError
    from sqlalchemy.pool import NullPool

    base = make_url(base_dsn)
    if base.drivername == "postgresql+asyncpg":
        base = base.set(drivername="postgresql+psycopg")
    name = make_url(dsn).database
    eng = create_engine(base, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with eng.connect() as c:
            for attempt in range(tries):
                if c.execute(
                    text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": name}
                ).first():
                    return
                try:
                    c.execute(text(f'CREATE DATABASE "{name}"'))
                    return
                except DBAPIError as exc:
                    # psycopg 3 names it sqlstate, and psycopg2 pgcode.
                    state = (getattr(exc.orig, "sqlstate", None)
                             or getattr(exc.orig, "pgcode", None))
                    if state == _DUPLICATE_DATABASE:
                        return
                    if state != _OBJECT_IN_USE or attempt == tries - 1:
                        raise
                time.sleep(1)
    finally:
        eng.dispose()


def point_the_worker_at_its_own_databases(environ=os.environ, create=create_worker_database):
    """Give this pytest-xdist worker its own R8 databases. Return the new DSNs.

    Every CREATE runs before the first variable changes, so a failure leaves
    the environment as it was.
    """
    urls = worker_database_urls(environ)
    for var, dsn in urls.items():
        create(environ[var], dsn)
    for var, dsn in urls.items():
        environ[var] = dsn
    if "TENANT_LADDER_DATABASE_URL" in urls:
        # The controller took this snapshot of the SHARED database before it
        # started the worker, and the worker inherits it. The setdefault below
        # would keep it, so the worker sets its own.
        environ["_ACB_TENANT_LADDER_URL_AT_LAUNCH"] = urls["TENANT_LADDER_DATABASE_URL"]
    worker = environ.get("PYTEST_XDIST_WORKER", "").strip()
    if worker:
        environ[XDIST_DONE] = worker
    return urls


point_the_worker_at_its_own_databases()

# ── Task 1856: one Redis store for each pytest-xdist worker ─────────────────
#
# CI starts one Redis 7 and sets R8_REDIS_URL. The suites below read their own
# variable and run FLUSHDB, so two workers on one store would delete each
# other's keys. A Redis server has 16 numbered stores. A serial run takes the
# store of R8_REDIS_URL, and worker gwN takes the store N + 1 places after it.
# LINK_R8_REDIS_URL is not here: its suites run on store 0 and never clear it.
#
# R8_REDIS_URL wins over a value that is already set, because a worker inherits
# the environment of its controller. With no R8_REDIS_URL nothing changes, so a
# builder can still export one variable by hand.
# Fence: tests/unit/test_xdist_worker_redis.py.
R8_REDIS_VARS = (
    "AGENT_WRITES_REDIS_URL",
    "DOOR_R8_REDIS_URL",
    "GITHUB_R8_REDIS_URL",
    "HELD_R8_REDIS_URL",
    "SEND_ONCE_REDIS_URL",
    "TENANT_KEYS_REDIS_URL",
)
#: The last store of a Redis server with the default settings.
_LAST_REDIS_STORE = 15


def point_the_redis_suites_at_their_own_store(environ=os.environ) -> str:
    """Set each variable of R8_REDIS_VARS from R8_REDIS_URL. Return the URL.

    Store 0 is refused, because the link suites use it. A worker past the last
    store is refused too: it would share a store that another worker clears.
    """
    base = environ.get("R8_REDIS_URL", "").strip()
    if not base:
        return ""
    server, _, store = base.rpartition("/")
    if not re.fullmatch(r"rediss?://[^/]+", server) or not re.fullmatch(r"[1-9]\d?", store):
        raise RuntimeError("R8_REDIS_URL must end with a store number from 1, like redis://host:6379/1")
    worker = environ.get("PYTEST_XDIST_WORKER", "").strip()
    number = int(store)
    if worker:
        if not _XDIST_WORKER_ID.match(worker):
            raise RuntimeError(f"PYTEST_XDIST_WORKER is {worker!r}, not a pytest-xdist id like 'gw0'")
        number += int(worker[2:]) + 1
    if number > _LAST_REDIS_STORE:
        raise RuntimeError(
            f"{worker or 'this run'} needs Redis store {number}, and the last one is "
            f"{_LAST_REDIS_STORE}. Use fewer pytest-xdist workers."
        )
    url = f"{server}/{number}"
    for var in R8_REDIS_VARS:
        environ[var] = url
    return url


point_the_redis_suites_at_their_own_store()

# Snapshot DATABASE_URL before any test module imports. `import litellm`
# (reached through acb_llm by several test modules) calls load_dotenv() at
# import time, which copies a dev machine's .env DATABASE_URL into os.environ
# mid-collection — and the DB-gated tests in test_tenant_coverage.py would then
# run against whatever that value names instead of skipping. Those gates must
# answer to the environment pytest was LAUNCHED with, not to whichever module
# happened to import first. conftest.py imports before every test module, so
# this line runs ahead of any litellm import.
os.environ.setdefault("_ACB_DATABASE_URL_AT_LAUNCH", os.environ.get("DATABASE_URL", ""))

# The same idiom, one variable along (WS-31 CP-2b, customer_console.md §6(i)).
# `tests/unit/test_deployment_resolve_cache.py` is R8-gated on the TENANT
# database, which answers to TENANT_LADDER_DATABASE_URL and deliberately NEVER
# to DATABASE_URL: setting the latter for a `tests/unit/` run would arm
# test_tenant_coverage.py's two DB-gated tests, which fail by construction on a
# freshly-replayed ladder (one wants FORCE-RLS policies that live only in
# infra/postgres/generated/04_policies.sql, never replayed; the other wants a
# non-superuser app role). Both are WS-29 MT-1b/MT-1c's gates, not CP-2b's.
#
# One idiom, two variables; never a raw os.environ read at module scope. The
# snapshot exists for the identical reason the first one does — litellm's
# import-time load_dotenv() must not be able to point an R8 gate at whatever a
# dev machine's .env happens to name.
os.environ.setdefault(
    "_ACB_TENANT_LADDER_URL_AT_LAUNCH",
    os.environ.get("TENANT_LADDER_DATABASE_URL", ""),
)

# Starter credits OFF by default under test (owner decision 2026-09-29 grants
# 500 to every new organization in production). Hundreds of Console tests
# provision an organization and assert on its balance, and they were written
# against a start of zero. The starter-credit tests in
# `test_customer_console_end_to_end.py` delete or set this themselves.
os.environ.setdefault("CUSTOMER_CONSOLE_STARTER_CREDITS", "0")
# No daily cap under test either: suites provision many orgs in a run, and a
# cap would make grant assertions depend on test order. The cap test sets it.
os.environ.setdefault("CUSTOMER_CONSOLE_STARTER_DAILY_CAP", "0")
# The email model budget is OFF under test (WS-17 EM-T4b). The shipped
# default is `log`, which counts each model call of a mailbox job in tenant
# Redis. Under test that wrote real keys into whatever Redis a dev machine
# runs, and each count then carried over to the next run. The budget suite
# (`tests/unit/test_email_llm_cap.py`) sets each mode it tests, over a fake
# Redis client.
os.environ.setdefault("EMAIL_LLM_BUDGET_MODE", "off")


@pytest.fixture(autouse=True)
def _isolate_write_artifact_context():
    """Start every test with NO run artifact context, and restore it after.

    The run's artifact context (``acb_skills.write_artifact.artifact_context``)
    is a ContextVar since H-201 (§21.16). A synchronous test that binds it
    binds it on the main thread's context, which every later test shares. A
    test that bound a session and left it would leak that session into every
    test after it, and the next test on that path would block on a gateway
    call that never returns. The failure is order-dependent, so it would stay
    invisible. The token below gives each test a clean start and removes
    whatever it bound.
    """
    try:
        from acb_skills.write_artifact import (
            _RUN_ARTIFACT_CONTEXT,
            reset_artifact_context,
        )
    except ImportError:  # acb_skills unavailable — nothing to isolate
        yield
        return
    token = _RUN_ARTIFACT_CONTEXT.set(None)
    try:
        yield
    finally:
        reset_artifact_context(token)


@pytest.fixture(autouse=True)
def _isolate_the_run_binding():
    """Start every test with NO run binding, and restore it after.

    The run binding (``acb_common.bind_run_context``: the member, its
    ``member_verified`` flag, the run and the agent) lives in structlog's
    ContextVars. A synchronous test that binds it binds it on the main
    thread's context, which every later test shares. Since MCP-C3 the
    integration filter of a run that names nobody reads that binding
    (``executor._bound_run_member``). So a member that one test left bound
    would filter the credentials of a later test that expects none, and the
    failure would depend on the order of the tests.
    """
    try:
        from acb_common import clear_run_context, run_context_scope
    except ImportError:  # acb_common unavailable — nothing to isolate
        yield
        return
    with run_context_scope():
        clear_run_context()
        yield


@pytest.fixture(autouse=True)
def _isolate_the_egress_mark(monkeypatch):
    """Keep the upward-egress mark (WS-17 EM-G11d) in memory under test.

    The mark lives in tenant Redis, and its read FAILS CLOSED. The shared
    pool of ``acb_common.tenant_redis`` belongs to the event loop of the first
    test that used it. The read in a later test then failed, and the gate
    asked a card for an MCP call of a session that read nothing. So each test
    starts with an empty process set and its own in-memory client. A test
    that inspects the store, or makes it fail, patches over this one. The
    store is the one helper ``tests/unit/_egress_mark_store.py``, which the
    routing eval of skill-eval calls too.
    """
    from tests.unit._egress_mark_store import clear_marks, install_memory_mark_store

    install_memory_mark_store(monkeypatch)
    yield
    clear_marks()


@pytest.fixture(autouse=True)
def _no_docker_daemon_outside_the_sandbox_docker_marker(request, monkeypatch):
    """A unit test never reaches the Docker daemon through the sandbox broker.

    WS-43c, PR #591 review round 3. Every test that runs the real gateway
    lifespan (``TestClient(app)`` in ``test_smoke.py`` and others) starts the
    broker's startup sweep. On a dev box that sweep removed EVERY container
    labelled ``metorite.sandbox=1`` on the daemon, other sessions' included.
    So outside the ``sandbox_docker`` marker, ``DockerCLI._binary`` raises
    ``SandboxUnavailable``. The sweep then logs one line and removes nothing.
    A test that patches ``_binary`` on an instance (to run python) still works.
    Fence: ``tests/unit/test_sandbox_broker_seam.py``
    (``test_the_unit_suite_never_reaches_the_docker_daemon``).
    """
    if request.node.get_closest_marker("sandbox_docker") is not None:
        yield
        return
    try:
        from orchestrator import sandbox_broker
    except ImportError:  # the orchestrator is not on the path
        yield
        return

    def _refuse(_self):
        raise sandbox_broker.SandboxUnavailable(
            "Unit tests never reach the Docker daemon. Mark the test sandbox_docker."
        )

    monkeypatch.setattr(sandbox_broker.DockerCLI, "_binary", _refuse)
    yield


# ── R8: say out loud when the database-gated suites did not run ─────────────
#
# 🔴 **The hole this closes.** Measured 2026-08-30: a local `pytest` over the 26
# Console suites reported **123 passed, 843 skipped**, and every skip read "R8
# requires a REAL Postgres". Nothing about that run looked wrong. pytest prints
# the skip count in the same grey as everything else, and in a full-tree run it
# sits under 4,900 passes where nobody reads it. So the loop was: change SQL,
# run the suite, see green, push — and find out in CI, or in production.
#
# ⚠️ **ADVISORY, not a fence (R7).** This prevents nothing. It makes an
# invisible fact visible, which is a different and weaker thing, and it is
# labelled that way on purpose. The fence for R8 is CI, which sets both DSNs
# and fails when a test does.
#
# ⚠️ **Keyed on the ENVIRONMENT, never on the skip reasons.** Counting skips
# whose reason names the variable was the obvious design and it is a mirror:
# the 26 suites do NOT share one reason string (three of them phrase it
# differently), so the count would silently under-report the moment somebody
# wrote a twenty-seventh. Whether the variable is set is a fact with nothing to
# go stale.

_R8_VARS = ("CUSTOMER_CONSOLE_DATABASE_URL", "TENANT_LADDER_DATABASE_URL")


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Print what this run did NOT prove."""
    missing = [v for v in _R8_VARS if not os.environ.get(v, "").strip()]
    if not missing:
        return

    skipped = len(terminalreporter.stats.get("skipped", []))
    if skipped == 0:
        return

    w = terminalreporter.write_line
    terminalreporter.write_sep("=", "R8: what this run did not prove", yellow=True)
    w(f"{skipped} test(s) skipped. These are unset: {', '.join(missing)}")
    w("")
    w("Every suite that checks SQL against a real database was among them.")
    w("A hermetic fake agrees with whatever SQL it is handed, which is how")
    w("five live bugs shipped green (CLAUDE.md R8).")
    w("")
    w("  bash scripts/dev_db.sh                       # start the scratch DBs")
    w('  eval "$(bash scripts/dev_db.sh --export)"    # then re-run this suite')


# ── H-91: the scratch database must not grow without bound ──────────────────
#
# 🔴 **Every provisioning fixture leaked an organization per test.** About
# twenty of them post `/orgs/provision` with a fresh slug and remove nothing.
# Measured 2026-09-19 on one developer's scratch database: 7,766 organizations,
# 14,134 `control_audit` rows, 259 provider credentials.
#
# 🔴 **It is a MEASUREMENT defect, not a disk-space one.** The Operator Console
# reads the same database. Those rows drew 210 ghost tiers and 248 vendors onto
# the console's own pages, which stretched /providers to 25,000 pixels, and a
# page-size decision was nearly taken on a number the fixtures produced.
#
# ⚠️ **SESSION-scoped teardown, deliberately not per-test.** A per-test sweep
# would change what every existing test sees between cases, and several of the
# 26 suites build state across cases on purpose. This runs once, after the last
# test, so it changes no test's behaviour — it only stops the growth.
#
# ⚠️ **A DELETE on `organization` alone RAISES.** Most dependants cascade, but
# `payment_order`, `discount_code` and `discount_redemption` are NO ACTION and
# block, while `control_audit` and `provisioning_run` are SET NULL and would
# survive as orphans. The order below is that fact, written down.
#
# ⚠️ **The ids are CAST, and the sweep REPORTS its rowcount.** The first
# version passed a list of UUID objects to `= ANY(:ids)`, which matched
# nothing, and a DELETE that matches nothing raises nothing — so it ran
# happily and removed not one row. Silence was its only failure mode.
#
# ⚠️ **TWO CONCURRENT RUNS against one scratch database interfere**, and
# this sweep is one more way they do: it deletes every organization that
# appeared while it was running, which includes the other run's. Met on
# 2026-09-20, when a full `tests/unit/` run in another checkout was writing to
# the same database. Two runs already share `tier_catalog` and
# `provider_credential`, so they were never isolated -- give a second run its
# own databases with `METORITE_SCRATCH_SLOT` (task 4105). A port variable alone
# does not: `dev_db.sh` reuses a running container by its name.
#
# Set `METORITE_KEEP_SCRATCH=1` to inspect a run's rows afterwards.

#: Each is `(table, sql)`, in DEPENDENCY order -- children first.
#:
#: 🔴 **The order is the database's, not a guess.** Measured from
#: `pg_constraint` on 2026-09-20, after the first version deleted
#: `payment_order` before `discount_redemption` and the foreign key stopped it:
#:
#:   discount_redemption -> discount_code, organization, payment_order
#:   payment_order_line  -> payment_order
#:   payment_order       -> organization
#:   discount_code       -> organization
#:   control_audit       -> organization   (SET NULL, so it orphans)
#:   provisioning_run    -> organization   (SET NULL, so it orphans)
#:
#: ⚠️ **A redemption reaches my organizations by THREE paths.** Its own
#: column, the order it settled, and the code it spent. Deleting only by the
#: first leaves a row that then blocks the other two.
_IDS = "CAST(:ids AS uuid[])"
_SWEEP = (
    ("discount_redemption",
     "DELETE FROM discount_redemption WHERE "
     f"  organization_id = ANY({_IDS}) "
     f"  OR order_id IN (SELECT id FROM payment_order WHERE organization_id = ANY({_IDS})) "
     "  OR discount_code_id IN (SELECT id FROM discount_code "
     f"                         WHERE organization_id = ANY({_IDS}))"),
    ("payment_order_line",
     "DELETE FROM payment_order_line WHERE order_id IN ("
     f"  SELECT id FROM payment_order WHERE organization_id = ANY({_IDS}))"),
    ("payment_order",
     f"DELETE FROM payment_order WHERE organization_id = ANY({_IDS})"),
    ("discount_code",
     f"DELETE FROM discount_code WHERE organization_id = ANY({_IDS})"),
    ("control_audit",
     f"DELETE FROM control_audit WHERE organization_id = ANY({_IDS})"),
    ("provisioning_run",
     f"DELETE FROM provisioning_run WHERE organization_id = ANY({_IDS})"),
    ("organization",
     f"DELETE FROM organization WHERE id = ANY({_IDS})"),
)


@pytest.fixture(scope="session", autouse=True)
def _sweep_scratch_organizations():
    """Delete the organizations THIS run created, and nothing else.

    Keyed on the id set seen before the first test, so a row somebody staged by
    hand before running the suite survives. A truncate would be simpler and it
    would also destroy the thing a developer was looking at.
    """
    dsn = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
    if not dsn or os.environ.get("METORITE_KEEP_SCRATCH", "").strip():
        yield
        return

    from sqlalchemy import create_engine, text

    eng = create_engine(dsn.replace("postgresql+asyncpg:", "postgresql+psycopg:"))
    try:
        with eng.begin() as c:
            before = {str(r[0]) for r in c.execute(text("SELECT id FROM organization"))}
    except Exception:
        # No database, no ladder, no sweep. A teardown must never be the
        # reason a suite fails to start.
        eng.dispose()
        yield
        return

    yield

    try:
        with eng.begin() as c:
            after = {str(r[0]) for r in c.execute(text("SELECT id FROM organization"))}
            mine = sorted(after - before)
            if not mine:
                return
            removed = {}
            for table, sql in _SWEEP:
                removed[table] = c.execute(text(sql), {"ids": mine}).rowcount
            left = c.execute(
                text("SELECT count(*) FROM organization WHERE id = ANY(CAST(:ids AS uuid[]))"),
                {"ids": mine},
            ).scalar_one()
        # Reported, because a sweep that quietly does nothing is the bug this
        # replaces. The organization count is the one that has to reach zero.
        print(
            "\nH-91 sweep: this run created "
            f"{len(mine)} organization(s); removed "
            f"{removed.get('organization', 0)}, {left} left behind"
        )
        if left:
            print(f"  H-91 sweep INCOMPLETE — rows by table: {removed}")
    except Exception as exc:  # pragma: no cover - diagnostics only
        print(f"\nH-91 sweep could not run: {exc!r}")
    finally:
        eng.dispose()


@pytest.fixture(autouse=True)
def _reset_the_access_tables_latch():
    """Start and end every test with the access-tables latch OFF.

    ``acb_auth.access._tables_missing`` is a process-wide latch. The first
    ``resolve_access`` that fails with "does not exist" sets it, and from
    then on every member in the process resolves to ``is_active=False``
    without a query.

    Measured 2026-11-01 (task 1332, pr-check run 41305223510, shard 4, and
    a replay of that shard in the metorite-ci distro).
    ``test_delegated_artifact_card.py`` ran an agent run whose access read
    met a dropped database ("database acb_tenant_h3rls does not exist"), and
    it left the latch set. Four admit tests in
    ``test_h3_rls_promotion_rehearsal.py`` and ``test_h6_identity_shadow.py``
    failed later in the shard, and passed alone. Nineteen suites guarded the
    latch one by one. This guard covers every test.

    ``sys.modules`` and not an import, so a test that never loads
    ``acb_auth`` pays nothing. Fence:
    ``tests/unit/test_cross_test_state_guards.py``.
    """
    import sys

    access = sys.modules.get("acb_auth.access")
    if access is not None:
        access._tables_missing = False
    yield
    access = sys.modules.get("acb_auth.access")
    if access is not None:
        access._tables_missing = False


@pytest.fixture(autouse=True)
def _restore_the_database_url():
    """End every test with the DATABASE_URL it started with.

    ``tests/unit/_tenant_ladder.py::tenant_engine_scope`` points the shared
    engine at a DSN through DATABASE_URL, and writes the old value back on
    exit. Two scopes open in two concurrent tasks write back in the order
    they finish. In the same replay (task 1332),
    ``test_crm_z10d_modules_r8.py`` left DATABASE_URL naming its dedicated
    database, and the module then dropped that database. Each later scope
    saved and restored the stale value, so every later engine in the process
    pointed at a database that did not exist.

    The value at the start of a test already holds what a module or session
    fixture set, so a fixture of a wider scope keeps its DSN. Fence:
    ``tests/unit/test_cross_test_state_guards.py``.
    """
    before = os.environ.get("DATABASE_URL")
    yield
    if before is None:
        os.environ.pop("DATABASE_URL", None)
    else:
        os.environ["DATABASE_URL"] = before


# ── The tier rule of R8 scale and timing cases (task 5372) ───────────────────
#
# The owner's rule (answer 31e0f78e, 2026-12-06): a scale or timing case of an
# R8 file carries ``@pytest.mark.r8_scale``. It SKIPS when the R8 database has
# under ``R8_SCALE_MIN_VCPU`` vCPU, and it runs everywhere else.
#
# ``scripts/aroh/sql_test.sh r8`` exports ``R8_DB_VCPU`` and ``R8_DB_TIER`` for
# the Cloud SQL test tier. CI and the local slots set neither, so they run each
# case in full. ``cmd_summary`` counts these skips apart. Measured on
# db-custom-1-3840: the 20 000-row seed of test_email_fts_column_r8 takes 88 s,
# and its filled-or-NULL case needs over 410 s (200 s on CI).
#
# Mark a case only for its size or its clock, never for a defect.
# Fence: tests/unit/test_r8_scale_rule.py.
R8_SCALE_MIN_VCPU = 2


def r8_scale_skip_reason(environ) -> str | None:
    """The skip reason of an ``r8_scale`` case, or None when it must run.

    It skips only on a whole number of vCPU under the minimum. A value that is
    not a whole number runs the case, so a typo never hides a test.
    """
    raw = (environ.get("R8_DB_VCPU") or "").strip()
    if not raw.isdigit() or int(raw) >= R8_SCALE_MIN_VCPU:
        return None
    tier = (environ.get("R8_DB_TIER") or "").strip() or "unnamed"
    return (f"r8_scale: the R8 database has {int(raw)} vCPU (tier {tier}), under "
            f"{R8_SCALE_MIN_VCPU}. Scale and timing cases run on CI (task 5372).")


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    """Skip a marked case before its fixtures, so its seed never runs."""
    if item.get_closest_marker("r8_scale") is None:
        return
    reason = r8_scale_skip_reason(os.environ)
    if reason:
        pytest.skip(reason)


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    # CIV-15b (task 2187). pyproject.toml sets ``timeout_method = "signal"``,
    # and Windows has no SIGALRM, so pytest-timeout stopped every run with an
    # INTERNALERROR before the first test. The command line option wins over
    # the ini value, so a platform with no SIGALRM takes ``thread``. Linux and
    # CI keep ``signal``. Fence: tests/unit/test_pytest_timeout_platform.py.
    if config.getoption("timeout_method", None) is None and not hasattr(signal, "SIGALRM"):
        config.option.timeout_method = "thread"
    config.addinivalue_line(
        "markers",
        "direct_arm_guard: the test runs the real guard of the direct AI arm "
        "(task 3554), so _allow_the_direct_ai_arm does not replace it",
    )
    config.addinivalue_line(
        "markers",
        "sandbox_meter_guard: the test runs the real production rule of the "
        "sandbox meter (SBX-7b), so _the_sandbox_meter_reads_dev does not replace it",
    )


@pytest.fixture(autouse=True)
def _allow_the_direct_ai_arm(request, monkeypatch):
    """Let a unit test take the direct AI arm (local litellm), as before task 3554.

    ``acb_llm.routed.refuse_direct_arm`` closes the direct arm outside
    ``ACB_ENV=dev``, and the suite runs as production. Many tests stub
    litellm with routing off and pin the direct arm, so this fixture replaces
    ``direct_arm_allowed`` with an allow. It does NOT set ``ACB_ENV=dev``,
    because dev also opens the fail-closed auth rule of ``acb_auth.deps``.

    A test that proves the refusal carries the ``direct_arm_guard`` marker,
    and runs the real guard. Fence: the classes that ``refuse_direct_arm``
    names in ``tests/unit/test_internal_ai_is_routed.py``.

    The fixture imports the guard module itself, so a test that imports
    ``acb_llm`` only in its body still gets the allow. ``acb_llm`` loads
    litellm, once for each process. A tree with no ``acb_llm`` skips.
    """
    if request.node.get_closest_marker("direct_arm_guard") is not None:
        yield
        return
    try:
        from acb_llm import routed
    except ImportError:  # acb_llm unavailable: no direct arm to allow
        yield
        return
    monkeypatch.setattr(routed, "direct_arm_allowed", lambda: True)
    yield


@pytest.fixture(autouse=True)
def _the_sandbox_meter_reads_dev(request, monkeypatch):
    """Let a sandbox step run with the meter off, as before SBX-7b (task 3806).

    ``acb_skills.sandbox_meter.metered_step`` refuses each step outside
    ``ACB_ENV=dev`` while ``SANDBOX_METER_MODE`` is off, and the suite runs as
    production. The tests of the broker and the step engine stub the broker
    and predate the meter, so this fixture makes the meter read dev. It does
    NOT set ``ACB_ENV=dev``, for the reason of ``_allow_the_direct_ai_arm``.

    A test that proves the production refusal carries the
    ``sandbox_meter_guard`` marker. Fence: tests/unit/test_sandbox_metering.py.
    """
    if request.node.get_closest_marker("sandbox_meter_guard") is not None:
        yield
        return
    try:
        from acb_skills import sandbox_meter
    except ImportError:  # acb_skills unavailable: no meter to relax
        yield
        return
    monkeypatch.setattr(sandbox_meter, "_production", lambda: False)
    yield


@pytest.fixture(autouse=True)
def _reset_agent_repo_refresh_clock():
    """The loader pulls a repo at most once per TTL. That clock is module
    state, so one test's pull would make the next test skip its own."""
    import sys

    loader = sys.modules.get("acb_skills.loader")
    if loader is not None:
        loader._REFRESHED_AT.clear()
    yield


@pytest.fixture(autouse=True)
def _reset_the_operator_key_limit():
    """No test inherits a wrong key, or a used minute, from another test (task 6969).

    ``customer_console.operator_breakglass`` counts the wrong keys of the whole
    process, and many suites send one. The sixth in a minute answers 429, so
    without this a test that expects a 401 fails by its order.
    """
    import sys

    alarm = sys.modules.get("customer_console.operator_breakglass")
    if alarm is not None:
        alarm.reset()
    signin = sys.modules.get("customer_console.operator_code")  # OPC-PK-1b, the same reason
    if signin is not None:
        signin.reset()
    yield


# ── CIV-4e-2 (task 4499): no structlog logger is cached under test ──────────
#
# `acb_common.configure_logging` sets `cache_logger_on_first_use=True`, and
# each gateway lifespan (`with TestClient(app)`) calls it. A module logger
# that is first used after that keeps the processor list of that moment. A
# later lifespan installs a NEW list, and `capture_logs` edits the new list
# only. So the cached logger writes past the capture, and the test reads [].
#
# pr-check run 46452458615 (shard 5, worker gw3) met it under xdist: 21
# capture tests of test_mcp_oauth_refresh.py and test_mcp_tool_autoload.py
# read nothing. The serial order hid it. So under test every configure turns
# the cache off, and each log call reads the configuration of its own moment.
# Fence: tests/unit/test_structlog_cache_off.py.


def _never_caches(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        kwargs["cache_logger_on_first_use"] = False
        return fn(*args, **kwargs)

    wrapper._acb_never_caches = True  # type: ignore[attr-defined]
    return wrapper


def _turn_off_the_structlog_cache() -> None:
    try:
        import structlog
        import structlog._config as structlog_config
    except ImportError:
        # A minimal env has no structlog: the Windows job of the Tally bridge
        # installs the bridge and pytest only. No logger to cache, so no patch.
        return

    if not getattr(structlog.configure, "_acb_never_caches", False):
        # Both names: `configure_once` calls the one in structlog._config.
        structlog_config.configure = _never_caches(structlog_config.configure)
        structlog.configure = structlog_config.configure
    structlog_config._CONFIG.cache_logger_on_first_use = False
    _undo_of_a_logger_patch_leaves_nothing(structlog_config.BoundLoggerLazyProxy)


def _undo_of_a_logger_patch_leaves_nothing(proxy_class) -> None:
    """Tasks 5374, 5864 and 6646: the undo of a patched log method removes it.

    ``monkeypatch.setattr(module._log, "info", keep)`` reads the old value
    first. A lazy logger has no ``info`` of its own, so the read gives a method
    that is bound to the setup of that moment. The undo then WRITES that method
    on the logger, and it stays for the life of the process. After a later
    ``structlog.configure``, the logger writes past ``capture_logs``, and a
    test in another file reads []. So a write of a method of a real bound
    logger over a patch removes the patch, and writes nothing.
    Fence: tests/unit/test_structlog_cache_off.py.
    """
    from structlog._base import BoundLoggerBase

    if getattr(proxy_class, "_acb_clean_undo", False):
        return

    def __setattr__(self, name, value):
        if name in vars(self) and isinstance(getattr(value, "__self__", None), BoundLoggerBase):
            object.__delattr__(self, name)
            return
        object.__setattr__(self, name, value)

    proxy_class.__setattr__ = __setattr__
    proxy_class._acb_clean_undo = True


_turn_off_the_structlog_cache()


@pytest.fixture(autouse=True)
def _reset_job_worker_stop_flag():
    """Leave ``gateway.jobs.worker._stopping`` clear before and after each test.

    ``stop_job_worker`` sets the module-level flag, and ``run_org`` reads it
    before each claim. A test that stops the worker and does not clear the
    flag would make every later job-draining test, in the same process, claim
    nothing. The pr-check shard runs about 700 files in one process, so that
    shows as an order-dependent failure far from its cause. The module is not
    imported here: a test that never imported it left no flag to clear.
    The clear before the test also covers a flag that an import or a
    session fixture set. Fence: ``tests/unit/test_job_worker_stop_flag_reset.py``.
    """
    import sys

    def _clear() -> None:
        worker = sys.modules.get("gateway.jobs.worker")
        flag = getattr(worker, "_stopping", None)
        if flag is not None:
            flag.clear()

    _clear()
    yield
    _clear()


# ── CIV-8p (task 6648): no product module keeps a fake after its file ───────

_kept_fakes: KeptFakes | None = None


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    """Take back each fake that a product module keeps after its test file."""
    kept: list[str] = []
    try:
        result = yield
    finally:
        # Also after a teardown error, so the next file meets no fake and no blame.
        if _kept_fakes is not None:
            _kept_fakes.after_test(item.nodeid)
            if nextitem is None or nextitem.path != item.path:
                kept = _kept_fakes.end_of_file()
    if kept:
        pytest.fail(
            "A product module keeps a fake of this file, and the check cannot "
            "take it back. Import the module before the patch, or undo the "
            "patch (tests/_kept_fakes.py):\n  " + "\n  ".join(kept),
            pytrace=False,
        )
    return result


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtestloop(session):
    """Start the check after the collection, so its imports are not new."""
    global _kept_fakes
    _kept_fakes = KeptFakes()
    return (yield)
