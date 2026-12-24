"""BO-2 residuals #3 and #4 — service identity vs. LLM key, and webhook signing.

Two holes that let a caller act as the platform:

* **The LLM key was the identity token.** ``_get_internal_token`` fell back to
  ``LITELLM_MASTER_KEY``, and the orchestrator handed agents whichever value it
  resolved to. Every agent therefore held a credential that grants
  ``SERVICE_ACCESS`` — it could call ``/admin/*`` and grant itself anything,
  defeating the entire org access model. WS-24b (2026-11-06) removed the
  fallback. An unset token now fails closed outside ``ACB_ENV=dev``.

* **``/agent/webhook/{source}`` was unauthenticated.** It dispatches an agent
  run, so it was a fourth run path bypassing ``assert_can_run_agent``.
"""
from __future__ import annotations

import functools
import hashlib
import hmac
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path

import pytest
from acb_auth import require_internal_auth, require_llm_api_auth
from acb_auth.deps import _get_internal_token, _get_llm_api_token
from fastapi import FastAPI
from fastapi.testclient import TestClient

IDENTITY = "sk-identity-secret"
LLM_KEY = "sk-llm-api-key"


@pytest.fixture
def split_tokens(monkeypatch):
    """A correctly provisioned deployment: two distinct secrets."""
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", IDENTITY)
    monkeypatch.setenv("LITELLM_MASTER_KEY", LLM_KEY)
    return IDENTITY, LLM_KEY


# ── Token resolution ────────────────────────────────────────────────────────

def test_the_two_tokens_are_distinct_when_provisioned(split_tokens) -> None:
    assert _get_internal_token() == IDENTITY
    assert _get_llm_api_token() == LLM_KEY
    assert _get_internal_token() != _get_llm_api_token()


def test_identity_never_falls_back_to_the_llm_key(unprovisioned) -> None:
    """WS-24b (2026-11-06): an unset token is unset. It is never the LLM key.

    This test used to pin the fallback (``..._falls_back_to_the_llm_key_when_
    unprovisioned``). The fallback made the key that every agent holds a
    platform credential, so the pin now runs the other way.
    """
    assert _get_llm_api_token() == LLM_KEY
    assert _get_internal_token() == ""


def test_no_secrets_at_all_gives_no_identity_token(unprovisioned, monkeypatch) -> None:
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    assert _get_internal_token() == ""


# ── An unprovisioned box fails closed ───────────────────────────────────────
#
# With no GATEWAY_INTERNAL_TOKEN, no Bearer is service identity, and nothing
# else stands in for one. Before WS-24b the LLM-key fallback kept the token
# non-empty, so these checks were closed on every real box. Removing the
# fallback must not open them.

VICTIM = "someone-else@fracktal.in"


@pytest.fixture
def unprovisioned(monkeypatch):
    """A production box that forgot GATEWAY_INTERNAL_TOKEN, LLM key set."""
    from acb_common import get_settings

    settings = get_settings()
    monkeypatch.delenv("GATEWAY_INTERNAL_TOKEN", raising=False)
    monkeypatch.setattr(settings, "gateway_internal_token", "", raising=False)
    monkeypatch.setenv("LITELLM_MASTER_KEY", LLM_KEY)
    monkeypatch.setattr(settings, "acb_env", "prod", raising=False)
    monkeypatch.delenv("GATEWAY_TRUST_UNVERIFIED_SSO_HEADERS", raising=False)

    async def _passthrough(user):
        return user

    monkeypatch.setattr("acb_auth.deps._with_resolved_access", _passthrough)
    return settings


async def test_the_llm_key_cannot_assert_an_identity(unprovisioned) -> None:
    from acb_auth.deps import get_current_user

    user = await get_current_user(
        x_user_email=VICTIM, x_user_role=None,
        authorization=f"Bearer {LLM_KEY}",
    )
    assert user.email is None
    assert not user.has_permission("*")


async def test_the_llm_key_is_not_service_access(unprovisioned) -> None:
    """A bare Bearer that matched would be SERVICE_ACCESS (branch 1b)."""
    from acb_auth.deps import get_current_user

    user = await get_current_user(
        x_user_email=None, x_user_role=None,
        authorization=f"Bearer {LLM_KEY}",
    )
    assert user.email != "system:internal"
    assert not user.has_permission("*")


async def test_a_bare_identity_header_is_refused(unprovisioned) -> None:
    """No token to check means no proof, so the header is not trusted."""
    from acb_auth.deps import get_current_user

    user = await get_current_user(
        x_user_email=VICTIM, x_user_role=None, authorization=None,
    )
    assert user.email is None
    assert not user.has_permission("*")


def test_identity_routes_answer_401(unprovisioned) -> None:
    client = _client()
    assert client.get("/identity").status_code == 401
    assert client.get(
        "/identity", headers={"Authorization": f"Bearer {LLM_KEY}"}
    ).status_code == 401
    assert client.get(
        "/identity", headers={"Authorization": "Bearer "}
    ).status_code == 401


def test_v1_still_accepts_the_llm_key(unprovisioned) -> None:
    """The /v1 key keeps its one job, so agents can still reach their model."""
    res = _client().get("/v1/models", headers={"Authorization": f"Bearer {LLM_KEY}"})
    assert res.status_code == 200


async def test_a_dev_laptop_stays_open_but_the_llm_key_is_still_no_identity(
    unprovisioned, monkeypatch
) -> None:
    """ACB_ENV=dev keeps the old open behaviour of an unset token. The LLM key
    is not service identity there either."""
    from acb_auth.deps import get_current_user

    monkeypatch.setattr(unprovisioned, "acb_env", "dev", raising=False)
    assert _client().get("/identity").status_code == 200
    header_only = await get_current_user(
        x_user_email="dev@fracktal.in", x_user_role=None, authorization=None,
    )
    assert header_only.email == "dev@fracktal.in"
    bare_key = await get_current_user(
        x_user_email=None, x_user_role=None, authorization=f"Bearer {LLM_KEY}",
    )
    assert bare_key.email != "system:internal"
    assert not bare_key.has_permission("*")


async def test_a_provisioned_token_is_identity_and_the_llm_key_is_not(
    split_tokens, monkeypatch
) -> None:
    from acb_auth.deps import get_current_user

    async def _passthrough(user):
        return user

    monkeypatch.setattr("acb_auth.deps._with_resolved_access", _passthrough)

    proxied = await get_current_user(
        x_user_email=VICTIM, x_user_role=None,
        authorization=f"Bearer {IDENTITY}",
    )
    assert proxied.email == VICTIM

    agent = await get_current_user(
        x_user_email=VICTIM, x_user_role=None,
        authorization=f"Bearer {LLM_KEY}",
    )
    assert agent.email is None


# ── No caller sends the LLM key as service identity ─────────────────────────
#
# WS-24c (task 1843) folded the wide scanner of
# ``test_no_llm_key_identity_fence.py`` into this file. PR 1765 (WS-24b) is
# merged, so no file keeps an old shape and the known-debt set is gone. The
# two regexes of the first WS-24b fence stay as the ``legacy`` shape, so the
# set of shapes caught did not shrink.
#
# The scan reads ``.py``, ``.ts``, ``.tsx``, ``.sh``, ``.mjs`` and ``.js``
# under the trees in ``_TREES``. Its shapes:
#
# 1. ``fallback``: an identity read, then ``or``, ``||`` or ``??``, then an
#    LLM-key read, in one expression. Comments and blank lines do not count.
# 2. ``reverse``: the same with the LLM key first.
# 3. ``nested``: an identity getter whose default argument reads the LLM key.
#    The shell form ``${GATEWAY_INTERNAL_TOKEN:-$LITELLM_MASTER_KEY}`` too.
# 4. ``seed``: a name that says identity is set from an LLM-key read.
# 5. ``reassign``: a variable that holds the identity token gets the LLM key
#    in a later line of the same block.
# 6. ``bearer``: ``Bearer`` with an LLM-key read, and no ``/v1`` target in
#    the lines before it. A ``/v1`` client may send the LLM key.
# 7. ``legacy``: the two regexes of the first WS-24b fence, on the raw text.

ROOT = Path(__file__).resolve().parents[2]

#: The first WS-24b fence: an identity read that falls back to the LLM key.
_LEGACY_FALLBACK = re.compile(
    r"(?:gateway_internal_token|GATEWAY_INTERNAL_TOKEN)[^\n]{0,80}"
    r"(?:\n[^\n]{0,80}){0,2}?(?:\bor\b|\?\?)\s*"
    r"(?:getattr\([^)]*?|os\.environ\.get\(|os\.getenv\(|process\.env\.)\s*"
    r"[\"']?(?:litellm_master_key|LITELLM_MASTER_KEY)"
)
#: The nested-default shape of the same fallback.
_LEGACY_NESTED = re.compile(
    r"GATEWAY_INTERNAL_TOKEN[\"'],\s*os\.environ\.get\(\s*[\"']LITELLM_MASTER_KEY"
)

_TREES = (
    "apps", "packages", "scripts", "evals", "deploy", "tests/integration",
    "workbench/control_plane/src", "workbench/operator_console/src",
)
_SUFFIXES = {".py", ".ts", ".tsx", ".sh", ".mjs", ".js"}
_SKIP_PARTS = {"node_modules", ".next", "dist", "build", "__pycache__", ".venv"}

#: An identity-token read. ``INTERNAL_TOKEN`` covers the env name and the
#: TS constant. ``_internal_token(`` covers the Python helpers.
_ID = (
    r"(?:gateway_internal_token|GATEWAY_INTERNAL_TOKEN|\bINTERNAL_TOKEN\b"
    r"|_get_internal_token\s*\(|\b_internal_token\s*\(|\binternalToken\b)"
)
#: An LLM-key read. ``LITELLM_KEY`` is the shell name in setup_secrets.sh.
_LLM = (
    r"(?:litellm_master_key|LITELLM_MASTER_KEY|\bllm_api_key\b|\bLLM_API_KEY\b"
    r"|_get_llm_api_token\s*\(|\bLITELLM_KEY\b)"
)
#: The names in ``_LLM`` and in the two legacy regexes.
_LLM_NAMES = (
    "litellm_master_key", "LITELLM_MASTER_KEY", "llm_api_key", "LLM_API_KEY",
    "_get_llm_api_token", "LITELLM_KEY",
)
#: ``else`` is the Python ternary: ``a if a else b`` falls back to ``b``.
_OR = r"(?:\bor\b|\belse\b|\|\||\?\?)"

#: Between the two reads: no statement end, and no comparison. A comparison
#: (``key == a or key == b``) checks a value and sends nothing.
_GAP = r"[^;{}\n=]{0,160}"

#: After the operator: the read itself, through one accessor at most. So
#: ``x or ""`` and a comma list that names the LLM key later do not hit.
_ACCESS = (
    r"\s*\(?\s*(?:getattr\(\s*[\w.()]+\s*,\s*[\"']|[\w.]*[(\[]\s*[\"']"
    r"|[\w.()]*\.|\$\{?)?\s*"
)
_FALLBACK = re.compile(_ID + _GAP + _OR + _ACCESS + _LLM)
_REVERSE = re.compile(_LLM + _GAP + _OR + _ACCESS + _ID)
#: A read of a value, just before the LLM-key name. It is a template or
#: shell expansion, wrapper calls such as ``str(``, then a call or subscript
#: with a quoted name, or an attribute access. It is never a bare quote, so a
#: list, a set or a dict key that only names the env var is not a read.
_READ = (
    r"(?:f[\"']\{|`\$\{|[\"']?\$\{?)?"
    r"(?:\w+\(\s*)*"
    r"(?:[\w.]+\s*[(\[]\s*(?:[\w.()]+\s*,\s*)?[\"']|\w[\w.()]*\.)?"
)
#: A getter whose default argument is a read of the LLM key.
_NESTED = re.compile(
    r"(?:getenv|\.get|getattr)\s*\(\s*(?:[\w.()]+\s*,\s*)?[\"']"
    r"(?:GATEWAY_INTERNAL_TOKEN|gateway_internal_token)[\"']\s*,\s*" + _READ + _LLM
    + r"|\$\{GATEWAY_INTERNAL_TOKEN:?[-=]\s*\"?\$\{?" + _LLM
)
_SEED = re.compile(
    r"(?:[\"']?\w*(?:internal|INTERNAL|identity|IDENTITY)\w*(?:token|TOKEN)\w*[\"']?\]?)"
    r"\s*(?::\s*[\w\[\]|. ]+)?\s*(?<![=!<>])[:=](?!=)\s*" + _READ + _LLM
)
_BEARER = re.compile(r"Bearer[^\n]{0,60}?" + _LLM)
#: A ``Bearer`` string that ends its line, so the next lines add the token.
_BEARER_OPEN = re.compile(r"Bearer\s*[\"'`]\s*\+?\s*$")
_BEARER_SPLIT = re.compile(r"Bearer\s*[\"'`][\s+()]*" + _READ + _LLM)
_V1 = re.compile(r"/v1\b|chat/completions|/embeddings|v1Base\s*\(|LITELLM_BASE_URL|litellm_base_url")

#: A shell test compares with one ``=``. It checks a value and sets nothing.
_SHELL_TEST = re.compile(r"\[\[?\s.*\s\]\]?")
_COMMENT = re.compile(r"^\s*(?:#|//|\*|/\*)")
_ASSIGN_ID = re.compile(r"^\s*(?:const|let|var|local)?\s*(\w+)\s*(?::[^=]+)?=(?!=)[^\n]*" + _ID)
_STATEMENT = re.compile(r"^\s*(?:def|class|async def|function|export)\b")


_TRIPLE = re.compile(r'("""|\'\'\')(.*?)\1', re.S)


def _code_lines(text: str) -> list[tuple[int, str]]:
    """The code lines with their line numbers, comments and blanks out.

    A docstring is prose, so a triple-quoted string goes too, and its line
    count stays. A trailing ``#`` or ``//`` comment goes too. A ``#`` inside
    a string can cut a line short. That only hides text, so it cannot add a
    false hit.
    """
    text = _TRIPLE.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip() or _COMMENT.match(line):
            continue
        line = re.sub(r"\s(?:#|//)\s.*$", "", line)
        out.append((n, line))
    return out


def scan(text: str) -> list[tuple[str, int]]:
    """Every hit in *text*, as (shape, line number).

    Each shape needs a read of the LLM key, so a text with no such name has no
    hit. The search of a name is far faster than the shapes (task 4037)."""
    return _shapes(text) if any(name in text for name in _LLM_NAMES) else []


def _shapes(text: str) -> list[tuple[str, int]]:
    lines = _code_lines(text)
    hits: list[tuple[str, int]] = []

    # One string of code, with the original line number kept per line. A
    # newline stays, but the expression shapes may cross up to 6 code lines.
    for i in range(len(lines)):
        window = " ".join(ln for _, ln in lines[i:i + 6])
        first = lines[i][1]
        for shape, rx in (("fallback", _FALLBACK), ("reverse", _REVERSE)):
            m = rx.search(window)
            if m and m.start() < len(first):
                hits.append((shape, lines[i][0]))
        if _NESTED.search(first):
            hits.append(("nested", lines[i][0]))
        if _SEED.search(first) and not _SHELL_TEST.search(first):
            hits.append(("seed", lines[i][0]))
        bearer = _BEARER.search(first)
        if not bearer and _BEARER_OPEN.search(first):
            bearer = _BEARER_SPLIT.search(" ".join(ln for _, ln in lines[i:i + 3]))
        if bearer:
            before = " ".join(ln for _, ln in lines[max(0, i - 8):i + 1])
            if not _V1.search(before):
                hits.append(("bearer", lines[i][0]))
        m = _ASSIGN_ID.match(first)
        if m:
            var = re.escape(m.group(1))
            later = re.compile(
                rf"^\s*(?:if\b[^\n]*)?\b{var}\s*(?:=|\|\|=|\?\?=|:=)(?!=)[^\n]*" + _LLM
                + rf"|\$\{{{var}:?-\s*\"?\$\{{?" + _LLM
            )
            for _, nxt in lines[i + 1:i + 30]:
                if _STATEMENT.match(nxt):
                    break
                if later.search(nxt):
                    hits.append(("reassign", lines[i][0]))
                    break
    # The two regexes of the first WS-24b fence, on the raw text. They stay,
    # so that the set of shapes that this fence catches never shrinks.
    for rx in (_LEGACY_FALLBACK, _LEGACY_NESTED):
        for m in rx.finditer(text):
            hits.append(("legacy", text.count("\n", 0, m.start()) + 1))
    return sorted(set(hits), key=lambda h: (h[1], h[0]))


def _tree_files() -> list[Path]:
    out = []
    for tree in _TREES:
        base = ROOT / tree
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if p.suffix in _SUFFIXES and p.is_file() and not _SKIP_PARTS & set(p.parts):
                out.append(p)
    return sorted(out)


# ── The positive controls ────────────────────────────────────────────────────

#: Each sample is a shape that escaped the WS-24b fence. Each must hit.
ESCAPED = {
    "attribute access": (
        "token = settings.gateway_internal_token or settings.litellm_master_key\n",
        "fallback",
    ),
    "llm_api_key fallback": (
        "token = settings.gateway_internal_token or settings.llm_api_key\n",
        "fallback",
    ),
    "helper fallback": (
        "token = _get_internal_token() or _get_llm_api_token()\n",
        "fallback",
    ),
    "nested getenv": (
        'TOKEN = os.getenv("GATEWAY_INTERNAL_TOKEN", os.getenv("LITELLM_MASTER_KEY"))\n',
        "nested",
    ),
    "typescript or": (
        "const t = process.env.GATEWAY_INTERNAL_TOKEN || process.env.LITELLM_MASTER_KEY;\n",
        "fallback",
    ),
    "environ subscript as bearer": (
        'headers = {"Authorization": f"Bearer {os.environ[\'LITELLM_MASTER_KEY\']}"}\n'
        'httpx.post(f"{base}/internal/tasks", headers=headers)\n',
        "bearer",
    ),
    "far fallback": (
        "token = (\n"
        "    settings.gateway_internal_token\n"
        "    # The LLM key keeps an old box working.\n"
        "\n"
        "    # Remove it when every box has the split.\n"
        "    # Ask the owner first.\n"
        "    or settings.litellm_master_key\n"
        ")\n",
        "fallback",
    ),
    "reverse order": (
        "token = settings.litellm_master_key or settings.gateway_internal_token\n",
        "reverse",
    ),
}

#: More shapes in the languages the old fence did not read.
EXTRA = {
    "shell seed": ('echo "GATEWAY_INTERNAL_TOKEN=${LITELLM_KEY}" >> .env\n', "seed"),
    "shell default": ('token="${GATEWAY_INTERNAL_TOKEN:-$LITELLM_MASTER_KEY}"\n', "nested"),
    "typescript nullish": (
        "const t = process.env.GATEWAY_INTERNAL_TOKEN ?? process.env.LITELLM_MASTER_KEY;\n",
        "fallback",
    ),
    "typescript reverse": (
        'const t = process.env.LITELLM_MASTER_KEY ?? process.env.GATEWAY_INTERNAL_TOKEN ?? "x";\n',
        "reverse",
    ),
    "getattr fallback": (
        "return (\n"
        '    getattr(settings, "gateway_internal_token", "")\n'
        '    or getattr(settings, "litellm_master_key", "")\n'
        ")\n",
        "fallback",
    ),
    "environ get nested": (
        'T = os.environ.get("GATEWAY_INTERNAL_TOKEN", os.environ.get("LITELLM_MASTER_KEY", ""))\n',
        "nested",
    ),
    "named seed": ('internal_token = os.environ["LITELLM_MASTER_KEY"]\n', "seed"),
    "reassign later": (
        "token = settings.gateway_internal_token\n"
        "log.info('x')\n"
        "log.info('y')\n"
        "log.info('z')\n"
        "if not token:\n"
        "    token = settings.litellm_master_key\n",
        "reassign",
    ),
    "js or": (
        "const t = process.env.GATEWAY_INTERNAL_TOKEN || process.env.LITELLM_MASTER_KEY\n",
        "fallback",
    ),
}

#: The legitimate /v1 readers. None may hit.
CLEAN = {
    "v1 provider": "api_key = settings.llm_api_key\n",
    "v1 bearer": (
        'res = await gatewayFetch(`${v1Base()}/chat/completions`, {\n'
        '  headers: { Authorization: `Bearer ${LITELLM_KEY}` },\n'
    ),
    "ts v1 key": 'const LITELLM_KEY =\n  process.env.LITELLM_MASTER_KEY ?? "";\n',
    "identity only": 'const INTERNAL_TOKEN = process.env.GATEWAY_INTERNAL_TOKEN ?? "";\n',
    "comparison": (
        'if (key === INTERNAL_TOKEN || key === (process.env.LITELLM_MASTER_KEY ?? "").trim()) {\n'
    ),
    "python comparison": "if tok == settings.gateway_internal_token or tok == settings.litellm_master_key:\n",
    "shell new token": 'INTERNAL_TOKEN=$(openssl rand -hex 32)\n',
    "two reads apart": (
        "def a():\n"
        "    return settings.gateway_internal_token\n"
        "def b():\n"
        "    return settings.litellm_master_key or ''\n"
    ),
    "distinct check": 'if [ "$current" = "$LITELLM_KEY" ]; then\n',
    "shell identity check": 'elif [ "$INTERNAL_TOKEN" = "$LITELLM_KEY" ]; then\n',
}


#: Shapes the review of PR 1843 found. Each must hit.
REVIEW = {
    "python ternary": (
        "token = s.gateway_internal_token if s.gateway_internal_token else s.litellm_master_key\n",
        "fallback",
    ),
    "subscript seed from environ": (
        "env['GATEWAY_INTERNAL_TOKEN'] = os.environ['LITELLM_MASTER_KEY']\n",
        "seed",
    ),
    "subscript seed from settings": (
        'env["GATEWAY_INTERNAL_TOKEN"] = settings.litellm_master_key\n',
        "seed",
    ),
    "split bearer": (
        "headers = {\n"
        "    'Authorization': (\n"
        "        'Bearer '\n"
        "        + settings.litellm_master_key\n"
        "    ),\n"
        "}\n",
        "bearer",
    ),
    "getattr nested": (
        'T = getattr(settings, "gateway_internal_token", getattr(settings, "litellm_master_key", ""))\n',
        "nested",
    ),
}

#: A bare quoted name in a list, a tuple, a set or a dict key is not a read.
#: None may hit. The first two are copies of real lines in the tree.
NOT_A_READ = {
    "ts loop list (emailOtpAdapter.test.ts)": (
        "    for (const secret of [\n"
        '      "GATEWAY_INTERNAL_TOKEN",\n'
        '      "LITELLM_MASTER_KEY",\n'
        '      "CUSTOMER_CONSOLE_DEPLOYMENT_KEY",\n'
        "    ]) {\n"
    ),
    "redaction set (agent_signing.py)": (
        "    values = {\n"
        '        os.getenv("GATEWAY_INTERNAL_TOKEN", ""),\n'
        '        str(getattr(settings, "gateway_internal_token", "") or ""),\n'
        '        os.getenv("LITELLM_MASTER_KEY", ""),\n'
        '        str(getattr(settings, "litellm_master_key", "") or ""),\n'
        "    }\n"
    ),
    "required tuple": 'REQUIRED = ("GATEWAY_INTERNAL_TOKEN", "LITELLM_MASTER_KEY")\n',
    "redaction set on one line": 'REDACT = {"GATEWAY_INTERNAL_TOKEN", "LITELLM_MASTER_KEY"}\n',
    "ts list": "const names = ['GATEWAY_INTERNAL_TOKEN', 'LITELLM_MASTER_KEY'];\n",
    "secret keys list": 'SECRET_KEYS = ["GATEWAY_INTERNAL_TOKEN", "LITELLM_MASTER_KEY", "X"]\n',
    "child env dict": 'env = {"GATEWAY_INTERNAL_TOKEN": tok, "LITELLM_MASTER_KEY": key}\n',
    "identity token names list": 'INTERNAL_TOKEN_NAMES = ["LITELLM_MASTER_KEY", "GATEWAY_INTERNAL_TOKEN"]\n',
    "ts env object": "const env = { GATEWAY_INTERNAL_TOKEN: tok, LITELLM_MASTER_KEY: key };\n",
    "getenv with a literal default": 'T = os.getenv("GATEWAY_INTERNAL_TOKEN", "LITELLM_MASTER_KEY")\n',
}


@pytest.mark.parametrize("name", sorted(ESCAPED))
def test_each_shape_that_escaped_ws24b_is_caught(name: str) -> None:
    text, shape = ESCAPED[name]
    assert shape in {s for s, _ in scan(text)}, (name, scan(text))


@pytest.mark.parametrize("name", sorted(EXTRA))
def test_each_extra_shape_is_caught(name: str) -> None:
    text, shape = EXTRA[name]
    assert shape in {s for s, _ in scan(text)}, (name, scan(text))


@pytest.mark.parametrize("name", sorted(CLEAN))
def test_the_legitimate_reads_do_not_hit(name: str) -> None:
    assert scan(CLEAN[name]) == [], (name, scan(CLEAN[name]))


@pytest.mark.parametrize("name", sorted(REVIEW))
def test_each_shape_from_the_review_is_caught(name: str) -> None:
    text, shape = REVIEW[name]
    assert shape in {s for s, _ in scan(text)}, (name, scan(text))


@pytest.mark.parametrize("name", sorted(NOT_A_READ))
def test_a_name_that_is_not_a_read_does_not_hit(name: str) -> None:
    assert scan(NOT_A_READ[name]) == [], (name, scan(NOT_A_READ[name]))


def test_the_scan_reads_every_language_and_tree() -> None:
    """The old fence read .py, .ts and .tsx only, and skipped deploy/."""
    files = _tree_files()
    rel = {p.relative_to(ROOT).parts[0] for p in files}
    assert {"apps", "packages", "scripts", "evals", "deploy"} <= rel
    assert {p.suffix for p in files} >= {".py", ".ts", ".sh", ".mjs"}


#: The samples of the first WS-24b fence. Each must still hit.
LEGACY = {
    "getattr chain": (
        'return (\n    getattr(settings, "gateway_internal_token", "")\n'
        '    or getattr(settings, "litellm_master_key", "")\n    or "sk-local"\n)'
    ),
    "ts nullish across lines": (
        "process.env.GATEWAY_INTERNAL_TOKEN ??\n  process.env.LITELLM_MASTER_KEY ??"
    ),
    "environ or across lines": (
        'os.environ.get("GATEWAY_INTERNAL_TOKEN")\n    or os.environ.get("LITELLM_MASTER_KEY")'
    ),
    "environ nested": (
        'os.environ.get("GATEWAY_INTERNAL_TOKEN", os.environ.get("LITELLM_MASTER_KEY", ""))'
    ),
    "keyword default": (
        'tok = os.getenv("GATEWAY_INTERNAL_TOKEN", default="") or os.getenv("LITELLM_MASTER_KEY")'
    ),
}

#: The legal reads of the first WS-24b fence. None may hit.
LEGACY_CLEAN = {
    "llm key alone": 'key = getattr(settings, "litellm_master_key", "")',
    "two names side by side": (
        'os.getenv("GATEWAY_INTERNAL_TOKEN", ""),\n        os.getenv("LITELLM_MASTER_KEY", ""),'
    ),
}


@pytest.mark.parametrize("name", sorted(LEGACY))
def test_each_shape_of_the_first_fence_is_still_caught(name: str) -> None:
    assert scan(LEGACY[name]), name


@pytest.mark.parametrize("name", sorted(LEGACY_CLEAN))
def test_the_legal_reads_of_the_first_fence_do_not_hit(name: str) -> None:
    assert scan(LEGACY_CLEAN[name]) == [], (name, scan(LEGACY_CLEAN[name]))


def test_no_caller_sends_the_llm_key_as_service_identity() -> None:
    """Zero hits in the tree. No known-debt set exists (PR 1765 merged).

    The gateway does not accept the LLM key as identity, so a caller that
    falls back to it sends a token that gets 401. A box that seeds the two as
    one value has no split at all.
    """
    found = []
    for p in _tree_files():
        rel = p.relative_to(ROOT).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        for shape, line in scan(text):
            found.append(f"{rel}:{line} ({shape})")
    assert not found, (
        "These lines send, seed or fall back to the LLM key as the "
        f"service-identity token. Use GATEWAY_INTERNAL_TOKEN only: {found}"
    )


# ── One reader of the internal token, one header rule (WS-24c slice 2) ──────
#
# Three rules, over every ``.py`` file under apps/ packages/ scripts/ evals/.
# Tests are not scanned.
#
# 1. ``direct``: a code reference to the token itself, the string
#    ``GATEWAY_INTERNAL_TOKEN`` or ``gateway_internal_token``, or an attribute
#    ``.gateway_internal_token``. Only the files in ``_DIRECT_ALLOWED`` may.
# 2. ``reader``: a reference to ``internal_service_token``, by name, by
#    attribute or by import. Only ``_READER_ALLOWED`` may. Every other caller
#    spreads ``internal_auth_headers()``, so it cannot send ``Bearer ``.
# 3. ``copy``: a ``def``, a ``lambda`` binding or an assignment whose name is
#    in ``_COPY_NAMES``, outside settings.py.

_ACCESSOR = "packages/acb_common/acb_common/settings.py"

#: The files that may reference the token directly, each with its reason.
_DIRECT_ALLOWED = {
    _ACCESSOR: "the one caller-side reader",
    "packages/acb_auth/acb_auth/deps.py": "the gateway verifier (_get_internal_token)",
    "packages/acb_auth/acb_auth/agent_signing.py": "redacts the value; branch-0 digest pins it",
    "packages/acb_common/acb_common/studio_residency.py":
        "names the setting in NOT_A_RECORD_PATH, a set of names, and reads no value",
    "scripts/onboarding_preflight.py": "checks the env files of a box, sends nothing",
    # Task 574. Names the setting in REQUIRED for the log line only. The value
    # comes from internal_service_token (_READER_ALLOWED), and the pin
    # test_the_startup_check_judges_the_token_through_the_one_reader below
    # goes red on a getattr read of the settings field.
    "packages/acb_auth/acb_auth/secret_check.py":
        "names the setting in REQUIRED; reads the value only through the reader",
    "scripts/_test_memory_e2e.py": "a manual e2e script, with its E2E_TOKEN override first",
    "evals/coding_engine/run.py": "the harness sets the token of the run under test",
    "evals/email_narrowing/run.py": "the harness passes the token to the agent child env",
    "evals/whatsapp_narrowing/run.py": "the harness passes the token to the agent child env",
    "evals/search_company/run.py": "the harness sends its own bearer to a live gateway",
}

#: The files that may call ``internal_service_token`` itself.
_READER_ALLOWED = {
    _ACCESSOR: "defines it, and internal_auth_headers calls it",
    "apps/services/orchestrator/orchestrator/executor.py":
        "passes the token as ctx gateway_token to write_artifact and documents",
    "packages/acb_auth/acb_auth/secret_check.py":
        "task 574: tests that the token is usable at start; never sends, logs or keeps it",
}

_TOKEN_NAMES = frozenset({"GATEWAY_INTERNAL_TOKEN", "gateway_internal_token"})
_COPY_NAMES = frozenset({"_internal_token", "internal_token", "internal_service_token"})


#: An escape that can stand for a letter, a digit, ``_`` or ``-``.
_LETTER_ESCAPE = re.compile(r"\\(?:x[2-7]|u00[2-7]|U0{6}[2-7]|N\{|[0-7]{2,3})")


def _in_parts(text: str, word: str) -> bool:
    """True when string literals of *text* can give *word* together.

    Python joins literals that stand side by side. Each part of the word then
    touches a quote: the first part before one, the last part after one, and a
    middle part on both sides. This looks for the parts alone, and not for what
    stands between them. So no comment, prefix or bracket can hide a split. It can
    say True for parts that are far apart, and then the caller parses the file.
    *text* has one kind of quote.
    """
    ends = [i for i in range(1, len(word)) if f'{word[:i]}"' in text]
    seen = set(ends)
    while ends:
        i = ends.pop()
        if f'"{word[i:]}' in text:
            return True
        more = [j for j in range(i + 1, len(word)) if j not in seen and f'"{word[i:j]}"' in text]
        seen.update(more)
        ends += more
    return False


def _may_hold(text: str, words: Iterable[str]) -> bool:
    """False when no name and no string of the Python *text* holds a word.

    A parse of each file took a minute (task 4037). The second look finds a word
    in two or more literals (``_in_parts``). It reads the letters as Python does,
    so a full-width letter hides nothing. An escape can hide a letter, so a text
    with one always gives True.
    """
    if any(word in text for word in words) or _LETTER_ESCAPE.search(text):
        return True
    plain = unicodedata.normalize("NFKC", text).replace("\\\n", "").replace("'", '"')
    return any(word in plain or _in_parts(plain, word) for word in words)


#: A word of each name that ``token_hits`` looks for.
_TOKEN_WORDS = ("internal_token", "INTERNAL_TOKEN", "internal_service_token")


def _py_modules() -> list[tuple[str, object]]:
    """(path, AST) of each code file that may hold a token name. Such a file that
    does not parse fails."""
    import ast

    out = []
    for tree in ("apps", "packages", "scripts", "evals"):
        for p in sorted((ROOT / tree).rglob("*.py")):
            if _SKIP_PARTS & set(p.parts):
                continue
            rel = p.relative_to(ROOT).as_posix()
            # utf-8-sig: deps.py starts with a BOM, and a skip would hide it.
            text = p.read_text(encoding="utf-8-sig")
            if _may_hold(text, _TOKEN_WORDS):
                out.append((rel, ast.parse(text, rel)))
    return out


def token_hits(rel: str, mod) -> list[str]:
    """Every hit of the three rules in one parsed module."""
    import ast

    docstrings = {
        id(n.body[0].value) for n in ast.walk(mod)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and n.body and isinstance(n.body[0], ast.Expr)
        and isinstance(n.body[0].value, ast.Constant)
    }
    hits = []
    for n in ast.walk(mod):
        line = getattr(n, "lineno", 0)
        if rel not in _DIRECT_ALLOWED and (
            (isinstance(n, ast.Constant) and n.value in _TOKEN_NAMES and id(n) not in docstrings)
            or (isinstance(n, ast.Attribute) and n.attr == "gateway_internal_token")
        ):
            hits.append(f"{rel}:{line} (direct)")
        if rel not in _READER_ALLOWED and (
            (isinstance(n, ast.Name) and n.id == "internal_service_token")
            or (isinstance(n, ast.Attribute) and n.attr == "internal_service_token")
            or (isinstance(n, ast.alias) and n.name == "internal_service_token")
        ):
            hits.append(f"{rel}:{line} (reader)")
        if rel != _ACCESSOR:
            names: list[str] = []
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [n.name]
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                targets = n.targets if isinstance(n, ast.Assign) else [n.target]
                names = [t.id for t in targets if isinstance(t, ast.Name)]
            if _COPY_NAMES & set(names):
                hits.append(f"{rel}:{line} (copy)")
    return hits


@pytest.mark.parametrize("source", [
    'x = "GATEWAY_INTERNAL_TOKEN"',
    'x = "GATEWAY_INTER" "NAL_TOKEN"',
    'x = ("GATEWAY_"  # it\'s a note\n  f"INTERNAL_TOKEN")',
    "x = 'GATEWAY_' \\\n  'INTERNAL_TOKEN'",
    'x = "GATEWAY_INTER\\\nNAL_TOKEN"',
    'x = ("GATEWAY_INTER"  # a \\\n  "NAL_TOKEN")',
    'x = "GATEWAY_INTER" "" f"" "NAL_TOKEN"',
    'x = "GATEWAY_INTE" "R" "NAL_TOKEN"',
    'f("#fff", "GATEWAY_INTER" "NAL_TOKEN")',
    'log("#", "GATEWAY_INTERNAL"  # the name\n    "_TOKEN")',
    "x = ('GATEWAY_INTE'\"R\" R'NAL_'\n\"TOKEN\")",
    'x = "GATEWAY_INTERN\\x41L_TOKEN"',
    "x = internal_service_token()",
    "x = s.gateway_internal_token",
    "x = s.gateway_i\uff4eternal_token",
    'x = "GATEWAY\\x5fINTERNAL_TOKEN"',
    'x = "GATEWAY\\137INTERNAL_TOKEN"',
    'x = "GATEWAY\\N{LOW LINE}INTERNAL_TOKEN"',
])
def test_the_word_check_sees_each_string_that_python_sees(source: str) -> None:
    """Task 4037. ``_may_hold`` skips the parse, so it must miss no form."""
    import ast

    assert token_hits("apps/x.py", ast.parse(source)), "the sample is no hit"
    assert _may_hold(source, _TOKEN_WORDS)
    assert not _may_hold('x = "GATEWAY" + key("NAL_TOKEN")\n', _TOKEN_WORDS)


@pytest.mark.parametrize("name", [
    "litellm_master_key", "LITELLM_MASTER_KEY", "llm_api_key", "LLM_API_KEY", "LITELLM_KEY",
    "_get_llm_api_token",
])
def test_the_word_check_knows_each_name_of_the_llm_key(name: str) -> None:
    read = f"{name}()" if name.startswith("_") else f"settings.{name}"
    assert ("seed", 1) in scan(f"internal_token = {read}\n")


def test_the_word_check_sees_a_placeholder_in_two_parts() -> None:
    value = "change-me-dev-only"
    assert placeholder_hits("apps/x.py", 'K = "change-me" "-dev-only"\n', frozenset({value})) == [(1, value)]


def test_no_copy_of_the_internal_token_reader() -> None:
    """R7. One reader: ``acb_common.settings.internal_service_token``.

    Ten copies of ``_internal_token`` each held the same rule, and WS-24b had
    to edit all ten. Mutations, each red: an inline
    ``get_settings().gateway_internal_token``, a ``lambda`` or an assignment
    named ``_internal_token``, a renamed ``def`` that calls the reader,
    ``"Bearer " + internal_service_token()``, and an import alias of it.
    """
    found = [h for rel, mod in _py_modules() for h in token_hits(rel, mod)]
    assert found == [], (
        "Send internal_auth_headers(). Do not read the token or copy the "
        f"reader: {found}"
    )


def test_the_startup_check_judges_the_token_through_the_one_reader(monkeypatch) -> None:
    """Task 574. ``secret_check.py`` is on both allow lists, so the AST rule
    cannot see a read through ``getattr(settings, need.setting)``. This pin
    can: the env holds a good token and the settings field is empty. The one
    reader reads the env first, like the gateway verifier, so the check must
    find the token usable. A settings read finds it empty and names it.
    """
    from acb_auth.secret_check import unusable_secrets
    from acb_common import settings as settings_mod
    from acb_common.settings import Settings

    field_empty = Settings(_env_file=None, acb_env="prod", gateway_internal_token="")
    monkeypatch.setattr(settings_mod, "get_settings", lambda: field_empty)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "env-token-read-first-5b7d9f1a3c")
    assert "gateway_internal_token" not in unusable_secrets("gateway", field_empty)
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", "")
    assert "gateway_internal_token" in unusable_secrets("gateway", field_empty)

    # The allow entries cover one name and one reader, and nothing more. A
    # second read, such as os.getenv("GATEWAY_INTERNAL_TOKEN"), adds a hit.
    import ast

    rel = "packages/acb_auth/acb_auth/secret_check.py"
    mod = ast.parse((ROOT / rel).read_text(encoding="utf-8-sig"), rel)
    hits = token_hits("packages/acb_auth/acb_auth/on_no_list.py", mod)
    kinds = sorted(h.rsplit(" ", 1)[1] for h in hits)
    # The Need name, the import of the reader, and its one call.
    assert kinds == ["(direct)", "(reader)", "(reader)"], hits


def test_each_allowed_file_exists() -> None:
    """A stale allow-list entry hides nothing today, and a new file could take
    the path tomorrow."""
    for rel in {**_DIRECT_ALLOWED, **_READER_ALLOWED}:
        assert (ROOT / rel).is_file(), rel


#: Each sample is one shape of the six verifier mutations. Each must hit.
COPY_SAMPLES = {
    "inline settings read": 'h = {"Authorization": f"Bearer {get_settings().gateway_internal_token}"}\n',
    "lambda": '_internal_token = lambda: os.environ.get("X", "")\n',
    "assignment": 'internal_token = os.environ.get("GATEWAY_INTERNAL_TOKEN", "")\n',
    "renamed def": "def _svc_token():\n    return internal_service_token()\n",
    "concatenation": 'h = {"Authorization": "Bearer " + internal_service_token()}\n',
    "alias": "from acb_common.settings import internal_service_token as _t\n",
    "settings getattr": 'tok = getattr(s, "gateway_internal_token", "")\n',
}


@pytest.mark.parametrize("name", sorted(COPY_SAMPLES))
def test_each_copy_shape_is_caught(name: str) -> None:
    import ast

    rel = "apps/agents/agent-x/agents.py"
    assert token_hits(rel, ast.parse(COPY_SAMPLES[name])), name


def test_the_header_helper_is_not_a_hit() -> None:
    import ast

    text = (
        '"""Reads GATEWAY_INTERNAL_TOKEN through the seam."""\n'
        "from acb_common.settings import internal_auth_headers\n"
        'h = {**internal_auth_headers(), "X-User-Email": user}\n'
    )
    assert token_hits("apps/agents/agent-x/agents.py", ast.parse(text)) == []


@pytest.mark.parametrize(("token", "want"), [("", None), ("tok-ctx", "Bearer tok-ctx")])
async def test_the_artifact_notify_sends_no_empty_bearer(token, want, monkeypatch) -> None:
    """``write_artifact._notify`` takes the run's ``gateway_token`` from ctx.
    An empty one sends no ``Authorization`` header (WS-24c)."""
    import importlib

    import httpx

    # The package exports a function of the same name, so import the module.
    wa = importlib.import_module("acb_skills.write_artifact")
    sent: list[dict] = []

    class _Client:
        def __init__(self, **_kw): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return False
        async def patch(self, _url, **kw): sent.append(kw["headers"])
        async def post(self, _url, **kw): sent.append(kw["headers"])

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    await wa._notify(session_id="s1", workspace_root="/w", artifact={"path": "a.md"},
                     gateway_url="http://gw", gateway_token=token)
    assert sent, "the notify made no gateway call"
    assert all(h.get("Authorization") == want for h in sent), sent


def test_the_accessor_reads_the_token_and_never_the_llm_key(
    unprovisioned, monkeypatch
) -> None:
    from acb_common.settings import internal_service_token

    assert internal_service_token() == ""
    monkeypatch.setattr(unprovisioned, "gateway_internal_token", " from-settings ")
    assert internal_service_token() == "from-settings"
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", IDENTITY)
    assert internal_service_token() == IDENTITY


def test_the_accessor_sends_what_the_gateway_checks(split_tokens) -> None:
    from acb_common.settings import internal_service_token

    assert internal_service_token() == _get_internal_token() == IDENTITY


def test_an_empty_token_sends_no_authorization_header(unprovisioned) -> None:
    """``Bearer `` with no token is an illegal header value in httpx."""
    from acb_common.settings import internal_auth_headers

    assert internal_auth_headers() == {}


def test_a_set_token_sends_its_bearer(split_tokens) -> None:
    from acb_common.settings import internal_auth_headers

    assert internal_auth_headers() == {"Authorization": f"Bearer {IDENTITY}"}


def test_no_header_gets_a_clean_401_from_the_gateway(unprovisioned) -> None:
    """The call leaves with no header, and the identity route answers 401.

    The wire layer of httpx (h11) refuses the old ``Bearer `` header with
    ``LocalProtocolError``, so the caller crashed before any answer came.
    """
    import h11
    from acb_common.settings import internal_auth_headers

    def _send(headers: dict[str, str]) -> None:
        h11.Connection(h11.CLIENT).send(h11.Request(
            method="GET", target="/identity",
            headers=[("Host", "gw"), *headers.items()]))

    with pytest.raises(h11.LocalProtocolError):
        _send({"Authorization": "Bearer "})
    _send(internal_auth_headers())
    assert _client().get("/identity", headers=internal_auth_headers()).status_code == 401


# ── No placeholder key as a code default (task 3847) ────────────────────────
#
# ``write_artifact`` and ``documents`` read ``ctx.get("gateway_token",
# "sk-local-dev-change-me")``. That literal is the dev ``LITELLM_MASTER_KEY``
# of ``.env.example``. A ctx with no token sent the LLM key as the service
# identity, and the regexes above cannot see a literal. Two rules, over the
# code trees (tests and docs are not scanned):
#
# 1. ``literal``: the dev LLM key value, anywhere in the raw text of a file.
# 2. ``placeholder``: the value of a ``*_KEY``, ``*_TOKEN`` or ``*_SECRET``
#    line of ``.env.example`` as a whole token. In a ``.py`` file the scan
#    reads the AST string constants, so ``"Bearer <value>"`` is a hit, and a
#    docstring does not count. In another file it reads the raw text.
#
# The scan reads ``_PLACEHOLDER_TREES``, the ``*.py`` files of the repo root
# and the config files of each workbench app (``_PLACEHOLDER_GLOBS``).
#
# ``_PLACEHOLDER_ALLOWED`` holds each (file, value) that may stay, with the
# EXACT count of lines that hit and the reason. One more line in an allowed
# file is red, and so is one less. So a second default in ``settings.py``
# cannot hide behind the first one.
#
# Out of scope, by name (deferred):
# * ``.github/`` workflows. ``skill-eval.yml`` falls back to the dev LLM key.
# * ``.gitleaks.toml``. It lists the two values as known public defaults.
# * ``*_PASSWORD`` names such as ``POSTGRES_PASSWORD``. The key pattern does
#   not match them.
# * ``gateway/routes/oauth.py`` falls back to ``"change-me"``, which is not a
#   value of ``.env.example``.

_ENV_EXAMPLE = ROOT / ".env.example"
_KEYLIKE = re.compile(r"^[A-Z][A-Z0-9_]*_(?:KEY|TOKEN|SECRET)$")
_PLACEHOLDER_TREES = (*(t for t in _TREES if not t.startswith("tests")), "infra")
_PLACEHOLDER_SUFFIXES = _SUFFIXES | {".yml", ".yaml", ".toml", ".json"}
_PLACEHOLDER_GLOBS = ("*.py", "workbench/*/*.config.*")
#: The value of ``LITELLM_MASTER_KEY`` in ``.env.example``.
_DEV_LLM_KEY = "sk-local-dev-change-me"

#: (file, value) -> (the exact count of lines that hit, the reason).
_PLACEHOLDER_ALLOWED = {
    ("packages/acb_common/acb_common/settings.py", "change-me-dev-only"): (1,
        "the gateway_session_secret default. member_proof (with v1_compat), "
        "attribution, agent_paths and the email signer refuse it through "
        "PUBLIC_DEFAULT_SECRETS. whatsapp_channel/acts.py code_hash uses it "
        "raw, and task 3854 repairs that"),
    ("packages/acb_auth/acb_auth/member_proof.py", "change-me-dev-only"): (1,
        "PUBLIC_DEFAULT_SECRETS, the deny set that refuses the public default"),
    ("packages/acb_auth/acb_auth/member_proof.py", _DEV_LLM_KEY): (2,
        "PUBLIC_DEFAULT_SECRETS refuses the dev LLM key as a secret, and its "
        "comment names the value. Neither line sends it"),
    ("evals/_runner.py", _DEV_LLM_KEY): (1,
        "a /v1 eval client. The LLM key is a legal /v1 bearer, and it never "
        "goes to an identity route"),
    # The four scripts below send the literal as a bearer to identity routes
    # of the gateway. The gateway refuses the LLM key as an identity since
    # WS-24b, so the literal opens nothing, and the script gets 401. They
    # stay until each one reads its bearer from the env only.
    ("scripts/feature_check.py", _DEV_LLM_KEY): (2,
        "an operator smoke check that runs on the box, with X-User-Email and "
        "X-User-Role. CC_AUTH_TOKEN overrides the literal. Its docstring names "
        "the literal too"),
    ("scripts/run_chat_tests.sh", _DEV_LLM_KEY): (1,
        "runs tests/integration/test_chat_features.py on the box and exports "
        "the literal as CC_AUTH_TOKEN"),
    ("scripts/test_chat.py", _DEV_LLM_KEY): (1,
        "a manual POST to a local /copilot/chat, with X-User-Email"),
    ("scripts/_audit_ui.py", _DEV_LLM_KEY): (1,
        "a manual audit of local gateway and UI routes. It sends only the "
        "Authorization header"),
}


def env_placeholders(text: str) -> dict[str, str]:
    """``{name: value}`` of each non-empty key-like line of an env file.

    A commented line does not count, and an inline `` #`` comment goes.
    """
    out = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.removeprefix("export ").strip()
        value = re.sub(r"\s+#.*$", "", value).strip().strip("\"'")
        if _KEYLIKE.match(name) and value:
            out[name] = value
    return out


def _placeholder_values() -> frozenset[str]:
    return frozenset(env_placeholders(_ENV_EXAMPLE.read_text(encoding="utf-8")).values())


def placeholder_hits(rel: str, text: str, values: frozenset[str]) -> list[tuple[int, str]]:
    """Every (line, value) hit of the two rules in one file."""
    import ast

    hits: set[tuple[int, str]] = set()
    for n, line in enumerate(text.splitlines(), 1):
        if _DEV_LLM_KEY in line:
            hits.add((n, _DEV_LLM_KEY))
    if rel.endswith(".py"):
        if not _may_hold(text, values):
            return sorted(hits)
        mod = ast.parse(text, rel)
        docstrings = {
            id(n.body[0].value) for n in ast.walk(mod)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.body and isinstance(n.body[0], ast.Expr)
            and isinstance(n.body[0].value, ast.Constant)
        }
        for node in ast.walk(mod):
            if (isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in docstrings):
                for value in values:
                    if _token_rx(value).search(node.value):
                        hits.add((node.lineno, value))
    else:
        for value in (v for v in values if v in text):
            for m in _token_rx(value).finditer(text):
                hits.add((text.count("\n", 0, m.start()) + 1, value))
    return sorted(hits)


@functools.cache
def _token_rx(value: str) -> re.Pattern[str]:
    """*value* as a whole token. ``${X:-value}`` and ``Bearer value`` are
    hits, and ``x-value`` and ``value-2`` are other names."""
    return re.compile(rf"(?<![\w.])(?<!\w-){re.escape(value)}(?![\w.-])")


def _placeholder_files() -> list[Path]:
    out = [p for g in _PLACEHOLDER_GLOBS for p in ROOT.glob(g) if p.is_file()]
    for tree in _PLACEHOLDER_TREES:
        base = ROOT / tree
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if (p.suffix in _PLACEHOLDER_SUFFIXES and p.is_file()
                    and not _SKIP_PARTS & set(p.parts)):
                out.append(p)
    return sorted(set(out))


@functools.cache
def _tree_placeholder_hits() -> tuple[tuple[str, int, str], ...]:
    values = _placeholder_values()
    found = []
    for p in _placeholder_files():
        rel = p.relative_to(ROOT).as_posix()
        text = p.read_text(encoding="utf-8-sig", errors="replace")
        found += [(rel, line, value) for line, value in placeholder_hits(rel, text, values)]
    return tuple(found)


def test_the_env_example_parse_finds_the_dev_llm_key() -> None:
    """An empty parse must not let rule 2 pass with nothing to look for."""
    got = env_placeholders(_ENV_EXAMPLE.read_text(encoding="utf-8"))
    assert got.get("LITELLM_MASTER_KEY") == _DEV_LLM_KEY, got
    assert not any(name.endswith("TOKENS") for name in got), got


def test_the_env_parse_reads_only_key_like_lines() -> None:
    text = (
        "A_API_KEY=sk-a\n"
        "#B_TOKEN=commented\n"
        "C_SECRET='quoted' # note\n"
        "export D_TOKEN=exported\n"
        "MAX_OUTPUT_TOKENS=32000\n"
        "E_KEY=\n"
        "PLAIN=value\n"
    )
    assert env_placeholders(text) == {
        "A_API_KEY": "sk-a", "C_SECRET": "quoted", "D_TOKEN": "exported",
    }


#: Each sample must hit. ``values`` is the set that the test passes in.
PLACEHOLDER_SAMPLES = {
    "ctx default": ("a.py", 'tok = ctx.get("gateway_token", "sk-local-dev-change-me")\n'),
    "bearer string": ("a.py", 'h = {"Authorization": "Bearer sk-local-dev-change-me"}\n'),
    "comment": ("a.py", "# falls back to sk-local-dev-change-me\n"),
    "arg default": ("a.py", 'def f(secret="change-me-dev-only"):\n    return secret\n'),
    "getenv default": ("a.py", 'k = os.getenv("X_SECRET", "change-me-dev-only")\n'),
    "ts nullish": ("a.ts", 'const k = process.env.K ?? "change-me-dev-only";\n'),
    "shell default": ("a.sh", 'KEY="${SESSION_SECRET:-change-me-dev-only}"\n'),
    "bearer in a py string": ("a.py", 'h = {"Authorization": "Bearer change-me-dev-only"}\n'),
    "class field": ("a.py", 'class S:\n    plant_secret: str = "change-me-dev-only"\n'),
}

#: Each sample must not hit.
PLACEHOLDER_CLEAN = {
    "empty default": ("a.py", 'tok = ctx.get("gateway_token") or ""\n'),
    "other value": ("a.py", 'secret = getattr(s, "gateway_session_secret", "change-me")\n'),
    "docstring": ("a.py", 'def f():\n    """Refuses change-me-dev-only."""\n'),
    "longer name": ("a.ts", 'const k = "change-me-dev-only-2";\n'),
    "prefixed name": ("a.ts", 'const k = "my-change-me-dev-only";\n'),
    "prefixed in a py string": ("a.py", 'k = "my-change-me-dev-only"\n'),
}

_SAMPLE_VALUES = frozenset({_DEV_LLM_KEY, "change-me-dev-only"})


@pytest.mark.parametrize("name", sorted(PLACEHOLDER_SAMPLES))
def test_each_placeholder_shape_is_caught(name: str) -> None:
    rel, text = PLACEHOLDER_SAMPLES[name]
    assert placeholder_hits(rel, text, _SAMPLE_VALUES), name


@pytest.mark.parametrize("name", sorted(PLACEHOLDER_CLEAN))
def test_a_clean_shape_is_not_a_placeholder_hit(name: str) -> None:
    rel, text = PLACEHOLDER_CLEAN[name]
    assert placeholder_hits(rel, text, _SAMPLE_VALUES) == [], name


def test_no_code_uses_a_placeholder_key_as_a_default() -> None:
    """R7 (task 3847). No ``.env.example`` placeholder key in the code trees.

    Mutations, each red: the literal default put back at one site of
    ``write_artifact.py``, the dev LLM key planted in another module, a
    second default in ``settings.py``, a plant in the root ``agents.py`` and
    in ``next.config.ts``, and ``"Bearer change-me-dev-only"`` in a module.
    """
    from collections import Counter

    hits = _tree_placeholder_hits()
    counts = Counter((rel, value) for rel, _line, value in hits)
    found = [
        f"{rel}:{line} ({value})" for rel, line, value in hits
        if (rel, value) not in _PLACEHOLDER_ALLOWED
    ]
    found += [
        f"{rel} holds {counts[(rel, value)]} lines of {value}, and {want} may stay"
        for (rel, value), (want, _why) in _PLACEHOLDER_ALLOWED.items()
        if counts[(rel, value)] > want
    ]
    assert found == [], (
        "These lines hold a placeholder key from .env.example. A missing "
        "token sends no Authorization header, never a fallback key. Send "
        f"internal_auth_headers() for a service call: {found}"
    )


def test_each_placeholder_allowance_still_hits() -> None:
    """A stale allowance hides nothing today, and hides a new hit tomorrow.
    A count that is too high would let a new line in that file stay green."""
    from collections import Counter

    counts = Counter((rel, value) for rel, _line, value in _tree_placeholder_hits())
    stale = sorted(
        f"{rel} ({value}): {counts[(rel, value)]} lines, {want} allowed"
        for (rel, value), (want, _why) in _PLACEHOLDER_ALLOWED.items()
        if counts[(rel, value)] < want
    )
    assert stale == [], stale


def test_the_scan_reads_the_root_and_the_workbench_configs() -> None:
    files = {p.relative_to(ROOT).as_posix() for p in _placeholder_files()}
    assert "agents.py" in files
    assert "workbench/control_plane/next.config.ts" in files


# The behaviour of each site that read the literal default. A ctx with no
# ``gateway_token`` must send no Authorization header, and no LLM key.

@pytest.fixture
def gateway_calls(monkeypatch):
    """The headers of each call that ``_notify`` makes, with no network."""
    import importlib

    import httpx

    wa = importlib.import_module("acb_skills.write_artifact")
    sent: list[dict] = []

    class _Client:
        def __init__(self, **_kw): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return False
        async def patch(self, _url, **kw): sent.append(dict(kw["headers"]))
        async def post(self, _url, **kw): sent.append(dict(kw["headers"]))

    async def _no_mirror(*_a, **_kw):
        return None

    monkeypatch.setattr(httpx, "AsyncClient", _Client)
    monkeypatch.setattr(wa, "mirror_to_blob_store", _no_mirror)
    return sent


async def _settle(before: set) -> None:
    """Wait for the tasks that the site spawned, and for their own tasks.

    A task that was there before the site ran is not waited for.
    """
    import asyncio

    for _ in range(10):
        rest = [t for t in asyncio.all_tasks() - before if not t.done()]
        rest = [t for t in rest if t is not asyncio.current_task()]
        if not rest:
            return
        await asyncio.wait(rest, timeout=5)


def _run_ctx(workspace: Path, token: str | None) -> dict:
    ctx = {"session_id": "s-3847", "agent_name": "agent-x", "run_id": "r-3847",
           "workspace_root": str(workspace), "instance": "", "member": "",
           "gateway_url": "http://gw"}
    if token is not None:
        ctx["gateway_token"] = token
    return ctx


async def _site_announce_file(wa, tmp: Path) -> None:
    assert wa.announce_file("outputs/a.md", 2, "ab") is not None


async def _site_deliver(wa, tmp: Path) -> None:
    dest = {"workspace_root": str(tmp / "chat"), "session_id": "s-chat"}
    (tmp / "chat").mkdir()
    out = await wa._deliver(wa.artifact_context(), dest, "outputs/a.md", b"hi",
                            overwrite=False)
    assert "error" not in out, out


async def _site_write_artifact(wa, tmp: Path) -> None:
    out = await wa.write_artifact("outputs/a.md", "hi")
    assert "error" not in out, out


async def _site_share_artifact(wa, tmp: Path) -> None:
    (tmp / "outputs").mkdir()
    (tmp / "outputs" / "a.md").write_text("hi", encoding="utf-8")
    out = await wa.share_artifact("outputs/a.md")
    assert "error" not in out, out


async def _site_documents_announce(wa, tmp: Path) -> None:
    from acb_skills import documents

    dest = {"workspace_root": str(tmp), "session_id": "s-3847"}
    file = {"path": "outputs/a.md", "size": 2, "sha256": "ab", "mime_type": "text/markdown"}
    documents._announce(wa.artifact_context(), dest, file)


_SITES = {
    "write_artifact.announce_file": _site_announce_file,
    "write_artifact._deliver": _site_deliver,
    "write_artifact.write_artifact": _site_write_artifact,
    "write_artifact.share_artifact": _site_share_artifact,
    "documents._announce": _site_documents_announce,
}


@pytest.mark.parametrize("site", sorted(_SITES))
@pytest.mark.parametrize(("token", "want"), [(None, None), ("tok-svc", "Bearer tok-svc")])
async def test_a_site_sends_no_llm_key_when_ctx_has_no_token(
    site, token, want, gateway_calls, tmp_path, monkeypatch,
) -> None:
    """No token in ctx: no Authorization header, and no LLM key in any header.
    A token in ctx: its exact bearer, so a site that drops it goes red."""
    import asyncio
    import importlib

    wa = importlib.import_module("acb_skills.write_artifact")
    monkeypatch.setenv("GATEWAY_INTERNAL_TOKEN", IDENTITY)  # the ctx alone decides
    with wa.artifact_context_scope():
        wa.bind_artifact_context(**_run_ctx(tmp_path, token))
        before = asyncio.all_tasks()
        await _SITES[site](wa, tmp_path)
        await _settle(before)
    assert gateway_calls, f"{site} made no gateway call"
    assert all(h.get("Authorization") == want for h in gateway_calls), gateway_calls
    assert not any(_DEV_LLM_KEY in v or LLM_KEY in v
                   for h in gateway_calls for v in h.values()), gateway_calls


# ── The guards ──────────────────────────────────────────────────────────────

def _client() -> TestClient:
    from fastapi import Depends

    app = FastAPI()

    @app.get("/identity", dependencies=[Depends(require_internal_auth)])
    async def _identity() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/v1/models", dependencies=[Depends(require_llm_api_auth)])
    async def _v1() -> dict[str, bool]:
        return {"ok": True}

    return TestClient(app)


def test_llm_key_does_not_open_identity_routes(split_tokens) -> None:
    """The headline fix: an agent's key is not a platform credential."""
    res = _client().get("/identity", headers={"Authorization": f"Bearer {LLM_KEY}"})
    assert res.status_code == 401


def test_identity_token_opens_identity_routes(split_tokens) -> None:
    res = _client().get("/identity", headers={"Authorization": f"Bearer {IDENTITY}"})
    assert res.status_code == 200


def test_v1_accepts_the_llm_key(split_tokens) -> None:
    """Agents route completions with it, so /v1 must keep working."""
    res = _client().get("/v1/models", headers={"Authorization": f"Bearer {LLM_KEY}"})
    assert res.status_code == 200


def test_v1_also_accepts_the_identity_token(split_tokens) -> None:
    """The Next.js server and internal jobs route completions too."""
    res = _client().get("/v1/models", headers={"Authorization": f"Bearer {IDENTITY}"})
    assert res.status_code == 200


def test_v1_rejects_an_unknown_token(split_tokens) -> None:
    res = _client().get("/v1/models", headers={"Authorization": "Bearer nope"})
    assert res.status_code == 401


def test_both_routes_reject_a_missing_header(split_tokens) -> None:
    client = _client()
    assert client.get("/identity").status_code == 401
    assert client.get("/v1/models").status_code == 401


# ── The BYOK clients must not carry identity ────────────────────────────────

def test_llm_api_key_accessor_never_returns_the_identity_token(
    split_tokens, monkeypatch
) -> None:
    """`settings.llm_api_key` is what every /v1 client is pointed at."""
    from acb_common import Settings

    settings = Settings(
        litellm_master_key=LLM_KEY, gateway_internal_token=IDENTITY
    )
    assert settings.llm_api_key == LLM_KEY
    assert settings.llm_api_key != settings.gateway_internal_token


def test_no_v1_client_reads_the_identity_token() -> None:
    """Guards against a regression re-introducing the escalation.

    Every module that builds a `/v1` provider config must resolve its key from
    `llm_api_key`. Modules calling gateway *business* APIs still legitimately
    use `gateway_internal_token` and are excluded by name.
    """
    import pathlib

    v1_client_modules = [
        "apps/services/orchestrator/orchestrator/agents.py",
        "apps/services/orchestrator/orchestrator/_model_resolution.py",
        "apps/services/orchestrator/orchestrator/code_session.py",
        "apps/services/orchestrator/orchestrator/mutation.py",
    ]
    root = pathlib.Path(__file__).resolve().parents[2]
    for rel in v1_client_modules:
        source = (root / rel).read_text(encoding="utf-8")
        offending = [
            line.strip()
            for line in source.split("\n")
            if "gateway_internal_token" in line and not line.strip().startswith("#")
        ]
        assert not offending, (
            f"{rel} resolves gateway_internal_token for a /v1 client: {offending}. "
            f"Use settings.llm_api_key — the identity token must not reach "
            f"model-authored code."
        )


# ── Webhook signing ─────────────────────────────────────────────────────────

BODY = b'{"event_type":"taskCreated","payload":{}}'


def _sign(secret: str, body: bytes = BODY) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_webhook_accepts_a_valid_signature(monkeypatch) -> None:
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "wh-secret")
    verify_webhook_signature("clickup", BODY, _sign("wh-secret"))  # must not raise


def test_webhook_accepts_a_bare_hex_signature(monkeypatch) -> None:
    """The `sha256=` prefix is conventional, not required."""
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "wh-secret")
    bare = _sign("wh-secret").removeprefix("sha256=")
    verify_webhook_signature("clickup", BODY, bare)


def test_webhook_rejects_a_wrong_signature(monkeypatch) -> None:
    from fastapi import HTTPException
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "wh-secret")
    with pytest.raises(HTTPException) as exc:
        verify_webhook_signature("clickup", BODY, _sign("wrong-secret"))
    assert exc.value.status_code == 401


def test_webhook_rejects_a_tampered_body(monkeypatch) -> None:
    from fastapi import HTTPException
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "wh-secret")
    signature = _sign("wh-secret")
    with pytest.raises(HTTPException) as exc:
        verify_webhook_signature("clickup", b'{"event_type":"evil"}', signature)
    assert exc.value.status_code == 401


def test_webhook_rejects_a_missing_signature(monkeypatch) -> None:
    from fastapi import HTTPException
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "wh-secret")
    with pytest.raises(HTTPException) as exc:
        verify_webhook_signature("clickup", BODY, None)
    assert exc.value.status_code == 401


def test_webhook_fails_closed_when_unconfigured(monkeypatch) -> None:
    """No secret means the endpoint is shut, not open.

    This endpoint starts an agent run and is internet-reachable, so an
    implicit allow would leave the hole this change exists to close.
    """
    from fastapi import HTTPException
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.delenv("AGENT_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("AGENT_WEBHOOK_SECRET_CLICKUP", raising=False)
    with pytest.raises(HTTPException) as exc:
        verify_webhook_signature("clickup", BODY, _sign("anything"))
    assert exc.value.status_code == 503
    assert "AGENT_WEBHOOK_SECRET" in exc.value.detail


def test_per_source_secret_overrides_the_global(monkeypatch) -> None:
    """One leaked integration must not authorise every agent on the platform."""
    from fastapi import HTTPException
    from gateway.routes.agent import verify_webhook_signature

    monkeypatch.setenv("AGENT_WEBHOOK_SECRET", "global-secret")
    monkeypatch.setenv("AGENT_WEBHOOK_SECRET_CLICKUP", "clickup-secret")

    verify_webhook_signature("clickup", BODY, _sign("clickup-secret"))
    # The global secret no longer works for this source...
    with pytest.raises(HTTPException):
        verify_webhook_signature("clickup", BODY, _sign("global-secret"))
    # ...but still does for a source with no override.
    verify_webhook_signature("zoho", BODY, _sign("global-secret"))


def test_source_name_is_normalised_for_the_env_lookup(monkeypatch) -> None:
    """`zoho-crm` → AGENT_WEBHOOK_SECRET_ZOHO_CRM (dashes are not env-safe)."""
    monkeypatch.setenv("AGENT_WEBHOOK_SECRET_ZOHO_CRM", "zoho-secret")
    from gateway.routes.agent import verify_webhook_signature

    verify_webhook_signature("zoho-crm", BODY, _sign("zoho-secret"))
