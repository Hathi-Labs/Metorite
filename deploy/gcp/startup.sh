#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The startup script of the VM aroh-app-test (AROH-2, task 4239).
#
# infra.sh puts this file in the instance metadata as `startup-script`. Google's
# guest agent runs it as root at EACH boot. Its output goes to the serial port
# and to the journal (`journalctl -u google-startup-scripts`).
#
# It does four things, and then the target commit's own files do the rest:
#   1. read the settings from the instance metadata (aroh-repo, aroh-ref),
#   2. clone the repo to /usr/local/lib/aroh/src as ROOT, and check out
#      aroh-ref. Root runs code from this clone only,
#   3. clone the repo to /opt/acb/app as acb, at the same commit. The app
#      runs from this clone. Root runs no file of it, because acb can change
#      it (its files and its .git),
#   4. run bootstrap.sh, render_env.sh and deploy.sh from the root clone.
#      Each one runs a build step as acb with `sudo -u`. acb gets NO sudo.
#
# THE RELEASE LAYOUT (AROH-REL, task 6345). After the first `infra.sh
# release`, /opt/acb/app is a symlink to /opt/aroh/releases/<sha>. Then step
# 3 is release_dir.sh boot: it makes the folder of aroh-ref when it is new,
# and points the symlink at it. A commit older than release_dir.sh has no such
# file. Then the live folder takes the checkout in place, as before, and a
# note says that its name no longer matches.
#
# It refuses to run on a machine that is not a Google Compute Engine VM with a
# name that starts with aroh-. So a copy on the Hostinger box does nothing.
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

MD=http://metadata.google.internal/computeMetadata/v1
md() { curl -fsS -H 'Metadata-Flavor: Google' "$MD/$1" 2>/dev/null || true; }
say() { printf '\n==> [aroh-startup] %s\n' "$*"; }
fail() { printf '\n!! [aroh-startup] %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || fail "run as root (the guest agent does)"
# The ops agent takes no request while this boot deploy runs (task 6362).
install -d -m 0700 /run/aroh
touch /run/aroh/boot-running
trap 'rm -f /run/aroh/boot-running' EXIT
name="$(md instance/name)"
case "$name" in aroh-*) ;; *) fail "this is not an aroh-* VM on Google Cloud (name '${name:-none}'). Refusing." ;; esac

repo="$(md instance/attributes/aroh-repo)"
ref="$(md instance/attributes/aroh-ref)"
[ -n "$repo" ] || fail "the metadata has no aroh-repo"
[ -n "$ref" ] || fail "the metadata has no aroh-ref"
[[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "aroh-ref holds a character that is not allowed"
case "$repo" in https://github.com/*) ;; *) fail "aroh-repo must be an https://github.com/ address" ;; esac

src=/usr/local/lib/aroh/src
app=/opt/acb/app
say "VM $name, repo $repo, ref $ref"

command -v git >/dev/null || { apt-get update -qq; apt-get install -y -qq git ca-certificates curl >/dev/null; }

# ── The root clone ──────────────────────────────────────────────────────────
install -d -m 0755 -o root -g root /usr/local/lib/aroh
[ -d "$src/.git" ] || git clone -q "$repo" "$src"
git -C "$src" remote set-url origin "$repo"
git -C "$src" fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*'
# A branch name resolves through origin/, and a SHA resolves as it is.
sha="$(git -C "$src" rev-parse --verify -q "origin/$ref^{commit}" \
  || git -C "$src" rev-parse --verify -q "$ref^{commit}" || true)"
[ -n "$sha" ] || fail "the ref $ref is not in $repo"
git -C "$src" checkout -q --detach --force "$sha"
git -C "$src" clean -q -fdx
chown -R root:root "$src"
say "Root clone at ${sha:0:12}"

# ── The app clone, as acb ───────────────────────────────────────────────────
id acb >/dev/null 2>&1 || useradd -m -s /bin/bash acb
install -d -m 0755 -o acb -g acb /opt/acb
if [ -L "$app" ] && [ -f "$src/deploy/gcp/release_dir.sh" ]; then
  bash "$src/deploy/gcp/release_dir.sh" boot "$sha"
elif [ -L "$app" ]; then
  say "!! ${sha:0:12} has no release_dir.sh. The live folder $(readlink "$app") takes the checkout in place, and its name no longer matches."
fi
acb_git() { sudo -u acb -H git -C "$app" "$@"; }
[ -d "$app/.git" ] || sudo -u acb -H git clone -q "$repo" "$app"
acb_git remote set-url origin "$repo"
acb_git fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*'
# The box writes untracked or ignored files (.env, .env.local, .next,
# node_modules, data), and they stay. The gateway also writes two TRACKED
# files, apps/services/gateway/agents.json and infra/provider_models_cache.json.
# The forced checkout resets them to the commit at each boot. On this test
# box that loses nothing that matters: no agent is registered here.
acb_git checkout -q --detach --force "$sha"
[ "$(acb_git rev-parse HEAD)" = "$sha" ] || fail "the app clone is not at ${sha:0:12}"
say "App clone at ${sha:0:12}"

bash "$src/deploy/gcp/bootstrap.sh"
bash "$src/deploy/gcp/render_env.sh"
bash "$src/deploy/gcp/deploy.sh"
say "Done at ${sha:0:12}"
