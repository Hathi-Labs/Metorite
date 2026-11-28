"""The brand layer for backend words (AROH-3c, Metorite task 4256, epic 4236).

A member reads words that the gateway makes: errors, cards, WhatsApp messages
and chart images. With ``BRAND=aroh`` they name Aroh. The seam is
``acb_common.brand``: ``branded()`` for a literal and ``{product_name()}`` in
an f-string. There is no second setting.

Fences:

1. With no ``BRAND``, ``branded()`` returns its input unchanged.
2. Each literal in the gateway that holds the word "Metorite" goes through the
   brand. ``KEPT`` names the files where the word is a machine name or text
   for our own engineers.
3. No f-string goes into ``branded()``: it would rewrite a member's own words.
4. With ``BRAND=aroh``, a fresh process that imports the modules reads "Aroh".
5. The chart image mark follows the brand, and Metorite sends the same request
   as before.
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from acb_common import brand as brand_mod
from acb_common.brand import BRANDS, branded

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = ROOT / "apps" / "services" / "gateway" / "gateway"
SKILLS = ROOT / "packages" / "acb_skills" / "acb_skills"

#: The files outside the gateway whose words a member reads.
SKILL_FILES = [
    *(SKILLS / n for n in ("whatsapp_engine.py", "whatsapp_render.py", "whatsapp_ui.py")),
    ROOT / "packages/acb_auth/acb_auth/deps.py",
    ROOT / "packages/acb_common/acb_common/app_manifests/projects.py",
    ROOT / "packages/acb_playbook/acb_playbook/kit_zip.py",
    ROOT / "apps/services/email_ingestion/email_ingestion/providers/imap.py",
    ROOT / "apps/services/whatsapp_ingestion/whatsapp_ingestion/persist.py",
]

#: ``whatsapp_ui`` text that the MODEL reads, not the member.
MODEL_ONLY = ('"Confirm" and "Cancel" are Metorite',)

#: The word, outside a ``[Metorite`` platform tag. The chat sanitisers match
#: that tag, so it is a protocol marker and keeps its name.
WORD = re.compile(r"(?<!\[)\bMetorite\b")

#: Gateway files that keep a literal "Metorite", with the reason.
KEPT = {
    "connections/github_app.py": "the User-Agent of our GitHub calls",
    "routes/email/automation/senders.py": "the User-Agent of an unsubscribe call",
    "routes/email/transport/attachments.py": "the User-Agent of the image proxy",
    "routes/workflows/tools.py": "the User-Agent of a workflow HTTP step",
    "routes/apps/durability.py": "the git identity of an app checkpoint",
    "routes/monorepo_pr.py": "a pull request on our own monorepo, for our engineers",
}

#: AROH-3b (task 4244, PR 3006) brands these. Remove this when it is on main.
OTHER_SLICE = ("calendar_sync/",)

#: The one literal of a listed file that stays outside the brand.
KEPT_LITERALS = {"routes/workflows/tools.py": ("Metorite-Workflows/1.0",)}


def _literals(path: Path):
    """(node, parent chain) for each non-docstring literal that holds the word."""
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
            continue
        if isinstance(parents[node], ast.Expr) or not WORD.search(node.value):
            continue
        chain, cur = [], node
        while cur in parents:
            cur = parents[cur]
            chain.append(cur)
        yield node, chain


def _is_branded_call(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and getattr(node.func, "id", None) == "branded"


def _unbranded(path: Path) -> list[str]:
    return [
        f"{node.lineno}: {node.value[:70]!r}"
        for node, chain in _literals(path)
        if not any(_is_branded_call(p) for p in chain)
    ]


def _rel(path: Path) -> str:
    return path.relative_to(GATEWAY).as_posix()


def _gateway_files() -> list[Path]:
    return [
        p for p in sorted(GATEWAY.rglob("*.py"))
        if b"Metorite" in p.read_bytes() and not _rel(p).startswith(OTHER_SLICE)
    ]


@pytest.mark.parametrize("path", [p for p in _gateway_files() if _rel(p) not in KEPT], ids=_rel)
def test_gateway_words_go_through_the_brand(path):
    assert _unbranded(path) == [], "use branded() or {product_name()} (acb_common.brand)"


@pytest.mark.parametrize("path", SKILL_FILES, ids=lambda p: p.name)
def test_member_words_outside_the_gateway_go_through_the_brand(path):
    left = [h for h in _unbranded(path) if not any(m[1:20] in h for m in MODEL_ONLY)]
    assert left == []


def test_kept_files_still_need_their_exemption():
    for rel in KEPT:
        assert _unbranded(GATEWAY / rel), f"{rel} holds no literal now: remove it from KEPT"
    for rel, values in KEPT_LITERALS.items():
        assert any(v in h for h in _unbranded(GATEWAY / rel) for v in values)


def test_no_f_string_goes_into_branded():
    bad = []
    for path in [*GATEWAY.rglob("*.py"), *SKILL_FILES]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            if _is_branded_call(node) and not all(
                isinstance(a, ast.Constant) for a in node.args
            ):
                bad.append(f"{path.name}:{node.lineno}")
    assert bad == []


def _use_brand(monkeypatch, raw: str) -> None:
    monkeypatch.setattr(brand_mod, "current_brand", lambda: brand_mod.brand_for(raw))


@pytest.mark.parametrize("raw", ["", "metorite", "typo"])
def test_default_returns_the_same_text(monkeypatch, raw):
    _use_brand(monkeypatch, raw)
    text = "A Metorite file. [Metorite] Metorite's {x} metorite_files"
    assert branded(text) is text


def test_aroh_text(monkeypatch):
    _use_brand(monkeypatch, "aroh")
    assert branded("Metorite could not reach {host}.") == "Aroh could not reach {host}."
    assert branded("A Metorite file, a Metorite page") == "An Aroh file, an Aroh page"
    assert branded("*Metorite* on WhatsApp") == "*Aroh* on WhatsApp"
    # A platform tag and an identifier keep their names.
    assert branded("[Metorite: ok] by Metorite") == "[Metorite: ok] by Aroh"
    assert branded("metorite_files MetoriteFile") == "metorite_files MetoriteFile"


_PROBE = """
import json
from acb_skills import whatsapp_render, whatsapp_ui
from gateway.chat_recovery import compose_resumed_call_note
from gateway.connections import mcp_oauth
from gateway.reach import push_message
from gateway.routes.crm import text_asks
from gateway.routes.projects import agent_summary
from gateway.routes.whatsapp_channel import inbound
print(json.dumps({
    "client_name": mcp_oauth.CLIENT_NAME,
    "shared": agent_summary.SHARED_LABEL,
    "mark": whatsapp_render._footer(10),
    "note": compose_resumed_call_note("t", "r", "other"),
}))
"""


@pytest.mark.parametrize("raw,name", [("", "Metorite"), ("aroh", "Aroh")])
def test_a_fresh_process_reads_the_brand(raw, name):
    env = {**os.environ, "BRAND": raw}
    proc = subprocess.run(
        [sys.executable, "-c", _PROBE], env=env, capture_output=True, text=True,
        timeout=120, check=False,
    )
    assert proc.returncode == 0, proc.stderr[-2000:]
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    assert got["client_name"] == name
    assert got["shared"] == f"shared by {name}"
    assert f">{name}</text>" in got["mark"]
    assert f"{name} ran the tool" in got["note"]
    assert got["note"].startswith("[Metorite] ")


def test_the_chart_engine_draws_the_given_mark():
    kinds = (ROOT / "workbench/control_plane/src/lib/charts/kinds.mjs").read_text(encoding="utf-8")
    render = (ROOT / "workbench/control_plane/src/lib/charts/render.mjs").read_text(encoding="utf-8")
    assert 'text: opts.mark || "Metorite"' in kinds
    assert "mark: req.mark" in render and "mark: opts.mark" in render
    assert BRANDS["metorite"].product_name == "Metorite"


@pytest.mark.parametrize("raw,mark", [("", None), ("aroh", "Aroh")])
def test_the_chart_request(monkeypatch, raw, mark):
    from acb_skills import whatsapp_engine as engine

    _use_brand(monkeypatch, raw)
    monkeypatch.setattr(engine, "current_brand", lambda: brand_mod.brand_for(raw))
    seen: dict = {}

    def fake_run(argv, *, input, **kw):
        seen.update(json.loads(input))
        raise OSError("no node in this test")

    monkeypatch.setattr(engine, "_node", lambda: "node")
    monkeypatch.setattr(engine.subprocess, "run", fake_run)
    with pytest.raises(engine.EngineUnavailable):
        engine.render_many([{"type": "bar"}])
    assert seen.get("mark") == mark
    assert ("mark" in seen) is (mark is not None)


def test_the_agent_edge_matches_the_gateway_detail_of_each_brand():
    """The edge picks its text by the exact detail of the gateway's 403."""
    from agent_edge import tools
    from gateway.routes.projects import activities

    default = tools.COMMENT_NOT_OWN_DETAIL
    assert activities.AGENT_COMMENT_NOT_OWN == default
    for b in BRANDS.values():
        sent = default.replace("Metorite", b.product_name)
        assert tools._COMMENT_CHANGE_DETAILS[(403, sent)] == tools.TEXT_COMMENT_NOT_OWN


def test_the_pdf_parent_names_the_brand(monkeypatch):
    from gateway import pdf_render

    _use_brand(monkeypatch, "aroh")
    stderr = b"422|A visual is not an image that Metorite drew."
    with pytest.raises(pdf_render.PdfRenderError, match="that Aroh drew"):
        pdf_render._outcome(pdf_render._EXIT_REFUSED, b"", stderr)
