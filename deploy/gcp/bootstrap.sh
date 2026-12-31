#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# Make a fresh Ubuntu 24.04 VM into the Aroh test box (AROH-2, task 4239).
#
# startup.sh runs it as root at each boot. Each step checks first, so a second
# run changes nothing that is already right. It is modelled on
# deploy/hostinger/bootstrap.sh and bootstrap_staging.sh, and it installs the
# Hostinger unit files AS THEY ARE, with GCP drop-ins beside them. It edits no
# file under deploy/hostinger/.
#
# What it does, in order:
#   1. Refuses on a machine that is not an aroh-* VM of Google Cloud.
#   2. Firewall (ufw): 80 and 443 in, and 22 from Google IAP only. The VPC
#      rule of infra.sh is the first layer, and this is the second.
#   3. A 4 GB swap file, so the two Next.js builds fit in 8 GB.
#   4. Packages: Docker, Caddy, git, the Postgres client, socat.
#   5. Node 20.20.2, root-owned, as production runs it.
#   6. The user acb (no sudo, no docker group) and uv for acb.
#   7. The metadata guard: acb cannot reach 169.254.169.254, so an agent
#      child of the gateway cannot take the VM's Google token.
#   8. The systemd units: the Hostinger files, then the GCP drop-ins. The
#      MCP edge is one of them (AROH-7b, task 4927. README.md §7a).
#   9. Caddy, from deploy/gcp/caddy/Caddyfile.template.
#  10. The release agent (task 6362): `infra.sh release` with no SSH.
#
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
# shellcheck source=deploy/gcp/lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

node_ver=v20.20.2

# ── 1. Only on an aroh VM ───────────────────────────────────────────────────
say "1. Checking that this is an aroh-* VM on Google Cloud"
require_aroh_vm
note "VM $(md instance/name), zone $(md instance/zone | sed 's#.*/##')"

# ── 2. Firewall ─────────────────────────────────────────────────────────────
# The gateway listens on 0.0.0.0:8080 (acb-gateway.service). Without this, a
# request that passed the VPC rule could reach it past Caddy's header strip.
say "2. Firewall: 80 and 443 in, 22 from IAP only"
command -v ufw >/dev/null || apt-get install -y -qq ufw >/dev/null
ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw allow from 35.235.240.0/20 to any port 22 proto tcp >/dev/null
ufw --force enable >/dev/null
ufw status | sed 's/^/    /'

# ── 3. Swap ─────────────────────────────────────────────────────────────────
say "3. Swap"
if ! swapon --show=NAME --noheadings | grep -qx /swapfile; then
  [ -f /swapfile ] || { fallocate -l 4G /swapfile; chmod 0600 /swapfile; mkswap /swapfile >/dev/null; }
  swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
note "$(swapon --show=NAME,SIZE --noheadings | tr '\n' ' ')"

# ── 4. Packages ─────────────────────────────────────────────────────────────
say "4. Packages"
need=()
for p in git curl ca-certificates gnupg postgresql-client socat python3 iptables \
         debian-keyring debian-archive-keyring apt-transport-https; do
  dpkg -s "$p" >/dev/null 2>&1 || need+=("$p")
done
if [ "${#need[@]}" -gt 0 ]; then
  apt-get update -qq
  apt-get install -y -qq "${need[@]}" >/dev/null
fi
# Docker, from Docker's own repo, as deploy/hostinger/bootstrap.sh step 2.
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  # shellcheck disable=SC1091
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null
fi
systemctl enable --now docker >/dev/null 2>&1
note "$(docker --version)"
# Caddy, from the Caddy repo, as deploy/hostinger/bootstrap.sh step 4.
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy >/dev/null
fi
note "caddy $(caddy version | cut -d' ' -f1)"

# ── 5. Node ─────────────────────────────────────────────────────────────────
# Root-owned under /usr/local, so acb cannot swap the binary that its units
# run. The GCP drop-ins start Next.js with /usr/local/bin/npm.
say "5. Node $node_ver"
if [ "$(/usr/local/bin/node -v 2>/dev/null || true)" != "$node_ver" ]; then
  tarball="node-$node_ver-linux-x64.tar.xz"
  tmpd="$(mktemp -d)"
  curl -fsSL "https://nodejs.org/dist/$node_ver/$tarball" -o "$tmpd/$tarball"
  curl -fsSL "https://nodejs.org/dist/$node_ver/SHASUMS256.txt" -o "$tmpd/SHASUMS256.txt"
  (cd "$tmpd" && grep " $tarball\$" SHASUMS256.txt | sha256sum -c --quiet -) || fail "the Node tarball failed its checksum"
  rm -rf /usr/local/lib/nodejs && install -d -m 0755 /usr/local/lib/nodejs
  tar -xJf "$tmpd/$tarball" -C /usr/local/lib/nodejs --strip-components=1
  chown -R root:root /usr/local/lib/nodejs
  for b in node npm npx; do ln -sf "/usr/local/lib/nodejs/bin/$b" "/usr/local/bin/$b"; done
  rm -rf "$tmpd"
fi
note "node $(/usr/local/bin/node -v)"

# ── 6. The user acb ─────────────────────────────────────────────────────────
# No sudo and no docker group: the root scripts of this folder do every root
# step. On Hostinger acb has sudo, and here it needs none.
say "6. The user acb"
id acb >/dev/null 2>&1 || useradd -m -s /bin/bash acb
rm -f /etc/sudoers.d/acb /etc/sudoers.d/acb-aroh
# acb must be in no group that gives root: sudo, admin, docker, lxd, and
# google-sudoers (the guest agent adds a user with an instance SSH key to it).
for g in $(id -nG acb); do
  case "$g" in sudo|admin|wheel|docker|lxd|google-sudoers) fail "acb is in the group $g, which gives root. Remove it." ;; esac
done
install -d -m 0755 -o acb -g acb /home/acb/.local /home/acb/.local/bin /opt/acb
[ -x /home/acb/.local/bin/uv ] || as_acb bash -c 'curl -LsSf https://astral.sh/uv/install.sh | sh' >/dev/null
note "uv $(as_acb /home/acb/.local/bin/uv --version | cut -d' ' -f2)"

# ── 7. The metadata guard ───────────────────────────────────────────────────
say "7. The metadata guard (acb cannot reach the metadata server)"
install -m 0644 "$GCP_DIR/units/aroh-metadata-guard.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable aroh-metadata-guard.service >/dev/null 2>&1
# start, not restart: the gateway Requires= the guard, so a restart of the
# guard would restart the gateway too. Its ExecStart checks before it adds.
systemctl start aroh-metadata-guard.service
if as_acb curl -fsS -m 3 -H 'Metadata-Flavor: Google' "$MD/instance/name" >/dev/null 2>&1; then
  fail "acb still reaches the metadata server. The guard did not load."
fi
note "acb gets no answer from 169.254.169.254. OK."

# ── 8. The units ────────────────────────────────────────────────────────────
# The Hostinger files, unchanged, then the GCP drop-ins (60-aroh-*.conf). A
# drop-in sorts after the Hostinger 40-* and 50-* files, so it wins.
# acb-agent-edge gets its Hostinger sandbox (50-hardening.conf) and a GCP
# drop-in that closes the metadata server to it. Its env file turns agent
# access on, and AGENT_ACCESS_ORGS opens the orgs (render_env.sh, README.md §7a).
# units.sh keeps the files as the unit set of the sha of this clone. A
# release (release.sh) sets AROH_UNITS_STAGE_ONLY=1: the set waits, and the
# switch installs it when the live units start on the new folder (task 6378).
say "8. The systemd units"
# shellcheck source=deploy/gcp/units.sh
. "$GCP_DIR/units.sh"
units_stage "$(src_sha)" "$SRC" || fail "the unit set of $(src_sha | cut -c1-12) could not be stored"
if [ "${AROH_UNITS_STAGE_ONLY:-}" = 1 ]; then
  note "stored the unit set of $(src_sha | cut -c1-12). The switch installs it."
else
# The boot path: the files of this clone, which are the set stored above.
UNITS=(acb.service acb-customer-console.service acb-gateway.service acb-workbench.service acb-operator-console.service
       acb-agent-edge.service)
for u in "${UNITS[@]}"; do
  install -m 0644 "$HOSTINGER_DIR/$u" "/etc/systemd/system/$u"
  install -d -m 0755 "/etc/systemd/system/$u.d"
  for c in "$HOSTINGER_DIR/$u.d"/*.conf "$GCP_DIR/units/$u.d"/*.conf; do
    [ -f "$c" ] && install -m 0644 "$c" "/etc/systemd/system/$u.d/"
  done
done
systemctl daemon-reload
for u in "${UNITS[@]}"; do systemctl enable "$u" >/dev/null 2>&1; done
note "installed and enabled: ${UNITS[*]}"
fi

# ── 9. Caddy ────────────────────────────────────────────────────────────────
say "9. Caddy"
base="$(base_host)"
tls="$(tls_mode)"
tls_line=""
[ "$tls" = internal ] && tls_line="tls internal"
tmp="$(mktemp)"
sed -e "s/{{BASE}}/$base/g" -e "s/{{TLS}}/$tls_line/g" "$GCP_DIR/caddy/Caddyfile.template" > "$tmp"
caddy validate --adapter caddyfile --config "$tmp" >/dev/null 2>&1 || { rm -f "$tmp"; fail "the rendered Caddyfile does not validate"; }
if ! cmp -s "$tmp" /etc/caddy/Caddyfile; then
  [ -f /etc/caddy/Caddyfile ] && cp /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.bak.$(date +%s)"
  install -m 0644 "$tmp" /etc/caddy/Caddyfile
  # `admin off` means no reload, so Caddy restarts (deploy/hostinger/caddy/Caddyfile).
  systemctl enable caddy >/dev/null 2>&1
  # The restart cuts each open answer, so the notice goes first.
  [ ! -f "$APP_LINK/.env" ] || tell_stop "$APP_LINK/.env" 8080
  systemctl restart caddy
  note "Caddyfile installed for app.$base, api.$base, operator.$base, mcp.$base and forms.$base (tls: $tls)"
else
  systemctl enable --now caddy >/dev/null 2>&1
  note "Caddyfile unchanged"
fi
rm -f "$tmp"

# ── 10. The release agent ───────────────────────────────────────────────────
# AROH_RELEASE_VIA=metadata (task 6362): the agent runs the release requests
# of the instance metadata, so a release needs no SSH. Each file goes in by a
# rename, so a running agent never reads a half-written file. `start`, never
# `restart`: a release that the agent runs comes here (release.sh runs
# bootstrap.sh), and a restart would stop the agent under its own run. The
# agent restarts itself between two runs when its file changed.
say "10. The release agent"
install -d -m 0755 -o root -g root /usr/local/lib/aroh
install -d -m 0755 -o root -g root /usr/local/lib/aroh/ops_sql
for f in aroh-ops-agent.sh:ops-agent.sh remote_release.sh:remote_release.sh release_request.py:release_request.py \
         ops_logs.py:ops_logs.py ops_flags.py:ops_flags.py ops_sql.sh:ops_sql.sh envfile.sh:envfile.sh \
         ops_report.sh:ops_report.sh ops_console_flags.py:ops_console_flags.py \
         ops_sql/agent_run_timings.sql:ops_sql/agent_run_timings.sql ops_sql/agent_run_summary.sql:ops_sql/agent_run_summary.sql \
         ops_sql/member_changes.sql:ops_sql/member_changes.sql ops_pgurl.py:ops_pgurl.py \
         ops_sql/router_steps.sql:ops_sql/router_steps.sql \
         ops_sql/router_usage_summary.sql:ops_sql/router_usage_summary.sql; do
  dst="/usr/local/lib/aroh/${f#*:}"; tmp="$(dirname "$dst")/.$(basename "$dst").new"
  install -m 0755 -o root -g root "$GCP_DIR/${f%%:*}" "$tmp"
  mv -f "$tmp" "$dst"
done
# The first test install (2026-12-17) named the unit aroh-release-agent. That
# name matched the busy glob of remote_release.sh, so it goes.
if [ -f /etc/systemd/system/aroh-release-agent.service ]; then
  systemctl disable --now aroh-release-agent.service >/dev/null 2>&1 || true
  rm -f /etc/systemd/system/aroh-release-agent.service /usr/local/lib/aroh/release-agent.sh
fi
install -m 0644 "$GCP_DIR/units/aroh-ops-agent.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable aroh-ops-agent.service >/dev/null 2>&1
systemctl start aroh-ops-agent.service
note "aroh-ops-agent: $(systemctl is-active aroh-ops-agent.service)"
say "Bootstrap done"
