#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The release folders of the Aroh VM (AROH-REL, task 6345).
#
#   release_dir.sh prepare <sha>   adopt the old layout once, then make the
#                                  folder /opt/aroh/releases/<sha> at <sha>.
#                                  The last line of the output is the folder
#   release_dir.sh boot <sha>      prepare, then point /opt/acb/app at the
#                                  folder. startup.sh runs it at a boot, when
#                                  nothing serves yet
#
# THE LAYOUT. /opt/acb/app is the path that every unit and Caddy name. Here it
# is a symlink:
#   /opt/acb/app            -> /opt/aroh/releases/<live sha>
#   /opt/aroh/previous      -> /opt/aroh/releases/<sha before it>
#   /opt/aroh/releases/<sha>/data -> /opt/aroh/shared/data
# Each release folder is a git clone at one commit, with its own .env files,
# .venv, node_modules and .next. acb owns /opt/aroh and each folder, as acb
# owned /opt/acb/app. Root runs no file of a folder (lib.sh SRC). Each write
# here runs as acb, so a symlink that acb made reaches only what acb can write.
#
# ADOPT. On the first run, /opt/acb/app is a plain clone. It moves to
# /opt/aroh/releases/<its sha> in one rename, its data folder moves to
# /opt/aroh/shared/data, and /opt/acb/app becomes the symlink. The running
# units keep their open folders: a rename keeps each inode.
#
# Fence: tests/unit/test_gcp_release.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"
# shellcheck source=deploy/gcp/switch.sh
. "$GCP_DIR/switch.sh"
require_aroh_vm

cmd="${1:-}"
sha="${2:-}"
case "$cmd" in prepare|boot) ;; *) fail "usage: release_dir.sh prepare|boot <sha>" ;; esac
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || fail "release_dir.sh needs a full commit sha, not '$sha'"
[ "$(src_sha)" = "$sha" ] || fail "the root clone is at $(src_sha | cut -c1-12), not ${sha:0:12}"

# shellcheck disable=SC2034  # switch.sh reads the ZDR_* names
{
  ZDR_LINK="$APP_LINK"
  ZDR_RELEASES="$AROH_RELEASES"
  ZDR_PREVIOUS=/opt/aroh/previous
  ZDR_AS=as_acb
}

repo="$(md instance/attributes/aroh-repo)"
case "$repo" in https://github.com/*) ;; *) fail "aroh-repo must be an https://github.com/ address" ;; esac

install -d -m 0755 -o acb -g acb /opt/aroh
as_acb mkdir -p "$AROH_RELEASES" "$AROH_SHARED"

# ── Adopt the old layout, once ──────────────────────────────────────────────
if [ -d "$APP_LINK" ] && [ ! -L "$APP_LINK" ]; then
  say "Adopt: $APP_LINK becomes a symlink to its release folder"
  old_sha="$(as_acb git -C "$APP_LINK" rev-parse HEAD)"
  [[ "$old_sha" =~ ^[0-9a-f]{40}$ ]] || fail "could not read the commit of $APP_LINK"
  dest="$(zdr_release_dir "$old_sha")"
  [ ! -e "$dest" ] || fail "$dest exists already. Stop and look: adopt does not merge two folders."
  as_acb mv -T "$APP_LINK" "$dest"
  as_acb ln -s "$dest" "$APP_LINK"
  if [ -d "$dest/data" ] && [ ! -L "$dest/data" ] && [ ! -e "$AROH_SHARED/data" ]; then
    as_acb mv -T "$dest/data" "$AROH_SHARED/data"
  fi
  as_acb mkdir -p "$AROH_SHARED/data"
  [ -L "$dest/data" ] || as_acb ln -s "$AROH_SHARED/data" "$dest/data"
  printf 'AROH-ADOPT sha=%s folder=%s\n' "$old_sha" "$dest"
fi

# ── The venv of a folder that was /opt/acb/app ──────────────────────────────
# It runs at each call, not only at adopt, so a failed run is repaired by the
# next one. It changes nothing in a folder that names no /opt/acb/app/.
for dest in "$AROH_RELEASES"/*; do
  { [ -d "$dest/.venv" ] && [ -n "$(zdr_sha_of "$dest")" ]; } || continue
  # uv wrote the venv when the folder was /opt/acb/app, so its scripts and
  # its .pth files name that path. After the next switch that path names the
  # NEW folder, and a rollback here would run the new code (review of task
  # 6345). So each such path now names the folder itself. A process that
  # runs already read these files at its start. acb runs the system Python
  # on its own files, and the script text is this file's own.
  # shellcheck disable=SC2016  # the text is Python
  as_acb /usr/bin/python3 -I -c '
import pathlib, sys
dest = sys.argv[1]
old, new = b"/opt/acb/app/", dest.encode() + b"/"
venv = pathlib.Path(dest, ".venv")
files = [p for p in (venv / "bin").glob("*") if p.is_file() and not p.is_symlink()]
for sp in venv.glob("lib/python3*/site-packages"):
    files += list(sp.glob("*.pth")) + list(sp.glob("*editable*.py"))
n = 0
for f in files:
    data = f.read_bytes()
    if b"\0" in data[:4096] or old not in data:
        continue
    f.write_bytes(data.replace(old, new))
    n += 1
if n:
    print(f"    {n} venv files now name {dest}")
' "$dest" || fail "the venv paths of $dest were not rewritten"
done
as_acb mkdir -p "$AROH_SHARED/data"

live="$(zdr_live_dir)"
[ -n "$live" ] || [ ! -e "$APP_LINK" ] || fail "$APP_LINK is not a symlink to a release folder. Stop and look."
# A folder must hold the commit of its name. A legacy boot of another commit
# checks out in place, and then the name lies (startup.sh, the old path).
# A boot goes on (it moves the link off that folder). A release stops.
if [ -n "$live" ] && [ "$(as_acb git -C "$live" rev-parse HEAD)" != "$(zdr_sha_of "$live")" ]; then
  [ "$cmd" = boot ] || fail "$live is not at the commit of its name. Stop and look."
  note "!! $live is not at the commit of its name"
fi

# ── Prune: keep the live folder and the previous one ────────────────────────
dir="$(zdr_release_dir "$sha")"
zdr_prune "$dir"

# ── The folder of <sha> ─────────────────────────────────────────────────────
# Room for a build: the clone, two node_modules, two .next and a .venv.
avail_kb="$(df -Pk "$AROH_RELEASES" | awk 'NR==2 {print $4}')"
[[ "$avail_kb" =~ ^[0-9]+$ ]] || fail "could not read the free disk"
if [ -d "$dir" ]; then
  [ "$(as_acb git -C "$dir" rev-parse HEAD 2>/dev/null || true)" = "$sha" ] \
    || fail "$dir exists, but not at ${sha:0:12}. Stop and look."
  note "the folder of ${sha:0:12} exists. Its build steps skip what is built."
else
  [ "$avail_kb" -ge $((6 * 1024 * 1024)) ] || fail "less than 6 GB free under $AROH_RELEASES ($((avail_kb / 1024)) MB). Prune by hand first."
  part="$dir.part"
  [ ! -e "$part" ] || as_acb rm -rf --one-file-system -- "$part"
  # A local clone of the live folder hard-links its objects, so it is quick.
  # The fetch then takes only the new commits from GitHub.
  if [ -n "$live" ]; then
    as_acb git clone -q --no-checkout "$live" "$part"
  else
    as_acb git clone -q --no-checkout "$repo" "$part"
  fi
  as_acb git -C "$part" remote set-url origin "$repo"
  as_acb git -C "$part" fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*'
  as_acb git -C "$part" cat-file -e "$sha^{commit}" 2>/dev/null \
    || as_acb git -C "$part" fetch -q origin "$sha" \
    || fail "the commit ${sha:0:12} is not in $repo"
  as_acb git -C "$part" checkout -q --detach --force "$sha"
  as_acb mv -T "$part" "$dir"
  note "made $dir"
fi
[ "$(as_acb git -C "$dir" rev-parse HEAD)" = "$sha" ] || fail "$dir is not at ${sha:0:12}"
[ -L "$dir/data" ] || { [ ! -e "$dir/data" ] || as_acb rm -rf --one-file-system -- "$dir/data"; as_acb ln -s "$AROH_SHARED/data" "$dir/data"; }

if [ "$cmd" = boot ]; then
  # A boot restarts every unit in deploy.sh step 7 anyway, so the link
  # moves with no candidate. A unit that crashes before step 7 starts on the
  # new folder before its build: a boot is not a zero-downtime path.
  if [ "$live" != "$dir" ]; then
    zdr_point "$APP_LINK" "$dir"
    [ -z "$live" ] || zdr_point "$ZDR_PREVIOUS" "$live"
    note "boot: $APP_LINK -> $dir"
  fi
fi
printf '%s\n' "$dir"
