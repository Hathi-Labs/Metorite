"""Fence of scripts/flag_flip.py, the guarded flag flip (task 4086).

Hermetic. Each test runs the tool on a fake app dir, with fake ``curl``,
``sudo``, ``systemctl`` and ``journalctl`` first on PATH. No test touches a
real env file, a real unit or the network.
"""

from __future__ import annotations

import importlib.util
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "flag_flip.py"
ORG1 = "11111111-1111-4111-8111-111111111111"
ORG2 = "22222222-2222-4222-8222-222222222222"
EDGE = "apps/services/agent_edge/.env"


def _load():
    spec = importlib.util.spec_from_file_location("flag_flip", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


ff = _load()

FAKE = {
    # curl prints the /version body that the test chose.
    "curl": '#!/bin/sh\ncat "$FAKE_DIR/version.json"\n',
    # sudo runs the rest, and records it.
    "sudo": '#!/bin/sh\necho "sudo $*" >> "$FAKE_DIR/calls"\nexec "$@"\n',
    "systemctl": (
        "#!/bin/sh\n"
        'echo "systemctl $*" >> "$FAKE_DIR/calls"\n'
        'case "$*" in\n'
        '  *"kill -s HUP"*) [ -f "$FAKE_DIR/hup_fails" ] && exit 1; '
        'cat "$FAKE_DIR/reload_line" >> "$FAKE_DIR/journal" 2>/dev/null; exit 0 ;;\n'
        '  *"restart acb-agent-edge"*) [ -f "$FAKE_DIR/environ.after" ] && mv "$FAKE_DIR/environ.after" "$FAKE_DIR/environ"; exit 0 ;;\n'
        '  *is-active*) echo active ;;\n'
        '  *MainPID*) echo 4242 ;;\n'
        "esac\nexit 0\n"
    ),
    # The cursor is the line count of the fake journal at the call.
    "journalctl": (
        "#!/bin/sh\n"
        'j="$FAKE_DIR/journal"; touch "$j"\n'
        'for a in "$@"; do case "$a" in\n'
        '  --show-cursor) echo "-- cursor: $(wc -l < "$j" | tr -d " ")"; exit 0 ;;\n'
        '  --after-cursor=*) n="${a#--after-cursor=}"; tail -n +"$((n + 1))" "$j"; exit 0 ;;\n'
        "esac; done\ncat \"$j\"\nexit 0\n"
    ),
    # cat /proc/<pid>/environ reads the fake process env.
    "cat": (
        '#!/bin/sh\ncase "$1" in\n  /proc/*/environ) cat "$FAKE_DIR/environ" 2>/dev/null ;;\n'
        '  *) exec /bin/cat "$@" ;;\nesac\n'
    ),
}


@pytest.fixture
def box(tmp_path, monkeypatch):
    app = tmp_path / "app"
    (app / "apps/services/agent_edge").mkdir(parents=True)
    root = app / ".env"
    root.write_text(f"# head\nDATABASE_URL=x\nTOOL_PACKS_ORGS={ORG1}\nAGENT_ACCESS_ORGS=*\n", encoding="utf-8")
    os.chmod(root, 0o600)
    (app / EDGE).write_text("AGENT_EDGE_SIGNING_KEY=k\nAGENT_ACCESS_ORGS=*\n", encoding="utf-8")
    fake = tmp_path / "fake"
    bin_ = fake / "bin"
    bin_.mkdir(parents=True)
    for name, body in FAKE.items():
        p = bin_ / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    (fake / "version.json").write_text('{"flag_reload": true}')
    monkeypatch.setenv("FAKE_DIR", str(fake))
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    monkeypatch.setenv("FLAG_FLIP_RELOAD_WAIT_S", "2")
    monkeypatch.setattr(ff, "APP_DIR", app)
    monkeypatch.setattr(ff, "RELOAD_WAIT_S", 2.0)
    monkeypatch.setattr(ff, "LOCK_WAIT_S", 2.0)
    monkeypatch.setattr(ff.time, "sleep", lambda _s: None)

    class Box:
        pass

    b = Box()
    b.app, b.root, b.fake = app, root, fake

    def reload_line(text):
        (fake / "reload_line").write_text(text + "\n")

    b.reload_line = reload_line
    b.calls = lambda: (fake / "calls").read_text() if (fake / "calls").exists() else ""
    return b


def flip(*args):
    return ff.main(list(args))


def test_add_an_org_rewrites_one_line_and_keeps_every_other_byte(box, capsys):
    box.reload_line("\x1b[1mflags.reloaded\x1b[0m applied=['TOOL_PACKS_ORGS'] restart=[]")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "4086", "--no-smoke") == 0
    text = box.root.read_text(encoding="utf-8")
    assert text == f"# head\nDATABASE_URL=x\nTOOL_PACKS_ORGS={ORG1},{ORG2}\nAGENT_ACCESS_ORGS=*\n"
    assert oct(box.root.stat().st_mode & 0o777) == "0o600"
    assert "kill -s HUP --kill-whom=main acb-gateway" in box.calls()
    assert "restart acb-agent-edge" not in box.calls()  # the edge file does not hold the key
    baks = list(box.app.glob(".env.bak.*.flagflip-4086"))
    assert len(baks) == 1 and f"TOOL_PACKS_ORGS={ORG1}\n" in baks[0].read_text()
    audit = (box.app.parent / "acb-flag-flips.log").read_text().split("\t")
    assert audit[1:5] == ["4086", "TOOL_PACKS_ORGS", ORG1, f"{ORG1},{ORG2}"]
    out = capsys.readouterr().out
    assert "OK TOOL_PACKS_ORGS is" in out and "proved at" in out and "cat " in out


def test_a_name_outside_the_registry_is_refused_before_any_write(box):
    before = box.root.read_bytes()
    assert flip("AGENT_BOX_TOKENS_ENABLED", "--set", "true", "--task", "1") == 2
    assert flip("DATABASE_URL", "--off", "--task", "1") == 2
    # A per-org shape that is not a registry field: only the registry guard refuses it.
    assert flip("NOT_A_REGISTRY_ORGS", "--set", ORG1, "--task", "1") == 2
    assert box.root.read_bytes() == before and box.calls() == ""


def test_an_owner_only_flag_needs_the_owner_answer(box):
    before = box.root.read_bytes()
    assert flip("AGENT_ACCESS_ORGS", "--set", ORG1, "--task", "1") == 2
    assert box.root.read_bytes() == before
    box.reload_line("flags.reloaded applied=['AGENT_ACCESS_ORGS']")
    (box.fake / "environ.after").write_text(f"A=1\0AGENT_ACCESS_ORGS={ORG1}\0")
    assert flip("AGENT_ACCESS_ORGS", "--set", ORG1, "--task", "1", "--owner-approved", "not-a-uuid") == 2
    assert flip("AGENT_ACCESS_ORGS", "--set", ORG1, "--task", "1", "--owner-approved",
                "64887a7a-c190-44d1-a360-61e813b8f118", "--no-smoke") == 0
    # Closing an owner-only flag is the safe way, and needs no answer.
    box.reload_line("flags.reloaded applied=['AGENT_ACCESS_ORGS']")
    (box.fake / "environ.after").write_text("A=1\0AGENT_ACCESS_ORGS=\0")
    assert flip("AGENT_ACCESS_ORGS", "--off", "--task", "1", "--no-smoke") == 0


@pytest.mark.parametrize("value", ["not-an-org", f"{ORG1},*", f"{ORG1},{ORG1}", f"{ORG1};rm -rf /", f"{ORG1}\nX=1"])
def test_a_bad_value_is_refused(box, value):
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--set", value, "--task", "1") == 2
    assert box.root.read_bytes() == before


def test_a_modes_value_takes_name_mode_pairs_and_add_replaces_the_mode(box):
    # A feature name (DECIDE_FEATURE_MODES) and an org id (AGENT_CLAIM_SCOPE_MODES).
    box.root.write_text(box.root.read_text() + "DECIDE_FEATURE_MODES=email.cold_check=shadow\n"
                        + f"AGENT_CLAIM_SCOPE_MODES={ORG1}=warn\n")
    box.reload_line("flags.reloaded applied=['DECIDE_FEATURE_MODES']")
    assert flip("DECIDE_FEATURE_MODES", "--add", "email.cold_check=on", "--task", "1",
                "--owner-approved", ORG2, "--no-smoke") == 0
    assert "DECIDE_FEATURE_MODES=email.cold_check=on\n" in box.root.read_text()
    box.reload_line("flags.reloaded applied=['AGENT_CLAIM_SCOPE_MODES']")
    assert flip("AGENT_CLAIM_SCOPE_MODES", "--add", f"{ORG1}=refuse", "--task", "1", "--no-smoke") == 0
    assert f"AGENT_CLAIM_SCOPE_MODES={ORG1}=refuse\n" in box.root.read_text()
    assert flip("AGENT_CLAIM_SCOPE_MODES", "--add", ORG2, "--task", "1") == 2  # no mode


def test_a_gateway_with_no_reload_handler_is_refused_before_any_write(box):
    (box.fake / "version.json").write_text('{"flag_reload": false}')
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2
    assert box.root.read_bytes() == before and "HUP" not in box.calls()


def test_no_reload_line_is_exit_3_with_the_rollback(box, capsys):
    box.reload_line("flags.reloaded applied=['CRM_ORGS']")  # names another key
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3
    err = capsys.readouterr()
    assert "FLIP NOT PROVED" in err.err and "cat " in err.out
    assert "\tnot proved\t" in (box.app.parent / "acb-flag-flips.log").read_text()


def test_a_refused_reload_is_exit_3(box):
    box.reload_line("flags.reload_refused error=invalid restart=[]")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3


def test_an_edge_held_key_changes_both_files_and_restarts_the_edge(box):
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    for f in (box.root, box.app / EDGE):
        f.write_text(f.read_text() + "MCP_IMAGE_UPLOAD_ORGS=\n")
    (box.fake / "environ.after").write_text(f"X=1\0MCP_IMAGE_UPLOAD_ORGS={ORG1}\0")
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert f"MCP_IMAGE_UPLOAD_ORGS={ORG1}\n" in (box.app / EDGE).read_text()
    assert "restart acb-agent-edge" in box.calls()


def test_the_edge_env_must_hold_the_new_value_after_the_restart(box):
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    for f in (box.root, box.app / EDGE):
        f.write_text(f.read_text() + "MCP_IMAGE_UPLOAD_ORGS=\n")
    (box.fake / "environ.after").write_text("X=1\0MCP_IMAGE_UPLOAD_ORGS=\0")  # the old value
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 3


def test_a_value_that_differs_between_files_is_refused(box):
    box.root.write_text(box.root.read_text() + f"MCP_IMAGE_UPLOAD_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + "MCP_IMAGE_UPLOAD_ORGS=\n")
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--add", ORG2, "--task", "1") == 2


def test_dry_run_writes_nothing_and_no_change_still_syncs_the_gateway(box):
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--dry-run") == 0
    assert box.root.read_bytes() == before and "HUP" not in box.calls()
    # No file changes. The gateway reload still runs, and a line that applies
    # nothing proves that the gateway already runs the file value.
    box.reload_line("flags.reloaded applied=[] restart=[]")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert box.root.read_bytes() == before and "HUP" in box.calls()
    assert not list(box.app.glob(".env.bak.*"))


def test_star_rules(box):
    box.root.write_text(box.root.read_text().replace(f"TOOL_PACKS_ORGS={ORG1}", "TOOL_PACKS_ORGS=*"))
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2  # already every org
    assert flip("TOOL_PACKS_ORGS", "--remove", ORG2, "--task", "1") == 2  # vague under *


def test_a_second_flip_waits_for_the_lock(box):
    import fcntl

    lock = box.app.parent / "acb-deploy.lock"
    lock.touch()
    fd = os.open(lock, os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    ff.LOCK_WAIT_S = 0.0
    try:
        # The deploy lock: a release that holds it stops the flip.
        before = box.root.read_bytes()
        assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2
        assert box.root.read_bytes() == before
    finally:
        os.close(fd)


def test_task_is_required_and_numeric(box):
    with pytest.raises(SystemExit):
        flip("TOOL_PACKS_ORGS", "--add", ORG2)
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "x;y") == 2


def test_duplicate_key_lines_become_one(tmp_path):
    p = tmp_path / ".env"
    p.write_text("A=1\nK=old\nB=2\nK=older\n")
    assert ff.rewrite(p, "K", "new").decode() == "A=1\nK=new\nB=2\n"
    p.write_text("A=1")
    assert ff.rewrite(p, "K", "v").decode() == "A=1\nK=v\n"


def test_the_smoke_runs_only_when_it_is_on(box, monkeypatch):
    ran = []
    monkeypatch.setattr(ff, "run_smoke", lambda app: ran.append(app) or 1)
    (box.app / "deploy").mkdir()
    (box.app / "deploy/smoke_chat.sh").write_text("exit 0\n")
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 0 and ran == []
    box.root.write_text(box.root.read_text() + "SMOKE_CHAT_TURN=1\n")
    assert flip("TOOL_PACKS_ORGS", "--remove", ORG2, "--task", "1") == 4 and len(ran) == 1


def test_each_owner_only_flag_is_a_registry_field():
    from acb_common import flag_registry as fr

    assert fr.OWNER_ONLY_FLAGS.issubset(fr.FlagRegistry.model_fields)


def test_the_wrapper_refuses_with_no_python(tmp_path):
    env = {**os.environ, "FLAG_FLIP_PYTHON": str(tmp_path / "none")}
    res = subprocess.run(["bash", str(REPO / "scripts/flag_flip.sh"), "X", "--off", "--task", "1"],
                         env=env, capture_output=True, text=True, timeout=30, check=False)
    assert res.returncode == 2 and "REFUSED" in res.stderr


def test_the_wrapper_runs_the_tool(tmp_path):
    env = {**os.environ, "FLAG_FLIP_PYTHON": sys.executable, "PYTHONPATH": str(REPO / "packages/acb_common")}
    res = subprocess.run(["bash", str(REPO / "scripts/flag_flip.sh"), "--help"],
                         env=env, capture_output=True, text=True, timeout=30, check=False)
    assert res.returncode == 0 and "--owner-approved" in res.stdout


def test_the_flip_keeps_the_inode_of_each_env_file(box):
    """The gateway binds the inode of the root .env (50-hardening.conf)."""
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    edge = box.app / EDGE
    inodes = (box.root.stat().st_ino, edge.stat().st_ino)
    (box.fake / "environ.after").write_text(f"X=1\0MCP_IMAGE_UPLOAD_ORGS={ORG1}\0")
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert (box.root.stat().st_ino, edge.stat().st_ino) == inodes
    assert not list(box.app.rglob(".*.flagflip.*"))  # no temp copy is left


def test_an_edge_flag_goes_into_the_edge_file_even_when_it_is_absent(box):
    box.reload_line("flags.reloaded applied=['PLAYBOOK_ORGS']")
    (box.fake / "environ.after").write_text(f"X=1\0PLAYBOOK_ORGS={ORG1}\0")
    assert flip("PLAYBOOK_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert f"PLAYBOOK_ORGS={ORG1}\n" in (box.app / EDGE).read_text()
    assert f"PLAYBOOK_ORGS={ORG1}\n" in box.root.read_text()
    assert "restart acb-agent-edge" in box.calls()


def test_a_key_in_a_console_env_file_is_refused(box):
    cc = box.app / "apps/services/customer_console"
    cc.mkdir(parents=True)
    (cc / ".env").write_text(f"TOOL_PACKS_ORGS={ORG1}\n")
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2
    assert box.root.read_bytes() == before


def _edge_acb_auth_uses() -> set[tuple[str, str]]:
    """``(module, function)`` of each ``acb_auth`` function that an edge file
    names as ``<alias>.<function>`` or imports by name."""
    import ast

    edge_dir = REPO / "apps/services/agent_edge/agent_edge"
    trees = [ast.parse(p.read_text(encoding="utf-8")) for p in edge_dir.rglob("*.py")]
    aliases: dict[str, str] = {}
    used: set[tuple[str, str]] = set()
    for node in (n for tree in trees for n in ast.walk(tree)):
        if isinstance(node, ast.ImportFrom) and node.module == "acb_auth":
            aliases.update({a.asname or a.name: a.name for a in node.names})
        elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("acb_auth."):
            used |= {(node.module.split(".")[1], a.name) for a in node.names}
    for node in (n for tree in trees for n in ast.walk(tree)):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in aliases):
            used.add((aliases[node.value.id], node.attr))
    return used


def _function_reads(path: Path, flags: set[str]) -> dict[str, set[str]]:
    """``{function: flags}`` of one module. A function also carries the flags
    of each function of its own module that it calls."""
    import ast

    tree = ast.parse(path.read_text(encoding="utf-8"))
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)}
    reads = {f: {x for x in flags if re.search(rf"\b{x}\b", ast.unparse(fn))}
             for f, fn in funcs.items()}
    calls = {f: {c.func.id for c in ast.walk(fn) if isinstance(c, ast.Call)
                 and isinstance(c.func, ast.Name) and c.func.id in funcs}
             for f, fn in funcs.items()}
    changed = True
    while changed:
        changed = False
        for f in funcs:
            for c in calls[f]:
                if not reads[c] <= reads[f]:
                    reads[f] |= reads[c]
                    changed = True
    return reads


def _edge_package_reads(flags: set[str]) -> dict[str, set[str]]:
    """``{FLAG: {"module.function", ...}}`` for each registry flag that a
    function of ``acb_auth`` names, when the edge calls that function.

    LNK-2 review (P1): ``acb_auth.connector_pairing.link_connector_any`` reads
    ``LINK_CONNECTOR_ORGS`` for the edge, and the edge source never names the
    flag. So the scan follows each ``acb_auth`` module that an edge file uses.
    """
    used = _edge_acb_auth_uses()
    out: dict[str, set[str]] = {}
    for module in {m for m, _ in used}:
        path = REPO / "packages/acb_auth/acb_auth" / f"{module}.py"
        if not path.is_file():
            continue
        reads = _function_reads(path, flags)
        for m, f in used:
            if m == module:
                for flag in reads.get(f, set()):
                    out.setdefault(flag.upper(), set()).add(f"{m}.{f}")
    return out


def test_edge_flags_holds_each_registry_flag_that_the_edge_reads():
    from acb_common import flag_registry as fr

    src = "\n".join(p.read_text(encoding="utf-8") for p in (REPO / "apps/services/agent_edge/agent_edge").rglob("*.py"))
    read = {n.upper() for n in fr.FlagRegistry.model_fields if re.search(rf"\b{n}\b", src)}
    assert read, "the scan found no flag: the edge path moved"
    through = _edge_package_reads(set(fr.FlagRegistry.model_fields))
    assert "AGENT_ACCESS_ORGS" in through, "the package scan found no flag: the edge path moved"
    read |= set(through)
    assert read <= ff.EDGE_FLAGS, (
        f"the edge reads {sorted(read - ff.EDGE_FLAGS)} ({through}): add them to EDGE_FLAGS")
    assert {n.lower() for n in ff.EDGE_FLAGS} <= set(fr.FlagRegistry.model_fields)


def test_the_edge_reads_the_link_connector_flag_through_acb_auth():
    """LNK-2: the edge answers 404 on /connectors/pair/* until its own env
    holds LINK_CONNECTOR_ORGS. A flip must write the edge env and restart it."""
    from acb_common import flag_registry as fr

    through = _edge_package_reads(set(fr.FlagRegistry.model_fields))
    assert "connector_pairing.link_connector_any" in through.get("LINK_CONNECTOR_ORGS", set())
    assert "LINK_CONNECTOR_ORGS" in ff.EDGE_FLAGS


OWNER_MARK = re.compile(
    r"owner-only|owner only|only the owner|billed|credit|is the owner's|flip is the owner|does not cover"
    r"|real person|vendor money|spends? model|\bpays\b|H-166",
    re.IGNORECASE,
)


def test_each_flag_whose_comment_marks_it_owner_only_is_listed():
    """A comment that says the flip is the owner's puts its flag in OWNER_ONLY_FLAGS."""
    from acb_common import flag_registry as fr

    text = (REPO / "packages/acb_common/acb_common/flag_registry.py").read_text(encoding="utf-8")
    block: list[str] = []
    marked = set()
    for line in text.splitlines():
        if line.startswith("    #"):
            block.append(line)
            continue
        m = re.match(r"    ([a-z0-9_]+_(?:orgs|modes)): ", line)
        if m:
            if OWNER_MARK.search(" ".join(block)):
                marked.add(m.group(1))
            block = []
    assert len(marked) > 20, "the scan found too few: the comment form changed"
    missing = marked - fr.OWNER_ONLY_FLAGS
    assert not missing, f"add these to OWNER_ONLY_FLAGS: {sorted(missing)}"


def test_an_older_reloaded_line_never_proves_this_flip(box):
    # A line from an earlier flip sits in the journal before the cursor.
    (box.fake / "journal").write_text("flags.reloaded applied=['TOOL_PACKS_ORGS'] restart=[]\n")
    box.reload_line("flags.reloaded applied=[] restart=[]")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3


def test_a_refused_line_fails_even_after_a_reloaded_line(box):
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS'] restart=[]\nflags.reload_refused error=x")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3


def test_the_key_must_be_in_applied_not_in_restart(box):
    box.reload_line("flags.reloaded applied=[] restart=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3


def test_set_fixes_a_value_that_differs_between_files(box):
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    box.root.write_text(box.root.read_text() + f"MCP_IMAGE_UPLOAD_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + "MCP_IMAGE_UPLOAD_ORGS=\n")
    (box.fake / "environ.after").write_text(f"X=1\0MCP_IMAGE_UPLOAD_ORGS={ORG2}\0")
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--set", ORG2, "--task", "1", "--no-smoke") == 0
    assert f"MCP_IMAGE_UPLOAD_ORGS={ORG2}\n" in (box.app / EDGE).read_text()


def test_a_key_only_in_the_edge_file_is_not_drift(box):
    box.reload_line("flags.reloaded applied=['PLAYBOOK_ORGS']")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    (box.fake / "environ.after").write_text(f"X=1\0PLAYBOOK_ORGS={ORG1},{ORG2}\0")
    assert flip("PLAYBOOK_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 0
    assert f"PLAYBOOK_ORGS={ORG1},{ORG2}\n" in box.root.read_text()


@pytest.mark.parametrize("line", [f"export TOOL_PACKS_ORGS={ORG1}", f"TOOL_PACKS_ORGS = {ORG1}",
                                  f'TOOL_PACKS_ORGS="{ORG1}"'])
def test_each_dotenv_form_is_read_and_replaced(box, line):
    box.root.write_text(box.root.read_text().replace(f"TOOL_PACKS_ORGS={ORG1}", line))
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 0
    text = box.root.read_text()
    assert f"TOOL_PACKS_ORGS={ORG1},{ORG2}\n" in text and text.count("TOOL_PACKS_ORGS") == 1


@pytest.mark.parametrize("arg", [f'"{ORG2}"', f"'{ORG2}"])
def test_add_stores_the_clean_item(box, arg):
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", arg, "--task", "1", "--no-smoke") == 0
    assert f"TOOL_PACKS_ORGS={ORG1},{ORG2}\n" in box.root.read_text()


def test_add_takes_one_item(box):
    assert flip("TOOL_PACKS_ORGS", "--add", f"{ORG1},{ORG2}", "--task", "1") == 2


def test_a_write_that_fails_midway_puts_each_file_back(box, monkeypatch):
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    for f in (box.root, box.app / EDGE):
        f.write_text(f.read_text() + "MCP_IMAGE_UPLOAD_ORGS=\n")
    before = {f: f.read_bytes() for f in (box.root, box.app / EDGE)}
    real = ff.write_in_place
    calls = []

    def flaky(path, data):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, data)

    monkeypatch.setattr(ff, "write_in_place", flaky)
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 3
    monkeypatch.setattr(ff, "write_in_place", real)
    assert {f: f.read_bytes() for f in before} == before
    assert "HUP" not in box.calls()
    assert "\twrite failed\t" in (box.app.parent / "acb-flag-flips.log").read_text()


def test_an_empty_means_all_flag_is_never_emptied(box):
    box.root.write_text(box.root.read_text() + f"ASSISTANT_PROFILE_ORGS={ORG1}\n")
    assert flip("ASSISTANT_PROFILE_ORGS", "--off", "--task", "1") == 2
    assert flip("ASSISTANT_PROFILE_ORGS", "--remove", ORG1, "--task", "1") == 2


def test_empty_means_all_matches_its_reader():
    """ASSISTANT_PROFILE_ORGS: empty is every org. A change of the reader must update the set."""
    src = (REPO / "packages/acb_common/acb_common/assistant_profile.py").read_text(encoding="utf-8")
    assert "return not orgs or org in orgs" in src
    assert set(ff.EMPTY_MEANS_ALL) == {"ASSISTANT_PROFILE_ORGS"}


def test_the_incident_case_an_edge_file_that_lacks_the_key_is_repaired(box):
    """2026-11-27: the root holds the value, the edge file does not."""
    box.root.write_text(box.root.read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    box.reload_line("flags.reloaded applied=[] restart=[]")  # the root did not change
    (box.fake / "environ").write_text("X=1\0")
    (box.fake / "environ.after").write_text(f"X=1\0PLAYBOOK_ORGS={ORG1}\0")
    assert flip("PLAYBOOK_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert f"PLAYBOOK_ORGS={ORG1}\n" in (box.app / EDGE).read_text()
    assert "restart acb-agent-edge" in box.calls()


def test_a_hand_edit_with_no_restart_is_made_live(box):
    box.root.write_text(box.root.read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    box.reload_line("flags.reloaded applied=[] restart=[]")
    (box.fake / "environ").write_text("X=1\0PLAYBOOK_ORGS=\0")  # the edge runs the old value
    (box.fake / "environ.after").write_text(f"X=1\0PLAYBOOK_ORGS={ORG1}\0")
    assert flip("PLAYBOOK_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert "restart acb-agent-edge" in box.calls()


def test_an_edge_that_runs_the_value_is_not_restarted(box):
    box.root.write_text(box.root.read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"PLAYBOOK_ORGS={ORG1}\n")
    box.reload_line("flags.reloaded applied=[] restart=[]")
    (box.fake / "environ").write_text(f"X=1\0PLAYBOOK_ORGS={ORG1}\0")
    assert flip("PLAYBOOK_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert "restart acb-agent-edge" not in box.calls()


def test_set_empty_makes_drifted_files_one(box):
    box.reload_line("flags.reloaded applied=['MCP_IMAGE_UPLOAD_ORGS']")
    box.root.write_text(box.root.read_text() + f"MCP_IMAGE_UPLOAD_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"MCP_IMAGE_UPLOAD_ORGS={ORG2}\n")
    (box.fake / "environ.after").write_text("X=1\0MCP_IMAGE_UPLOAD_ORGS=\0")
    assert flip("MCP_IMAGE_UPLOAD_ORGS", "--set", "", "--task", "1", "--no-smoke") == 0
    assert "MCP_IMAGE_UPLOAD_ORGS=\n" in box.root.read_text()
    assert "MCP_IMAGE_UPLOAD_ORGS=\n" in (box.app / EDGE).read_text()


def test_an_empty_means_all_flag_is_not_emptied_under_drift(box):
    box.root.write_text(box.root.read_text() + f"ASSISTANT_PROFILE_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"ASSISTANT_PROFILE_ORGS={ORG2}\n")
    assert flip("ASSISTANT_PROFILE_ORGS", "--set", "", "--task", "1") == 2


def test_the_smoke_runs_after_the_deploy_lock_is_free(box, monkeypatch):
    import fcntl

    seen = []

    def smoke(app):
        fd = os.open(box.app.parent / "acb-deploy.lock", os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)  # smoke_chat.sh takes a shared hold
            seen.append("free")
        except BlockingIOError:
            seen.append("busy")
        finally:
            os.close(fd)
        return 0

    monkeypatch.setattr(ff, "run_smoke", smoke)
    (box.app / "deploy").mkdir()
    (box.app / "deploy/smoke_chat.sh").write_text("exit 0\n")
    box.root.write_text(box.root.read_text() + "SMOKE_CHAT_TURN=1\n")
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 0
    assert seen == ["free"]


def test_a_key_line_inside_a_multi_line_value_is_kept(tmp_path):
    p = tmp_path / ".env"
    p.write_text('PEM="l1\nTOOL_PACKS_ORGS=x\nl3"\nTOOL_PACKS_ORGS=a\nB=2\n')
    assert ff.rewrite(p, "TOOL_PACKS_ORGS", "b").decode() == 'PEM="l1\nTOOL_PACKS_ORGS=x\nl3"\nTOOL_PACKS_ORGS=b\nB=2\n'


def test_a_failed_backup_is_refused_and_leaves_nothing(box, monkeypatch):
    def broken(path, stamp, task):
        raise OSError("disk full")

    monkeypatch.setattr(ff, "backup", broken)
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2
    assert box.root.read_bytes() == before and "HUP" not in box.calls()


def test_the_temp_copy_is_outside_the_checkout(box, monkeypatch):
    """The full copy holds secrets. A failed read-back keeps it, so it must not sit in the checkout."""
    dirs = []
    real = ff.tempfile.mkstemp

    def spy(*args, **kw):
        dirs.append(Path(kw["dir"]))
        return real(*args, **kw)

    monkeypatch.setattr(ff.tempfile, "mkstemp", spy)
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 0
    assert dirs and all(d == box.app.parent for d in dirs)


def test_an_owner_only_flag_can_be_removed_with_no_answer(box):
    box.root.write_text(box.root.read_text() + f"CRM_DIGEST_ORGS={ORG1},{ORG2}\n")
    box.reload_line("flags.reloaded applied=['CRM_DIGEST_ORGS']")
    assert flip("CRM_DIGEST_ORGS", "--remove", ORG1, "--task", "1", "--no-smoke") == 0
    assert flip("CRM_DIGEST_ORGS", "--add", ORG1, "--task", "1") == 2


def test_a_key_line_inside_a_single_quoted_multi_line_value_is_kept(tmp_path):
    p = tmp_path / ".env"
    p.write_text("PEM='l1\nTOOL_PACKS_ORGS=x\nl3'\nTOOL_PACKS_ORGS=a\n")
    assert ff.rewrite(p, "TOOL_PACKS_ORGS", "b").decode() == "PEM='l1\nTOOL_PACKS_ORGS=x\nl3'\nTOOL_PACKS_ORGS=b\n"


def test_a_write_that_does_not_read_back_is_put_back(box, monkeypatch):
    monkeypatch.setattr(ff, "rewrite", lambda path, key, value: b"X=1\n")  # drops the key
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3
    assert box.root.read_bytes() == before and "HUP" not in box.calls()


def test_a_timeout_is_exit_3_with_an_audit_line(box, monkeypatch):
    real = ff.subprocess.run

    def slow(argv, **kw):
        if "kill" in argv:
            raise ff.subprocess.TimeoutExpired(argv, kw.get("timeout", 1))
        return real(argv, **kw)

    monkeypatch.setattr(ff.subprocess, "run", slow)
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 3
    assert "\tnot proved\t" in (box.app.parent / "acb-flag-flips.log").read_text()


def test_a_busy_smoke_says_so(box, monkeypatch, capsys):
    monkeypatch.setattr(ff, "run_smoke", lambda app: ff.SMOKE_BUSY)
    (box.app / "deploy").mkdir()
    (box.app / "deploy/smoke_chat.sh").write_text("exit 0\n")
    box.root.write_text(box.root.read_text() + "SMOKE_CHAT_TURN=1\n")
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 4
    assert "SMOKE NOT RUN" in capsys.readouterr().err


def test_a_skipped_smoke_is_never_a_pass(box, monkeypatch, capsys):
    """Task 6936: the flip printed "the smoke passed" when no model turn ran."""
    monkeypatch.setattr(ff, "run_smoke", lambda app: ff.SMOKE_SKIPPED)
    (box.app / "deploy").mkdir()
    (box.app / "deploy/smoke_chat.sh").write_text("exit 0\n")
    box.root.write_text(box.root.read_text() + "SMOKE_CHAT_TURN=1\n")
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 4
    got = capsys.readouterr()
    assert "SMOKE SKIPPED: no model turn ran" in got.err and "SMOKE FAILED" not in got.err
    assert "the smoke passed" not in got.out


def test_the_skip_code_is_the_one_of_the_turn_module():
    src = (Path(ff.__file__).with_name("smoke_chat_turn.py")).read_text(encoding="utf-8")
    assert f"\nSKIPPED = {ff.SMOKE_SKIPPED}\n" in src


def test_the_flip_writes_the_lock_holder_line(box):
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "4086", "--no-smoke") == 0
    pid, _stamp, who = (box.app.parent / "acb-deploy.lock.holder").read_text().split()
    assert int(pid) == os.getpid() and who == "flag_flip-task-4086"


def test_an_empty_means_all_flag_held_only_by_the_edge_file_is_not_emptied(box):
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"ASSISTANT_PROFILE_ORGS={ORG2}\n")
    assert flip("ASSISTANT_PROFILE_ORGS", "--set", "", "--task", "1") == 2


def test_the_owner_only_names_are_one_string_so_no_reader_fence_counts_them():
    import ast

    tree = ast.parse((REPO / "packages/acb_common/acb_common/flag_registry.py").read_text(encoding="utf-8"))
    from acb_common import flag_registry as fr

    consts = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not consts & set(fr.OWNER_ONLY_FLAGS)


def test_a_closed_value_with_a_quote_in_its_comment_is_not_multi_line(tmp_path):
    p = tmp_path / ".env"
    p.write_text("A='x' # don't\nTOOL_PACKS_ORGS=a\nB=\"y\" # say \"hi\n")
    assert ff.rewrite(p, "TOOL_PACKS_ORGS", "b").decode() == "A='x' # don't\nTOOL_PACKS_ORGS=b\nB=\"y\" # say \"hi\n"


def test_a_failed_audit_write_only_warns(box, monkeypatch, capsys):
    monkeypatch.setenv("FLAG_FLIP_AUDIT_LOG", str(box.app.parent / "missing-dir" / "audit.log"))
    box.reload_line("flags.reloaded applied=['TOOL_PACKS_ORGS']")
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1", "--no-smoke") == 0
    assert "the audit line was not written" in capsys.readouterr().err


def test_a_deploy_lock_that_cannot_open_is_refused(box, monkeypatch):
    monkeypatch.setenv("FLAG_FLIP_DEPLOY_LOCK", str(box.app.parent / "missing-dir" / "lock"))
    before = box.root.read_bytes()
    assert flip("TOOL_PACKS_ORGS", "--add", ORG2, "--task", "1") == 2
    assert box.root.read_bytes() == before


# ── STU-ONE-5 review P1: STUDIO_FOLDER_ORGS needs STUDIO_ORGS in the edge env ──


def test_a_studio_folder_flip_needs_studio_orgs_in_the_edge_env(box, capsys):
    """The edge reads only its own env. A root .env that holds STUDIO_ORGS
    and an edge env that does not would take the flip, exit 0 and show no
    Studio tool. So the flip is refused, it names the command to run first,
    and it writes nothing. Mutation: drop ``check_paired`` from
    ``_flip_locked`` and this test fails."""
    box.root.write_text(box.root.read_text() + f"STUDIO_ORGS={ORG1}\n")
    before = {f: f.read_bytes() for f in (box.root, box.app / EDGE)}
    assert flip("STUDIO_FOLDER_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 2
    err = capsys.readouterr().err
    assert f"flag_flip.py STUDIO_ORGS --set {ORG1}" in err
    assert {f: f.read_bytes() for f in before} == before
    assert "kill -s HUP" not in box.calls()


def test_a_studio_folder_flip_goes_on_when_both_envs_hold_studio_orgs(box):
    for f in (box.root, box.app / EDGE):
        f.write_text(f.read_text() + f"STUDIO_ORGS={ORG1}\n")
    box.reload_line("flags.reloaded applied=['STUDIO_FOLDER_ORGS']")
    (box.fake / "environ.after").write_text(f"X=1\0STUDIO_ORGS={ORG1}\0STUDIO_FOLDER_ORGS={ORG1}\0")
    assert flip("STUDIO_FOLDER_ORGS", "--add", ORG1, "--task", "1", "--no-smoke") == 0
    assert f"STUDIO_FOLDER_ORGS={ORG1}\n" in (box.app / EDGE).read_text()


def test_a_studio_publish_flip_needs_the_folder_flag_in_the_edge_env(box, capsys):
    """STU-MCP S1. The edge shows ``studio_publish`` only for an org of
    STUDIO_FOLDER_ORGS too, and it reads only its own env."""
    box.root.write_text(box.root.read_text() + f"STUDIO_FOLDER_ORGS={ORG1}\n")
    assert flip("STUDIO_MCP_PUBLISH_ORGS", "--add", ORG1, "--task", "1", "--no-smoke",
                "--owner-approved", ORG2) == 2
    assert f"flag_flip.py STUDIO_FOLDER_ORGS --set {ORG1}" in capsys.readouterr().err


def test_a_studio_folder_flip_that_closes_the_flag_always_runs(box):
    """A close is fail-safe, so the missing edge STUDIO_ORGS does not stop it."""
    box.root.write_text(box.root.read_text() + f"STUDIO_ORGS={ORG1}\nSTUDIO_FOLDER_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + f"STUDIO_FOLDER_ORGS={ORG1}\n")
    box.reload_line("flags.reloaded applied=['STUDIO_FOLDER_ORGS']")
    (box.fake / "environ.after").write_text("X=1\0STUDIO_FOLDER_ORGS=\0")
    assert flip("STUDIO_FOLDER_ORGS", "--off", "--task", "1", "--no-smoke") == 0


# ── SRV-2a: FORGE_ENROLL_ORGS needs FORGE_ORGS and three switches at the edge ──

_SWITCHES = ("AGENT_ACCESS_WRITES_ENABLED", "AGENT_BOX_TOKENS_ENABLED",
             "AGENT_OAUTH_LIMIT_ENABLED")
_ENROLL = ("FORGE_ENROLL_ORGS", "--add", ORG1, "--task", "1", "--no-smoke",
           "--owner-approved", ORG2)


def _enroll_envs(box, *, edge_forge: str = f"FORGE_ORGS={ORG1}\n") -> None:
    on = "".join(f"{s}=true\n" for s in _SWITCHES)
    box.root.write_text(box.root.read_text() + on + f"FORGE_ORGS={ORG1}\n")
    (box.app / EDGE).write_text((box.app / EDGE).read_text() + on + edge_forge)


def test_an_enroll_flip_needs_forge_orgs_in_the_edge_env(box, capsys):
    """Mutation: drop ``FORGE_ENROLL_ORGS`` from ``PAIRED_EDGE_FLAGS`` -> red."""
    _enroll_envs(box, edge_forge="")
    before = {f: f.read_bytes() for f in (box.root, box.app / EDGE)}
    assert flip(*_ENROLL) == 2
    assert f"flag_flip.py FORGE_ORGS --set {ORG1}" in capsys.readouterr().err
    assert {f: f.read_bytes() for f in before} == before


@pytest.mark.parametrize("switch", _SWITCHES)
@pytest.mark.parametrize("where", ["root", "edge"])
@pytest.mark.parametrize("bad", ["", "{}=false\n", "{}=\n"])
def test_an_enroll_flip_needs_each_switch_in_both_envs(box, capsys, switch, where, bad):
    """Mutation: drop a switch from ``NEEDED_SWITCHES``, or read one file only
    -> red."""
    _enroll_envs(box)
    path = box.root if where == "root" else box.app / EDGE
    path.write_text(path.read_text().replace(f"{switch}=true\n", bad.format(switch)))
    before = path.read_bytes()
    assert flip(*_ENROLL) == 2
    assert switch in capsys.readouterr().err and path.read_bytes() == before


def test_an_enroll_flip_goes_on_with_the_four_and_always_closes(box):
    _enroll_envs(box)
    box.reload_line("flags.reloaded applied=['FORGE_ENROLL_ORGS']")
    (box.fake / "environ.after").write_text(
        f"X=1\0FORGE_ORGS={ORG1}\0FORGE_ENROLL_ORGS={ORG1}\0")
    assert flip(*_ENROLL) == 0
    assert f"FORGE_ENROLL_ORGS={ORG1}\n" in (box.app / EDGE).read_text()
    for f in (box.root, box.app / EDGE):
        f.write_text(f.read_text().replace("AGENT_OAUTH_LIMIT_ENABLED=true", ""))
    (box.fake / "environ.after").write_text("X=1\0FORGE_ENROLL_ORGS=\0")
    assert flip("FORGE_ENROLL_ORGS", "--off", "--task", "1", "--no-smoke") == 0


# ── Task 6239: * for a switch whose reader does not take it ─────────────────


@pytest.mark.parametrize("key", ["WORKFLOW_STOP_ORGS", "WORKFLOW_UNATTENDED_ORGS"])
@pytest.mark.parametrize("args", [("--set", "*"), ("--add", "*")])
def test_a_flag_whose_reader_drops_star_refuses_star(box, key, args, capsys):
    before = box.root.read_bytes()
    assert flip(key, *args, "--task", "1", "--owner-approved", ORG1) == 2
    assert "does not take *" in capsys.readouterr().err
    assert box.root.read_bytes() == before and "HUP" not in box.calls()


@pytest.mark.parametrize("key", ["WORKFLOW_STOP_ORGS", "WORKFLOW_UNATTENDED_ORGS"])
def test_a_flag_whose_reader_drops_star_still_takes_org_ids(box, key, monkeypatch):
    monkeypatch.setattr(ff, "_ask", lambda *_a: True)
    box.reload_line("flags.reloaded applied=['" + key.lower() + "']")
    assert flip(key, "--set", ORG1, "--task", "1", "--owner-approved", ORG1, "--no-smoke") in (0, 3)
    assert f"{key}={ORG1}" in box.root.read_text()


@pytest.mark.parametrize("key", ["COMPUTE_RUN_ORGS", "SANDBOX_DOOR_ORGS"])
def test_star_is_refused_while_signup_is_on(box, key, capsys):
    box.root.write_text(box.root.read_text() + "SELF_SERVE_SIGNUP_ENABLED=true\n")
    before = box.root.read_bytes()
    assert flip(key, "--set", "*", "--task", "1", "--owner-approved", ORG1) == 2
    err = capsys.readouterr().err
    assert "SELF_SERVE_SIGNUP_ENABLED" in err and "List the org ids" in err
    assert box.root.read_bytes() == before and "HUP" not in box.calls()


@pytest.mark.parametrize("key", ["COMPUTE_RUN_ORGS", "SANDBOX_DOOR_ORGS"])
def test_star_passes_the_signup_guard_while_signup_is_off(box, key):
    ff.check_star(box.app, key, ["*"])  # no signup line: no refusal
    box.root.write_text(box.root.read_text() + "SELF_SERVE_SIGNUP_ENABLED=false\n")
    ff.check_star(box.app, key, ["*"])


def test_org_ids_pass_the_signup_guard_while_signup_is_on(box):
    box.root.write_text(box.root.read_text() + "SELF_SERVE_SIGNUP_ENABLED=true\n")
    ff.check_star(box.app, "COMPUTE_RUN_ORGS", [ORG1])


def test_each_probe_names_a_real_reader_of_a_real_flag():
    from acb_common import flag_registry as fr

    assert "WORKFLOW_HTTP_ALLOWLIST_ORGS" in ff.READER_PROBES  # FO-62a (task 4476)
    assert {k.lower() for k in ff.READER_PROBES} <= set(fr.FlagRegistry.model_fields)
    for mod, fn, _ in ff.READER_PROBES.values():
        assert callable(getattr(importlib.import_module(mod), fn)), (mod, fn)


def test_the_proof_asks_the_reader_and_fails_when_the_listed_org_is_off(monkeypatch, tmp_path):
    asked = []

    def fake(app, mod, fn, org):
        asked.append(org)
        return False

    monkeypatch.setattr(ff, "_ask", fake)
    with pytest.raises(RuntimeError, match="listed org is off"):
        ff.ask_reader(tmp_path, "WORKFLOW_STOP_ORGS", [ORG1])
    assert asked[0] == ORG1 and len(asked) == 2


def test_the_proof_fails_when_an_unlisted_org_is_on(monkeypatch, tmp_path):
    monkeypatch.setattr(ff, "_ask", lambda *_a: True)
    with pytest.raises(RuntimeError, match="unlisted org is on"):
        ff.ask_reader(tmp_path, "WORKFLOW_STOP_ORGS", [ORG1])


def test_the_proof_passes_when_the_reader_answers_by_the_value(monkeypatch, tmp_path):
    monkeypatch.setattr(ff, "_ask", lambda app, mod, fn, org: org == ORG1)
    assert "True" in ff.ask_reader(tmp_path, "WORKFLOW_STOP_ORGS", [ORG1])


def test_a_reader_that_cannot_be_called_says_so_and_does_not_fail(monkeypatch, tmp_path):
    monkeypatch.setattr(ff, "_ask", lambda *_a: None)
    assert "not callable" in ff.ask_reader(tmp_path, "WORKFLOW_STOP_ORGS", [ORG1])
    assert ff.ask_reader(tmp_path, "TOOL_PACKS_ORGS", [ORG1]) == ""  # no probe for this flag


def test_the_star_lists_are_registry_fields_in_one_string():
    import ast

    from acb_common import flag_registry as fr

    names = {n.lower() for n in fr.FlagRegistry.model_fields}
    assert names >= fr.NO_WILDCARD_FLAGS and names >= fr.WILDCARD_OFF_UNDER_SIGNUP
    assert not fr.NO_WILDCARD_FLAGS & fr.WILDCARD_OFF_UNDER_SIGNUP
    tree = ast.parse((REPO / "packages/acb_common/acb_common/flag_registry.py").read_text(encoding="utf-8"))
    consts = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    assert not consts & (set(fr.NO_WILDCARD_FLAGS) | set(fr.WILDCARD_OFF_UNDER_SIGNUP))


def test_each_reader_that_drops_or_gates_star_is_on_its_list():
    """Rule R7 fence of NO_WILDCARD_FLAGS and WILDCARD_OFF_UNDER_SIGNUP (task 6239).

    For each registry flag, find the function that reads it by name. When that
    function says ``!= "*"`` or "not a wildcard", the flag must be in
    NO_WILDCARD_FLAGS. When it reads ``self_serve_signup_enabled``, the flag
    must be in WILDCARD_OFF_UNDER_SIGNUP. Add a reader of that kind, and this
    test fails until the flag is listed.
    """
    import ast

    from acb_common import flag_registry as fr

    flags = {n.lower() for n in fr.FlagRegistry.model_fields if n.endswith(("_orgs", "_modes"))}
    found_star: set[str] = set()
    found_signup: set[str] = set()
    for root in ("apps", "packages"):
        for path in (REPO / root).rglob("*.py"):
            if "/tests/" in path.as_posix() or path.name == "flag_registry.py":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "_orgs" not in text and "_modes" not in text:
                continue
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            for fn in ast.walk(tree):
                if not isinstance(fn, ast.FunctionDef | ast.AsyncFunctionDef):
                    continue
                body = ast.get_source_segment(text, fn) or ""
                read = {n.value for n in ast.walk(fn) if isinstance(n, ast.Constant)
                        and isinstance(n.value, str) and n.value in flags}
                if not read:
                    continue
                if '!= "*"' in body or "not a wildcard" in body:
                    found_star |= read
                if "self_serve_signup_enabled" in body:
                    found_signup |= read
    assert {"workflow_stop_orgs", "workflow_unattended_orgs"} <= found_star, "the scan lost a known reader"
    assert {"compute_run_orgs", "sandbox_door_orgs"} <= found_signup, "the scan lost a known reader"
    # A reader function may read several flags, so only a flag that the function
    # also names in its own docstring or comparison is certain. The lists must
    # hold the known ones, and no listed flag may be unread.
    assert found_star >= fr.NO_WILDCARD_FLAGS
    assert found_signup >= fr.WILDCARD_OFF_UNDER_SIGNUP
    unlisted_star = {f for f in found_star if f not in fr.NO_WILDCARD_FLAGS}
    # user_tool_disabled_orgs is a DENY list: its reader honours `*` (it denies
    # every org). The signup text in that function gates the scope, not the flag.
    deny_lists = {"user_tool_disabled_orgs"}
    unlisted_signup = {f for f in found_signup if f not in fr.WILDCARD_OFF_UNDER_SIGNUP | deny_lists}
    assert not unlisted_star, f"a reader drops *: add to NO_WILDCARD_FLAGS: {sorted(unlisted_star)}"
    assert not unlisted_signup, f"a reader gates * on signup: add to WILDCARD_OFF_UNDER_SIGNUP: {sorted(unlisted_signup)}"
