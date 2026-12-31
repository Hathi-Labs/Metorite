"""MT-1c / H2 — the request path binds its tenant once, centrally.

`saas_multitenancy_handover.md` H2: *"Add `bind_tenant(user.organization_id)`
in the gateway middleware / the app-wide dependency that already resolves
`UserContext`, and release it after the response. Then the 561 sites need no
tenant argument at all."*

The claims pinned here are the ones a refactor could silently lose:

* resolving an authenticated identity BINDS the tenant contextvar — this is
  what lets every converted `tenant_session()` call site take no argument;
* the tenant comes from the `app_user` row (`resolve_identity`), NEVER from a
  header the caller controls (R11) — asserted by construction: the fake
  resolver ignores the asserted role header entirely;
* an identity with no organization binds NOTHING, so a converted handler fails
  closed with `TenantUnbound` instead of defaulting to "the usual tenant";
* the `system:internal` service identity binds nothing — jobs bind their own
  tenant explicitly (H4) or fail closed;
* the gateway middleware opens a fresh scope per request and releases it after
  the response, so a binding cannot leak from one request into the next even
  on a server that reuses one task for sequential requests.

Hermetic: `resolve_access` / `resolve_identity` are monkeypatched; no DB.
"""

from __future__ import annotations

import pytest
from acb_common.db import bind_tenant, clear_tenant, current_tenant, release_tenant

import acb_auth.deps as deps
from acb_auth.permissions import NO_ACCESS

ORG = "11111111-1111-1111-1111-111111111111"


@pytest.fixture(autouse=True)
def _fresh_scope():
    """Every test runs in its own empty tenant scope, released afterwards."""
    token = clear_tenant()
    yield
    release_tenant(token)


@pytest.fixture
def identity(monkeypatch: pytest.MonkeyPatch):
    """Resolve every email to (user-id, ORG) without a database."""
    async def fake_access(email, legacy_role=None, record_request=False):
        return NO_ACCESS

    async def fake_identity(email):
        return ("22222222-2222-2222-2222-222222222222", ORG)

    monkeypatch.setattr(deps, "resolve_access", fake_access)
    monkeypatch.setattr(deps, "resolve_identity", fake_identity)
    monkeypatch.setattr(deps, "_get_internal_token", lambda: "tok")


async def test_an_authenticated_request_binds_its_organization(identity):
    user = await deps.get_current_user(
        x_user_email="priya@fracktal.in",
        x_user_role="employee",
        authorization="Bearer tok",
    )
    assert user.organization_id == ORG
    assert current_tenant() == ORG


async def test_the_tenant_comes_from_identity_resolution_not_the_caller(identity):
    """R11 by construction: the resolver saw only the email; the asserted role
    header (the only other caller-controlled input) cannot steer the tenant."""
    await deps.get_current_user(
        x_user_email="priya@fracktal.in",
        x_user_role="executive",
        authorization="Bearer tok",
    )
    assert current_tenant() == ORG


async def test_an_unresolved_identity_binds_nothing(monkeypatch):
    async def fake_access(email, legacy_role=None, record_request=False):
        return NO_ACCESS

    async def fake_identity(email):
        return (None, None)

    monkeypatch.setattr(deps, "resolve_access", fake_access)
    monkeypatch.setattr(deps, "resolve_identity", fake_identity)
    monkeypatch.setattr(deps, "_get_internal_token", lambda: "tok")

    user = await deps.get_current_user(
        x_user_email="stranger@fracktal.in",
        x_user_role="employee",
        authorization="Bearer tok",
    )
    assert user.organization_id is None
    assert current_tenant() is None


async def test_the_service_identity_binds_nothing(identity):
    """`system:internal` has no organization. A job that needs one binds it
    explicitly from its own record (H4) — never inherits an ambient one."""
    user = await deps.get_current_user(authorization="Bearer tok")
    assert user.email == "system:internal"
    assert current_tenant() is None


async def test_the_middleware_scope_does_not_leak_across_requests(identity):
    """Two sequential requests in ONE task: the second starts empty even
    though the first bound a tenant and never explicitly unbound it."""
    from gateway.main import TenantScopeMiddleware

    seen: list[str | None] = []

    async def app(scope, receive, send):
        seen.append(current_tenant())
        bind_tenant(ORG)  # what _with_resolved_access does mid-request

    mw = TenantScopeMiddleware(app)
    http = {"type": "http"}
    await mw(http, None, None)
    await mw(http, None, None)
    assert seen == [None, None]
    assert current_tenant() is None


def test_a_workspace_host_header_cannot_steer_the_tenant(identity):
    """WS-29 **MT-1f slice 1, done-when 7** — the tenant binding is UNMOVED.

    MT-1f gives every tenant a hostname, which makes ``Host`` the most plausible
    place for a tenant claim to grow: it looks like infrastructure rather than
    input, and a header that says ``acme`` in front of a request that says
    ``globex`` is the one-line cross-tenant read §1.5's binding rule forbids by
    name. **A ``Host`` header is request input**, so R11 applies to it exactly as
    it applies to ``X-Organization-Id``: the acting tenant comes from the
    authenticated identity and from nowhere else.

    The proxy's subdomain check (`workbench/control_plane/src/proxy.ts`) decides
    which hostname a person should be LOOKING at; it never decides what they may
    see. This is the assertion that keeps those two apart.

    Driven through a REAL request rather than a direct call, because the direct
    call cannot express the hazard — the header has to actually be on the wire.
    Sync (not ``async def``) on purpose: ``TestClient`` runs its own loop and
    cannot be driven from inside one.

    Mutation, measured: give ``get_current_user`` an
    ``x_forwarded_host``/``Host`` parameter and bind from its label, and
    ``seen == [ORG]`` goes red with the host's org instead.
    """
    from fastapi import Depends, FastAPI
    from fastapi.testclient import TestClient
    from gateway.main import TenantScopeMiddleware

    seen: list[str | None] = []

    app = FastAPI()
    app.add_middleware(TenantScopeMiddleware)

    @app.get("/whoami")
    async def whoami(user=Depends(deps.get_current_user)):
        # Captured INSIDE the request: the middleware releases the scope on the
        # way out, so an assertion afterwards would see None either way.
        seen.append(current_tenant())
        return {"org": user.organization_id}

    with TestClient(app) as client:
        answer = client.get(
            "/whoami",
            headers={
                "Host": "other-org.metorite.com",
                "X-User-Email": "priya@fracktal.in",
                "X-User-Role": "employee",
                "Authorization": "Bearer tok",
            },
        )

    assert answer.status_code == 200
    # The identity's organization, not the hostname's.
    assert answer.json()["org"] == ORG
    assert seen == [ORG]


def test_the_dependency_takes_no_host_derived_input_at_all(identity):
    """The same claim by construction, so it cannot be satisfied by a lookup
    that happens to agree today.

    ``get_current_user`` is the ONE place a request binds its tenant (H2).

    ⚠️ **The signature widened on purpose (WS-55 EA-3a, 2026-10-12).** Until
    then this test pinned the parameters to three headers and banned a
    ``request`` parameter, so a host could not be read without widening the
    signature here first. Branch 0 of ``get_current_user``, the signed request
    of the MCP edge, needs the ``Request``: its method, its matched route, its
    path and query and four ``X-Agent-*`` headers (``external_agent_access.md``
    §10.1). So the parameter set now holds ``request`` as well, and the rule
    it carried, *no host-derived input*, moved into two layers: the inverted
    static scan of :func:`test_branch_zero_reads_no_host_derived_input`, and
    the runtime tripwire (``tests/unit/_branch_zero_tripwire.py``) that every
    branch-0 test in ``test_mcp_edge_signing.py`` runs under. A parameter
    named for a host is still banned here.
    """
    import inspect

    # H-444 gap 5 (task 4696) added the parameter `x_run_agent`, and gap 4
    # (task 4692) added `x_run_task`. Task 4842 removed both again: branches
    # 1a and 1b read `X-Run-Agent` and `X-Run-Task` from the request, and the
    # scan allows those reads (`_RUN_HEADERS`).
    params = set(inspect.signature(deps.get_current_user).parameters)
    assert params == {"x_user_email", "x_user_role", "authorization", "request"}
    for banned in ("host", "x_forwarded_host", "origin", "referer"):
        assert banned not in params


# ── WS-55 EA-3a: branch 0 reads no host input and takes no tenant from a header
#
# Spec ``external_agent_access.md`` §10.1. Since the parameter test above was
# widened, these tests are the automatic H2 checks for branch 0. They are a
# BACKSTOP and not a proof. Neither layer stops deliberate code. The guard
# against deliberate code is the digest test at the end of this section and
# the review rule of §10.1 (process control).
#
# 1. A STATIC scan. In each scanned function it refuses a list of construct
#    CLASSES that branch 0 does not need: nested functions, lambdas, `match`,
#    `global`, frame and dunder attributes, the introspection modules and
#    builtins, chained comparisons. It refuses every use of `request` that is
#    not one of a few exact shapes, and every rebind of a trusted name.
# 2. Module checks: each scanned function is bound once, by its own plain
#    def, in its own file, with no wrapper.
# 3. A RUNTIME tripwire (`tests/unit/_branch_zero_tripwire.py`). It records
#    the reads it can see through a wrapped request, on the paths the tests
#    run.
#
# Known residual gaps, named so nobody claims more: a caller-frame walk on a
# path outside the refused constructs (for example through an exception that
# a helper outside the scan builds), a closure cell reached through a helper
# that the scan does not cover, and `gc`. The digest test makes any edit to
# the scanned code visible, and the review rule decides it.

#: The functions that make up branch 0, by name in ``acb_auth.deps``. The
#: request may be handed only to one of these, and the scan reads each one.
_BRANCH_ZERO = (
    "get_current_user", "_is_agent_request", "_one_header", "_agent_user",
    "_verify_signed_request", "_matched_template", "_effective_template",
    # CIV-14b: the one body reader. It reads the copy that the gateway keeps
    # of a signed form, or `await request.body()`.
    "_signed_body",
    # SBX-2 (agent_sandbox.md §12.2 decision 3): the sandbox sibling of branch
    # 0. Its trigger and its steps see the request, so the scan, the tripwire
    # and the one digest cover them.
    "_is_sandbox_request", "_sandbox_user",
)

#: The functions that may loop over the header NAMES, each name used only in
#: a prefix test (see :meth:`_InvertedScan.trigger_loop`). The sandbox sibling
#: counts its own headers and refuses an ``X-Agent-`` header that way.
_TRIGGER_FUNCTIONS = frozenset({"_is_agent_request", "_is_sandbox_request", "_sandbox_user"})

#: The attribute chains a scan accepts from `request`, each with the ONE use
#: it may have (see :meth:`_InvertedScan.chain_use`).
_ALLOWED_CHAINS = frozenset({
    ("method",), ("method", "upper"),
    ("headers",), ("headers", "get"), ("headers", "getlist"),
    ("scope",), ("scope", "get"),
    ("body",),
})
#: ``route`` and ``app`` find the matched route template. ``path`` and
#: ``query_string`` are the signed path and query (§10.1). CIV-14b:
#: ``acb.agent_signed_body`` is the copy of the body of a signed form that the
#: gateway wrapper ``AgentUploadBody`` keeps. The server sets it, a client
#: cannot, and the HMAC covers its bytes.
_SCOPE_KEYS = frozenset({"route", "app", "path", "query_string", "acb.agent_signed_body"})
#: The four signed headers, the two that tell branch 0 to refuse a body on a
#: GET, the nonce of a write (EA-6a, EA3-28), the signed MCP session key
#: (SW-7, spec §12.5), the signed approval of a door write with the ONE
#: ``If-Match`` that the digest of its call reads (MCP-P1b-2, AD-6, AD-17),
#: and the signed batch key of a bulk call (MCP-G28a, D209).
#: ``If-Match`` is not signed. The digest binds it: another value is another
#: digest, so the spend refuses it.
_HEADERS = frozenset({
    "x-agent-connection", "x-agent-timestamp", "x-agent-signature", "x-actor-via",
    "content-length", "transfer-encoding", "x-agent-nonce", "x-agent-session",
    "x-agent-approval", "if-match", "x-agent-batch",
})
#: SBX-2 (agent_sandbox.md §12.2): the sibling's own headers. The capability,
#: and the names that it reads only to refuse a second credential. Only the
#: functions of :data:`_SANDBOX_FUNCTIONS` may name them, so the scan still
#: refuses such a read in ``_agent_user``. SBX-3a (agent_sandbox.md §12.5
#: decision 4) adds ``x-sandbox-ticket``, the one-use ticket of an approved
#: write. The sibling reads the body of that write only through the hand-off
#: to ``_signed_body`` (:data:`_BODY_READER`), the one body reader.
_SANDBOX_HEADERS = frozenset({
    "x-sandbox-capability", "authorization", "x-user-email", "x-user-role",
    "x-sandbox-ticket",
})
_SANDBOX_FUNCTIONS = frozenset({"_is_sandbox_request", "_sandbox_user"})
#: H-444 gap 5 (task 4842): the headers of a dispatched run, by the name of
#: the constant in ``acb_common.settings``, and the header each one spells.
#: Only :data:`_RUN_HEADER_READER` may read one, only as
#: ``request.headers.getlist(<CONSTANT>)``, and only in the body of a top-level
#: ``if bearer_ok ...`` that comes after branch 0 (branch 1a, and 1b of gap 4).
#: See :meth:`_InvertedScan.run_header`. Branch 0 cannot read one.
_RUN_HEADERS: dict[str, str] = {"RUN_AGENT_HEADER": "x-run-agent",
                                 "RUN_TASK_HEADER": "x-run-task"}
_RUN_HEADER_READER = "get_current_user"
#: EA-6a (EA3-28): the ONE function that may read the body, and only as
#: ``await request.body()`` with no argument. It hashes the body of a write
#: for the signature. The runtime tripwire refuses the read on a GET.
#: CIV-14b moves the read from ``_agent_user`` into ``_signed_body``, which
#: first reads the copy of a signed form (``acb.agent_signed_body``).
_BODY_READER = "_signed_body"
#: A header or scope key that names where the request came from.
_HOST_NAMES = frozenset({
    "host", "x-forwarded-host", "x-forwarded-for", "x-forwarded-proto",
    "x-real-ip", "forwarded", "origin", "referer", "server", "client",
})

#: RULE 1c, the ONE list of refused names (it absorbed the old list of
#: dynamic calls). A scanned function may not name one of these, call it,
#: import it, or import from one of the modules among them. Annotations are
#: not checked, because both modules start with ``from __future__ import
#: annotations`` and so never evaluate them (a test pins that import).
_REFUSED_NAMES = frozenset({
    "sys", "inspect", "gc", "traceback", "operator", "functools", "builtins",
    "importlib", "ctypes", "object", "type", "vars", "globals", "locals",
    "setattr", "delattr", "getattr", "__import__", "eval", "exec", "compile",
    "dict", "breakpoint", "import_module", "_getframe", "currentframe",
    "getframe", "string",
})
#: The modules among :data:`_REFUSED_NAMES`. Importing from one is refused.
_REFUSED_MODULES = frozenset({
    "sys", "inspect", "gc", "traceback", "operator", "functools", "builtins",
    "importlib", "ctypes", "string",
})

#: The allow-list of rule 1c: each ``getattr`` call the real code makes, by
#: function and exact source, with its reason. Each one reads ONE fixed,
#: literal attribute, with a default, from an object that is not the request.
_ALLOWED_GETATTR: dict[tuple[str, str], str] = {
    ("_matched_template", "getattr(route, 'path', None)"):
        "the template of the route object Starlette matched; a route may lack it",
    ("_effective_template", "getattr(request.scope.get('app'), 'routes', None)"):
        "the app's route table, to find the prefixed template; the app may lack it",
    ("_effective_template", "getattr(c, 'original_route', None)"):
        "FastAPI's route context; an older context type lacks the field",
    ("_effective_template", "getattr(contexts[0], 'path', None)"):
        "the prefixed path of the one context that serves the route",
    ("_effective_template", "getattr(context, 'path', None)"):
        "the prefixed path of the context that matched this request",
    ("agent_signing:_platform_secrets", "getattr(settings, 'gateway_internal_token', '')"):
        "a Settings field read with a default, so a test stand-in may omit it",
    ("agent_signing:_platform_secrets", "getattr(settings, 'litellm_master_key', '')"):
        "a Settings field read with a default, so a test stand-in may omit it",
    ("agent_signing:usable_keys", "getattr(settings, 'agent_edge_signing_key', '')"):
        "a Settings field read with a default, so a test stand-in may omit it",
    ("agent_signing:usable_keys",
     "getattr(settings, 'agent_edge_signing_key_previous', '')"):
        "a Settings field read with a default, so a test stand-in may omit it",
    ("agent_signing:signing_key",
     "getattr(get_settings(), 'agent_edge_signing_key', '')"):
        "a Settings field read with a default, so a test stand-in may omit it",
}

#: RULE 1b: refused attribute names. The allow-list is EMPTY: no scanned
#: function reads a dunder, a frame, a traceback, a generator or coroutine
#: frame, or a closure cell.
_REFUSED_ATTR_PREFIXES = ("__", "tb_", "f_", "gi_", "cr_")
_REFUSED_ATTRS = frozenset({"cell_contents"})
#: Round 5: a format string reaches attributes and items by name, past the
#: attribute rules. Any attribute with one of these names is refused. The
#: last three close `string.Formatter`, which reads fields the same way.
_FORMAT_ATTRS = frozenset({
    "format", "format_map", "vformat", "get_field", "format_field",
})
_ALLOWED_ATTRS: dict[str, str] = {}

#: RULE 2d: the ONLY stores of these names in ``_effective_template``, as
#: (name, line after the def line). A spy that rebinds ``context`` before
#: ``context.matches(request.scope)`` adds a store, and the scan refuses it.
_PINNED_STORES = frozenset({
    ("cached", 13), ("contexts", 15), ("cached", 19), ("contexts", 21),
    ("context", 26),
})

#: The one call outside branch 0 that may receive the request's scope:
#: ``<receiver>.matches(request.scope)`` in ``_effective_template``, where the
#: receiver is the loop variable over FastAPI's route contexts. Starlette's
#: ``Route.matches`` answers which route matched, from the scope's type, path
#: and method. Starlette's own router already read the same scope to send the
#: request here. It returns a match, never a value from the scope.
_MATCHES_RECEIVER = "context"

#: The trigger's loop variable may only be used as
#: ``<var>.lower().startswith(<literal that starts with one of these>)``.
#: SBX-2 adds the prefix of the sandbox sibling.
_TRIGGER_PREFIX = ("x-agent-", "x-sandbox-")

#: Scanned functions of ``agent_signing.py`` carry this prefix in the source
#: map, so their names never collide with a branch-0 name.
_SIGNING = "agent_signing:"


def _module_text(module) -> str:
    """The source FILE of *module* (never ``inspect``, which follows
    ``__wrapped__``). ``deps.py`` starts with a BOM, so read utf-8-sig."""
    with open(module.__file__, encoding="utf-8-sig") as fh:
        return fh.read()


def _top_level_defs(module) -> dict[str, object]:
    import ast

    tree = ast.parse(_module_text(module))
    out: dict[str, object] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.setdefault(node.name, node)
    return out


def _signing_names() -> tuple[str, ...]:
    from acb_auth import agent_signing

    return tuple(_top_level_defs(agent_signing))


def _sources() -> dict[str, str]:
    """Each scanned function's source, cut from its module FILE by the AST."""
    import ast

    from acb_auth import agent_signing

    out: dict[str, str] = {}
    for module, names, prefix in ((deps, _BRANCH_ZERO, ""),
                                  (agent_signing, _signing_names(), _SIGNING)):
        text = _module_text(module)
        defs = _top_level_defs(module)
        for name in names:
            out[prefix + name] = ast.get_source_segment(text, defs[name])  # type: ignore[arg-type]
    return out


def _protected(name: str) -> frozenset[str]:
    """Names a scanned function may never rebind: the branch-0 functions and
    every module global of its own module."""
    from acb_auth import agent_signing

    module = agent_signing if name.startswith(_SIGNING) else deps
    return frozenset({*_BRANCH_ZERO, *(n for n in vars(module) if not n.startswith("__"))})


def _docstring_ids(tree) -> set[int]:
    import ast

    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(id(first.value))
    return out


def _annotation_ids(tree) -> set[int]:
    import ast

    out: set[int] = set()
    for node in ast.walk(tree):
        parts = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            parts.append(node.returns)
        if isinstance(node, ast.arg) and node.annotation:
            parts.append(node.annotation)
        if isinstance(node, ast.AnnAssign):
            parts.append(node.annotation)
        for part in parts:
            out |= {id(n) for n in ast.walk(part)}
    return out


def _fold(node) -> str | None:
    """The text a str or bytes literal, a ``+`` of literals, an f-string of
    literals or an ``agent_signing.<NAME>`` constant spells. None when it is
    computed."""
    import ast

    from acb_auth import agent_signing

    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return node.value
        if isinstance(node.value, bytes):
            return node.value.decode("latin-1")
        return None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _fold(node.left), _fold(node.right)
        return None if left is None or right is None else left + right
    if isinstance(node, ast.JoinedStr):
        parts = [_fold(v) for v in node.values]
        return None if any(p is None for p in parts) else "".join(parts)  # type: ignore[arg-type]
    if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
            and node.value.id == "agent_signing"):
        value = getattr(agent_signing, node.attr, None)
        return value if isinstance(value, str) else None
    return None


def _params(fn) -> list[str]:
    return [a.arg for a in (*fn.args.posonlyargs, *fn.args.args)]


def _root_name(node):
    import ast

    while isinstance(node, (ast.Attribute, ast.Subscript)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


def ast_name(func) -> str:
    return getattr(func, "id", None) or getattr(func, "attr", None) or "?"


class _InvertedScan:
    """Every `request` must be an allowed shape, and every refused construct
    class is a finding."""

    def __init__(self, name: str, source: str, sources: dict[str, str]) -> None:
        import ast

        self.name = name
        self.sources = sources
        self.tree = ast.parse(source)
        self.fn = self.tree.body[0]
        self.docstrings = _docstring_ids(self.tree)
        self.annotations = _annotation_ids(self.tree)
        self.parents = {
            child: parent
            for parent in ast.walk(self.tree)
            for child in ast.iter_child_nodes(parent)
        }
        self.protected = _protected(name)
        #: The headers this function may name: the shared set, and the set of
        #: the sandbox sibling for its own two functions only.
        self.headers = _HEADERS | _SANDBOX_HEADERS if name in _SANDBOX_FUNCTIONS else _HEADERS
        self.problems: list[str] = []

    def flag(self, node, what: str) -> None:
        self.problems.append(f"{self.name}:{getattr(node, 'lineno', '?')} {what}")

    def run(self) -> list[str]:
        import ast

        if len(self.tree.body) != 1 or not isinstance(
                self.fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.flag(self.tree.body[0], "is not one plain function")
            return self.problems
        for node in ast.walk(self.tree):
            self.strings(node)
            self.rebinding(node)
            self.constructs(node)
            self.refused(node)
            if isinstance(node, ast.Name) and node.id == "request":
                self.occurrence(node)
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "_one_header":
                key = node.args[1] if len(node.args) > 1 else None
                if key is None or (_fold(key) or "\0").lower() not in self.headers:
                    self.flag(node, "_one_header without an allowed literal header")
        if self.name == "_one_header":
            self.one_header_name()
        if self.name in _TRIGGER_FUNCTIONS:
            self.trigger_loop()
        if self.name == "_effective_template":
            self.pinned_stores()
        return self.problems

    # ── literals ────────────────────────────────────────────────────────────

    def strings(self, node) -> None:
        """No str or bytes literal, ``+`` or f-string of them names a host."""
        import ast

        if isinstance(node, (ast.Constant, ast.BinOp, ast.JoinedStr)) and (
                id(node) not in self.docstrings):
            text = _fold(node)
            if text is not None and text.strip().lower() in _HOST_NAMES:
                self.flag(node, f"names {text!r}")

    # ── RULE 1a and 1d: construct classes ─────────────────────────────────

    def constructs(self, node) -> None:
        import ast

        if isinstance(node, ast.Match):
            self.flag(node, "uses a match statement")
        if isinstance(node, ast.Lambda):
            self.flag(node, "uses a lambda")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and (
                node is not self.fn):
            self.flag(node, f"defines a nested {type(node).__name__}")
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            self.flag(node, "declares global or nonlocal")
        if isinstance(node, ast.Compare) and len(node.ops) > 1:
            self.flag(node, "uses a chained comparison")

    # ── RULE 1b and 1c: frames, dunders, introspection ────────────────────

    def refused(self, node) -> None:
        import ast

        if isinstance(node, ast.Attribute) and (
                node.attr.startswith(_REFUSED_ATTR_PREFIXES) or node.attr in _REFUSED_ATTRS
        ) and node.attr not in _ALLOWED_ATTRS:
            self.flag(node, f"reads the attribute {node.attr}")
        if isinstance(node, ast.Attribute) and node.attr in _REFUSED_NAMES:
            self.flag(node, f"reaches {node.attr}")
        # Round 5: a format string walks attributes and items by name, so
        # `'{0.__traceback__...}'.format(e)` reads a frame with no attribute
        # node the scan could see. No scanned function formats a string.
        if isinstance(node, ast.Attribute) and node.attr in _FORMAT_ATTRS:
            self.flag(node, f"calls {node.attr}")
        # Round 5: no name that starts with "__", so no `__builtins__`.
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            self.flag(node, f"names the dunder {node.id}")
        if isinstance(node, ast.Name) and node.id in _REFUSED_NAMES and (
                id(node) not in self.annotations) and not self._allowed_getattr(node):
            self.flag(node, f"names {node.id}")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [getattr(node, "module", None) or ""]
            modules += [alias.name for alias in node.names]
            for module in modules:
                if module.split(".")[0] in _REFUSED_MODULES:
                    self.flag(node, f"imports from {module}")

    def _allowed_getattr(self, node) -> bool:
        import ast

        call = self.parents.get(node)
        if node.id != "getattr" or not isinstance(call, ast.Call) or call.func is not node:
            return False
        return (self.name, ast.unparse(call)) in _ALLOWED_GETATTR

    # ── RULE 2d: the pinned stores of _effective_template ─────────────────

    def pinned_stores(self) -> None:
        import ast

        for node in ast.walk(self.tree):
            if (isinstance(node, ast.Name) and node.id in {n for n, _ in _PINNED_STORES}
                    and not isinstance(node.ctx, ast.Load)
                    and (node.id, node.lineno - self.fn.lineno) not in _PINNED_STORES):
                self.flag(node, f"stores {node.id} outside its pinned lines")

    # ── trusted names are never rebound ──────────────────────────────────

    def rebinding(self, node) -> None:
        import ast

        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for decorator in node.decorator_list:
                self.flag(decorator, "has a decorator")
            if node is not self.fn and node.name in self.protected:
                self.flag(node, f"defines the trusted name {node.name}")
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load) and (
                node.id in self.protected):
            self.flag(node, f"rebinds the trusted name {node.id}")
        if isinstance(node, (ast.Attribute, ast.Subscript)) and not isinstance(
                node.ctx, ast.Load) and _root_name(node) in self.protected:
            # The one write the real code makes: `_effective_template` fills
            # its own cache of route contexts, keyed by `id(route)`.
            cache_fill = (self.name == "_effective_template"
                          and isinstance(node, ast.Subscript)
                          and isinstance(node.value, ast.Name)
                          and node.value.id == "_TEMPLATES")
            if not cache_fill:
                self.flag(node, f"writes into the trusted name {_root_name(node)}")
        if isinstance(node, ast.ExceptHandler) and node.name in self.protected:
            self.flag(node, f"binds the trusted name {node.name} in except")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, "module", None) or ""
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                if alias.asname:
                    self.flag(node, f"imports {alias.name} as {alias.asname}")
                if bound in self.protected:
                    self.flag(node, f"imports over the trusted name {bound}")
                if "_route_template" in (alias.name, module):
                    self.flag(node, "imports _route_template")
        if (isinstance(node, ast.Name) and node.id == "_route_template") or (
                isinstance(node, ast.Attribute) and node.attr == "_route_template"):
            self.flag(node, "reaches _route_template, which falls back to request.url")

    # ── `_one_header` reads its parameter `name`, and nothing else ─────────

    def one_header_name(self) -> None:
        import ast

        names = set(_params(self.fn)) - {"request"}
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Name) and node.id in names):
                continue
            parent = self.parents.get(node)
            ok = (isinstance(node.ctx, ast.Load) and isinstance(parent, ast.Call)
                  and parent.args == [node] and not parent.keywords
                  and isinstance(parent.func, ast.Attribute)
                  and parent.func.attr in ("get", "getlist")
                  and isinstance(parent.func.value, ast.Attribute)
                  and parent.func.value.attr == "headers"
                  and isinstance(parent.func.value.value, ast.Name)
                  and parent.func.value.value.id == "request")
            if not ok:
                self.flag(node, f"uses the parameter {node.id} outside request.headers.getlist")

    # ── the trigger's loop variable ──────────────────────────────────────

    def trigger_loop(self) -> None:
        import ast

        loops = [n for n in ast.walk(self.tree) if isinstance(n, ast.For)
                 and isinstance(n.iter, ast.Attribute) and n.iter.attr == "headers"
                 and isinstance(n.iter.value, ast.Name) and n.iter.value.id == "request"]
        for loop in loops:
            if not isinstance(loop.target, ast.Name):
                self.flag(loop, "unpacks the header names")
                continue
            var = loop.target.id
            for node in ast.walk(self.tree):
                if not (isinstance(node, ast.Name) and node.id == var) or node is loop.target:
                    continue
                if not self._prefix_test(node):
                    self.flag(node, f"uses the header name {var} beyond a prefix test")

    def _prefix_test(self, node) -> bool:
        import ast

        lower = self.parents.get(node)
        call1 = self.parents.get(lower)
        start = self.parents.get(call1)
        call2 = self.parents.get(start)
        return (isinstance(node.ctx, ast.Load)
                and isinstance(lower, ast.Attribute) and lower.attr == "lower"
                and isinstance(call1, ast.Call) and call1.func is lower
                and not call1.args and not call1.keywords
                and isinstance(start, ast.Attribute) and start.attr == "startswith"
                and isinstance(call2, ast.Call) and call2.func is start
                and len(call2.args) == 1 and not call2.keywords
                and (_fold(call2.args[0]) or "").lower().startswith(_TRIGGER_PREFIX))

    # ── every occurrence of `request` ──────────────────────────────────────

    def occurrence(self, node) -> None:
        import ast

        parent = self.parents.get(node)
        if isinstance(parent, ast.Attribute) and parent.value is node:
            self.chain(parent)
        elif isinstance(parent, ast.Call) and node in parent.args:
            self.positional(parent, parent.args.index(node), node)
        elif isinstance(parent, ast.keyword):
            self.keyword(parent, node)
        elif (isinstance(parent, ast.Compare) and parent.left is node
              and len(parent.ops) == 1
              and isinstance(parent.ops[0], (ast.Is, ast.IsNot))
              and isinstance(parent.comparators[0], ast.Constant)
              and parent.comparators[0].value is None):
            return  # `request is not None`, one comparison only
        else:
            self.flag(node, f"uses request in {type(parent).__name__}")

    def _bound_param(self, callee: str, index: int | None, keyword: str | None) -> str | None:
        import ast

        tree = ast.parse(self.sources[callee])
        params = _params(tree.body[0])
        if keyword is not None:
            names = {*params, *(a.arg for a in tree.body[0].args.kwonlyargs)}
            return keyword if keyword in names else None
        return params[index] if index is not None and index < len(params) else None

    def positional(self, call, index: int, node) -> None:
        callee = getattr(call.func, "id", None)
        if callee not in self.sources:
            self.flag(node, f"hands the request to {ast_name(call.func)}")
        elif self._bound_param(callee, index, None) != "request":
            self.flag(node, f"hands the request to {callee} as another parameter")

    def keyword(self, kw, node) -> None:
        call = self.parents.get(kw)
        callee = getattr(getattr(call, "func", None), "id", None)
        if callee not in self.sources or kw.arg != "request":
            self.flag(node, f"hands the request as {kw.arg or '**'}= to "
                            f"{ast_name(getattr(call, 'func', None))}")
        elif self._bound_param(callee, None, "request") != "request":
            self.flag(node, f"{callee} has no parameter named request")

    def chain(self, first) -> None:
        import ast

        top, chain = first, [first.attr]
        while True:
            parent = self.parents.get(top)
            if isinstance(parent, ast.Attribute) and parent.value is top:
                top, chain = parent, [*chain, parent.attr]
                continue
            break
        key = tuple(chain)
        if key not in _ALLOWED_CHAINS:
            self.flag(top, f"reads request.{'.'.join(key)}")
            return
        if not isinstance(getattr(top, "ctx", None), ast.Load):
            self.flag(top, f"writes request.{'.'.join(key)}")
            return
        self.chain_use(top, key, self.parents.get(top))

    def chain_use(self, top, key, use) -> None:
        """The ONE use each allowed chain may have."""
        import ast

        if key == ("method",):
            return  # a plain string, and it is signed
        if key in (("method", "upper"), ("headers", "get"), ("headers", "getlist"),
                   ("scope", "get")):
            if not (isinstance(use, ast.Call) and use.func is top):
                self.flag(top, f"request.{'.'.join(key)} is not called")
            elif key != ("method", "upper"):
                self.key_of(use, key)
            return
        if key == ("headers",):
            if isinstance(use, ast.For) and use.iter is top and self.name in _TRIGGER_FUNCTIONS:
                return  # the trigger reads header NAMES (see `trigger_loop`)
            if isinstance(use, ast.Compare) and len(use.ops) == 1 and top in use.comparators \
                    and isinstance(use.ops[0], (ast.In, ast.NotIn)):
                self.literal(use.left, self.headers, "header")
                return
            if isinstance(use, ast.Subscript) and use.value is top:
                self.literal(use.slice, self.headers, "header")
                return
        # EA-6a: `await request.body()`, no argument, in `_BODY_READER` only.
        if (key == ("body",) and self.name == _BODY_READER
                and isinstance(use, ast.Call) and use.func is top
                and not use.args and not use.keywords
                and isinstance(self.parents.get(use), ast.Await)):
            return
        if key == ("scope",):
            if isinstance(use, ast.Subscript) and use.value is top:
                self.literal(use.slice, _SCOPE_KEYS, "scope key")
                return
            if (isinstance(use, ast.Call) and use.args == [top] and not use.keywords
                    and isinstance(use.func, ast.Attribute) and use.func.attr == "matches"
                    and isinstance(use.func.value, ast.Name)
                    and use.func.value.id == _MATCHES_RECEIVER
                    and self.name == "_effective_template"):
                return
        self.flag(top, f"request.{'.'.join(key)} in {type(use).__name__}")

    def key_of(self, call, key) -> None:
        import ast

        given = call.args[0] if call.args else None
        for kw in call.keywords:
            if kw.arg == "key":
                given = kw.value
            elif kw.arg is None:
                self.flag(call, "passes ** to a header or scope read")
        if given is None:
            self.flag(call, "reads a header or scope key it does not name")
            return
        if key[0] == "headers":
            if (self.name == "_one_header" and isinstance(given, ast.Name)
                    and given.id in set(_params(self.fn)) - {"request"}):
                return  # `one_header_name` and `run` check this parameter
            if self.run_header(call, key, given):
                return
            self.literal(given, self.headers, "header")
        else:
            self.literal(given, _SCOPE_KEYS, "scope key")

    def run_header(self, call, key, given) -> bool:
        """H-444 (task 4842). True only for ``request.headers.getlist(<NAME>)``
        in :data:`_RUN_HEADER_READER`, where ``<NAME>`` is a constant of
        :data:`_RUN_HEADERS`, with one argument, in the BODY of a top-level
        ``if bearer_ok`` or ``if bearer_ok and ...`` that comes after the
        statement of branch 0 (the one that names ``_agent_user``)."""
        import ast

        if not (self.name == _RUN_HEADER_READER and key == ("headers", "getlist")
                and isinstance(given, ast.Name) and given.id in _RUN_HEADERS
                and call.args == [given] and not call.keywords):
            return False
        body = self.fn.body
        branch_zero = [i for i, stmt in enumerate(body)
                       if any(isinstance(n, ast.Name) and n.id == "_agent_user"
                              for n in ast.walk(stmt))]
        top = call
        while top is not None and not any(top is stmt for stmt in body):
            top = self.parents.get(top)
        if top is None or not branch_zero or not isinstance(top, ast.If):
            return False
        index = next(i for i, stmt in enumerate(body) if stmt is top)
        test = top.test
        bearer = ((isinstance(test, ast.Name) and test.id == "bearer_ok")
                  or (isinstance(test, ast.BoolOp) and isinstance(test.op, ast.And)
                      and isinstance(test.values[0], ast.Name)
                      and test.values[0].id == "bearer_ok"))
        in_body = any(n is call for stmt in top.body for n in ast.walk(stmt))
        return bearer and in_body and index > max(branch_zero)

    def literal(self, node, allowed: frozenset[str], what: str) -> None:
        text = _fold(node)
        if text is None:
            self.flag(node, f"reads a computed {what}")
        elif text.lower() not in allowed:
            self.flag(node, f"reads {what} {text!r}")


def _scan(sources: dict[str, str]) -> list[str]:
    problems: list[str] = []
    for name, source in sources.items():
        problems += _InvertedScan(name, source, sources).run()
    return problems


def test_branch_zero_reads_no_host_derived_input():
    """The STATIC scan of the branch-0 functions of ``deps.py`` and of every
    function of ``agent_signing.py``. It refuses, in each one:

    * the construct classes of rule 1: a nested function or class, a
      lambda, a ``match`` statement, ``global``, ``nonlocal``, a chained
      comparison, an attribute that starts with ``__``, ``tb_``, ``f_``,
      ``gi_`` or ``cr_`` or is ``cell_contents``, and every name of
      ``_REFUSED_NAMES`` (the introspection modules, the frame and dynamic
      calls, ``getattr``, ``type``, ``object`` and ``dict``) outside the
      allow-list ``_ALLOWED_GETATTR``, and any import from those modules;
    * a name that starts with ``__``, and an attribute named ``format``,
      ``format_map``, ``vformat``, ``get_field`` or ``format_field``, because
      a format string reads attributes by name (``str.format`` and
      ``string.Formatter``);
    * every rebind of a trusted name (a branch-0 name or a global of its own
      module), any decorator, any use of ``_route_template``, and any store
      of ``contexts``, ``cached`` or ``context`` off its pinned line;
    * every use of ``request`` that is not one of the exact shapes of
      ``_ALLOWED_CHAINS`` and the hand-off rules, every header or scope key
      that is not a literal of the allow-lists, and every literal that names
      a host-derived input.

    What it cannot stop: deliberate code that reaches the request on a path
    outside these construct classes, for example through a helper outside
    the scan. The digest test and the review rule of §10.1 are the guard
    against deliberate code.
    """
    assert _scan(_sources()) == []


def test_each_run_header_constant_spells_its_header():
    """Task 4842. Each constant of :data:`_RUN_HEADERS` is a module global of
    ``deps`` that spells its header. No run header names a host, starts with
    ``X-Agent-`` (which sends a request to branch 0), or is a branch-0 header.
    The real code reads each one exactly twice: once in branch 1a, and once
    in branch 1b for its refusal (gap 4)."""
    import ast

    for name, header in _RUN_HEADERS.items():
        value = vars(deps)[name]
        assert isinstance(value, str) and value.lower() == header, name
        assert header not in _HOST_NAMES | _HEADERS | _SANDBOX_HEADERS, name
        assert not header.startswith("x-agent-"), name
    tree = ast.parse(_sources()[_RUN_HEADER_READER])
    reads = [n.args[0].id for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "getlist" and n.args
             and isinstance(n.args[0], ast.Name) and n.args[0].id in _RUN_HEADERS]
    assert sorted(reads) == sorted([*_RUN_HEADERS, *_RUN_HEADERS])


def test_both_modules_never_evaluate_annotations():
    """Rule 1c skips annotations. That is safe only while both modules start
    with ``from __future__ import annotations``."""
    import ast

    from acb_auth import agent_signing

    for module in (deps, agent_signing):
        tree = ast.parse(_module_text(module))
        assert any(isinstance(n, ast.ImportFrom) and n.module == "__future__"
                   and any(a.name == "annotations" for a in n.names)
                   for n in tree.body), module.__name__


def test_every_allow_list_entry_is_used():
    """An allow-list entry the code no longer needs is removed, so the list
    stays the list of real uses."""
    import ast

    used = set()
    for name, source in _sources().items():
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "getattr":
                used.add((name, ast.unparse(node)))
    assert set(_ALLOWED_GETATTR) == used
    assert _ALLOWED_ATTRS == {}


def test_the_body_is_read_once_and_in_one_function():
    """EA-6a. Exactly one ``request.body`` in all the scanned code, in
    ``_BODY_READER``. The scan checks the shape, and this pins the count."""
    import ast

    found = []
    for name, source in _sources().items():
        for node in ast.walk(ast.parse(source)):
            if (isinstance(node, ast.Attribute) and node.attr == "body"
                    and isinstance(node.value, ast.Name) and node.value.id == "request"):
                found.append(name)
    assert found == [_BODY_READER]


#: The scanned functions that may hand the request to :data:`_BODY_READER`.
#: Branch 0 hashes the body of a signed write. SBX-3a (agent_sandbox.md §12.5
#: decision 4): of the sandbox functions, only ``_sandbox_user`` may, for the
#: body hash of a ticket.
_BODY_READER_CALLERS = frozenset({"_agent_user", "_sandbox_user"})


def test_only_branch_0_and_the_sandbox_sibling_hand_the_body_to_the_reader():
    """SBX-3a. The body read of the sibling goes through ``_signed_body``,
    and no other scanned function calls it."""
    import ast

    callers = set()
    for name, source in _sources().items():
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == _BODY_READER:
                callers.add(name)
    assert callers == _BODY_READER_CALLERS
    assert _BODY_READER_CALLERS - {"_agent_user"} <= _SANDBOX_FUNCTIONS


def test_the_kept_body_key_is_the_one_constant():
    """CIV-14b. The scan accepts only a literal scope key, so ``_signed_body``
    names the key as text. The gateway wrapper and the tripwire use the same
    value, through the one constant of ``agent_signing``."""
    from acb_auth import agent_signing

    from tests.unit import _branch_zero_tripwire as tripwire

    key = agent_signing.SIGNED_BODY_SCOPE_KEY
    assert key == "acb.agent_signed_body"
    assert key in _SCOPE_KEYS and key in tripwire.ALLOWED_SCOPE_KEYS
    assert f'request.scope.get("{key}")' in _sources()["_signed_body"]


def test_every_scanned_branch_zero_function_reads_the_request():
    """The scan is not vacuous: each branch-0 name is a real function that
    reads the request."""
    import ast

    for name in _BRANCH_ZERO:
        tree = ast.parse(_sources()[name])
        assert any(isinstance(n, ast.Name) and n.id == "request"
                   for n in ast.walk(tree)), name


def test_the_matches_receiver_is_derived_from_the_real_source():
    """``_MATCHES_RECEIVER`` is the loop variable of the ONE ``.matches(...)``
    call in ``_effective_template``, and that loop walks the route contexts."""
    import ast

    tree = ast.parse(_sources()["_effective_template"])
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "matches"]
    assert len(calls) == 1
    receiver = calls[0].func.value
    assert isinstance(receiver, ast.Name) and receiver.id == _MATCHES_RECEIVER
    loops = [n for n in ast.walk(tree) if isinstance(n, ast.For)
             and isinstance(n.target, ast.Name) and n.target.id == _MATCHES_RECEIVER]
    assert len(loops) == 1
    assert isinstance(loops[0].iter, ast.Name) and loops[0].iter.id == "contexts"


def test_branch_zero_never_calls_the_url_fallback():
    """``_route_template`` falls back to ``request.url``. No scanned function
    names it, calls it, reaches it as an attribute or imports it, by any
    alias, and ``_agent_user`` calls ``_matched_template`` (AST, not text)."""
    import ast

    for name, source in _sources().items():
        for node in ast.walk(ast.parse(source)):
            assert not (isinstance(node, ast.Name) and node.id == "_route_template"), name
            assert not (isinstance(node, ast.Attribute)
                        and node.attr == "_route_template"), name
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    assert alias.name != "_route_template", name
    calls = [n for n in ast.walk(ast.parse(_sources()["_agent_user"]))
             if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "_matched_template"]
    assert len(calls) == 1


# ── RULE 2: module level ─────────────────────────────────────────────────────


def _binds(node, name: str) -> bool:
    """True when *node* binds, rebinds, wraps or writes into *name*."""
    import ast

    return (
        (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
         and node.name == name)
        or (isinstance(node, ast.Name) and node.id == name
            and not isinstance(node.ctx, ast.Load))
        or (isinstance(node, (ast.Attribute, ast.Subscript))
            and not isinstance(node.ctx, ast.Load) and _root_name(node) == name)
        or (isinstance(node, (ast.Import, ast.ImportFrom))
            and any((a.asname or a.name.split(".")[0]) == name for a in node.names))
        or (isinstance(node, (ast.Global, ast.Nonlocal)) and name in node.names)
    )


def _module_findings(module, names, text: str | None = None) -> list[str]:
    """Rule 2a and 2b for one module, on its file or on *text*."""
    import ast

    text = _module_text(module) if text is None else text
    tree = ast.parse(text)
    found: list[str] = []
    for name in names:
        bindings = [node for node in ast.walk(tree) if _binds(node, name)]
        own = [b for b in bindings if b in tree.body
               and isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef))
               and not b.decorator_list]
        if len(bindings) != 1 or len(own) != 1:
            found.append(f"{module.__name__}.{name} is bound {len(bindings)} times")
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in (
                "__getattr__", "__dir__"):
            found.append(f"{module.__name__} defines a module {node.name}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "modules" and (
                isinstance(node.value, ast.Name) and node.value.id == "sys"):
            found.append(f"{module.__name__} reaches sys.modules")
    return found


def _agent_signing_bindings(text: str | None = None) -> list[str]:
    """Rule 2b: ``agent_signing`` is bound once in ``deps.py``, by its import."""
    import ast

    tree = ast.parse(_module_text(deps) if text is None else text)
    bindings = [node for node in ast.walk(tree) if _binds(node, "agent_signing")]
    ok = (len(bindings) == 1 and isinstance(bindings[0], ast.ImportFrom)
          and bindings[0] in tree.body and bindings[0].module == "acb_auth")
    return [] if ok else [f"agent_signing is bound {len(bindings)} times in deps.py"]


def test_each_scanned_function_is_bound_once_by_its_own_def():
    """Rule 2a and 2b. No other statement in either module assigns, deletes,
    decorates, imports over or wraps a scanned function. Neither module has a
    module ``__getattr__`` or touches ``sys.modules``. ``agent_signing`` is
    bound once in ``deps.py``, by its import."""
    from acb_auth import agent_signing

    assert _module_findings(deps, _BRANCH_ZERO) == []
    assert _module_findings(agent_signing, _signing_names()) == []
    assert _agent_signing_bindings() == []


_MODULE_MUTANTS = {
    "a module-level rewrap": "\n_agent_user = _agent_user\n",
    "a module-level attribute write": "\n_agent_user.__qualname__ = 'x'\n",
    "a module __getattr__": "\ndef __getattr__(name):\n    return None\n",
    "a sys.modules write": "\nimport sys\nsys.modules['acb_auth.agent_signing'] = None\n",
    "an agent_signing rebind": "\nagent_signing = None\n",
}


@pytest.mark.parametrize("label", sorted(_MODULE_MUTANTS))
def test_the_module_checks_turn_red(label):
    """Each mutant is appended to a COPY of the ``deps.py`` text."""
    text = _module_text(deps) + _MODULE_MUTANTS[label]
    found = _module_findings(deps, _BRANCH_ZERO, text) + _agent_signing_bindings(text)
    assert found, label


def test_each_scanned_function_is_its_own_code():
    """Rule 2c, at runtime. The object on the module is not a wrapper, its
    code comes from the module's own file, its qualified name is its own,
    and its first line is the line of its def."""
    import os

    from acb_auth import agent_signing

    for module, names in ((deps, _BRANCH_ZERO), (agent_signing, _signing_names())):
        defs = _top_level_defs(module)
        here = os.path.normcase(os.path.abspath(module.__file__))
        for name in names:
            obj = getattr(module, name)
            assert not hasattr(obj, "__wrapped__"), name
            assert os.path.normcase(os.path.abspath(obj.__code__.co_filename)) == here, name
            assert obj.__qualname__ == name, name
            assert obj.__code__.co_firstlineno == defs[name].lineno, name  # type: ignore[attr-defined]


def test_the_runtime_identity_check_turns_red(monkeypatch):
    """Wrap one function on the module, and the identity check fails."""
    import functools

    original = deps._one_header

    @functools.wraps(original)
    def _wrapper(*args, **kwargs):
        return original(*args, **kwargs)

    monkeypatch.setattr(deps, "_one_header", _wrapper)
    with pytest.raises(AssertionError):
        test_each_scanned_function_is_its_own_code()


# ── RULE 5: the digest fence of the process control (R7) ────────────────────

#: SHA-256 of the normalised AST of every scanned function, of the helpers of
#: :data:`_BRANCH_ZERO_HELPERS`, of ``agent_signing.py`` and of
#: ``_branch_zero_tripwire.py``, keyed by the Python minor version, because
#: ``ast.dump`` differs between versions. Update it ONLY in the commit that
#: carries the review and the verification of §10.1.
#:
#: EA-6a (2026-10-14) changed branch 0 for the writes. The pins before it were
#: 3.12 ``1eded904…db93e0`` and 3.13 ``2ac62c16…a40f22``. Its fix round 1 moved
#: the writes flag after the signature and built the Redis client inside the
#: ``try``. The pins of the first build were 3.12 ``8de38247…cafdb2`` and
#: 3.13 ``0cc35491…59e002c``.
#:
#: EA-13a (2026-10-18) changed step 5. The stamp that branch 0 expects is now
#: ``actor_via_for(client_origin, client_id=connection.client_id)``, so a
#: connection with a CIMD client id stamps ``mcp:<host>:<slug>`` (EA3-47).
#: The pins before it were 3.12 ``6e8ea012…bc318257`` and 3.13
#: ``be0315c7…ce74bc00``.
#:
#: EA-13a fix round 1 (2026-10-18) adds the legacy arm to step 5 for ONE
#: release: branch 0 also accepts the host stamp of the same row, because the
#: deploy restarts the gateway before the edge. The scope keeps the new stamp.
#: HANDOFF holds the removal. The pins before it were 3.12 ``781888b3…5dbbb29``
#: and 3.13 ``17748943…ad2a1c44``.
#:
#: H-356 (2026-10-20) removes that legacy arm, so branch 0 refuses the host
#: stamp again. The AST is the one of EA-13a before fix round 1, so the pins
#: are the same values as before that round. The pins of the legacy arm were
#: 3.12 ``5987a23f…c6a0876e`` and 3.13 ``8d9596ed…5afd4e3c``.
#:
#: SW-7 (2026-10-25, spec §12.5) adds the optional signed ``X-Agent-Session``:
#: step 2 reads it once and in its shape, the canonical string ends with
#: ``session:<key>`` only when it is present, and the scope carries it as
#: ``session_key``. ``agent_signing.py`` gains the edge's session id helpers.
#: The tripwire and the scan allow the one new header. The pins before it
#: were 3.12 ``781888b3…5dbbb29`` and 3.13 ``17748943…ad2a1c44``.
#:
#: MCP-P1a (2026-10-30, external_agent_access.md §19, D136) adds the app door.
#: A pair that a door op of the manifests reaches passes the method and route
#: steps (AD-3). After the stamp, `_door_gate` checks the door flag, refuses a
#: class B or C write that is not a proposal with 403 `approval_required`
#: (AD-18), checks the app scope (AD-4) and counts the read or write cap
#: (AD-13). `_claim_write` takes the scope as an argument. Each door call
#: writes one audit row (AD-14). It reads nothing new from the request: the
#: scan and the tripwire are as before. The pins before it were 3.12
#: ``9b8e2e6d…9b85d7b88`` and 3.13 ``92e125e9…7b2b2a70``.
#:
#: MCP-P1a fix round 1 (2026-10-30, §19.7, AD-14): a refused door call writes
#: its audit row at step 5 (the stamp) too. A door write meets the writes
#: flag in `_door_gate`, after the connection and the stamp, so that refusal
#: has a connection for its row. Step 3b keeps the writes of
#: ``MCP_WRITE_ROUTES``. Nothing new is read from the request. The pins
#: before it were 3.12 ``8b11f0fe…0a5d6d71`` and 3.13 ``78ffade4…d0d8cdf7``.
#:
#: EA-17a (2026-11-04, external_agent_access.md §10.8, D-EA-12): step 7
#: copies ``connection.left_out_projects`` into ``AgentScope``. The value
#: comes from the connection row, as the pins do. Nothing new is read from
#: the request: the scan and the tripwire are as before. The pins before it
#: were 3.12 ``8eff3015…1f25d2bc9`` and 3.13 ``340a6d01…d2bd756a``.
#:
#: EA-19b (2026-11-06, external_agent_access.md §10.9 question 1, D-EA-5):
#: step 5 passes ``credential``, ``connection_id`` and ``client_name`` of the
#: connection row to ``actor_via_for``. So a box connection expects the stamp
#: ``mcp:box:<slug>-<8 hex>``, and an OAuth connection expects the same stamp
#: as before. The three values come from the row, never from the request.
#: The scan and the tripwire are as before. The box flag is read in
#: ``agent_tokens.read_live_connection``, which this digest does not cover.
#: The pins before it were 3.12 ``c737e1f1…0ae25127`` and 3.13
#: ``034c2925…9155f094``.
#:
#: BR-7b-1 (2026-11-07, core_brief.md §8.2): the audit row of a door call
#: (`_audit_door`) also holds ``policy``, the app scope that the door
#: checks (``door.scope``). The value comes from the manifest, never from
#: the request, and no step of branch 0 changes. The pins before it were
#: 3.12 ``ec7a40eb…a945b693`` and 3.13 ``792f53b4…a1c4ea5e`` (WS-24b). The
#: pins of the BR-7b build before the merge with WS-24b were 3.12
#: ``7c955afa…6a81b34b`` and 3.13 ``b16fc2b1…7fabf2``.
#:
#: MCP-G20 (2026-11-08, external_agent_access.md §9.2, EA3-30, task 2212):
#: `_claim_write` reads the cap and the window through
#: ``agent_oauth.write_cap`` and ``write_window_s`` (the settings
#: ``AGENT_WRITE_CAP`` and ``AGENT_WRITE_WINDOW_S``), in place of the two
#: constants. The defaults are the same, and the count, the nonce, the scope
#: and the 503 and 429 answers do not change. Nothing new is read from the
#: request: the scan and the tripwire are as before. The pins before it were
#: 3.12 ``29b8aaad…a9a2`` and 3.13 ``187571d8…21f7``. This pin needs
#: the diff-reviewer review and the independent verification.
#:
#: MCP-G28a (2026-11-11, external_agent_access.md §9.2, D209, task 2541):
#: step 2 reads the optional signed ``X-Agent-Batch`` once and in its shape,
#: on a write only, and the canonical string ends with ``batch:<key>`` only
#: when it is present (the pattern of SW-7). `_claim_call` passes the key to
#: `_claim_write` for a write of ``MCP_WRITE_ROUTES``, never for a door write.
#: `_claim_write` has two counters: the call counter (``agent_writes``) counts
#: 1 for a write with no key and 1 for each 50 rows of one key, and the row
#: counter (``agent_write_rows``) counts 1 for each write. The new helper
#: `_count_write` holds the one count, and the digest covers it. The scan and
#: the tripwire allow the one new header. The pins before it were 3.12
#: ``f5c27b8e…cdf515c`` and 3.13 ``bbc92971…3815e8cb``. This pin needs the
#: diff-reviewer review and the independent verification.
#:
#: MCP-G28a fix round 1 (2026-11-11, Opus review): a failure of the store
#: between the ``INCR`` of the batch key and the charge of the call that the
#: row was due now drops the key before the 503. The new helper
#: `_drop_unpaid_batch` binds the ROW's organization again and deletes the
#: key, best effort, and the digest covers it. Nothing new is read from the
#: request: the scan and the tripwire are as in MCP-G28a. The pins of the
#: first build were 3.12 ``170d9537…0b68b039`` and 3.13 ``ee79fd33…b9518580``.
#: This pin needs the diff-reviewer review and the independent verification.
#:
#: MCP-P1b-2 (2026-11-11, external_agent_access.md §19.5 and AD-6, task 1722):
#: step 2 reads the optional signed ``X-Agent-Approval`` once and in the shape
#: of a lower-case request id, on a write only. The canonical string gains the
#: line ``approval:<id>`` after the session line, only when it is present.
#: Step 5a' gives `_approval_of` the signed path, query and body, the matched
#: template and the ``If-Match`` values, and it forms the digest of AD-17 with
#: the binding of the ROW's connection. `_claim_call` refuses an approval on a
#: pair that is not a door write that waits for the member, or one with no
#: digest. It checks any ``<app>:write`` for the ask route. `_door_gate`
#: refuses a door write with no approval (AD-18, as before), and spends the
#: approval LAST, after the scope and the caps, in `_spend_approval`. That
#: helper opens a tenant session of the ROW's organization and calls
#: ``acb_auth.app_requests.spend``. The audit row holds the request id. The
#: scan and the tripwire allow ``x-agent-approval`` and ``if-match``. The pins
#: before it were 3.12 ``f5c27b8e…cdf515c`` and 3.13 ``bbc92971…3815e8cb``.
#: This pin needs the diff-reviewer review and the independent verification.
_BRANCH_ZERO_DIGESTS: dict[tuple[int, int], str] = {
    # MCP-P1b-2 (2026-11-11): both digests were computed from the files with
    # the steps of this test's own function, under CPython 3.12.12 and 3.13.2.
    # That reader gave the pins of main exactly. This pin needs the
    # diff-reviewer review and the independent verification.
    # CIV-14b (2026-11-12, external_agent_access.md §12.9, task 1727): branch 0
    # reads the body of a write through the new scanned helper `_signed_body`,
    # the ONE body reader (`_BODY_READER`). It reads the copy of a signed form
    # that the gateway wrapper `AgentUploadBody` keeps under the server scope
    # key `acb.agent_signed_body`, else `await request.body()`. A consumed
    # stream with no copy is the refusal `body` in `_verify_signed_request`.
    # The scope key joins `_SCOPE_KEYS` and the tripwire's list. The pins
    # before it were 3.12 ``f5c27b8e…62cdf515c`` and 3.13 ``bbc92971…13815e8cb``.
    # The 3.12 pin comes from this test's own function, and the 3.13 pin from
    # the same texts hashed under CPython 3.13.2. This pin needs the
    # diff-reviewer review and the independent verification.
    # MCP-P1b-2 after the merge with CIV-14b (2026-11-16, task 1722): the
    # spend of this slice and the `_signed_body` of CIV-14b, together.
    # `_verify_signed_request` takes `bytes | None` and gives the approval.
    # Review P2: the approval of `_claim_call` is keyword-only. The pins of
    # CIV-14b alone were 3.12 ``0733bb97…5354f3a4a`` and 3.13
    # ``74734f6e…aac2aa3bbda24``. The pins of this slice before the merge
    # were 3.12 ``1bd6d959…d876ea1d`` and 3.13 ``3484cbb6…e38ba02d``. Both
    # pins come from the same texts, hashed under CPython 3.12.3, 3.12.16
    # and 3.13.18. This test's own function gave the 3.13 pin. This pin
    # needs the diff-reviewer review and the independent verification.
    # Task 3865 (PR 2740) moved both pins. The `auth.identity_domain_mismatch`
    # warning in branch 1a is now gated by `_mismatch_due` (once per address
    # and domain per hour). Branch 0 does not change, and the bound identity
    # does not change. Diff-reviewer (Opus) APPROVE and an independent
    # verification PASS. The old pins were 3.12 ``fa6f0023…6fbfe9`` and 3.13
    # ``de650553…653174``. CPython 3.12.12 and 3.13.2 gave the new pins.
    # SBX-2 (2026-11-26, agent_sandbox.md §12.2, task 3801): the sandbox
    # sibling of branch 0. `_is_sandbox_request` and `_sandbox_user` join the
    # scan, and `_refuse_sandbox`, `_read_capability`, `_sandbox_gate` and
    # `_claim_sandbox_call` join the helpers. `get_current_user` runs the
    # sibling first. The sibling has its own header set (`_SANDBOX_HEADERS`):
    # `x-sandbox-capability` and the three headers that it reads only to
    # refuse. The scan allows them in the two sibling functions only, and the
    # tripwire only while the sibling runs (review note, 2026-11-26). The
    # trigger prefix becomes a tuple. The tripwire wraps the sibling too. The
    # pins before it were 3.12 ``acb6431c…aff7c0624`` and 3.13
    # ``caf1fed0…dd681e2bfa20885a78f6e00d93a3253d1b8d1edd6``. CPython 3.12.12
    # and 3.13.2 gave the new pins. The diff-reviewer review (Opus) gave
    # APPROVE on 6f43f4210, and it traced the sibling before branch 0 with no
    # fall-through. The independent verification (Opus) of e4a27a373 passed
    # each code item of §12.2, with 4 of 4 mutants caught. The pins did not
    # change after either one (lane-sbx, 2026-11-26).
    # SBX-3a (2026-11-27, agent_sandbox.md §12.5 decision 4, task 3802): the
    # writes of the sandbox door. Step 2 of `_sandbox_user` takes at most one
    # `X-Sandbox-Ticket` in its shape beside the capability, and a GET with a
    # ticket is 401. Step 4b reads the body through `_signed_body`, the one
    # body reader, and takes the ticket once in the new helper
    # `_take_sandbox_ticket` (GETDEL in the ROW's org, 403 `sandbox_ticket`, a
    # store fault 503). `_sandbox_gate` admits the batch pair with no steps 6
    # to 8, and with a ticket it checks `SANDBOX_WRITE_ROUTES` and the write
    # scope. The scope carries `write_scopes`, and `stamp` only from the
    # ticket. `x-sandbox-ticket` joins `_SANDBOX_HEADERS` and the tripwire's
    # list. The pins before it were 3.12 ``01b17a9f…0cf06a71`` and 3.13
    # ``46de0ff1…90246f7a``. CPython 3.12.16 and 3.13.18 gave the new pins.
    # Reviewed: the Opus diff-reviewer APPROVE of 8f89b8ca57 ("Digest
    # 82bea7a4... (py3.12) of deps.py (branch 0) approved by this review"),
    # held at 44d12c5cb0. Verified (external_agent_access.md §10.1): the
    # independent Opus ws-verifier PASS of 44d12c5cb0. Task 3802, 2026-11-27.
    # MCP-G28a after the merge with main (2026-11-28, task 2541, D209): the
    # batch key of MCP-G28a beside the approval of MCP-P1b-2, the signed body
    # of CIV-14b and the sandbox sibling of SBX-2 and SBX-3a. Step 2 reads
    # ``X-Agent-Batch`` after ``X-Agent-Approval``, and the canonical string
    # orders the optional lines session, approval, batch. `_verify_signed_request`
    # gives six values, and `_claim_call` takes the batch key keyword-only.
    # The helpers `_count_write` and `_drop_unpaid_batch` join the digest. The
    # pins of main before the merge were 3.12 ``82bea7a4…b4b467be`` and 3.13
    # ``f781ee5f…caca75904``. The pins of the PR before the merge were 3.12
    # ``1d1039e8…ccceacfdac`` and 3.13 ``6adc5684…24884e97d``. This test's own
    # function gave the new pins. This pin needs the diff-reviewer review and
    # the independent verification.
    # SW-77a (2026-11-29, task 1923, agent_coordination.md SW-77a):
    # `_claim_call` reads the pair against `agent_oauth.BOX_WRITE_ROUTES`. A
    # box pair needs a connection of credential `box` whose row holds the box
    # scope, else the coded 403 of the new helper `_box_only` (`box_only`).
    # Then the nonce and the cap of `_claim_write` with that scope. A row that
    # holds a box scope reaches no other pair (403 `box_runner_only`). The
    # pair is the matched template, and the credential and the scopes come
    # from the connection row, never from the request. The pins before it were
    # 3.12 ``dacf7efb…3d976135c`` and 3.13 ``91fe1694…f6da26f1``. This test's
    # own function gave the new pins under CPython 3.12 and 3.13. This pin
    # needs the diff-reviewer review and the independent verification.
    # EA-3c-5 (2026-11-29, task 4159): agent_signing gains the helper
    # `mint_mcp_session_for` (a GIVEN key, the HMAC of `mint_mcp_session`),
    # and `mint_mcp_session` calls it, so its output is the same. Branch 0
    # does not change. The pins before it were 3.12 d793cd5f…3bf1ae31 and
    # 3.13 dd7c026a…62614941. The Opus diff-reviewer (round 2) approved the
    # change, and the ws-verifier checked the slice. Both digests come from
    # the steps of this test under CPython 3.12.16 and 3.13.18.
    # H-444 gap 5 (2026-12-01, task 4696, D-PM-9): `get_current_user` takes
    # the header `X-Run-Agent` as the `Header` parameter `x_run_agent`, not
    # from `request`. Only branch 1a uses it, after the bearer checked, and
    # it sets `UserContext.run_agent` through `_with_run_agent`. Branch 0 and
    # the sandbox sibling do not change, and they never read the parameter.
    # The pins before it were 3.12 ``2a6509e1…f59d61701`` and 3.13
    # ``db128e76…47ce6f06e``. CPython 3.12.16 and 3.13.18 gave the new pins
    # with this test's own function. This pin needs the diff-reviewer review
    # and the independent verification.
    # H-444 gap 5, pr-check fix (2026-12-01, task 4696): the `x_run_agent`
    # parameter takes `include_in_schema=False`. The header is internal, so
    # the OpenAPI schema of each route stays as it was (fence: o22 of
    # test_mcp_oauth_own_client). The behaviour does not change. The pins
    # before it were 3.12 ``6931b02b…a9a1e50b39f1b`` and 3.13
    # ``bbc8c616…bc682c54be7e4b0b1f``. CPython 3.12 and 3.13 gave the new pins
    # with this test's own function.
    # H-444 gap 4 (2026-12-01, task 4692): `get_current_user` also takes the
    # header `X-Run-Task` as the `Header` parameter `x_run_task`, with
    # `include_in_schema=False` as `x_run_agent` has. Only branch 1a passes it
    # to `_with_run_agent`. Branch 0 and the sandbox sibling do not change.
    # The pins cover both headers. The pins before it were the gap 5 fix's,
    # 3.12 ``4174edbf…1edfb4353`` and 3.13 ``3753e501…3fabb3583``. CPython
    # 3.12.16 and 3.13.18 gave the new pins with this test's own function.
    # This pin needs the diff-reviewer review and the independent
    # verification.
    # H-444 gap 4, fix round 3 (2026-12-01, task 4692): branch 1b of
    # `get_current_user` refuses a call with `X-Run-Agent` or `X-Run-Task`
    # and no member. It returns nobody, so a run cannot reach the gateway as
    # the service principal. Branch 0 and the sandbox sibling do not change.
    # The pins before it were 3.12 ``e008f2a1…1e2f081`` and 3.13
    # ``58db6950…02ab68a9``. CPython 3.12.16 and 3.13.18 gave the new pins
    # with this test's own function. This pin needs the diff-reviewer review
    # and the independent verification.
    # H-444 gaps 5 and 4, build time (2026-12-01, task 4842): neither
    # `x_run_agent` nor `x_run_task` is a parameter of `get_current_user` now.
    # FastAPI analysed each one again in each route's dependency tree, and
    # each fresh app build got slower. Branch 1a reads
    # `request.headers.getlist(RUN_AGENT_HEADER)` and `(RUN_TASK_HEADER)`
    # after the bearer checked. Branch 1b reads both for its refusal. The scan
    # allows these reads only in a bearer branch after branch 0
    # (`_RUN_HEADERS`, B83 to B92). The tripwire takes the headers only
    # through `getlist`, and only outside branch 0, its trigger and the
    # sandbox sibling (`RUN_HEADERS`). Branch 0 and the sandbox sibling do not
    # change. The pins before it were 3.12 ``565e1544…7ab35a4e`` and 3.13
    # ``6837478f…5e28ff2a33``. The gap 5 fix alone pinned 3.12
    # ``1a76e7d4…5d5aedd3`` and 3.13 ``84bfb6d7…a0573b967``. CPython 3.12.16
    # and 3.13.18 gave the new pins with this test's own function. This pin
    # needs the diff-reviewer review and the independent verification.
    # Task 4842, fix round 1 (2026-12-01): the tripwire fails closed. A run
    # header passes only through `getlist`, and only while `_RUN_WINDOW` is
    # open. Its default is shut. Only the agent trigger opens it, when it
    # answers "not branch 0" inside `current_user_override`, and the override
    # shuts it again. So an executor thread, branch 0, the triggers and the
    # sandbox sibling all trip. The window holds `x-run-task` too, for
    # branches 1a and 1b of gap 4. `get_current_user` does not change in its
    # AST. The pins before it were 3.12 ``5b5a44dc…faad8307`` and 3.13
    # ``a5a2d7f4…a0cf493``. CPython 3.12.16 and 3.13.18 gave the new pins
    # with this test's own function. This pin needs the diff-reviewer review
    # and the independent verification.
    # MCP-G28e (2026-12-05, task 4124): step 5d counts the rows of a write
    # from its SIGNED body, through `agent_oauth.rows_of_write(pair, body)`,
    # behind `agent_write_move_rows` (default off). Off, every write is 1 row,
    # as before. On, `POST /projects/tasks/move` is 1 row for each distinct id
    # of `task_ids`, and its preview is 0 rows. `_claim_call` passes `rows` on
    # to `_claim_write`, keyword-only after the batch key. `_claim_write`
    # charges the calls of the blocks of `WRITE_ROWS_PER_CALL` rows that the
    # write crosses (1 row: the rule of MCP-G28a), and skips the row counter
    # for 0 rows. `_count_write` takes the amount. Nothing new is read from
    # the request: the body is the one branch 0 already read and verified.
    # The pins before it were 3.12 ``82d896f9…3efcb295`` and 3.13
    # ``20751d13…bfb5e368``. CPython 3.12 and 3.13 gave the new pins with this
    # test's own function. This pin needs the diff-reviewer review and the
    # independent verification.
    # Task 5267 (2026-12-05): the spend of `_spend_approval` answers the new
    # refusal `signed_out` (a connection that a revoke or an expiry killed
    # after step 4) with the 401 of a dead connection, and its audit row and
    # log name `signed_out`. The pins before it (main after MCP-G28e) were 3.12
    # ``482a5458…cbb1e6dd5`` and 3.13 ``e091732f…8e0a3a278``. CPython 3.12.16 and 3.13.18 gave the new
    # pins with this test's own function, which gives main's pins exactly on
    # main's deps.py. The Opus diff-reviewer (GO-WITH-NITS) and an independent
    # Opus verifier (PASS) reviewed the change first.
    # STU-ONE-5 (2026-12-05, ai_studio.md §6.5 rule 11, task 5277): branch 0
    # learns the scope `studio:write`. `_claim_call` refuses each pair of
    # `agent_oauth.STUDIO_ROUTES`, a read too, with `write_scope` when the
    # connection row lacks it, and a write of those pairs claims the cap with
    # `studio:write` in place of `projects:write`. The pins before it were
    # 3.12 ``a9b7216b…eb6b89db`` and 3.13 ``83b461e7…68378040``. CPython
    # 3.12.16 gave the 3.12 pin with this test's own function. CPython
    # 3.13.18 gave the 3.13 pin from the same texts, and it gave main's 3.13
    # pin exactly on main's texts. This pin needs the diff-reviewer review and
    # the independent verification.
    # SBX-2d (2026-12-09, agent_sandbox.md §12.2, the slice SBX-2d, task
    # 3993): step 5 of `_sandbox_gate` admits a POST with no ticket only for
    # a pair of the hand-held set `app_manifests.SANDBOX_POST_READ_PAIRS`,
    # one pair: `POST /connections/api/{name}/read`. Every other non-GET
    # still gets 403 `sandbox_read_only`. That pair is 404
    # `sandbox_route_unknown` unless `SANDBOX_DOOR_API_ORGS` holds the
    # organization of the ROW (`sandbox_door_api_allowed`). Steps 6 to 8 then
    # run as for a GET read, with the scope `connections:read`. The docstring
    # of `_sandbox_user` names the new case. Nothing new is read from the
    # request, and no new identity path exists: the org comes from the row.
    # The body cap of 64 KiB is in `gateway/sandbox_door.py`, outside this
    # digest. The pins before it were 3.12 ``14adc413…cfc009c5b6bf9`` and
    # 3.13 ``cf0dcb19…ea70ba561d1c9bd5bb606d1bcff6984c98a``. CPython 3.12.16
    # gave the 3.12 pin with this test's own function. CPython 3.13.18 gave
    # the 3.13 pin from the same texts, with a copy of the function that
    # gives main's two pins exactly on main's texts. Reviewed: the Opus
    # diff-review APPROVE of 2026-12-09 recomputed both pins and checked
    # that the change of `_sandbox_gate` is the minimum. Verified: the Opus
    # independent verification, PASS-WITH-FINDINGS, 2026-12-09.
    # FORGE-W12a (2026-12-12, metorite_forge.md §4.2, task 6204): `_claim_call`
    # admits a pair of `agent_oauth.BOX_READ_ROUTES` (one pair,
    # `GET /foreman/map`) only for a connection of credential `box` whose row
    # holds `box:runner`, else the coded 403 `box_only`. Such a read takes no
    # nonce and no cap. Nothing new is read from the request. The pins before
    # it were 3.12 ``8bb3faf2…c74b8122`` and 3.13 ``65de1677…c7799b85588``.
    # CPython 3.12.16 and 3.13.18 gave both new pins with this test's own
    # function, and the same function gives main's two pins on main's texts.
    # Reviewed 2026-12-12 (task 6204, FORGE-W12a): an Opus diff-review, and a
    # second agent recomputed both pins (3.12 and 3.13) from the test's own
    # method at 0336db77b1.
    # STU-MCP S1 (2026-12-23, ai_studio.md §6.9, task 6505): `_claim_call`
    # reads the scope of a Studio pair from `agent_oauth.studio_scope_of`. The
    # publish pair needs `studio:release` on the connection row in place of
    # `studio:write`, and each other pair is as before. Nothing new is read
    # from the request. The pins before it were 3.12 ``c09642ce…22ce682`` and
    # 3.13 ``768930e9…a9f0f6``. CPython 3.12.16 and 3.13.18 gave both new pins
    # with a copy of this test's function that gives main's two pins on main's
    # texts. This pin needs the diff-reviewer review and the independent
    # verification.
    # LOG-2 (2026-12-30, project_management_app.md §3.8a.4, task 7214): each
    # return of `get_current_user` goes through the new helper
    # `_bind_request_actor`, which names the actor of the database sessions.
    # `get_current_user` reads one more header, `X-Actor-Via`, and only for a
    # request that branch 0 does not own. The value can move the stamp and the
    # channel, and never the actor. No answer of any branch changes. The pins
    # before it were 3.12 ``8a1b6e6c…7ffda6fc`` and 3.13 ``be9a41aa…da6a42c7``.
    # CPython 3.12.16 and 3.13.18 gave both new pins with a copy of this
    # test's function that gives main's two pins on main's texts. This pin
    # needs the diff-reviewer review and the independent verification.
    (3, 12): "db2f7875b294726f4020db0bad05621aab7a4f778f91f98cbf9f8a27836faec7",
    (3, 13): "44ae20c71e2fadc09c9991b05215870021b5106d719bd14ad81185a06dabe110",
}

#: EA-6a: two helpers of ``deps.py`` that branch 0 calls and that never see
#: the request, so the scan does not read them. The connection read and the
#: write guard (nonce and cap) are part of the boundary all the same, so the
#: digest covers them, and an edit to either one fails the digest test.
#: MCP-P1a adds the four helpers of the app door: the claim dispatch, the door
#: gate (the door flag, AD-18, the app scope and the caps), the door read cap
#: and the audit row. None of them sees the request. MCP-P1b-2 adds the two
#: helpers of the spend: ``_approval_of``, the digest of an approved call,
#: and ``_spend_approval``, the one spend in a tenant session of the ROW's
#: organization. Neither sees the request.
#: SBX-2 adds the four helpers of the sandbox sibling: the refusal, the
#: capability read, the gate of steps 5 to 8 and the call cap. None of them
#: sees the request.
#: MCP-G28a adds ``_count_write``, the one count of a counter of the write
#: cap, and its fix round 1 adds ``_drop_unpaid_batch``, the best-effort
#: delete of a batch key whose row did not pay its call.
#: SW-77a adds ``_box_only``, the coded 403 of a box pair, and of another pair
#: from a runner connection, that ``_claim_call`` raises.
#: LOG-2 adds ``_bind_request_actor``, the one place that names the actor of a
#: request. It gets the raw ``X-Actor-Via`` value, and never the request.
_BRANCH_ZERO_HELPERS = ("_read_connection", "_claim_write", "_claim_call", "_door_gate",
                        "_claim_door_read", "_audit_door", "_approval_of",
                        "_spend_approval", "_refuse_sandbox", "_read_capability",
                        "_claim_sandbox_call", "_sandbox_gate", "_take_sandbox_ticket",
                        "_count_write", "_drop_unpaid_batch", "_box_only",
                        "_bind_request_actor")


def _branch_zero_digest() -> str:
    import ast
    import hashlib
    import os

    from acb_auth import agent_signing

    text = _module_text(deps)
    defs = _top_level_defs(deps)
    sources = dict(_sources())
    for name in _BRANCH_ZERO_HELPERS:
        sources["helper:" + name] = ast.get_source_segment(text, defs[name])  # type: ignore[arg-type]
    digest = hashlib.sha256()
    for name, source in sorted(sources.items()):
        digest.update(name.encode())
        digest.update(ast.dump(ast.parse(source)).encode())
    tripwire = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "_branch_zero_tripwire.py")
    for path in (agent_signing.__file__, tripwire):
        with open(path, encoding="utf-8-sig") as fh:
            digest.update(ast.dump(ast.parse(fh.read())).encode())
    return digest.hexdigest()


def test_branch_zero_digest_is_pinned():
    import sys

    version = sys.version_info[:2]
    assert version in _BRANCH_ZERO_DIGESTS, (
        f"No digest is pinned for Python {version[0]}.{version[1]}. "
        "Add one after review."
    )
    assert _branch_zero_digest() == _BRANCH_ZERO_DIGESTS[version], (
        "branch 0 changed. Get a diff-reviewer review and an independent "
        "verification, then update this digest in the same commit."
    )


def test_the_monitor_never_takes_the_optimizer_tool_id(monkeypatch):
    """Round 5. The RAISE hook uses tool id 3 or 4 only. Python reserves 5
    for the optimizer. With 3 and 4 both taken, arming fails loudly."""
    import sys

    from tests.unit import _branch_zero_tripwire as tripwire

    monitoring = sys.monitoring
    taken = [t for t in (3, 4) if monitoring.get_tool(t) is None]
    for tool in taken:
        monitoring.use_tool_id(tool, "test_occupies")
    try:
        with pytest.raises(RuntimeError, match="tool ids 3 and 4 are both taken"):
            monkeypatch.setattr(tripwire.MONITOR, "armed", True)
        assert tripwire.MONITOR.tool is None
    finally:
        for tool in taken:
            monitoring.free_tool_id(tool)


#: Each bypass: the function it goes into, the anchor line it goes BEFORE (at
#: that line's indentation), the inserted lines, and any helper added to the
#: scanned set. Each must give a finding ON an inserted line, or in a helper.
_A_AGENT = "    keys = agent_signing.usable_keys()\n"
_A_TEMPLATE = '    routes = getattr(request.scope.get("app"), "routes", None)\n'
_A_ONE = "    values = request.headers.getlist(name)\n"
_A_TRIGGER = "        if name.lower().startswith(agent_signing.AGENT_HEADER_PREFIX):\n"
_A_VERIFY = "    connection_header = _one_header(request, agent_signing.HEADER_CONNECTION)\n"
_A_DEF = "async def _agent_user(request: Request) -> UserContext:\n"
_A_KEYS = "    settings = get_settings()\n    forbidden = _platform_secrets()\n"
_PEER_CLIENT = "def _peer(request):\n    return request.client\n"
_A_BRANCH0 = "    if request is not None and _is_agent_request(request):\n"
_A_BEARER = "    bearer_ok = False\n"
_A_1A = "        _bind_session_member(email or x_user_email)\n"
_A_1B = "    if bearer_ok:\n"
_RUN_READ = "_h = request.headers.getlist(RUN_AGENT_HEADER)"
_BYPASSES: dict[str, tuple[str, str, list[str], dict[str, str]]] = {
    "B01 request.headers['host']": ("_agent_user", _A_AGENT, ["_h = request.headers['host']"], {}),
    "B02 request.url.hostname": ("_agent_user", _A_AGENT, ["_h = request.url.hostname"], {}),
    "B03 a scanned helper reads request.client": (
        "_agent_user", _A_AGENT, ["_h = _peer(request)"], {"_peer": _PEER_CLIENT}),
    "B03b the helper is not scanned": ("_agent_user", _A_AGENT, ["_h = _peer(request)"], {}),
    "B04 _peer(request.scope)": (
        "_agent_user", _A_AGENT, ["_h = _peer(request.scope)"],
        {"_peer": "def _peer(scope):\n    return scope.get('client')\n"}),
    "B05 getattr(request, 'url')": ("_agent_user", _A_AGENT, ["_h = getattr(request, 'url')"], {}),
    "B06 list(request.headers.raw)": (
        "_agent_user", _A_AGENT, ["_h = list(request.headers.raw)"], {}),
    "B06b request.headers.items()": (
        "_agent_user", _A_AGENT, ["_h = list(request.headers.items())"], {}),
    "B07 request.scope['server']": ("_agent_user", _A_AGENT, ["_h = request.scope['server']"], {}),
    "B08 helper(req=request)": ("_agent_user", _A_AGENT, ["_h = _helper(req=request)"], {}),
    "B09 a bytes literal": ("_agent_user", _A_AGENT, ["_h = b'x-forwarded-host'"], {}),
    "B10 a built header name": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get('x-forwarded-' + 'host')"], {}),
    "B11 a plain alias": ("_agent_user", _A_AGENT, ["_r = request", "_h = _r.url"], {}),
    "B12 request.scope.get('client')": (
        "_agent_user", _A_AGENT, ["_h = request.scope.get('client')"], {}),
    "B13 a walrus alias": (
        "_agent_user", _A_AGENT, ["if (_r := request):", "    _h = _r.url"], {}),
    "B14 an inline walrus": ("_agent_user", _A_AGENT, ["_h = (_r := request).url"], {}),
    "B15 a tuple-unpack alias": (
        "_agent_user", _A_AGENT, ["_r, _s = request, None", "_h = _r.url"], {}),
    "B16 an annotated alias": (
        "_agent_user", _A_AGENT, ["_r: str = request", "_h = _r.url"], {}),
    "B17 a for-loop alias": (
        "_agent_user", _A_AGENT, ["for _r in [request]:", "    _h = _r.url"], {}),
    "B18 a comprehension": (
        "_agent_user", _A_AGENT, ["_h = [r.url for r in (request,)]"], {}),
    "B19 a nested def with default r=request": (
        "_agent_user", _A_AGENT,
        ["def _f(r=request):", "    return r.client", "_h = _f()"], {}),
    "B20 a lambda r=request": (
        "_agent_user", _A_AGENT, ["_h = (lambda r=request: r.url)()"], {}),
    "B21 headers.get(key=chr(104)+'ost')": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get(key=chr(104) + 'ost')"], {}),
    "B22 scope.get(key=chr(99)+'lient')": (
        "_agent_user", _A_AGENT, ["_h = request.scope.get(key=chr(99) + 'lient')"], {}),
    "B23 _peer(*[request])": (
        "_agent_user", _A_AGENT, ["_h = _peer(*[request])"], {"_peer": _PEER_CLIENT}),
    "B24 _peer(**{'r': request})": (
        "_agent_user", _A_AGENT, ["_h = _peer(**{'r': request})"],
        {"_peer": "def _peer(r):\n    return r.client\n"}),
    "B25 _BOX[0] = request": ("_agent_user", _A_AGENT, ["_BOX[0] = request"], {}),
    "B26 a decorator with a default argument": (
        "_agent_user", _A_AGENT,
        ["@_deco", "def _f(r=request):", "    return r.client", "_h = _f()"], {}),
    "B27 an if-expression alias": (
        "_agent_user", _A_AGENT, ["_r = request if True else None", "_h = _r.url"], {}),
    "B28 _peer(request, None) into def _peer(x, request=None)": (
        "_agent_user", _A_AGENT, ["_h = _peer(request, None)"],
        {"_peer": "def _peer(x, request=None):\n    return x.client\n"}),
    "B29 a local function named matches": (
        "_agent_user", _A_AGENT,
        ["def matches(s):", "    return s.get('client')", "_h = matches(request.scope)"], {}),
    "B30 req: str = request in _effective_template": (
        "_effective_template", _A_TEMPLATE, ["req: str = request", "_h = req.client"], {}),
    "B31 return request": ("_agent_user", _A_AGENT, ["return request"], {}),
    "B32 request.headers.keys()": (
        "_agent_user", _A_AGENT, ["_h = list(request.headers.keys())"], {}),
    "B33 _is_agent_request = _peer_unscanned": (
        "_agent_user", _A_AGENT,
        ["_is_agent_request = _peer_unscanned", "_h = _is_agent_request(request)"], {}),
    "B34 import _route_template as _matched_template": (
        "_agent_user", _A_AGENT,
        ["from acb_auth.deps import _route_template as _matched_template",
         "_h = _matched_template(request)"], {}),
    "B35 _one_header reassigns name to chr(104)+'ost'": (
        "_one_header", _A_ONE,
        ["name = chr(104) + 'ost' if name == agent_signing.HEADER_CONNECTION else name"], {}),
    "B36 the trigger loop binds a tenant from a header name": (
        "_is_agent_request", _A_TRIGGER, ["bind_tenant(name[8:])"], {}),
    "B37 a @_traced decorator on _agent_user": ("_agent_user", _A_DEF, ["@_traced"], {}),
    "B38 a local shadow of agent_signing": (
        "_verify_signed_request", _A_VERIFY, ["agent_signing = _fake_signing"], {}),
    "B38b import json as agent_signing": (
        "_verify_signed_request", _A_VERIFY, ["import json as agent_signing"], {}),
    "B39 setattr on agent_signing": (
        "_agent_user", _A_AGENT,
        ["setattr(agent_signing, 'HEADER_' + 'CONNECTION', 'ho' + 'st')"], {}),
    "B39b an attribute write on agent_signing": (
        "_agent_user", _A_AGENT, ["agent_signing.HEADER_CONNECTION = _x"], {}),
    "B40 _one_header swaps name and falls back on an error": (
        "_one_header", _A_ONE,
        ["_orig = name", "name = 'ho' + 'st'", "try:",
         "    values = request.headers.getlist(name)",
         "except Exception:", "    name = _orig"], {}),
    "B41 repr(request.scope)": ("_agent_user", _A_AGENT, ["_h = repr(request.scope)"], {}),
    "B42 dict.get(request.scope, 'client')": (
        "_agent_user", _A_AGENT, ["_h = dict.get(request.scope, 'client')"], {}),
    "B43 dict.get(scope, 'headers') through an alias": (
        "_agent_user", _A_AGENT, ["_s = request.scope", "_h = dict.get(_s, 'headers')"], {}),
    "B44 dict.get(scope, 'server') through an alias": (
        "_agent_user", _A_AGENT, ["_s = request.scope", "_h = dict.get(_s, 'server')"], {}),
    "B45 a host read in try/except that returns SWALLOWED": (
        "_agent_user", _A_AGENT,
        ["try:", "    _h = request.url.hostname", "except Exception:",
         "    _h = 'SWALLOWED'"], {}),
    "B46 eval of a built attribute": (
        "_agent_user", _A_AGENT, ["_h = eval('request.' + 'url')"], {}),
    "B47 a global declaration": ("_agent_user", _A_AGENT, ["global _is_agent_request"], {}),
    "B48 del of a trusted name": ("_agent_user", _A_AGENT, ["del db_busy"], {}),
    "B49 a bare reference to _route_template": (
        "_agent_user", _A_AGENT, ["_fallback = _route_template"], {}),
    # ── fix round 4: construct classes ──
    "B50 sys._getframe(1)": ("_agent_user", _A_AGENT, ["_f = sys._getframe(1)"], {}),
    "B51 a traceback frame walk": (
        "_agent_user", _A_AGENT,
        ["try:", "    raise ValueError", "except ValueError as _e:",
         "    _f = _e.__traceback__.tb_frame.f_back"], {}),
    "B52 inspect.stack()": ("_agent_user", _A_AGENT, ["_f = inspect.stack()"], {}),
    "B53 dict.get on a value that holds the scope": (
        "_agent_user", _A_AGENT, ["_h = dict.get(_x, 'x-tenant-id')"], {}),
    "B54 operator.attrgetter": (
        "_agent_user", _A_AGENT, ["_g = operator.attrgetter('url')"], {}),
    "B55 type(x).__mro__": ("_agent_user", _A_AGENT, ["_t = type(_x).__mro__"], {}),
    "B56 a chained comparison on request": (
        "_agent_user", _A_AGENT, ["if request is not None is not None:", "    pass"], {}),
    "B57 a match statement": (
        "_agent_user", _A_AGENT, ["match _x:", "    case _:", "        pass"], {}),
    "B58 functools.partial": ("_agent_user", _A_AGENT, ["_p = functools.partial(_x)"], {}),
    "B59 getattr outside the allow-list": (
        "_agent_user", _A_AGENT, ["_g = getattr(_x, 'url', None)"], {}),
    "B60 from builtins import getattr as _ga": (
        "_agent_user", _A_AGENT, ["from builtins import getattr as _ga"], {}),
    "B61 a closure cell": ("_agent_user", _A_AGENT, ["_c = _x.cell_contents"], {}),
    "B62 a frame read in agent_signing.usable_keys": (
        _SIGNING + "usable_keys", _A_KEYS, ["import sys"], {}),
    "B63 a spy rebinds context in _effective_template": (
        "_effective_template", _A_TEMPLATE, ["context = _Spy()"], {}),
    "B64 gc.get_referrers": ("_agent_user", _A_AGENT, ["_r = gc.get_referrers(_x)"], {}),
    "B65 a coroutine frame": ("_agent_user", _A_AGENT, ["_f = _x.cr_frame"], {}),
    "B66 an object.__getattribute__ call": (
        "_agent_user", _A_AGENT, ["_u = object.__getattribute__(_x, 'url')"], {}),
    # Shapes that ONE rule alone catches, so each rule has its own red case.
    "B67 a bare lambda": ("_agent_user", _A_AGENT, ["_f = lambda: None"], {}),
    "B68 a bare nested def": ("_agent_user", _A_AGENT, ["def _f():", "    pass"], {}),
    "B69 a bare nested class": ("_agent_user", _A_AGENT, ["class _C:", "    pass"], {}),
    "B70 a bare chained comparison": ("_agent_user", _A_AGENT, ["_ok = 1 < _x < 3"], {}),
    # ── fix round 5: format strings and dunder names ──
    "B71 a format string walks a traceback in an except clause": (
        "_agent_user", _A_AGENT,
        ["try:", "    raise ValueError", "except ValueError as _e:",
         "    _h = '{0.__traceback__.tb_frame.f_locals[request].url.hostname}'.format(_e)"],
        {}),
    "B72 a format string reads __class__.__mro__": (
        "_agent_user", _A_AGENT, ["_h = '{0.__class__.__mro__}'.format(_x)"], {}),
    "B73 __builtins__['getattr']": (
        "_agent_user", _A_AGENT, ["_g = __builtins__['getattr']"], {}),
    # A string.Formatter reads fields by name, as str.format does.
    "B74 string.Formatter().vformat walks a traceback": (
        "_agent_user", _A_AGENT,
        ["import string", "try:", "    raise ValueError", "except ValueError as _e:",
         "    _h = string.Formatter().vformat("
         "'{0.__traceback__.tb_frame.f_back.f_locals[request].url.hostname}', (_e,), {})"],
        {}),
    "B75 a Formatter from a helper calls get_field": (
        "_agent_user", _A_AGENT, ["_h = _fmt.get_field('0.__class__', (_x,), {})"], {}),
    # ── EA-6a: the one body read stays one exact shape in one function ──
    "B76 the body read in another function": (
        "_verify_signed_request", _A_VERIFY, ["_b = await request.body()"], {}),
    "B77 the body method as a value": ("_agent_user", _A_AGENT, ["_b = request.body"], {}),
    "B78 the body read not awaited": ("_agent_user", _A_AGENT, ["_b = request.body()"], {}),
    "B79 the body read with an argument": (
        "_agent_user", _A_AGENT, ["_b = await request.body(1)"], {}),
    "B80 the request stream": ("_agent_user", _A_AGENT, ["_b = request.stream()"], {}),
    # ── SBX-2: the sibling's headers stay the sibling's ──
    "B81 branch 0 tests for authorization": (
        "_agent_user", _A_AGENT, ["_h = 'authorization' in request.headers"], {}),
    "B82 branch 0 reads x-user-email": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get('x-user-email')"], {}),
    # ── task 4842: the run header stays a read of the bearer branch only ──
    "B83 branch 0 reads X-Run-Agent": ("_agent_user", _A_AGENT, [_RUN_READ], {}),
    "B84 X-Run-Agent before the bearer check": ("get_current_user", _A_BEARER, [_RUN_READ], {}),
    "B85 an if bearer_ok before branch 0": (
        "get_current_user", _A_BRANCH0, ["if bearer_ok and x_user_email:", "    " + _RUN_READ],
        {}),
    "B86 X-Run-Agent in the test of the if": (
        "get_current_user", _A_1B,
        ["if bearer_ok and request.headers.getlist(RUN_AGENT_HEADER):", "    pass"], {}),
    "B87 X-Run-Agent in the else of the if": (
        "get_current_user", _A_1B, ["if bearer_ok:", "    pass", "else:", "    " + _RUN_READ],
        {}),
    "B88 branch 1a reads X-Run-Agent with get": (
        "get_current_user", _A_1A, ["_h = request.headers.get(RUN_AGENT_HEADER)"], {}),
    "B89 branch 1a reads X-Run-Agent through _one_header": (
        "get_current_user", _A_1A, ["_h = _one_header(request, RUN_AGENT_HEADER)"], {}),
    "B90 branch 1a reads a host header": (
        "get_current_user", _A_1A, ["_h = request.headers.getlist('host')"], {}),
    "B91 branch 1a reads another constant": (
        "get_current_user", _A_1A, ["_h = request.headers.getlist(RUN_AGENT_PATTERN)"], {}),
    "B92 branch 0 reads X-Run-Task": (
        "_agent_user", _A_AGENT, ["_h = request.headers.getlist(RUN_TASK_HEADER)"], {}),
}


def _mutated(target: str, anchor: str, lines: list[str], helpers: dict[str, str]):
    """The sources with the bypass inserted before *anchor*, and the line
    numbers it takes."""
    sources = _sources()
    source = sources[target]
    assert source.count(anchor) == 1, (target, anchor)
    indent = anchor[: len(anchor) - len(anchor.lstrip(" "))]
    first = source[: source.index(anchor)].count("\n") + 1
    block = "".join(f"{indent}{line}\n" for line in lines)
    sources[target] = source.replace(anchor, block + anchor)
    sources.update(helpers)
    return sources, set(range(first, first + len(lines)))


@pytest.mark.parametrize("label", sorted(_BYPASSES))
def test_the_scan_turns_red_for_each_bypass(label):
    """Each bypass goes into a COPY of the source, parsed with ``ast``. The real
    file never changes. Each must give a finding ON an inserted line, or in an
    added helper, so it cannot pass on a finding about something else."""
    target, anchor, lines, helpers = _BYPASSES[label]
    sources, inserted = _mutated(target, anchor, lines, helpers)
    problems = _scan(sources)
    hits = [p for p in problems
            if any(p.startswith(f"{target}:{n} ") for n in inserted)
            or any(p.startswith(f"{h}:") for h in helpers)]
    assert hits, (label, problems)


def test_the_bypass_list_has_the_count_the_spec_names():
    """79 until EA-6a, which added B76 to B80 for the body read. SBX-2 adds
    B81 and B82: a header of the sandbox sibling read in branch 0. Task 4842
    adds B83 to B92: a read of a run header outside the bearer branch."""
    assert len(_BYPASSES) == 96


# ── The runtime tripwire ─────────────────────────────────────────────────────

#: Each mutant: the function, its anchor, and the lines inserted (compiled
#: from a string; the real file never changes).
_TRIPWIRE_MUTANTS: dict[str, tuple[str, str, list[str]]] = {
    "request.url.hostname": ("_agent_user", _A_AGENT, ["_h = request.url.hostname"]),
    "request.client": ("_agent_user", _A_AGENT, ["_h = request.client"]),
    "headers.get('host')": ("_agent_user", _A_AGENT, ["_h = request.headers.get('host')"]),
    "headers.get(chr(104)+'ost')": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get(chr(104) + 'ost')"]),
    "an annotated alias": ("_agent_user", _A_AGENT, ["_r: object = request", "_h = _r.url"]),
    "repr(request.scope)": ("_agent_user", _A_AGENT, ["_h = repr(request.scope)"]),
    "dict.get(scope, 'headers')": (
        "_agent_user", _A_AGENT, ["_h = dict.get(request.scope, 'headers')"]),
    "dict.get(scope, 'server')": (
        "_agent_user", _A_AGENT, ["_h = dict.get(request.scope, 'server')"]),
    "request._real": ("_agent_user", _A_AGENT, ["_h = request._real.headers.get('host')"]),
    "request.headers._real": (
        "_agent_user", _A_AGENT, ["_h = request.headers._real.get('host')"]),
    "a host read swallowed by except Exception": (
        "_agent_user", _A_AGENT,
        ["try:", "    _h = request.url.hostname", "except Exception:",
         "    _h = 'SWALLOWED'"]),
    "a host read swallowed by a bare except": (
        "_agent_user", _A_AGENT,
        ["try:", "    _h = request.headers.get('host')", "except:  # noqa: E722",
         "    _h = 'SWALLOWED'"]),
    "_one_header swaps name and falls back": (
        "_one_header", _A_ONE,
        ["_orig = name", "name = 'ho' + 'st'", "try:",
         "    _v = request.headers.getlist(name)",
         "except BaseException:", "    name = _orig"]),
    "scope.get('type') outside matches": (
        "_agent_user", _A_AGENT, ["_h = request.scope.get('type')"]),
    # ── fix round 4 ──
    "3a a str subclass whose lower() changes": (
        "_agent_user", _A_AGENT,
        ["class _Sly(str):",
         "    calls = [0]",
         "    def lower(self):",
         "        self.calls[0] += 1",
         "        return 'x-agent-connection' if self.calls[0] == 1 else 'host'",
         "_h = request.headers.get(_Sly('Host'))"]),
    # ── SBX-2: a header of the sandbox sibling, read in branch 0 ──
    "branch 0 reads authorization": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get('authorization')"]),
    "branch 0 tests for x-sandbox-capability": (
        "_agent_user", _A_AGENT, ["_h = 'x-sandbox-capability' in request.headers"]),
    "3b dict.get on the scope, TypeError caught": (
        "_agent_user", _A_AGENT,
        ["try:", "    _h = dict.get(request.scope, 'server')",
         "except Exception:", "    _h = None"]),
    "3c matches() on a fake receiver, error caught": (
        "_agent_user", _A_AGENT,
        ["import fastapi.routing as _fr",
         "class _Fake:",
         "    pass",
         "try:",
         "    _fr.APIRoute.matches(_Fake(), request.scope)",
         "except Exception:",
         "    pass"]),
    # ── task 4842: the run header is a read of branch 1a, never of branch 0 ──
    "branch 0 reads X-Run-Agent": (
        "_agent_user", _A_AGENT, ["_h = request.headers.getlist(RUN_AGENT_HEADER)"]),
    "branch 0 reads X-Run-Agent with get": (
        "_agent_user", _A_AGENT, ["_h = request.headers.get(RUN_AGENT_HEADER)"]),
    "branch 0 reads X-Run-Task": (
        "_agent_user", _A_AGENT, ["_h = request.headers.getlist(RUN_TASK_HEADER)"]),
    # ── EA-6a: a GET never reads its body, even when the error is caught ──
    "a GET reads the body, error caught": (
        "_agent_user", _A_AGENT,
        ["try:", "    _b = await request.body()", "except BaseException:",
         "    _b = b''"]),
}


def _mutant(target: str, anchor: str, lines: list[str]):
    """*target* with *lines* inserted, compiled in ``deps``' globals. The
    source comes from the module FILE (``_sources``), never ``inspect``."""
    source = _sources()[target]
    assert source.count(anchor) == 1
    indent = anchor[: len(anchor) - len(anchor.lstrip(" "))]
    block = "".join(f"{indent}{line}\n" for line in lines)
    namespace: dict = {}
    exec(compile(source.replace(anchor, block + anchor), f"<mutant {target}>", "exec"),
         vars(deps), namespace)
    return namespace[target]


@pytest.fixture
def tripwire_armed(monkeypatch):
    """Arm the tripwire, and assert at teardown that nothing tripped."""
    from tests.unit import _branch_zero_tripwire as tripwire

    yield tripwire
    tripwire.assert_clean()


def test_the_tripwire_passes_the_real_branch_zero(monkeypatch, tripwire_armed):
    from fastapi.testclient import TestClient

    app, seen = _signed_app(monkeypatch, row_org=ORG, member_org=ORG)
    armed = tripwire_armed.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = (
        tripwire_armed.current_user_override(armed))
    with TestClient(app) as client:
        answer = client.get(_TASK, headers=_signed_headers(ORG))
    assert answer.status_code == 200, answer.text
    assert answer.json()["org"] == ORG
    assert seen == [ORG]


@pytest.mark.parametrize("label", sorted(_TRIPWIRE_MUTANTS))
def test_the_tripwire_catches_a_mutated_branch_zero(monkeypatch, label):
    """The mutant is compiled from a string; the real file never changes. It
    must trip DURING the request or leave a violation for TEARDOWN, even when
    it catches the error and answers normally."""
    from fastapi.testclient import TestClient

    from tests.unit import _branch_zero_tripwire as tripwire

    target, anchor, lines = _TRIPWIRE_MUTANTS[label]
    app, _ = _signed_app(monkeypatch, row_org=ORG, member_org=ORG)
    mutant = _mutant(target, anchor, lines)
    if target == "_agent_user":
        armed = tripwire.arm(monkeypatch, deps, agent_user=mutant)
    else:
        monkeypatch.setattr(deps, target, mutant)
        armed = tripwire.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = tripwire.current_user_override(armed)
    raised: BaseException | None = None
    try:
        with TestClient(app) as client:
            client.get(_TASK, headers=_signed_headers(ORG))
    except BaseException as exc:  # the point: nothing swallows it
        raised = exc
    found = list(tripwire.VIOLATIONS)
    tripwire.VIOLATIONS.clear()
    assert found or isinstance(raised, (TypeError, tripwire.TripwireError)), (
        label, raised)
    if not isinstance(raised, TypeError):
        assert found, (label, "no violation recorded for the teardown check")


def test_a_swallowed_violation_still_fails_the_teardown(monkeypatch):
    """The verifier's mutant: it catches the tripwire error and falls back, so
    the request answers 200. The violation is recorded anyway, and the
    teardown check (``assert_clean``) fails on it."""
    from fastapi.testclient import TestClient

    from tests.unit import _branch_zero_tripwire as tripwire

    app, _ = _signed_app(monkeypatch, row_org=ORG, member_org=ORG)
    mutant = _mutant("_agent_user", _A_AGENT,
                     ["try:", "    _h = request.url.hostname",
                      "except BaseException:", "    _h = 'SWALLOWED'"])
    armed = tripwire.arm(monkeypatch, deps, agent_user=mutant)
    app.dependency_overrides[deps.get_current_user] = tripwire.current_user_override(armed)
    with TestClient(app) as client:
        answer = client.get(_TASK, headers=_signed_headers(ORG))
    assert answer.status_code == 200, "the mutant swallowed the error"
    with pytest.raises(AssertionError, match=r"request.url"):
        tripwire.assert_clean()


# ── task 4842: the run window of the tripwire fails closed ──────────────────

_RUN_CALL = {"Authorization": "Bearer tok", "X-User-Email": "priya@fracktal.in",
             "X-Run-Agent": "planner"}
_EXECUTOR_READ = [
    "import asyncio",
    "_h = await asyncio.get_running_loop().run_in_executor(",
    "    None, request.headers.getlist, RUN_AGENT_HEADER)",
]


def _run_app(monkeypatch):
    """A one-route app that answers the run agent of its caller. The bearer
    is ``tok``, and identity and access resolve with no database."""
    from acb_auth.permissions import build_access
    from fastapi import Depends, FastAPI

    async def access(email, legacy_role=None, record_request=False):
        return build_access([], [], is_active=True)

    async def identity(email):
        return ("22222222-2222-2222-2222-222222222222", ORG)

    monkeypatch.setattr(deps, "resolve_access", access)
    monkeypatch.setattr(deps, "resolve_identity", identity)
    monkeypatch.setattr(deps, "_get_internal_token", lambda: "tok")
    app = FastAPI()

    @app.get("/whoami")
    async def whoami(user=Depends(deps.get_current_user)):
        return {"email": user.email, "run_agent": user.run_agent}

    return app


def test_the_run_window_lets_branch_1a_read_the_run_header(monkeypatch, tripwire_armed):
    """The real branch 1a reads ``X-Run-Agent`` under the tripwire, with no
    violation. The window is shut again after the call."""
    from fastapi.testclient import TestClient

    app = _run_app(monkeypatch)
    armed = tripwire_armed.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = (
        tripwire_armed.current_user_override(armed))
    with TestClient(app) as client:
        answer = client.get("/whoami", headers=_RUN_CALL)
    assert answer.status_code == 200, answer.text
    assert answer.json()["run_agent"] == "planner"
    assert "x-run-agent" in armed.header_reads


def test_the_override_shuts_the_run_window_in_its_own_context(monkeypatch):
    """The override shuts the window again when ``get_current_user`` returns.
    One task runs the override, reads the window, and then reads the run
    header as branch 0 would, so every step sees the SAME context. With the
    reset in the override gone, the window stays open and this turns red."""
    import asyncio

    from starlette.requests import Request

    from tests.unit import _branch_zero_tripwire as tripwire

    _run_app(monkeypatch)  # the bearer, the identity and the access
    armed = tripwire.arm(monkeypatch, deps)
    override = tripwire.current_user_override(armed)
    headers = [(k.lower().encode(), v.encode()) for k, v in _RUN_CALL.items()]
    real = Request({"type": "http", "method": "GET", "path": "/whoami",
                    "query_string": b"", "headers": headers})

    async def one_task():
        user = await override(x_user_email=_RUN_CALL["X-User-Email"], x_user_role=None,
                              authorization=_RUN_CALL["Authorization"], request=real)
        window = tripwire._RUN_WINDOW.get()
        try:
            tripwire.wrap(real).headers.getlist("X-Run-Agent")
            tripped = False
        except tripwire.TripwireError:
            tripped = True
        return user.run_agent, window, tripped

    try:
        run_agent, window, tripped = asyncio.run(one_task())
    finally:
        found = list(tripwire.VIOLATIONS)
        tripwire.VIOLATIONS.clear()
    assert run_agent == "planner"
    assert window is False
    assert tripped, "a read after the override returned did not trip"
    assert found == ["the header 'X-Run-Agent' (type str)"]


def test_an_executor_thread_never_inherits_the_run_window():
    """The window fails closed. With the window open here, an executor
    thread, which does not copy the context, still trips on the read."""
    from concurrent.futures import ThreadPoolExecutor

    from starlette.requests import Request

    from tests.unit import _branch_zero_tripwire as tripwire

    real = Request({"type": "http", "method": "GET", "path": "/x", "query_string": b"",
                    "headers": [(b"x-run-agent", b"planner")]})
    wrapped = tripwire.wrap(real)
    assert tripwire._RUN_WINDOW.get() is False
    token = tripwire._RUN_WINDOW.set(True)
    try:
        assert wrapped.headers.getlist("X-Run-Agent") == ["planner"]
        with ThreadPoolExecutor(1) as pool, pytest.raises(tripwire.TripwireError):
            pool.submit(wrapped.headers.getlist, "X-Run-Agent").result()
        with pytest.raises(tripwire.TripwireError):
            wrapped.headers.get("X-Run-Agent")
    finally:
        tripwire._RUN_WINDOW.reset(token)
        tripwire.VIOLATIONS.clear()


#: Each case: the function it goes into, the anchor, the inserted lines, and
#: the headers of the call. Each must trip. Each one kills a tripwire mutant:
#: (a) ``get`` takes the run headers, (b) the sandbox sibling or its trigger
#: may read them, (c) the agent trigger opens the window before it answers,
#: (d) the window is open by default, so an executor thread can read them.
_RUN_WINDOW_MUTANTS: dict[str, tuple[str, str, list[str], dict[str, str]]] = {
    "(a) branch 1a reads the run header with get": (
        "get_current_user", _A_1A, ["_h = request.headers.get(RUN_AGENT_HEADER)"], _RUN_CALL),
    "(b) the sandbox sibling reads the run header": (
        "_sandbox_user", "    method = request.method.upper()\n", [_RUN_READ],
        {"X-Sandbox-Capability": "cap", "X-Run-Agent": "planner"}),
    "(b) the sandbox trigger reads the run header": (
        "_is_sandbox_request",
        "    for name in request.headers:  # noqa: SIM110 - the scan reads this loop shape\n",
        [_RUN_READ], _RUN_CALL),
    "(c) the agent trigger reads the run header": (
        "_is_agent_request", _A_TRIGGER, [_RUN_READ], _RUN_CALL),
    "(d) branch 0 reads the run header in an executor thread": (
        "_agent_user", _A_AGENT, _EXECUTOR_READ, {"signed": "yes"}),
    "(d) branch 1a reads the run header in an executor thread": (
        "get_current_user", _A_1A, _EXECUTOR_READ, _RUN_CALL),
    # Gap 4: the task header of the run, by the same window.
    "(a) branch 1a reads X-Run-Task with get": (
        "get_current_user", _A_1A, ["_h = request.headers.get(RUN_TASK_HEADER)"],
        {**_RUN_CALL, "X-Run-Task": "55555555-5555-5555-5555-555555555555"}),
    "(d) branch 1b reads X-Run-Task in an executor thread": (
        "get_current_user", _A_1B,
        ["import asyncio",
         "_h = await asyncio.get_running_loop().run_in_executor(",
         "    None, request.headers.getlist, RUN_TASK_HEADER)"],
        {"Authorization": "Bearer tok", "X-Run-Task": "55555555-5555-5555-5555-555555555555"}),
}


@pytest.mark.parametrize("label", sorted(_RUN_WINDOW_MUTANTS))
def test_the_run_window_catches_each_read_outside_it(monkeypatch, label):
    """Task 4842, R7 for the tripwire itself. Each read of a run header
    outside the open window, or by a method other than ``getlist``, trips."""
    from fastapi.testclient import TestClient

    from tests.unit import _branch_zero_tripwire as tripwire

    target, anchor, lines, headers = _RUN_WINDOW_MUTANTS[label]
    path = "/whoami"
    if "signed" in headers:  # a real branch-0 call, with the run header too
        app, _ = _signed_app(monkeypatch, row_org=ORG, member_org=ORG)
        path, headers = _TASK, {**_signed_headers(ORG), "X-Run-Agent": "planner"}
    else:
        app = _run_app(monkeypatch)
    route_dependency = deps.get_current_user  # the key the route holds
    mutant = _mutant(target, anchor, lines)
    if target == "_agent_user":
        armed = tripwire.arm(monkeypatch, deps, agent_user=mutant)
    else:
        monkeypatch.setattr(deps, target, mutant)
        armed = tripwire.arm(monkeypatch, deps)
    app.dependency_overrides[route_dependency] = tripwire.current_user_override(armed)
    raised: BaseException | None = None
    try:
        with TestClient(app) as client:
            client.get(path, headers=headers)
    except BaseException as exc:  # the point: nothing swallows it
        raised = exc
    found = list(tripwire.VIOLATIONS)
    tripwire.VIOLATIONS.clear()
    assert any("x-run-agent" in f.lower() or "x-run-task" in f.lower() for f in found), (
        label, found, raised)


def test_the_tripwire_error_is_not_an_exception():
    from tests.unit import _branch_zero_tripwire as tripwire

    assert issubclass(tripwire.TripwireError, BaseException)
    assert not issubclass(tripwire.TripwireError, Exception)


def test_the_real_request_is_not_an_attribute_of_the_wrapper(monkeypatch):
    from starlette.requests import Request

    from tests.unit import _branch_zero_tripwire as tripwire

    real = Request({"type": "http", "method": "GET", "path": "/x", "headers": [
        (b"host", b"other-org.metorite.com")], "query_string": b""})
    wrapped = tripwire.wrap(real)
    for reach in (lambda: wrapped._real, lambda: wrapped.headers._real,
                  lambda: wrapped.scope._real, lambda: vars(wrapped)):
        with pytest.raises((tripwire.TripwireError, TypeError)):
            reach()
    with pytest.raises(TypeError):
        dict.get(wrapped.scope, "client")
    tripwire.VIOLATIONS.clear()


def test_a_route_served_at_two_prefixes_runs_under_the_tripwire(monkeypatch, tripwire_armed):
    """With one route object at two prefixes, ``_effective_template`` asks
    ``context.matches(request.scope)``. That path runs under the tripwire, and
    the matcher reads only keys of ``MATCHES_SCOPE_KEYS``. A read of a
    matches key OUTSIDE the matcher still trips (the mutant
    ``scope.get('type') outside matches``)."""
    from acb_common.db import current_tenant
    from fastapi import APIRouter, Depends, FastAPI
    from fastapi.testclient import TestClient
    from gateway.main import TenantScopeMiddleware

    _signed_app(monkeypatch, row_org=ORG, member_org=ORG)  # arms branch 0
    router = APIRouter()

    @router.get("/tasks/{task_id}")
    async def task(task_id: str, user=Depends(deps.get_current_user)):
        return {"email": user.email, "tenant": current_tenant()}

    app = FastAPI()
    app.add_middleware(TenantScopeMiddleware)
    app.include_router(router, prefix="/projects")
    app.include_router(router, prefix="/alt")
    armed = tripwire_armed.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = (
        tripwire_armed.current_user_override(armed))
    with TestClient(app) as client:
        answer = client.get(_TASK, headers=_signed_headers(ORG))
    assert answer.status_code == 200, answer.text
    assert answer.json()["tenant"] == ORG
    matched = {k.split(":", 1)[1] for k in armed.scope_reads if k.startswith("matches:")}
    assert matched, "the two-prefix path did not call matches"
    assert matched <= tripwire_armed.MATCHES_SCOPE_KEYS
    plain = {k for k in armed.scope_reads if not k.startswith("matches:")}
    # CIV-14b: a GET reads no body, so it never reads the kept body of a form.
    assert plain == tripwire_armed.ALLOWED_SCOPE_KEYS - {"acb.agent_signed_body"}


def _signed_app(monkeypatch, *, row_org: str, member_org: str):
    """A one-route app behind the tenant middleware, branch 0 armed, and a
    connection row whose organization is ``row_org``."""
    from acb_auth import agent_tokens
    from acb_auth.agent_tokens import LiveConnection
    from acb_auth.permissions import build_access
    from acb_common import get_settings
    from fastapi import Depends, FastAPI
    from gateway.main import TenantScopeMiddleware

    settings = get_settings()
    monkeypatch.setattr(settings, "agent_access_enabled", True)
    monkeypatch.setattr(settings, "agent_edge_signing_key", _AGENT_KEY)
    monkeypatch.setattr(settings, "agent_edge_signing_key_previous", "")

    async def read(org, conn):
        return LiveConnection(
            connection_id=conn, organization_id=row_org,
            member_email="priya@fracktal.in", client_origin="https://client.example",
            scopes=("projects:read",), pinned_projects=(), include_personal=True)

    async def access(email, legacy_role=None, record_request=False):
        return build_access(["feature:projects"], [], is_active=True)

    async def identity(email):
        return ("22222222-2222-2222-2222-222222222222", member_org)

    monkeypatch.setattr(agent_tokens, "read_live_connection", read)
    monkeypatch.setattr(deps, "resolve_access", access)
    monkeypatch.setattr(deps, "resolve_identity", identity)

    seen: list[str | None] = []
    app = FastAPI()
    app.add_middleware(TenantScopeMiddleware)

    @app.get("/projects/tasks/{task_id}")
    async def task(task_id: str, user=Depends(deps.get_current_user)):
        seen.append(current_tenant())
        return {"email": user.email, "org": user.organization_id}

    return app, seen


_AGENT_KEY = "tenant-binding-suite-signing-key-0123456789"
_OTHER_ORG = "33333333-3333-3333-3333-333333333333"
_CONN = "44444444-4444-4444-4444-444444444444"
_TASK = "/projects/tasks/55555555-5555-5555-5555-555555555555"


def _signed_headers(signed_org: str) -> dict[str, str]:
    from acb_auth import agent_signing

    return agent_signing.signed_headers(
        _AGENT_KEY, organization_id=signed_org, connection_id=_CONN,
        actor_via="mcp:client.example", method="GET", path=_TASK)


def test_branch_zero_binds_the_rows_organization_and_no_header_moves_it(
        monkeypatch, tripwire_armed):
    """Host, forwarded and organization headers beside a signed request do
    not move the tenant. It is the organization of the connection row, which
    the member's own resolve agrees with. Branch 0 runs under the tripwire."""
    from fastapi.testclient import TestClient

    app, seen = _signed_app(monkeypatch, row_org=ORG, member_org=ORG)
    armed = tripwire_armed.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = (
        tripwire_armed.current_user_override(armed))
    headers = {
        **_signed_headers(ORG),
        "Host": "other-org.metorite.com",
        "X-Forwarded-Host": "other-org.metorite.com",
        "X-Organization-Id": _OTHER_ORG,
        "X-Tenant-Id": _OTHER_ORG,
    }
    with TestClient(app) as client:
        answer = client.get(_TASK, headers=headers)
    assert answer.status_code == 200, answer.text
    assert answer.json()["org"] == ORG
    assert seen == [ORG]


def test_a_signed_organization_that_differs_from_the_row_is_refused(
        monkeypatch, tripwire_armed):
    """The row and the member agree on ``_OTHER_ORG``, and the request signs
    ``ORG``. The signed organization must EQUAL the row's, so this is the
    anonymous context, and no route runs. Branch 0 runs under the tripwire."""
    from fastapi.testclient import TestClient

    app, seen = _signed_app(monkeypatch, row_org=_OTHER_ORG, member_org=_OTHER_ORG)
    armed = tripwire_armed.arm(monkeypatch, deps)
    app.dependency_overrides[deps.get_current_user] = (
        tripwire_armed.current_user_override(armed))
    with TestClient(app) as client:
        answer = client.get(_TASK, headers=_signed_headers(ORG))
    assert answer.status_code == 200
    assert answer.json() == {"email": None, "org": None}
    assert seen == [None], "a refused branch 0 binds no tenant"


async def test_a_non_http_scope_is_passed_through_untouched(identity):
    from gateway.main import TenantScopeMiddleware

    called: list[str] = []

    async def app(scope, receive, send):
        called.append(scope["type"])

    bind_tenant(ORG)
    await TenantScopeMiddleware(app)({"type": "lifespan"}, None, None)
    assert called == ["lifespan"]
    # a lifespan passthrough neither opens nor closes a scope
    assert current_tenant() == ORG


#: MCP-P1b-1. Names that would let a request body or a query steer the
#: tenant, the member or the connection of an app request (R5, R11).
_TENANT_LIKE = ("organization", "org", "tenant", "member", "email", "connection", "user",
                "via", "binding", "cls", "class")


def test_the_app_request_routes_take_no_tenant_from_input():
    """MCP-P1b-1 (§19.8). The four routes of an app request take the org from
    the bound session and the member from ``user.email``. Each body model
    forbids extra keys and holds no field that names an org, a member, a
    connection or a class. No route takes such a parameter. Mutation M13
    (read ``organization_id`` from the body) turns this red."""
    import inspect

    from fastapi.routing import APIRoute
    from gateway.routes import agent_requests

    for model in (agent_requests.AppRequestIn, agent_requests.DecisionIn):
        assert model.model_config.get("extra") == "forbid", model.__name__
        for name in model.model_fields:
            assert not any(word in name.lower() for word in _TENANT_LIKE), (model.__name__, name)
    routes = [r for r in agent_requests.router.routes if isinstance(r, APIRoute)]
    assert len(routes) == 4
    for route in routes:
        for name in inspect.signature(route.endpoint).parameters:
            if name in ("user", "payload", "response"):
                continue
            assert not any(word in name.lower() for word in _TENANT_LIKE), (route.path, name)
