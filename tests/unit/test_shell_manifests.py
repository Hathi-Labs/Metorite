"""Fence for the shell manifests: one source for the command bar's jobs (WS-PKG, PKG-1).

Spec: ``project-docs/specs/package_host.md`` §3.3 and §4. The pinned values
below are the two hand-kept lists as they stood before the slice, so a job
cannot change its id, label, link, gate or order by accident.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
from acb_common.app_manifests import shell_manifest
from acb_common.app_manifests.shell_manifest import (
    SYSTEM_POINTS,
    ShellManifestError,
    SystemContribution,
    load_anchors,
    load_contributes,
    load_gates,
    load_jobs,
    load_vocabulary,
)
from gateway.routes.shell import intent

ROOT = Path(__file__).resolve().parents[2]
GENERATED = ROOT / "workbench/control_plane/src/lib/shell/jobs.generated.ts"
ANCHORS_TS = ROOT / "workbench/control_plane/src/lib/shell/anchors.generated.ts"
VOCABULARY = ROOT / "workbench/control_plane/src/lib/shell/vocabulary.generated.ts"
ME = ROOT / "apps/services/gateway/gateway/routes/admin/me.py"
REGISTRY = ROOT / "workbench/control_plane/src/lib/shell/registry.ts"
INTENT = ROOT / "apps/services/gateway/gateway/routes/shell/intent.py"

ORDER = [
    "capture", "compose", "plan-day", "set-reminder", "new-project", "new-chat", "invite", "new-lead",
    "new-deal", "log-call", "find-record", "add-mcp", "review-integrations",
    "connect-agent", "find-person", "find-knowledge", "write-page", "add-product",
    "add-topic", "new-space", "edit-profile", "appearance", "whatsapp-reply", "find-chat-file",
    "review-approvals", "add-group", "ask-group",
]

#: (id, label, meaning, feature, href, fields, admin, (fallback_feature, fallback_href))
PRE_SLICE_PY = [
    # RX-6 (2026-11-02): the capture job stopped taking a reminder. The set-reminder job is new.
    ('capture', 'New task', 'add a task or a to-do for themselves. A reminder is a different job: set-reminder', 'projects', '/projects?do=capture', {'title': "the task itself, in the member's own words"}, False, ('tasks', '/tasks?do=capture')),
    ('compose', 'Write an email', 'write, send or reply to an email', 'email', '/email?do=compose', {'to': 'who the email goes to: a name or an email address', 'subject': 'a short subject line for the email'}, False, (None, None)),
    ('plan-day', 'Plan my day', 'plan, schedule or look at their day, their calendar or their agenda', 'tasks', '/calendar', {}, False, (None, None)),
    ('set-reminder', 'New reminder', 'set a reminder for themselves at a time. A reminder is a moment, not a task: it asks the member at that time', 'projects', '/calendar?do=new-reminder', {'title': "what to remind them of, in their own words, without 'remind me to'"}, False, (None, None)),
    ('new-project', 'New space', 'start a new space, project or department board in Projects', 'projects', '/projects?do=new-project', {}, False, (None, None)),
    ('new-chat', 'New chat', 'start a new conversation with the AI assistant', 'chat', '/chat?do=new-chat', {}, False, (None, None)),
    ('invite', 'Invite a member', 'invite a new person to join the organization', None, '/settings/organization?do=invite', {}, True, (None, None)),
    ('new-lead', 'New lead', 'add a new sales lead or prospect to the CRM', 'crm', '/crm?do=new-lead', {}, False, (None, None)),
    ('new-deal', 'New deal', 'add a new deal or sales opportunity to the CRM', 'crm', '/crm?do=new-deal', {}, False, (None, None)),
    ('log-call', 'Log a call', 'log a phone call with a lead, a contact or a customer in the CRM', 'crm', '/crm?do=log-call', {}, False, (None, None)),
    ('find-record', 'Find a record', 'find a lead, a deal, a contact or a company in the CRM', 'crm', '/crm?do=find-record', {}, False, (None, None)),
    ('add-mcp', 'Add an MCP server', 'connect a new MCP server, a tool source for the agents', 'integrations', '/integrations?do=add-mcp', {}, False, (None, None)),
    # INT-UX (task 4698): `?view=connections`, so the job lands on Connected when Browse is the home.
    ('review-integrations', 'Review connections', 'review the connections the company has made and their health', 'integrations', '/integrations?view=connections', {}, False, (None, None)),
    ('connect-agent', 'Connect an AI agent', 'connect an outside AI agent such as Claude Code to Metorite, or see and revoke their agents', None, '/integrations?view=agents', {}, False, (None, None)),
    ('find-person', 'Find a colleague', 'find a colleague, or who knows or does something', 'people', '/people', {}, False, (None, None)),
    ('find-knowledge', 'Find in Knowledge', 'find a page, a policy, a handbook entry or a how-to the company wrote down', 'knowledge', '/knowledge/search', {}, False, (None, None)),
    ('write-page', 'Write a page', 'write a new page of company knowledge, such as a policy, a handbook entry or a how-to', 'knowledge', '/knowledge?do=write-page', {}, False, (None, None)),
    ('add-product', 'Add a product', 'add a product of the company to the Knowledge directory, with a name and other names', 'knowledge', '/knowledge?do=add-product', {}, False, (None, None)),
    ('add-topic', 'Add a topic', 'add a topic to the Knowledge directory, with a name and other names', 'knowledge', '/knowledge?do=add-topic', {}, False, (None, None)),
    ('new-space', 'New knowledge space', 'make a new space in Knowledge for a group of people who need to see its pages', 'knowledge', '/knowledge?do=new-space', {}, False, (None, None)),
    ('edit-profile', 'Update my profile', 'change their own profile, skills, CV or working hours', None, '/people/me', {}, False, (None, None)),
    ('appearance', 'Change how Metorite looks', 'change the theme, dark or light mode, density or accent', None, '/settings/appearance', {}, False, (None, None)),
    ('whatsapp-reply', 'Reply on WhatsApp', 'answer the customers who wrote to the business on WhatsApp', 'whatsapp', '/whatsapp', {}, False, (None, None)),
    ('find-chat-file', 'Find a file from a chat', 'find a file, report or document the assistant made in a chat', 'artifacts', '/artifacts', {}, False, (None, None)),
    ('review-approvals', 'Review pending approvals', 'check and approve what the AI wants to send before it goes out', 'approvals', '/approvals', {}, False, (None, None)),
    # TC-4 (task 6038): the two jobs of the page Team chats.
    ('add-group', 'Add a group', 'add a group chat of the company to Team chats, so that the company can read it', 'chat', '/team-chats?do=add-group', {}, False, (None, None)),
    ('ask-group', 'Ask about a group', "ask the assistant what happened in one of the company's group chats", 'chat', '/team-chats?do=ask-group', {}, False, (None, None)),
]

#: (id, label, words, app, href, icon, own feature, fallback)
PRE_SLICE_TS = [
    ('capture', 'New task', ['task', 'todo', 'to-do', 'capture', 'add', 'note'], '/projects', '/projects?do=capture', 'CirclePlus', None, ('tasks', '/tasks?do=capture')),
    ('compose', 'Write an email', ['email', 'mail', 'compose', 'send', 'message', 'write'], '/email', '/email?do=compose', 'PenSquare', None, None),
    ('plan-day', 'Plan my day', ['calendar', 'schedule', 'plan', 'day', 'timebox', 'today', 'agenda'], '/calendar', '/calendar', 'CalendarClock', None, None),
    ('set-reminder', 'New reminder', ['remind', 'reminder', 'nudge'], '/calendar', '/calendar?do=new-reminder', 'BellPlus', 'projects', None),
    ('new-project', 'New space', ['space', 'project', 'workspace', 'department', 'board'], '/projects', '/projects?do=new-project', 'FolderPlus', None, None),
    ('new-chat', 'New chat', ['chat', 'conversation', 'assistant', 'ai', 'talk', 'thread'], '/chat', '/chat?do=new-chat', 'MessageSquarePlus', None, None),
    ('invite', 'Invite a member', ['invite', 'join', 'onboard', 'welcome', 'newcomer'], '/settings/organization', '/settings/organization?do=invite', 'UserPlus', None, None),
    ('new-lead', 'New lead', ['lead', 'prospect', 'crm', 'sales', 'enquiry', 'inquiry'], '/crm', '/crm?do=new-lead', 'UserPlus', None, None),
    ('new-deal', 'New deal', ['deal', 'deals', 'opportunity', 'pipeline', 'sale'], '/crm', '/crm?do=new-deal', 'Handshake', None, None),
    ('log-call', 'Log a call', ['call', 'phone', 'rang', 'dial', 'spoke', 'log'], '/crm', '/crm?do=log-call', 'PhoneCall', None, None),
    ('find-record', 'Find a record', ['record', 'records', 'company', 'companies', 'account', 'lookup'], '/crm', '/crm?do=find-record', 'Search', None, None),
    ('add-mcp', 'Add an MCP server', ['mcp', 'server', 'tool', 'tools', 'connect', 'integration', 'integrations'], '/integrations', '/integrations?do=add-mcp', 'Server', 'integrations', None),
    ('review-integrations', 'Review connections', ['connections', 'review', 'integrations', 'reconnect', 'health', 'status'], '/integrations', '/integrations?view=connections', 'Plug', 'integrations', None),
    ('connect-agent', 'Connect an AI agent', ['agent', 'agents', 'claude', 'mcp', 'connect', 'cursor', 'ai', 'revoke'], '/integrations', '/integrations?view=agents', 'Bot', None, None),
    ('find-person', 'Find a colleague', ['people', 'person', 'colleague', 'directory', 'who', 'team', 'contact'], '/people', '/people', 'Users', None, None),
    ('find-knowledge', 'Find in Knowledge', ['knowledge', 'wiki', 'handbook', 'docs', 'manual', 'policy', 'policies', 'page'], '/knowledge', '/knowledge/search', 'FileSearch', None, None),
    ('write-page', 'Write a page', ['page', 'pages', 'article', 'wiki', 'knowledge', 'handbook'], '/knowledge', '/knowledge?do=write-page', 'FilePlus', None, None),
    ('add-product', 'Add a product', ['product', 'products', 'item', 'catalogue', 'catalog', 'knowledge', 'add', 'new'], '/knowledge', '/knowledge?do=add-product', 'Package', None, None),
    ('add-topic', 'Add a topic', ['topic', 'topics', 'subject', 'theme', 'knowledge', 'add', 'new'], '/knowledge', '/knowledge?do=add-topic', 'Tag', None, None),
    ('new-space', 'New knowledge space', ['knowledge', 'wiki', 'shared', 'group', 'team', 'handbook', 'new'], '/knowledge', '/knowledge?do=new-space', 'FolderPlus', None, None),
    ('edit-profile', 'Update my profile', ['profile', 'skills', 'cv', 'resume', 'hours', 'me'], '/people/me', '/people/me', 'UserPen', None, None),
    ('appearance', 'Change how Metorite looks', ['appearance', 'theme', 'dark', 'light', 'colour', 'color', 'density', 'accent', 'sidebar'], '/settings/appearance', '/settings/appearance', 'Palette', None, None),
    ('whatsapp-reply', 'Reply on WhatsApp', ['whatsapp', 'wa', 'reply', 'customer', 'customers'], '/whatsapp', '/whatsapp', 'MessageCircle', None, None),
    ('find-chat-file', 'Find a file from a chat', ['file', 'files', 'artifact', 'artifacts', 'download', 'report', 'document', 'documents'], '/artifacts', '/artifacts', 'FolderOpen', None, None),
    ('review-approvals', 'Review pending approvals', ['approve', 'approval', 'approvals', 'pending', 'review', 'outgoing'], '/approvals', '/approvals', 'ShieldCheck', None, None),
    ('add-group', 'Add a group', ['group', 'groups', 'chats', 'team-chats', 'add', 'new'], '/team-chats', '/team-chats?do=add-group', 'Plus', None, None),
    ('ask-group', 'Ask about a group', ['group', 'groups', 'chats', 'team-chats', 'happened', 'summary', 'ask'], '/team-chats', '/team-chats?do=ask-group', 'MessagesSquare', None, None),
]


def _generator():
    spec = importlib.util.spec_from_file_location("gen_shell_manifests", ROOT / "scripts/gen_shell_manifests.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_shell_manifests"] = module
    spec.loader.exec_module(module)
    return module


def _ts_ids(text: str) -> list[str]:
    return re.findall(r'^    id: "([^"]+)",$', text, re.M)


def _write(folder: Path, name: str, jobs: list[dict]) -> None:
    doc = {"studio": 1, "kind": "system", "id": name, "contributes": {"jobs": jobs}}
    (folder / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def _job(id_: str, position: int, **over) -> dict:
    base = {"id": id_, "label": "L", "position": position, "words": ["w"], "icon": "Bot",
            "app": "/x", "href": "/x", "meaning": "m"}
    base.update(over)
    return base


def test_generated_ts_is_current():
    want = _generator().render_ts(load_jobs())
    have = GENERATED.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert have == want, "jobs.generated.ts is stale: run `uv run python scripts/gen_shell_manifests.py`"


def test_job_order_and_ids_are_pinned():
    assert [j.id for j in intent.JOBS] == ORDER
    assert _ts_ids(GENERATED.read_text(encoding="utf-8")) == ORDER


def test_python_jobs_equal_the_pre_slice_values():
    got = [
        (j.id, j.label, j.meaning, j.feature, j.href, j.fields, j.admin,
         (j.fallback_feature, j.fallback_href))
        for j in intent.JOBS
    ]
    assert got == PRE_SLICE_PY


def test_ts_jobs_equal_the_pre_slice_values():
    text = GENERATED.read_text(encoding="utf-8")
    got = []
    for chunk in re.split(r"\n  \{\n", text)[1:]:
        def one(key: str, chunk=chunk):
            m = re.search(rf'^    {key}: (["`])([^"`]*)\1,$', chunk, re.M)
            # AROH-3b: a branded word is a template. The pins read the default brand.
            return m.group(2).replace("${productName()}", "Metorite") if m else None
        words = re.search(r"^    words: \[(.*)\],$", chunk, re.M).group(1)
        fb = re.search(r'fallback: \{ feature: "([^"]+)", href: "([^"]+)" \}', chunk)
        got.append((one("id"), one("label"), tuple(json.loads("[" + words + "]")), one("app"),
                    one("href"), one("icon"), one("feature"), fb.groups() if fb else None))
    want = [(i, lb, tuple(w), a, h, ic, f, fb) for (i, lb, w, a, h, ic, f, fb) in PRE_SLICE_TS]
    assert got == want


def test_loader_rejects_bad_files(tmp_path):
    def attempt(*jobs: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        _write(tmp_path, "a", list(jobs))
        return load_jobs(tmp_path)

    assert [j.id for j in attempt(_job("x", 10), _job("y", 20))] == ["x", "y"]
    with pytest.raises(ShellManifestError, match="duplicate job id"):
        attempt(_job("x", 10), _job("x", 20))
    with pytest.raises(ShellManifestError, match="duplicate job position"):
        attempt(_job("x", 10), _job("y", 10))
    with pytest.raises(ShellManifestError, match="unknown key"):
        attempt(_job("x", 10, surprise=1))
    with pytest.raises(ShellManifestError, match="words"):
        attempt(_job("x", 10, words=[]))
    bad = _job("x", 10)
    del bad["position"]
    with pytest.raises(ShellManifestError, match="missing key"):
        attempt(bad)


def test_no_hand_kept_job_list_remains():
    assert 'id: "capture"' not in REGISTRY.read_text(encoding="utf-8")
    assert 'Job("capture"' not in INTENT.read_text(encoding="utf-8")
    assert "GENERATED_JOBS" in REGISTRY.read_text(encoding="utf-8")


def test_manifest_files_ship():
    files = sorted(shell_manifest.SHELL_DIR.glob("*.json"))
    assert files, "no shell manifest files found"
    count = sum(
        len(json.loads(f.read_text(encoding="utf-8"))["contributes"].get("jobs", [])) for f in files
    )
    assert count == len(ORDER) == 27
    assert not (shell_manifest.SHELL_DIR / "__init__.py").exists()


def _vocab_write(folder: Path, name: str, contributes: dict) -> None:
    doc = {"studio": 1, "kind": "system", "id": name, "contributes": contributes}
    (folder / f"{name}.json").write_text(json.dumps(doc), encoding="utf-8")


def test_vocabulary_ts_is_current():
    want = _generator().render_vocabulary_ts(load_vocabulary())
    have = VOCABULARY.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert have == want, "vocabulary.generated.ts is stale: run `uv run python scripts/gen_shell_manifests.py`"


def test_vocabulary_counts():
    vocab = load_vocabulary()
    assert len(vocab.panes) == 24  # WS-AP AP-2a added /waiting. TC-4 added /team-chats. MAP-2 added /company-map
    assert len(vocab.presets) == 8
    assert len(vocab.cards) == 5
    assert vocab.cards == ("needs", "today", "next", "team-pulse", "out-today")


def test_vocabulary_loader_rejects_bad_files(tmp_path):
    def attempt(**files: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        for name, contributes in files.items():
            _vocab_write(tmp_path, name, contributes)
        return load_vocabulary(tmp_path)

    ok = attempt(a={"nav": [{"href": "/a"}]}, home={"presets": [{"id": "p"}], "cards": [{"key": "c"}]})
    assert (ok.panes, ok.presets, ok.cards) == (("/a",), ("p",), ("c",))
    with pytest.raises(ShellManifestError, match="duplicate pane"):
        attempt(a={"nav": [{"href": "/a"}]}, b={"nav": [{"href": "/a"}]})
    with pytest.raises(ShellManifestError, match="'href' and an optional 'feature' only"):
        attempt(a={"nav": [{"href": "/a", "label": "A"}]})
    with pytest.raises(ShellManifestError, match="'href' and an optional 'feature' only"):
        attempt(a={"nav": [{"feature": "a"}]})
    assert attempt(a={"nav": [{"href": "/a", "feature": "x"}]}).panes == ("/a",)
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"nav": [{"href": "/a?do=x"}]})
    with pytest.raises(ShellManifestError, match=r"home.json only"):
        attempt(a={"presets": [{"id": "p"}]})
    with pytest.raises(ShellManifestError, match=r"home.json only"):
        attempt(a={"cards": [{"key": "c"}]})
    with pytest.raises(ShellManifestError, match="contributes must hold only"):
        attempt(a={})
    with pytest.raises(ShellManifestError, match="contributes must hold only"):
        attempt(a={"nav": [], "surprise": []})
    with pytest.raises(ShellManifestError, match="duplicate preset"):
        attempt(home={"presets": [{"id": "p"}, {"id": "p"}]})


def test_no_hand_kept_vocabulary_remains():
    me = ME.read_text(encoding="utf-8")
    assert "load_vocabulary()" in me
    assert '"founder"' not in me
    assert '"/tasks"' not in me
    assert '"team-pulse"' not in me


# --- PKG-3a: SCOPE_APPS and ALSO_SERVES ---------------------------------------

GATES_TS = VOCABULARY.with_name("gates.generated.ts")
SEARCH_PY = ROOT / "apps/services/gateway/gateway/routes/shell/search.py"
ASSISTANT_TS = VOCABULARY.with_name("assistant.ts")

#: The two maps as they stood before the slice. This copy is FROZEN.
FROZEN_SCOPE = {
    "/email": "email",
    "/projects": "tasks",
    "/tasks": "tasks",
    "/people": "people",
    "/crm": "crm",
    "/knowledge": "knowledge",
}
FROZEN_ALSO_SERVES = {"projects-assistant": ("/tasks", "/calendar")}


def test_gates_ts_is_current():
    want = _generator().render_gates_ts(load_gates())
    have = GATES_TS.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert have == want, "gates.generated.ts is stale: run `uv run python scripts/gen_shell_manifests.py`"


def test_gates_equal_the_pre_slice_values():
    gates = load_gates()
    assert gates.scope == FROZEN_SCOPE
    assert gates.also_serves == FROZEN_ALSO_SERVES
    from gateway.routes.shell import search

    assert search.SCOPE_APPS == FROZEN_SCOPE


def test_gates_counts():
    gates = load_gates()
    assert len(gates.scope) == 6
    assert sum(len(h) for h in gates.also_serves.values()) == 2


def test_gates_loader_rejects_bad_files(tmp_path):
    def attempt(**files: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        for name, contributes in files.items():
            _vocab_write(tmp_path, name, contributes)
        return load_gates(tmp_path)

    s = {"href": "/a", "source": "a"}
    p = {"agent": "x", "href": "/a"}
    ok = attempt(a={"scope": [s], "also_serves": [p]})
    assert (ok.scope, ok.also_serves) == ({"/a": "a"}, {"x": ("/a",)})
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"scope": [{**s, "extra": "y"}]})
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"scope": [{"href": "/a"}]})
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"also_serves": [{"agent": "x"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"scope": [{"href": "/a?x=1", "source": "a"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"also_serves": [{"agent": "x", "href": "/a?x=1"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"scope": [{"href": "a", "source": "a"}]})
    with pytest.raises(ShellManifestError, match="duplicate scope href"):
        attempt(a={"scope": [s]}, b={"scope": [{"href": "/a", "source": "b"}]})
    with pytest.raises(ShellManifestError, match="duplicate also_serves pair"):
        attempt(a={"also_serves": [p, p]})


def test_no_hand_kept_shell_map_remains():
    import ast

    tree = ast.parse(SEARCH_PY.read_text(encoding="utf-8"))
    found = False
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for t in targets:
            if isinstance(t, ast.Name) and t.id == "SCOPE_APPS":
                found = True
                assert not isinstance(node.value, ast.Dict), (
                    "SCOPE_APPS is a hand-kept dict literal: it must come from load_gates()"
                )
    assert found, "SCOPE_APPS moved out of search.py"
    ts = ASSISTANT_TS.read_text(encoding="utf-8")
    assert re.search(r"export const ALSO_SERVES[^=]*=\s*GENERATED_ALSO_SERVES\s*;", ts), (
        "ALSO_SERVES in assistant.ts must be GENERATED_ALSO_SERVES"
    )
    assert not re.search(r"export const ALSO_SERVES[^=]*=\s*\{", ts), (
        "ALSO_SERVES is a hand-kept object literal: it must come from gates.generated.ts"
    )


def test_eval_reads_the_same_also_serves():
    from evals.routing import shell

    assert shell.also_serves() == FROZEN_ALSO_SERVES


# --- PKG-3b: HREF_FEATURES and ALWAYS_ALLOWED ---------------------------------

ACCESS_TS = ROOT / "workbench/control_plane/src/lib/access.ts"

#: HREF_FEATURES (without the CENTERS rows) as it stood in access.ts at acc5188d9.
#: This copy is FROZEN. A missing pair leaves its route UNGUARDED (fail-open).
FROZEN_HREF_FEATURES = {
    "/chat": "chat",
    "/email": "email",
    "/inbox": "email",
    "/whatsapp": "whatsapp",
    "/memory": "memory",
    "/tasks": "tasks",
    "/calendar": "tasks",
    "/notes": "notes",
    "/crm": "crm",
    "/projects": "projects",
    "/people": "people",
    "/knowledge": "knowledge",
    "/dashboard": "dashboard",
    "/observability": "observability",
    "/artifacts": "artifacts",
    "/studio": "studio",  # STU-A1 added this pair, and STU-J1 moved it off `workflows`
    "/workflows": "workflows",
    "/settings/models": "models",
    "/agents": "agents",
    "/approvals": "approvals",
    "/integrations": "integrations",
    "/apis": "integrations",
    "/build/agents": "build.agents",
    "/build/apps": "build.apps",
    "/apps": "studio",  # PKG-8a added this pair: the sidebar path of an installed Studio app
    # WS-AGA AGA-6 added this pair: the member view of agents, a part of Projects
    # with no nav entry. No role holds `agents_view` yet, so the route is dark.
    "/projects/agents": "agents_view",
    "/team-chats": "chat",  # TC-4 added this pair: the page Team chats
    "/company-map": "crm",  # MAP-2 added this pair: the preview page Company map
}
#: ALWAYS_ALLOWED as it stood at acc5188d9, FROZEN. EXACT match. A wrong entry widens access.
FROZEN_ALWAYS_ALLOWED = {
    "/", "/signin", "/settings", "/settings/profile",
    "/people/access", "/access", "/people/me", "/integrations",
}


def test_href_features_equal_the_pre_slice_pairs():
    gates = load_gates()
    assert len(gates.href_features) == 28
    assert dict(gates.href_features) == FROZEN_HREF_FEATURES
    assert set(gates.href_features) == set(FROZEN_HREF_FEATURES.items())


def test_always_allowed_equals_the_pre_slice_list():
    gates = load_gates()
    assert len(gates.always_allowed) == 8
    assert set(gates.always_allowed) == FROZEN_ALWAYS_ALLOWED
    assert "/integrations/x" not in gates.always_allowed


def test_gates_ts_carries_both_maps():
    ts = GATES_TS.read_text(encoding="utf-8")
    assert "GENERATED_HREF_FEATURES: ReadonlyArray<readonly [string, string]>" in ts
    assert "GENERATED_ALWAYS_ALLOWED: readonly string[]" in ts


def test_access_gate_loader_rejects_bad_files(tmp_path):
    def attempt(**files: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        for name, contributes in files.items():
            _vocab_write(tmp_path, name, contributes)
        return load_gates(tmp_path)

    g = {"href": "/a", "feature": "a"}
    ok = attempt(a={"nav": [{"href": "/n", "feature": "n"}], "gates": [g], "always_allowed": [{"href": "/z"}]})
    assert ok.href_features == (("/n", "n"), ("/a", "a"))
    assert ok.always_allowed == ("/z",)
    with pytest.raises(ShellManifestError, match="'href' and an optional 'feature' only"):
        attempt(a={"nav": [{"href": "/n", "feature": "n", "extra": "y"}]})
    with pytest.raises(ShellManifestError, match="non-empty string"):
        attempt(a={"nav": [{"href": "/n", "feature": ""}]})
    with pytest.raises(ShellManifestError, match="non-empty string"):
        attempt(a={"gates": [{"href": "/a", "feature": " "}]})
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"gates": [{**g, "extra": "y"}]})
    with pytest.raises(ShellManifestError, match="duplicate gate href"):
        attempt(a={"gates": [g, g]})
    with pytest.raises(ShellManifestError, match="duplicate gate href"):
        attempt(a={"nav": [{"href": "/a", "feature": "x"}]}, b={"gates": [g]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"gates": [{"href": "/a?x=1", "feature": "a"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"gates": [{"href": "a", "feature": "a"}]})
    with pytest.raises(ShellManifestError, match="only 'href'"):
        attempt(a={"always_allowed": [{"href": "/z", "extra": "y"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"always_allowed": [{"href": "z"}]})
    with pytest.raises(ShellManifestError, match="duplicate always_allowed href"):
        attempt(a={"always_allowed": [{"href": "/z"}, {"href": "/z"}]})


def test_no_hand_kept_access_map_remains():
    ts = ACCESS_TS.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = re.search(r"const HREF_FEATURES[^=]*=\s*\[(.*?)\n\];", ts, re.S)
    assert m, "HREF_FEATURES moved out of access.ts"
    body = re.sub(r"//[^\n]*", "", m.group(1))
    assert "...GENERATED_HREF_FEATURES" in body
    # Only the CENTERS spread and the generated spread may stand in the array (D49).
    rest = re.sub(r"\.\.\.CENTERS\.map\(.*?\)\s*,", "", body, flags=re.S)
    assert not re.search(r"""\[\s*["'`][^\]]*\]""", rest), (
        "HREF_FEATURES holds a literal pair: it must come from the shell manifests"
    )
    a = re.search(r"const ALWAYS_ALLOWED[^=]*=\s*(.*?);", ts, re.S)
    assert a, "ALWAYS_ALLOWED moved out of access.ts"
    assert re.fullmatch(r"\[\s*\.\.\.GENERATED_ALWAYS_ALLOWED\s*\]", a.group(1).strip()), (
        "ALWAYS_ALLOWED is a hand-kept list: it must be a copy of GENERATED_ALWAYS_ALLOWED"
    )


# ── PKG-5b: the system keys of the three points of the resolve ─────────────


def test_contributes_are_the_keys_the_other_loaders_read():
    """``load_contributes`` reads the same files as the other loaders, so its
    keys and features equal theirs. The install store refuses each key."""
    got = load_contributes()
    assert tuple(got) == SYSTEM_POINTS == ("jobs", "nav", "cards")
    jobs = load_jobs()
    assert [(c.key, c.feature) for c in got["jobs"]] == [(j.id, j.feature) for j in jobs]
    assert tuple(c.key for c in got["nav"]) == load_vocabulary().panes
    assert tuple(c.key for c in got["cards"]) == load_vocabulary().cards
    gated = dict(load_gates().href_features)
    for c in got["nav"]:
        assert c.feature == gated.get(c.key), c
    assert {c.package for c in got["cards"]} == {"home"}
    assert all(c.feature is None for c in got["cards"])
    assert all(c.point == point for point, entries in got.items() for c in entries)
    assert SystemContribution("jobs", "capture", "projects", "projects") in got["jobs"]
    assert SystemContribution("nav", "/projects", "projects", "projects") in got["nav"]


def test_contributes_loader_rejects_bad_files(tmp_path):
    def attempt(**files: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        for name, contributes in files.items():
            _vocab_write(tmp_path, name, contributes)
        return load_contributes(tmp_path)

    ok = attempt(a={"nav": [{"href": "/a", "feature": "x"}, {"href": "/b"}]},
                 home={"cards": [{"key": "c"}]})
    assert ok == {
        "jobs": (),
        "nav": (SystemContribution("nav", "/a", "a", "x"), SystemContribution("nav", "/b", "a")),
        "cards": (SystemContribution("cards", "c", "home"),),
    }
    with pytest.raises(ShellManifestError, match="duplicate nav key"):
        attempt(a={"nav": [{"href": "/a"}]}, b={"nav": [{"href": "/a"}]})
    with pytest.raises(ShellManifestError, match="duplicate cards key"):
        attempt(home={"cards": [{"key": "c"}, {"key": "c"}]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"nav": [{"href": "/a?do=x"}]})
    with pytest.raises(ShellManifestError, match="only 'key'"):
        attempt(home={"cards": [{"key": "c", "feature": "x"}]})


# ── GD-1: the anchors a guide may ring (assistant_guide.md §5.1) ────────────


def test_anchors_ts_is_current():
    want = _generator().render_anchors_ts(load_anchors())
    have = ANCHORS_TS.read_text(encoding="utf-8").replace("\r\n", "\n")
    assert have == want, "anchors.generated.ts is stale: run `uv run python scripts/gen_shell_manifests.py`"


def test_anchors_are_the_shell_parts_and_the_crm_parts():
    got = load_anchors()
    assert [a.full_id for a in got] == [
        "chat.panel", "chat.message-field", "crm.new", "crm.pipeline", "crm.stage-column",
        "crm.timeline-tab", "crm.add-note", "crm.search",
        "crm.form-name", "crm.form-amount", "crm.form-company", "crm.form-contact",
        "crm.form-first-name", "crm.form-email", "crm.form-create", "crm.view-switch",
        "crm.convert", "crm.new-pipeline", "crm.stage-list", "crm.add-stage",
        "crm.win-chance", "crm.new-form", "crm.import", "crm.save-view", "crm.bulk-bar",
        "home.app-list", "home.ask",
        "home.my-day", "home.get-started", "home.account-menu", "integrations.add", "integrations.onprem",
    ]
    assert all(a.route.startswith("/") and a.label and a.does for a in got)


def test_anchors_loader_rejects_bad_files(tmp_path):
    def attempt(**files: dict):
        for p in tmp_path.glob("*.json"):
            p.unlink()
        for name, contributes in files.items():
            _vocab_write(tmp_path, name, contributes)
        return load_anchors(tmp_path)

    good = {"id": "x", "label": "X", "route": "/a", "does": "Does x."}
    assert [a.full_id for a in attempt(a={"anchors": [good]})] == ["a.x"]
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"anchors": [{**good, "selector": "#x"}]})
    with pytest.raises(ShellManifestError, match="must hold exactly"):
        attempt(a={"anchors": [{"id": "x", "label": "X", "route": "/a"}]})
    with pytest.raises(ShellManifestError, match="duplicate anchor id"):
        attempt(a={"anchors": [good, good]})
    with pytest.raises(ShellManifestError, match=r"no '[?]'"):
        attempt(a={"anchors": [{**good, "route": "/a?x=1"}]})
    with pytest.raises(ShellManifestError, match="lower-case"):
        attempt(a={"anchors": [{**good, "id": "Bad Id"}]})


# --- WS-AGA AGA-6: the member view of agents adds no nav entry -----------------


def test_the_agents_view_is_a_projects_gate_and_no_nav_entry():
    """AGA-6 (``agents_view.md`` §6.1). The member view of agents is a part of
    Projects. ``projects.json`` holds its gate, and no file holds a nav entry
    for it. ``agents.json`` keeps the one nav entry of the Agent Registry, as
    it was. A second file or a nav entry turns this red."""
    gated = dict(load_gates().href_features)
    assert gated["/projects/agents"] == "agents_view"
    nav = load_contributes()["nav"]
    assert [(c.key, c.package, c.feature) for c in nav if c.package == "agents"] == [
        ("/agents", "agents", "agents")
    ]
    assert not [c for c in nav if c.feature == "agents_view" or c.key.startswith("/projects/agents")]
    assert "/projects/agents" not in load_vocabulary().panes
    projects = json.loads((shell_manifest.SHELL_DIR / "projects.json").read_text(encoding="utf-8"))
    assert projects["contributes"]["gates"] == [{"href": "/projects/agents", "feature": "agents_view"}]
    assert not list(shell_manifest.SHELL_DIR.glob("agents_view*.json"))
