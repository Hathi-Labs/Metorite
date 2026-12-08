#!/usr/bin/env bash
# AROH-1 (task 4238): the Cloud SQL test instance `aroh-sql-test`.
#
# It makes the instance, applies the whole migration ladder with the repo's
# own runners, and runs the R8 suites against it from `aroh-dev-1`.
# `docs/gcp_aroh.md` §4b holds the facts. This script holds no secret.
#
# Usage:
#   bash scripts/aroh/sql_test.sh preflight   # can this account do it?
#   bash scripts/aroh/sql_test.sh create      # range, peering, instance, databases, password
#   bash scripts/aroh/sql_test.sh --psc create   # the same through Private Service Connect:
#                                                # subnet, instance, endpoint (no peering)
#   bash scripts/aroh/sql_test.sh probe       # roles, extensions, limits
#   bash scripts/aroh/sql_test.sh ladder      # tenant and console ladders, on each pair
#   bash scripts/aroh/sql_test.sh r8          # the R8 suites, one shard on each pair
#   bash scripts/aroh/sql_test.sh summary     # count the junit of the last r8 run
#   bash scripts/aroh/sql_test.sh status      # state, tier, address, labels
#   bash scripts/aroh/sql_test.sh cost        # the list-price estimate of the tier
#
# The fences of the Aroh epic (task 4236), and the check that holds each one:
#   * Every name starts with `aroh-`, the region is asia-south1, the network
#     is aroh-vpc, and the range is 10.41.0.0/16.            -> guard_config
#   * No public IP: create passes --no-assign-ip, and a run refuses an
#     instance with a PRIMARY (public) address.               -> instance_host
#   * A run reaches only a private address in 10.41.0.0/16, so it can never
#     reach Supabase or Metorite production.                  -> guard_host
#   * The password never goes in argv, a DSN, a log or stdout. It goes to
#     Cloud SQL in a request body file, to Secret Manager on stdin, and to
#     each client through PGPASSFILE.                          -> set_password,
#                                                                 leaked
#   * --psc (AROH-1b, task 4267): the endpoint must target the service
#     attachment of THIS instance, and its address must be in 10.41.0.0/16.
#                                                             -> instance_host
# Fence: tests/unit/test_aroh_sql_test_script.py.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

PROJECT="${AROH_PROJECT:-metorite-513907}"
REGION="${AROH_REGION:-asia-south1}"
ZONE="${AROH_ZONE:-asia-south1-a}"
INSTANCE="${AROH_SQL_INSTANCE:-aroh-sql-test}"
NETWORK="${AROH_VPC:-aroh-vpc}"
RANGE_NAME="${AROH_SQL_RANGE_NAME:-aroh-sql-psa}"
RANGE="${AROH_SQL_RANGE:-10.41.0.0/16}"
TIER="${AROH_SQL_TIER:-db-custom-1-3840}"
DISK_GB="${AROH_SQL_DISK_GB:-10}"
SHARDS="${AROH_SQL_SHARDS:-4}"
# A proof of one slice (task 5228): the R8 files to run, by path, in place of
# the whole list of affected_tests.py --r8. Empty means the whole list.
R8_FILES="${AROH_SQL_R8_FILES:-}"
SECRET="${AROH_SQL_SECRET:-aroh-sql-test-postgres}"
# The Private Service Connect route (--psc, task 4267). It needs no VPC
# peering, so no servicenetworking role. The subnet and the endpoint address
# sit inside the range that docs/gcp_aroh.md §3 keeps for Cloud SQL.
PSC=0
SUBNET="${AROH_SQL_SUBNET:-aroh-sql}"
SUBNET_RANGE="${AROH_SQL_SUBNET_RANGE:-10.41.0.0/24}"
PSC_NAME="${AROH_SQL_PSC_NAME:-aroh-sql-test-psc}"
PSC_ADDR="${AROH_SQL_PSC_ADDRESS:-10.41.0.10}"
LANES="${AROH_SQL_LANES:-$HOME/lanes}"
PGPASS_FILE="${AROH_SQL_PGPASS:-$LANES/aroh-sql-test.pgpass}"
LOCK_FILE="${AROH_SQL_LOCK:-$LANES/aroh-sql-test.lock}"
OUT="${AROH_SQL_OUT:-$LANES/aroh-sql-test}"
SHARD_TIMEOUT="${AROH_SQL_SHARD_TIMEOUT:-5400}"
TENANT_RUNNER="${AROH_SQL_TENANT_RUNNER:-$REPO_ROOT/scripts/apply_migrations.sh}"
CONSOLE_RUNNER="${AROH_SQL_CONSOLE_RUNNER:-$REPO_ROOT/scripts/apply_customer_console_migrations.sh}"
# Fixed on purpose: the token and the password body go to Google only.
SQLADMIN="https://sqladmin.googleapis.com/v1"
CRM="https://cloudresourcemanager.googleapis.com/v1"
ADMIN_USER="postgres"

say() { printf '%s\n' "$*" >&2; }
die() { say "ERROR: $1"; exit "${2:-1}"; }

# ── The fences ──────────────────────────────────────────────────────────────

# Each refusal exits 2, before any call to Google. A wrong value here would
# make a resource outside the Aroh fences, and Google cannot rename one.
guard_config() {
    local n
    [ "$PROJECT" = "metorite-513907" ] \
        || die "the project is '$PROJECT'. The aroh resources live in metorite-513907 only (docs/gcp_aroh.md §2)." 2
    for n in "$INSTANCE" "$RANGE_NAME" "$SECRET" "$SUBNET" "$PSC_NAME"; do
        case "$n" in
            aroh-*) ;;
            *) die "the name '$n' does not start with 'aroh-' (D229)." 2 ;;
        esac
    done
    [ "$REGION" = "asia-south1" ] || die "the region is '$REGION'. Aroh uses asia-south1 only." 2
    case "$ZONE" in asia-south1-*) ;; *) die "the zone '$ZONE' is not in asia-south1." 2 ;; esac
    [ "$NETWORK" = "aroh-vpc" ] || die "the network is '$NETWORK'. Aroh uses aroh-vpc only." 2
    [ "$RANGE" = "10.41.0.0/16" ] \
        || die "the range is '$RANGE'. docs/gcp_aroh.md §3 keeps 10.41.0.0/16 for Cloud SQL." 2
    case "$SHARDS" in [1-8]) ;; *) die "AROH_SQL_SHARDS must be 1 to 8, not '$SHARDS'." 2 ;; esac
    local f
    # No glob: each file is named in full, so the list is exactly what the
    # caller wrote, whatever the current directory holds.
    case "$R8_FILES" in
        *[\*\?\[]*) die "AROH_SQL_R8_FILES holds a glob character. Name each file tests/unit/<name>.py in full." 2 ;;
    esac
    for f in $R8_FILES; do
        [[ "$f" =~ ^tests/unit/[A-Za-z0-9_]+\.py$ ]] \
            || die "AROH_SQL_R8_FILES holds '$f'. Each entry is a file tests/unit/<name>.py." 2
        [ -f "$REPO_ROOT/$f" ] || die "AROH_SQL_R8_FILES names '$f', which does not exist." 2
    done
    # The PSC subnet must sit in 10.41.0.0/16, and the endpoint address in it.
    python3 - "$SUBNET_RANGE" "$PSC_ADDR" <<'PY' || die "the PSC subnet '$SUBNET_RANGE' must be a /24 to /28 in 10.41.0.0/16, and the address '$PSC_ADDR' must be a host in it." 2
import ipaddress, sys
try:
    net = ipaddress.ip_network(sys.argv[1], strict=True)
    addr = ipaddress.ip_address(sys.argv[2])
except ValueError:
    sys.exit(1)
ok = (net.subnet_of(ipaddress.ip_network("10.41.0.0/16")) and 24 <= net.prefixlen <= 28
      and addr in net and addr not in (net.network_address, net.broadcast_address))
sys.exit(0 if ok else 1)
PY
}

# A run reaches only a private address of the Cloud SQL range. A Supabase
# host, a public address or a typo all stop here.
guard_host() {
    local h="$1"
    # [[ =~ ]] tests the WHOLE value. grep tests each line, so a value with a
    # second line would pass it.
    if ! [[ "$h" =~ ^10\.41\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; then
        die "the database host '$h' is not a private address in 10.41.0.0/16. This script reaches aroh-sql-test only." 2
    fi
}

# The password must not be in a file that we print or keep as a log.
# `leaked FILE` empties FILE and returns 0 when FILE holds the password. The
# pattern goes to grep in a 0600 FILE (`-f`), never in argv: other users of
# the box read argv with `ps`. The builtin printf writes it, so no command
# starts with the password in its argv either.
leaked() {
    local file="$1"
    [ -n "$_AROH_PW" ] || return 1
    [ -f "$file" ] || return 1
    if [ ! -s "$TMP/pwpat" ]; then
        ( umask 077; printf '%s\n' "$_AROH_PW" > "$TMP/pwpat" )
    fi
    if grep -qFf "$TMP/pwpat" -- "$file"; then
        : > "$file"
        say "  !! the password reached $file. The script emptied the file."
        return 0
    fi
    return 1
}

# ── Google calls ────────────────────────────────────────────────────────────

gc() { gcloud --project="$PROJECT" --quiet "$@"; }

# A private temporary directory for the token, request bodies and pgpass.
# Made once, before the dispatch at the end, so that a function that runs in
# a command substitution writes into the same directory.
TMP=""
cleanup() { if [ -n "$TMP" ]; then rm -rf "$TMP"; fi; }
trap cleanup EXIT

# The access token goes in a header FILE (`curl -H @file`), never in argv.
auth_header() {
    local tok
    tok="$(gcloud auth print-access-token 2>/dev/null)" || die "gcloud cannot print an access token. Sign gcloud in first."
    ( umask 077; printf 'Authorization: Bearer %s\n' "$tok" > "$TMP/auth" )
    printf '%s' "$TMP/auth"
}

# One permission for each call. One bad name rejects a whole list, and the
# answer then looks like "no access" (docs/gcp_aroh.md §2).
has_permission() {
    local perm="$1" hdr out
    hdr="$(auth_header)"
    out="$(curl -s -X POST -H @"$hdr" -H 'Content-Type: application/json' \
        -d "{\"permissions\":[\"$perm\"]}" \
        "$CRM/projects/$PROJECT:testIamPermissions")" || return 1
    printf '%s' "$out" | grep -q "\"$perm\""
}

cmd_preflight() {
    guard_config
    say "Account: $(gcloud config get-value account 2>/dev/null || echo unknown)"
    if ! gc sql instances list --format='value(name)' >/dev/null 2>&1; then
        die "'gcloud sql instances list' fails for this account. Sign gcloud in with an account that has Cloud SQL rights. Create nothing."
    fi
    # create uses the beta track (sql instances create). Check it before any
    # step makes a resource.
    gcloud beta --help >/dev/null 2>&1 \
        || die "the gcloud beta component is missing. Install it first: gcloud components install beta, or apt install google-cloud-cli."
    local missing=0 p perms
    perms="cloudsql.instances.create cloudsql.instances.update cloudsql.databases.create cloudsql.users.update compute.networks.get"
    if [ "$PSC" = "1" ]; then
        say "Route: Private Service Connect (subnet $SUBNET, endpoint $PSC_NAME at $PSC_ADDR)"
        # Google registers each PSC endpoint in Service Directory (namespace
        # goog-psc-default), so the forwarding rule also needs these two. Live
        # run 2026-11-29 04:30 UTC: they were missing, and step 4 failed after
        # the instance existed.
        perms="$perms compute.subnetworks.create compute.subnetworks.use compute.addresses.create compute.forwardingRules.create compute.forwardingRules.use servicedirectory.namespaces.create servicedirectory.services.create"
    else
        say "Route: private services access (range $RANGE_NAME, VPC peering)"
        perms="$perms compute.globalAddresses.create servicenetworking.services.addPeering"
    fi
    for p in $perms; do
        if has_permission "$p"; then say "  ok       $p"
        else say "  MISSING  $p"; missing=$((missing + 1)); fi
    done
    if has_permission secretmanager.secrets.create; then
        say "  ok       secretmanager.secrets.create (the password goes to Secret Manager)"
    else
        say "  absent   secretmanager.secrets.create (the password goes to $PGPASS_FILE, mode 0600)"
    fi
    [ "$missing" -eq 0 ] || die "$missing permission(s) missing. Ask for them. Create nothing."
    say "preflight passed"
}

# ── The password ────────────────────────────────────────────────────────────

use_secret_manager() {
    gc secrets describe "$SECRET" --format='value(name)' >/dev/null 2>&1
}

# Load the password once into _AROH_PW. Call it in the main shell, never in
# a command substitution, so that the value stays for the next caller.
_AROH_PW=""
_AROH_PW_LOADED=""
load_password() {
    [ -z "$_AROH_PW_LOADED" ] || return 0
    _AROH_PW_LOADED=1
    if use_secret_manager; then
        _AROH_PW="$(gc secrets versions access latest --secret="$SECRET" 2>/dev/null)" || _AROH_PW=""
    fi
    if [ -z "$_AROH_PW" ] && [ -f "$PGPASS_FILE" ]; then
        _AROH_PW="$(cut -d: -f5- < "$PGPASS_FILE" | head -1)"
    fi
}

# Letters and digits only: no ':' or '\', which the pgpass format escapes.
new_password() {
    openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c 32
}

# Set the password of `postgres` through the Admin API, with the body in a
# 0600 file. `gcloud sql users set-password --password=...` puts it in argv,
# and every user of the box can read argv with `ps`.
set_password() {
    local pw="$1" hdr
    ( umask 077; printf '{"name":"%s","password":"%s"}' "$ADMIN_USER" "$pw" > "$TMP/user.json" )
    hdr="$(auth_header)"
    curl -sf -X PUT -H @"$hdr" -H 'Content-Type: application/json' \
        --data @"$TMP/user.json" \
        "$SQLADMIN/projects/$PROJECT/instances/$INSTANCE/users?name=$ADMIN_USER" >/dev/null \
        || die "the Admin API refused the password of $ADMIN_USER."
    rm -f "$TMP/user.json"
}

store_password() {
    local pw="$1" host="$2"
    # testIamPermissions can say yes while the Secret Manager API is off. So a
    # failed store falls back to the 0600 file.
    if has_permission secretmanager.secrets.create \
        && { use_secret_manager || gc secrets create "$SECRET" --replication-policy=user-managed \
                --locations="$REGION" --labels=app=aroh,env=test >/dev/null; } \
        && printf '%s' "$pw" | gc secrets versions add "$SECRET" --data-file=- >/dev/null; then
        say "  password: Secret Manager '$SECRET'"
    else
        mkdir -p "$(dirname "$PGPASS_FILE")"
        ( umask 077; printf '%s:5432:*:%s:%s\n' "$host" "$ADMIN_USER" "$pw" > "$PGPASS_FILE" )
        chmod 600 "$PGPASS_FILE"
        say "  password: $PGPASS_FILE (mode 0600). Secret Manager is not open to this account."
    fi
    _AROH_PW="$pw"
}

# A pgpass file for one run, in the private temporary directory.
run_pgpass() {
    local host="$1"
    load_password
    [ -n "$_AROH_PW" ] || die "no password found in Secret Manager '$SECRET' or in $PGPASS_FILE. Run 'create' first."
    ( umask 077; printf '%s:5432:*:%s:%s\n' "$host" "$ADMIN_USER" "$_AROH_PW" > "$TMP/pgpass" )
}

# ── The instance ────────────────────────────────────────────────────────────

# The private address. It refuses an instance that has a public one.
instance_host() {
    local json found host
    json="$(gc sql instances describe "$INSTANCE" --format=json 2>/dev/null)" \
        || die "the instance '$INSTANCE' does not exist, or this account cannot read it."
    # One of: PUBLIC, "PRIVATE <ip>", "PSC <service attachment>", or NONE.
    found="$(printf '%s' "$json" | python3 -c '
import json, sys
d = json.load(sys.stdin)
ips = d.get("ipAddresses") or []
ipc = (d.get("settings") or {}).get("ipConfiguration") or {}
if ipc.get("ipv4Enabled") or any(i.get("type") == "PRIMARY" for i in ips):
    print("PUBLIC")
elif any(i.get("type") == "PRIVATE" for i in ips):
    print("PRIVATE", next(i["ipAddress"] for i in ips if i.get("type") == "PRIVATE"))
elif (ipc.get("pscConfig") or {}).get("pscEnabled") and d.get("pscServiceAttachmentLink"):
    print("PSC", d["pscServiceAttachmentLink"])
else:
    print("NONE")
')"
    case "$found" in
        PUBLIC) die "the instance '$INSTANCE' has a public IP. Aroh allows no public IP on Cloud SQL. Remove it first." 2 ;;
        "PRIVATE "*) host="${found#PRIVATE }" ;;
        # `|| exit`: this function runs in a command substitution, where bash
        # does not apply set -e. Without it, a refusal of psc_host would go on
        # to guard_host with an empty host and the wrong message.
        "PSC "*) host="$(psc_host "${found#PSC }")" || exit $? ;;
        *) die "the instance '$INSTANCE' has no private IP and no PSC endpoint yet." ;;
    esac
    guard_host "$host"
    printf '%s' "$host"
}

# The address of the PSC endpoint, and only when the endpoint targets the
# service attachment of THIS instance. Another rule of the same name that
# points elsewhere would send the password to another server.
psc_host() {
    local attach="$1" have ip target
    have="$(gc compute forwarding-rules describe "$PSC_NAME" --region="$REGION" \
        --format='value(IPAddress,target)' 2>/dev/null)" \
        || die "the instance '$INSTANCE' has PSC on, but the endpoint '$PSC_NAME' does not exist. Run: bash scripts/aroh/sql_test.sh --psc create"
    ip="$(printf '%s' "$have" | awk '{print $1}')"
    target="$(printf '%s' "$have" | awk '{print $2}')"
    # Compare from "projects/" on: describe gives a full URL for the target,
    # and the instance gives a relative link for the attachment.
    [ -n "$attach" ] && [ "projects/${target#*projects/}" = "projects/${attach#*projects/}" ] \
        || die "the endpoint '$PSC_NAME' targets '$target', not the attachment of '$INSTANCE' ('$attach'). Stop and check it." 2
    printf '%s' "$ip"
}

# The database pairs: the main pair, then one pair for each R8 shard.
tenant_dbs() { printf 'acb_tenant\n'; for i in $(seq 1 "$SHARDS"); do printf 'acb_tenant_s%s\n' "$i"; done; }
console_dbs() { printf 'cc_platform\n'; for i in $(seq 1 "$SHARDS"); do printf 'cc_platform_s%s\n' "$i"; done; }

# The private services access route: a global range, the VPC peering, and an
# instance with a private IP from that range.
create_psa() {
    say "1. The private services range $RANGE_NAME ($RANGE)"
    local have
    if have="$(gc compute addresses describe "$RANGE_NAME" --global \
            --format='value(address,prefixLength,network.basename())' 2>/dev/null)"; then
        # An old range of the same name with another CIDR or network is not ours.
        [ "$(printf '%s' "$have" | tr -s '[:space:]' ' ' | sed 's/ $//')" = "${RANGE%/*} ${RANGE#*/} $NETWORK" ] \
            || die "the range $RANGE_NAME exists as '$have', not '$RANGE' on $NETWORK. Stop and check it."
        say "   exists"
    else
        gc compute addresses create "$RANGE_NAME" --global --purpose=VPC_PEERING \
            --addresses="${RANGE%/*}" --prefix-length="${RANGE#*/}" \
            --network="$NETWORK" --description="Cloud SQL private IP for aroh (task 4238)"
        gc compute addresses update "$RANGE_NAME" --global --update-labels=app=aroh,env=test \
            || say "   !! the range has no app=aroh label. Add it by hand: gcloud compute addresses update $RANGE_NAME --global --update-labels=app=aroh,env=test"
    fi

    say "2. The peering of servicenetworking to $NETWORK"
    if gc services vpc-peerings list --network="$NETWORK" --format='value(reservedPeeringRanges)' 2>/dev/null \
            | grep -qw "$RANGE_NAME"; then
        say "   exists"
    elif ! gc services vpc-peerings connect --service=servicenetworking.googleapis.com \
            --ranges="$RANGE_NAME" --network="$NETWORK"; then
        die "the peering failed. It needs servicenetworking.services.addPeering and the API servicenetworking.googleapis.com. Stop here and ask for that role (task 4238 step 1)."
    fi

    say "3. The instance $INSTANCE ($TIER, zonal, private IP only)"
    if gc sql instances describe "$INSTANCE" --format='value(name)' >/dev/null 2>&1; then
        say "   exists"
    else
        # --no-assign-ip: no public IP (the Aroh fence). --edition=enterprise:
        # PG16 defaults to Enterprise Plus, which has no custom tier.
        # The BETA track: in SDK 594 the GA command has no --labels and no
        # --allocated-ip-range-name, and it refuses both.
        # --zone and no --region: gcloud takes at most one of the two, and it
        # refuses both with "At most one of --region | --gce-zone". The zone
        # sets the region (asia-south1-a is in asia-south1, guard_config).
        gc beta sql instances create "$INSTANCE" \
            --database-version=POSTGRES_16 --edition=enterprise --tier="$TIER" \
            --zone="$ZONE" --availability-type=zonal \
            --storage-type=SSD --storage-size="${DISK_GB}GB" --storage-auto-increase \
            --network="projects/$PROJECT/global/networks/$NETWORK" --no-assign-ip \
            --allocated-ip-range-name="$RANGE_NAME" \
            --ssl-mode=ENCRYPTED_ONLY --deletion-protection \
            --backup-start-time=20:00 --labels=app=aroh,env=test
    fi
}

# The Private Service Connect route (task 4267): a subnet, an instance with
# PSC on and no IP of its own, and an endpoint in the subnet that targets the
# service attachment of the instance. No VPC peering, so no servicenetworking role.
create_psc() {
    local have attach
    say "1. The subnet $SUBNET ($SUBNET_RANGE) in $NETWORK"
    if have="$(gc compute networks subnets describe "$SUBNET" --region="$REGION" \
            --format='value(ipCidrRange,network.basename())' 2>/dev/null)"; then
        [ "$(printf '%s' "$have" | tr -s '[:space:]' ' ' | sed 's/ $//')" = "$SUBNET_RANGE $NETWORK" ] \
            || die "the subnet $SUBNET exists as '$have', not '$SUBNET_RANGE' on $NETWORK. Stop and check it."
        say "   exists"
    else
        # A subnet takes no labels. Its name carries aroh- (D229).
        gc compute networks subnets create "$SUBNET" --network="$NETWORK" --region="$REGION" \
            --range="$SUBNET_RANGE"
    fi

    say "2. The instance $INSTANCE ($TIER, zonal, PSC only, no IP of its own)"
    if gc sql instances describe "$INSTANCE" --format='value(name)' >/dev/null 2>&1; then
        say "   exists"
    else
        # --no-assign-ip and no --network: the instance gets no public IP and
        # no peered IP. It is reached only through the endpoint of step 4.
        gc beta sql instances create "$INSTANCE" \
            --database-version=POSTGRES_16 --edition=enterprise --tier="$TIER" \
            --zone="$ZONE" --availability-type=zonal \
            --storage-type=SSD --storage-size="${DISK_GB}GB" --storage-auto-increase \
            --enable-private-service-connect --allowed-psc-projects="$PROJECT" --no-assign-ip \
            --ssl-mode=ENCRYPTED_ONLY --deletion-protection \
            --backup-start-time=20:00 --labels=app=aroh,env=test
    fi
    attach="$(gc sql instances describe "$INSTANCE" --format='value(pscServiceAttachmentLink)' 2>/dev/null)"
    [ -n "$attach" ] || die "the instance '$INSTANCE' has no PSC service attachment. Is PSC on?"

    say "3. The endpoint address $PSC_NAME ($PSC_ADDR) in $SUBNET"
    if have="$(gc compute addresses describe "$PSC_NAME" --region="$REGION" \
            --format='value(address,subnetwork.basename())' 2>/dev/null)"; then
        [ "$(printf '%s' "$have" | tr -s '[:space:]' ' ' | sed 's/ $//')" = "$PSC_ADDR $SUBNET" ] \
            || die "the address $PSC_NAME exists as '$have', not '$PSC_ADDR' in $SUBNET. Stop and check it."
        say "   exists"
    else
        gc compute addresses create "$PSC_NAME" --region="$REGION" --subnet="$SUBNET" \
            --addresses="$PSC_ADDR" --description="PSC endpoint of $INSTANCE (task 4267)"
        gc compute addresses update "$PSC_NAME" --region="$REGION" --update-labels=app=aroh,env=test \
            || say "   !! the address has no app=aroh label. Add it by hand."
    fi

    say "4. The endpoint (forwarding rule) $PSC_NAME to the service attachment"
    if gc compute forwarding-rules describe "$PSC_NAME" --region="$REGION" --format='value(name)' >/dev/null 2>&1; then
        say "   exists"
    else
        gc compute forwarding-rules create "$PSC_NAME" --region="$REGION" --network="$NETWORK" \
            --address="$PSC_NAME" --target-service-attachment="$attach" \
            --description="PSC endpoint of $INSTANCE (task 4267)"
        gc compute forwarding-rules update "$PSC_NAME" --region="$REGION" --update-labels=app=aroh,env=test \
            || say "   !! the endpoint has no app=aroh label. Add it by hand."
    fi
}

cmd_create() {
    guard_config
    cmd_preflight

    if [ "$PSC" = "1" ]; then create_psc; else create_psa; fi
    local host
    host="$(instance_host)"
    say "   the address to connect to: $host"

    say "Then: the password of $ADMIN_USER"
    load_password
    if [ -n "$_AROH_PW" ]; then
        # Set it again: the PUT is safe to repeat, and a set that failed after
        # the store would otherwise leave the store and the instance apart.
        set_password "$_AROH_PW"
        say "   kept (it exists), and set on the instance again"
    else
        local pw
        pw="$(new_password)"
        # Store first, then set. A store that fails then leaves the instance
        # password as it was, and never leaves a password that no store holds.
        store_password "$pw" "$host"
        set_password "$pw"
    fi

    say "Then: the databases"
    local db
    for db in $(tenant_dbs) $(console_dbs); do
        if gc sql databases describe "$db" --instance="$INSTANCE" --format='value(name)' >/dev/null 2>&1; then
            say "   $db exists"
        else
            gc sql databases create "$db" --instance="$INSTANCE" >/dev/null
            say "   $db created"
        fi
    done
    say "created. Next: bash scripts/aroh/sql_test.sh probe"
}

# The libpq environment of a run. No DSN carries the password.
pg_env() {
    local host="$1"
    run_pgpass "$host"
    export PGHOST="$host" PGPORT=5432 PGUSER="$ADMIN_USER" PGSSLMODE=require
    export PGPASSFILE="$TMP/pgpass"
}

cmd_probe() {
    guard_config
    local host
    host="$(instance_host)"
    pg_env "$host"
    psql -d acb_tenant -v ON_ERROR_STOP=1 -X -q <<'SQL'
\echo '== server'
SELECT version();
SHOW max_connections;
\echo '== the admin role (CI runs as a superuser, Cloud SQL gives none)'
SELECT rolname, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication
  FROM pg_roles WHERE rolname = current_user;
SELECT string_agg(b.rolname, ', ') AS member_of
  FROM pg_auth_members m JOIN pg_roles b ON b.oid = m.roleid
 WHERE m.member = (SELECT oid FROM pg_roles WHERE rolname = current_user);
\echo '== the extensions of the ladder'
SELECT name, default_version, installed_version FROM pg_available_extensions
 WHERE name IN ('vector', 'uuid-ossp', 'pgcrypto', 'pg_trgm', 'citext', 'age')
 ORDER BY name;
\echo '== the Supabase and app roles that the migrations name'
SELECT r AS role, EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) AS present
  FROM unnest(ARRAY['anon', 'authenticated', 'service_role', 'acb_app']) AS r;
SQL
    say "== SET LOCAL session_replication_role (14 R8 files use it)"
    if psql -d acb_tenant -X -q -c 'BEGIN; SET LOCAL session_replication_role = replica; ROLLBACK;' >/dev/null 2>"$TMP/srr.err"; then
        say "   allowed"
    else
        say "   refused: $(head -1 "$TMP/srr.err")"
    fi
}

# ── The ladders ─────────────────────────────────────────────────────────────

# The tenant ladder on one database, by the same three steps as dev_db.sh:
# the extensions, 01_schema.sql on an empty database, then the runner. The
# runner goes a second time and must apply nothing (idempotency).
tenant_ladder() {
    local db="$1" log="$2" tables note
    psql -d "$db" -X -q -v ON_ERROR_STOP=1 \
        -c 'CREATE EXTENSION IF NOT EXISTS "uuid-ossp"; CREATE EXTENSION IF NOT EXISTS pgcrypto;' \
        >>"$log" 2>&1 || { say "  FAILED the extensions on $db"; return 1; }
    tables="$(psql -d "$db" -X -tAc \
        "SELECT count(*) FROM information_schema.tables WHERE table_schema='public'" 2>>"$log" | tr -d '[:space:]')"
    if [ "${tables:-0}" = "0" ]; then
        psql -d "$db" -X -q -v ON_ERROR_STOP=1 -f "$REPO_ROOT/infra/postgres/01_schema.sql" >>"$log" 2>&1 \
            || { say "  FAILED 01_schema.sql on $db"; return 1; }
    fi
    local pass
    for pass in 1 2; do
        APP_DIR="$REPO_ROOT" PG_MODE=local PG_USER="$ADMIN_USER" PG_DB="$db" \
            SKIP_PRE_MIGRATION_BACKUP=1 bash "$TENANT_RUNNER" >>"$log" 2>&1 \
            || { say "  FAILED the tenant runner on $db (pass $pass)"; return 1; }
        note="$(grep -oE '\([0-9]+ applied, [0-9]+ already recorded\)' "$log" | tail -1)"
        say "  $db pass $pass: ${note:-no count line}"
    done
    case "$note" in
        "(0 applied,"*) ;;
        *) say "  FAILED $db: the second pass applied files, so the ladder is not idempotent here"; return 1 ;;
    esac
}

console_ladder() {
    local db="$1" log="$2" host="$3"
    CUSTOMER_CONSOLE_DATABASE_URL="postgresql://$ADMIN_USER@$host:5432/$db" \
        bash "$CONSOLE_RUNNER" >>"$log" 2>&1 \
        || { say "  FAILED the console ladder on $db"; return 1; }
    say "  $db: $(grep -oE 'ladder applied \([0-9]+ files\)' "$log" | tail -1)"
}

cmd_ladder() {
    guard_config
    local host rc=0 db log
    host="$(instance_host)"
    pg_env "$host"
    mkdir -p "$OUT/ladder"
    say "Tenant ladder ($(ls "$REPO_ROOT"/infra/postgres/[0-9]*_*.sql | wc -l | tr -d ' ') files):"
    local leak=0 ok
    # The leak check comes BEFORE the tail of a failed log, so a log that
    # holds the password is emptied before any line of it is printed.
    for db in $(tenant_dbs); do
        log="$OUT/ladder/$db.log"; : > "$log"
        ok=1; tenant_ladder "$db" "$log" || { ok=0; rc=1; }
        if leaked "$log"; then leak=1; rc=1
        elif [ "$ok" -eq 0 ]; then tail -20 "$log" >&2; fi
    done
    say "Console ladder:"
    for db in $(console_dbs); do
        log="$OUT/ladder/$db.log"; : > "$log"
        ok=1; console_ladder "$db" "$log" "$host" || { ok=0; rc=1; }
        if leaked "$log"; then leak=1; rc=1
        elif [ "$ok" -eq 0 ]; then tail -20 "$log" >&2; fi
    done
    [ "$leak" -eq 0 ] || die "the password reached a ladder log. Find the leak before the next run."
    if [ "$rc" -eq 0 ]; then say "both ladders applied on every pair"
    else say "a ladder failed. The logs are in $OUT/ladder/"; fi
    return "$rc"
}

# ── The R8 suites ───────────────────────────────────────────────────────────

# The vCPU count of a tier: N for db-custom-N-M, 0 for a shared-core tier,
# and empty for any other name. The R8 shards get it as R8_DB_VCPU, and
# tests/conftest.py skips the r8_scale cases under 2 vCPU (task 5372).
tier_vcpu() {
    case "$1" in
        db-custom-*-*) local rest="${1#db-custom-}"; printf '%s' "${rest%%-*}" ;;
        db-f1-micro|db-g1-small) printf '0' ;;
        *) printf '' ;;
    esac
}

cmd_r8() {
    guard_config
    mkdir -p "$(dirname "$LOCK_FILE")"
    exec 8>>"$LOCK_FILE"
    flock -n 8 || die "another run holds $LOCK_FILE. One run at a time uses aroh-sql-test." 75
    local host
    host="$(instance_host)"
    pg_env "$host"
    mkdir -p "$OUT/r8"
    rm -f "$OUT"/r8/*.xml "$OUT"/r8/*.log
    local count
    if [ -n "$R8_FILES" ]; then
        # A proof of named files. The gate of the full list does not apply.
        printf '%s\n' $R8_FILES > "$OUT/r8/files.txt"
        count="$(wc -l < "$OUT/r8/files.txt" | tr -d ' ')"
    else
        ( cd "$REPO_ROOT" && python3 scripts/affected_tests.py --r8 ) > "$OUT/r8/files.txt"
        count="$(wc -l < "$OUT/r8/files.txt" | tr -d ' ')"
        [ "$count" -ge 100 ] || die "affected_tests.py --r8 found $count files. The gate expects over 400."
    fi
    say "R8 files: $count, in $SHARDS shards"

    local pids=() i
    # SIGINT or SIGTERM stops the shards that THIS run started, by PID.
    trap 'say "stopping the shards"; kill -TERM "${pids[@]}" 2>/dev/null; exit 130' INT TERM
    for i in $(seq 1 "$SHARDS"); do
        (
            cd "$REPO_ROOT"
            export TENANT_LADDER_DATABASE_URL="postgresql+psycopg://$ADMIN_USER@$host:5432/acb_tenant_s$i"
            export CUSTOMER_CONSOLE_DATABASE_URL="postgresql+psycopg://$ADMIN_USER@$host:5432/cc_platform_s$i"
            # No DATABASE_URL, as in CI (pr-check.yml and deploy.yml say why,
            # and tests/conftest.py). _tenant_ladder.tenant_engine_scope sets
            # it for each test from the tenant DSN. asyncpg reads PGSSLMODE
            # and PGPASSFILE, so TLS and the password reach it too.
            unset DATABASE_URL
            # The tier of the instance. tests/conftest.py skips the r8_scale
            # cases (scale and timing) when it has under 2 vCPU (task 5372).
            # CI sets neither, so CI runs every case in full.
            export R8_DB_TIER="$TIER" R8_DB_VCPU="$(tier_vcpu "$TIER")"
            # shellcheck disable=SC2046
            # exec: the shard PID IS timeout, and timeout passes a TERM on to
            # pytest. So the trap below stops a shard by its own PID.
            exec timeout "$SHARD_TIMEOUT" uv run python -m pytest $(cat "$OUT/r8/files.txt") \
                -q -rs --reruns 1 -p no:cacheprovider \
                --splits "$SHARDS" --group "$i" --splitting-algorithm duration_based_chunks \
                -o junit_family=xunit1 --junitxml="$OUT/r8/shard-$i.xml"
        ) > "$OUT/r8/shard-$i.log" 2>&1 &
        pids+=("$!")
        say "  shard $i: pid $! (log $OUT/r8/shard-$i.log)"
    done
    # Wait for EVERY shard first, then check every file. A stop at the first
    # leak would leave the other shards running and their files unchecked.
    for i in "${!pids[@]}"; do
        wait "${pids[$i]}" || say "  shard $((i + 1)) ended with a failure"
    done
    local leak=0 f
    for f in "$OUT"/r8/shard-*.log "$OUT"/r8/shard-*.xml; do
        if leaked "$f"; then leak=1; fi
    done
    [ "$leak" -eq 0 ] || die "the password reached an R8 log or junit file. Find the leak before the next run."
    cmd_summary
}

# Count the junit files. A skip count near the total means the run did not
# reach the database, and that is a failure, not a pass (843 once read green).
cmd_summary() {
    python3 - "$OUT/r8" <<'PY'
import collections, glob, os, re, sys
import xml.etree.ElementTree as ET

out = sys.argv[1]
files = sorted(glob.glob(os.path.join(out, "shard-*.xml")))
if not files:
    sys.exit(f"no junit file in {out}. Run 'r8' first.")

CAUSES = (
    ("superuser or REPLICATION (session_replication_role)", r"session_replication_role"),
    ("superuser needed", r"must be superuser|superuser"),
    ("BYPASSRLS missing", r"bypassrls|row-level security|row level security"),
    ("permission denied", r"permission denied|insufficient privilege|42501"),
    ("extension", r"extension .* (is not|not available)|could not open extension"),
    ("connections", r"too many clients|remaining connection slots|53300"),
    ("timeout", r"timeout|timed out|canceling statement"),
)
counts = collections.Counter()
failing = collections.defaultdict(list)
causes = collections.Counter()
skips = collections.Counter()
# A skip by the tier rule of tests/conftest.py (task 5372). It is counted
# apart, and it does not count toward "the run did not reach the database".
SCALE = "r8_scale:"
for path in files:
    for case in ET.parse(path).getroot().iter("testcase"):
        counts["total"] += 1
        bad = case.find("failure")
        if bad is None:
            bad = case.find("error")
        if bad is not None:
            counts["failed" if bad.tag == "failure" else "error"] += 1
            # The message first. The traceback holds the test SOURCE too (for
            # example "NOSUPERUSER" in a fixture), so read only its "E " lines.
            msg = bad.get("message") or ""
            err = "\n".join(l for l in (bad.text or "").splitlines() if l.startswith("E "))
            cause = next((name for t in (msg, err) for name, rx in CAUSES
                          if re.search(rx, t, re.I)), "other")
            causes[cause] += 1
            name = case.get("file") or case.get("classname") or "?"
            failing[name].append((case.get("name"), cause))
        elif case.find("skipped") is not None:
            counts["skipped"] += 1
            reason = case.find("skipped").get("message") or "?"
            if SCALE in reason:
                counts["scale"] += 1
            else:
                skips[reason[:120]] += 1
        else:
            counts["passed"] += 1

t = counts["total"]
print(f"total {t}: passed {counts['passed']}, failed {counts['failed']}, "
      f"error {counts['error']}, skipped {counts['skipped']}")
for cause, n in causes.most_common():
    print(f"  cause {cause}: {n}")
if counts["scale"]:
    print(f"  skip {counts['scale']}: r8_scale cases, by the tier rule (task 5372)")
for reason, n in skips.most_common(5):
    print(f"  skip {n}: {reason}")
with open(os.path.join(out, "failing.txt"), "w", encoding="utf-8") as fh:
    for name in sorted(failing):
        for test, cause in failing[name]:
            fh.write(f"{name}::{test}\t{cause}\n")
print(f"failing tests: {os.path.join(out, 'failing.txt')} ({len(failing)} files)")
# Every file here is an R8 file, so a skip is rare when the run reaches the
# database. Half the run skipped means a database of the pair was not reached.
ran = t - counts["scale"]
if t and ran == 0:
    sys.exit("every case skipped by the tier rule (r8_scale), so nothing ran. This is not a pass.")
if t == 0 or counts["skipped"] - counts["scale"] >= 0.5 * ran:
    sys.exit("the skips are half the run or more, so it did not reach the database. This is not a pass.")
sys.exit(1 if counts["failed"] or counts["error"] else 0)
PY
}

cmd_status() {
    guard_config
    gc sql instances describe "$INSTANCE" \
        --format='yaml(state,databaseVersion,settings.tier,settings.edition,settings.availabilityType,settings.ipConfiguration.ipv4Enabled,settings.ipConfiguration.pscConfig,pscServiceAttachmentLink,ipAddresses,settings.userLabels)'
    gc compute forwarding-rules describe "$PSC_NAME" --region="$REGION" \
        --format='yaml(name,IPAddress,target,labels)' 2>/dev/null || say "(no PSC endpoint $PSC_NAME)"
}

# The list price, read from cloud.google.com/sql/pricing for asia-south1 on
# 2026-11-28 is an ESTIMATE. Read the real figure in the billing report.
cmd_cost() {
    local vcpu mem
    case "$TIER" in
        db-custom-*-*) vcpu="$(printf '%s' "$TIER" | cut -d- -f3)"; mem="$(printf '%s' "$TIER" | cut -d- -f4)" ;;
        *) die "no estimate for the tier '$TIER'." ;;
    esac
    python3 - "$vcpu" "$mem" "$DISK_GB" <<'PY'
import sys
vcpu, mem_mb, disk = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
# Enterprise edition, asia-south1, list price per hour (estimate).
VCPU_H, GB_H, SSD_GB_MONTH = 0.0496, 0.0084, 0.204
hour = vcpu * VCPU_H + (mem_mb / 1024) * GB_H
day = hour * 24 + disk * SSD_GB_MONTH / 30
print(f"estimate: USD {hour:.3f} an hour for {vcpu} vCPU and {mem_mb / 1024:.2f} GB, "
      f"USD {day:.2f} a day with {disk} GB SSD, USD {day * 30:.0f} a month")
PY
}

# --psc counts in any place: `--psc create` and `create --psc` are the same.
# A flag that only counted first would build the peering route silently.
_args=()
for _a in "$@"; do
    if [ "$_a" = "--psc" ]; then PSC=1; else _args+=("$_a"); fi
done
set -- "${_args[@]+"${_args[@]}"}"

TMP="$(mktemp -d)"
chmod 700 "$TMP"

case "${1:-}" in
    preflight) cmd_preflight ;;
    create) cmd_create ;;
    probe) cmd_probe ;;
    ladder) cmd_ladder ;;
    r8) cmd_r8 ;;
    summary) cmd_summary ;;
    status) cmd_status ;;
    cost) cmd_cost ;;
    guard) guard_config; say "the configuration passes the Aroh fences" ;;
    *) say "usage: $0 [--psc] preflight|create|probe|ladder|r8|summary|status|cost|guard"; exit 2 ;;
esac
