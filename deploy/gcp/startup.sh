#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The startup script of the VM aroh-app-test (AROH-2, task 4239).
#
# infra.sh puts this file in the instance metadata as `startup-script`. Google's
# guest agent runs it as root at EACH boot. Its output goes to the serial port
# and to the journal (`journalctl -u google-startup-scripts`).
#
# It does three things, and then the target commit's own files do the rest:
#   1. read the settings from the instance metadata (aroh-repo, aroh-ref),
#   2. clone the repo to /opt/acb/app as the user acb, and check out aroh-ref,
#   3. run the target's own deploy/gcp/bootstrap.sh, render_env.sh and
#      deploy.sh, as root. Each one runs a build step as acb with `sudo -u`.
#      So a change to those files takes effect with the commit that carries
#      it, and this copy stays small. acb gets NO sudo on this box.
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
name="$(md instance/name)"
case "$name" in aroh-*) ;; *) fail "this is not an aroh-* VM on Google Cloud (name '${name:-none}'). Refusing." ;; esac

repo="$(md instance/attributes/aroh-repo)"
ref="$(md instance/attributes/aroh-ref)"
[ -n "$repo" ] || fail "the metadata has no aroh-repo"
[ -n "$ref" ] || fail "the metadata has no aroh-ref"
[[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "aroh-ref holds a character that is not allowed"
case "$repo" in https://github.com/*) ;; *) fail "aroh-repo must be an https://github.com/ address" ;; esac

app=/opt/acb/app
say "VM $name, repo $repo, ref $ref"

command -v git >/dev/null || { apt-get update -qq; apt-get install -y -qq git ca-certificates curl >/dev/null; }
id acb >/dev/null 2>&1 || useradd -m -s /bin/bash acb
install -d -m 0755 -o acb -g acb /opt/acb

if [ ! -d "$app/.git" ]; then
  say "Cloning to $app"
  sudo -u acb -H git clone -q "$repo" "$app"
fi
sudo -u acb -H git -C "$app" remote set-url origin "$repo"
sudo -u acb -H git -C "$app" fetch -q --prune origin '+refs/heads/*:refs/remotes/origin/*'
# A branch name resolves through origin/, and a SHA resolves as it is.
target="$(sudo -u acb -H git -C "$app" rev-parse --verify -q "origin/$ref^{commit}" \
  || sudo -u acb -H git -C "$app" rev-parse --verify -q "$ref^{commit}" || true)"
[ -n "$target" ] || fail "the ref $ref is not in $repo"
# The checkout holds no change of its own: every file the box writes is
# untracked or ignored (.env, .env.local, .next, node_modules, data).
sudo -u acb -H git -C "$app" checkout -q --detach --force "$target"
say "At $(sudo -u acb -H git -C "$app" rev-parse --short HEAD)"

bash "$app/deploy/gcp/bootstrap.sh"
bash "$app/deploy/gcp/render_env.sh"
bash "$app/deploy/gcp/deploy.sh"
say "Done at $(sudo -u acb -H git -C "$app" rev-parse --short HEAD)"
