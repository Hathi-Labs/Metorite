"""CRM-FORMS UX-8 (task 5018): a form never reads a credit, a plan or a lifecycle.

Spec: ``project-docs/specs/crm_conversational.md`` CRM-M10, decision 5, and
"UX-8 build notes". A form never drops a lead for a credit, seat or plan
limit. Today this is true by construction: no module of the form path calls
the Router, reads a credit balance, or reads the org lifecycle. This static
fence keeps it true (R7).

The check walks the syntax tree of each module of the form path:

1. No import of ``acb_llm`` (the Router and its 402), a credit, seat or
   billing module, or the Console lifecycle read
   (``acb_auth.console_resolve``, ``customer_console``). An import inside a
   function counts too.
2. No name, attribute or string in the code says ``registry_status`` or
   ``registry_capabilities``. Those columns are display data, and no code may
   gate on them (``console_resolve.py``, ``routes/admin/me.py``). A docstring
   may name them.

The checker itself is proved on a small bad source, so a broken walk fails
here and never passes in silence.

⚠️ Limits: the fence reads DIRECT imports and LITERAL names only. It does
not follow an import into the module that it imports, and it does not see a
name that the code builds at run time (``getattr`` with a joined string).
A reviewer still reads a new import of the form path.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"

#: The modules of the form path (UX-8 build notes). Paths are under the gateway.
FORM_PATH: tuple[str, ...] = (
    "routes/crm/public_form.py",
    "routes/crm/forms.py",
    "routes/crm/form_page.py",
    "routes/crm/form_layout.py",  # WF-3e: the layouts, constants and no SQL
    # WF-4 LP-1 (task 5900): the landing page of a form.
    "routes/crm/form_landing.py",
    "routes/crm/form_pictures.py",
    # WF-1a (task 5891): the look of the page, and the previews.
    "routes/crm/form_design.py",
    "routes/crm/form_preview.py",
    # WF-2b (task 5895): the rules that pick the pipeline of an answer.
    "routes/crm/form_routing.py",
    # CRM-M10-UX-5 (task 5015): where a form was seen.
    "routes/crm/form_seen.py",
    "routes/crm/form_embed.py",
    "routes/crm/form_lead.py",
    "routes/crm/form_deal.py",
    "routes/crm/form_targets.py",
    # WF-2c (task 5896): a module of the company as a place.
    "routes/crm/form_module.py",
    # WF-2d (task 5897): a module from the questions of a form.
    "routes/crm/form_new_module.py",
    # WF-3c (task 6092): the draft and the old versions of a live form.
    "routes/crm/form_versions.py",
    # WF-3d (task 6093): choose many, a rating and "show only if".
    "routes/crm/form_kit.py",
    "form_targets.py",
    "routes/crm/form_consent.py",
    "routes/crm/form_retry.py",
    "routes/crm/form_mail.py",
    "routes/crm/form_mail_job.py",
    # CRM-M10-UX-4 (task 5014): the test submit of a CRM admin.
    "routes/crm/form_test.py",
    # CRM-M10-UX-1b2 (task 5568): the try of a CRM admin on a failed answer.
    "routes/crm/form_again.py",
    # CRM-M10-UX-7b (task 5017): the delete of one submission by a CRM admin.
    "routes/crm/form_erase.py",
    "public_door.py",
    "routes/public_door.py",
)

#: An import of one of these, or of a module under one, is refused.
FORBIDDEN_IMPORTS: tuple[str, ...] = (
    "acb_llm",
    "acb_auth.console_resolve",
    "acb_skills.sandbox_meter",
    "customer_console",
    "gateway.provider_alerts",
    "gateway.routes.admin.me",
    "gateway.routes.billing",
    "gateway.routes.projects.limit_pause",
    "gateway.routes.seats",
)

#: No code of the form path names these. They are display data only.
FORBIDDEN_NAMES: tuple[str, ...] = ("registry_status", "registry_capabilities")


def _module_name(rel: str) -> str:
    return "gateway." + rel.removesuffix(".py").replace("/", ".")


def _imports(tree: ast.AST, module: str) -> set[str]:
    """Each module that *tree* imports, as a dotted name. ``from a import b``
    gives both ``a`` and ``a.b``, so an import of a submodule is seen."""
    package = module.rsplit(".", 1)[0]
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = package.split(".")
                parts = parts[:len(parts) - (node.level - 1)]
                base = ".".join([*parts, base] if base else parts)
            out.add(base)
            out.update(f"{base}.{alias.name}" for alias in node.names)
    return out


def _docstrings(tree: ast.AST) -> set[int]:
    """The ids of the string nodes that are docstrings."""
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                ids.add(id(body[0].value))
    return ids


def _named(tree: ast.AST) -> set[str]:
    """Each forbidden name that the code of *tree* says, outside a docstring."""
    skip = _docstrings(tree)
    hits: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            words = [node.id]
        elif isinstance(node, ast.Attribute):
            words = [node.attr]
        elif isinstance(node, ast.alias):
            words = [node.name, node.asname or ""]
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            words = [node.value]
        else:
            continue
        hits.update(n for n in FORBIDDEN_NAMES for w in words if n in w)
    return hits


def problems(source: str, module: str) -> list[str]:
    """The breaches of decision 5 in one module source. Empty when clean."""
    tree = ast.parse(source)
    found = [f"imports {name}" for name in sorted(_imports(tree, module))
             for bad in FORBIDDEN_IMPORTS if name == bad or name.startswith(bad + ".")]
    found += [f"names {name}" for name in sorted(_named(tree))]
    return found


@pytest.mark.parametrize("rel", FORM_PATH)
def test_no_form_module_reads_a_credit_a_plan_or_a_lifecycle(rel: str) -> None:
    path = _GATEWAY / rel
    assert path.is_file(), f"the form path moved: {rel}"
    assert problems(path.read_text(encoding="utf-8"), _module_name(rel)) == []


def test_each_crm_form_module_is_on_the_list() -> None:
    """A new ``form_*.py`` or ``public_form*.py`` module of CRM joins the list."""
    crm = _GATEWAY / "routes" / "crm"
    found = {p.relative_to(_GATEWAY).as_posix()
             for pattern in ("form_*.py", "public_form*.py") for p in crm.glob(pattern)}
    assert found <= set(FORM_PATH), sorted(found - set(FORM_PATH))


@pytest.mark.parametrize(("source", "want"), [
    ("from acb_llm import routed\n", "imports acb_llm"),
    ("import acb_llm.routed as r\n", "imports acb_llm.routed"),
    ("def f():\n    from acb_auth import console_resolve\n",
     "imports acb_auth.console_resolve"),
    ("from gateway.routes import billing\n", "imports gateway.routes.billing"),
    ("from ..seats import x\n", "imports gateway.routes.seats"),
    ("def f(org):\n    return org.registry_status\n", "names registry_status"),
    ("SQL = 'SELECT registry_capabilities FROM organization'\n",
     "names registry_capabilities"),
])
def test_the_checker_finds_a_breach(source: str, want: str) -> None:
    assert want in problems(source, "gateway.routes.crm.form_fake")


def test_the_checker_lets_a_docstring_name_the_column() -> None:
    source = '"""It never reads registry_status."""\nimport json\n'
    assert problems(source, "gateway.routes.crm.form_fake") == []
