"""Fence for the lane container (task 4557, docs/lane_containers.md).

A lane container runs an agent with the host user's sign-ins. These tests fail
when a change could bake a secret into the image, give a lane production
reach, drop a resource cap, or stop a container by a name pattern.

Pure text checks: no Docker, no database.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIR = ROOT / "scripts" / "lane_container"
DOCKERFILE = DIR / "Dockerfile"
LANE_SH = DIR / "lane.sh"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _code_lines(text: str) -> list[str]:
    """The lines that are not comments (a leading #)."""
    return [ln for ln in text.splitlines() if not ln.lstrip().startswith("#")]


def test_dockerfile_copies_nothing_from_disk() -> None:
    # COPY --from=<image> pulls from another image, not from disk, and is allowed.
    bad = [
        ln
        for ln in _code_lines(_read(DOCKERFILE))
        if re.match(r"\s*(COPY|ADD)\b", ln, re.I) and not re.match(r"\s*COPY\s+--from=", ln, re.I)
    ]
    assert not bad, f"the lane image must take no file from disk: {bad}"


def _instructions(text: str) -> list[str]:
    """The Dockerfile instructions, with each backslash continuation joined."""
    out: list[str] = []
    cur = ""
    for ln in _code_lines(text):
        cur += ln.rstrip()
        if cur.endswith("\\"):
            cur = cur[:-1] + " "
            continue
        if cur.strip():
            out.append(cur)
        cur = ""
    if cur.strip():
        out.append(cur)
    return out


def test_dockerfile_names_no_secret() -> None:
    secret = re.compile(r"(TOKEN|SECRET|PASSWORD|PASSWD|API_KEY|_KEY\b|CREDENTIAL)", re.I)
    bad = [
        ins
        for ins in _instructions(_read(DOCKERFILE))
        if re.match(r"\s*(ENV|ARG)\b", ins, re.I) and secret.search(ins)
    ]
    assert not bad, f"no ENV or ARG of the lane image may carry a secret: {bad}"


def test_build_sends_no_context() -> None:
    text = _read(LANE_SH)
    builds = [ln for ln in _code_lines(text) if "docker build" in ln]
    assert builds, "lane.sh must build the image"
    # The build reads the Dockerfile from stdin with `-` and no context path.
    assert re.search(r'^\s*-\s*<\s*"\$HERE/Dockerfile"\s*$', text, re.M), (
        "lane.sh must build with `- < Dockerfile`, so no file reaches the build context"
    )
    code = "\n".join(_code_lines(text))
    for flag in ("--build-context", "--secret", "--ssh"):
        assert flag not in code, f"the lane build must not take {flag}: it can bring a host file in"


def test_every_container_has_caps() -> None:
    code = "\n".join(_code_lines(_read(LANE_SH)))
    for flag in ("--memory ", "--memory-swap ", "--cpus ", "--pids-limit "):
        assert flag in code, f"lane.sh must start each container with {flag.strip()}"
    # Every `docker run` takes the shared ARGS, which hold the caps.
    runs = [ln for ln in code.splitlines() if re.search(r"\bdocker run\b", ln)]
    assert runs, "lane.sh must run a container"
    for ln in runs:
        assert '"${ARGS[@]}"' in ln, f"a docker run without the capped ARGS: {ln.strip()}"


# The only mounts a lane container may have. A new mount is a review of what
# it exposes: add it here and in docs/lane_containers.md 3 in the same PR.
ALLOWED_MOUNTS = {
    "$wt:$wt",
    "$common:$common",
    "$HOME/.claude:$HOME/.claude",
    "$STATE/claude.json:$HOME/.claude.json",
    "$HOME/.config/gh:$HOME/.config/gh:ro",
    "$HOME/.gitconfig:$HOME/.gitconfig:ro",
    "$LANES_DIR:$LANES_DIR",
    "$HOME/.cache/uv:$HOME/.cache/uv",
    "$HOME/.npm:$HOME/.npm",
    "/var/run/docker.sock:/var/run/docker.sock",
}


def test_mounts_are_the_fixed_list() -> None:
    code = "\n".join(_code_lines(_read(LANE_SH)))
    assert not re.search(r"--mount\b|--volume\b|--volumes-from\b|--privileged\b|--device\b", code), (
        "lane.sh may mount only with -v and the fixed list"
    )
    # Any spelling of the flag: -v x, -v"x", "-v" x, '-v' x.
    every_v = re.findall(r"""(?<![\w-])["']?-v["']?(?:\s+|(?=["'$/]))(\S+)""", code)
    quoted = re.findall(r'(?<![\w-])-v\s+"([^"]+)"', code)
    assert len(every_v) == len(quoted), f"write each -v mount quoted: {every_v}"
    assert set(quoted) == ALLOWED_MOUNTS, (
        f"the mounts changed: added {set(quoted) - ALLOWED_MOUNTS}, removed {ALLOWED_MOUNTS - set(quoted)}"
    )
    forbidden = re.compile(r"(\.ssh|\.env\b|gcloud|secrets|\.metorite|\.aws|\.kube|box\.env)", re.I)
    assert not [m for m in quoted if forbidden.search(m)]


def test_worktree_is_checked() -> None:
    # A plain folder, or HOME itself, would mount every key of the user.
    code = "\n".join(_code_lines(_read(LANE_SH)))
    assert "--is-inside-work-tree" in code
    assert '"$wt" != "$HOME"' in code


def test_claude_json_is_a_per_lane_copy() -> None:
    # A bind mount of the host's own ~/.claude.json goes stale when a host
    # session rewrites it by rename. A copy is safe: the file holds no token.
    code = "\n".join(_code_lines(_read(LANE_SH)))
    assert '"$HOME/.claude.json:$HOME/.claude.json"' not in code
    assert '"$STATE/claude.json:$HOME/.claude.json"' in code


def test_stop_by_id_never_by_pattern() -> None:
    code = "\n".join(_code_lines(_read(LANE_SH)))
    assert not re.search(r"\b(pkill|pgrep|killall|xargs\s+docker)\b", code)
    for ln in code.splitlines():
        if re.search(r"\bdocker (stop|rm|kill)\b", ln):
            assert '"$id"' in ln, f"stop a lane container by its id only: {ln.strip()}"
    # The id comes from the exact lane label AND the user label: one daemon
    # serves several users on a box.
    assert '--filter "label=metorite.lane=$1" --filter "label=metorite.lane.user=$ME"' in code
    assert '--label "metorite.lane.user=$ME"' in code


def test_every_listing_is_this_users() -> None:
    # One daemon serves every user of a box. A `docker ps` with no user filter
    # would show, and let status or stop act on, another user's lanes.
    code = "\n".join(_code_lines(_read(LANE_SH)))
    listings = [ln for ln in code.splitlines() if re.search(r"\bdocker ps\b", ln)]
    assert listings, "lane.sh must list its containers"
    for ln in listings:
        assert '--filter "label=metorite.lane.user=$ME"' in ln, f"a docker ps without the user filter: {ln.strip()}"


def test_run_keep_still_takes_the_caps() -> None:
    code = "\n".join(_code_lines(_read(LANE_SH)))
    assert 'docker run "${rm[@]}" "${ARGS[@]}"' in code
