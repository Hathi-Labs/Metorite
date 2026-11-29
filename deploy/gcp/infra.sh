#!/usr/bin/env bash
# ════════════════════════════════════════════════════════════════════════════
# The Google Cloud resources of the Aroh test stack (AROH-2, task 4239).
#
# Run it on the operator's machine (aroh-dev-1 or a laptop), as a person who
# has signed gcloud in. It never runs on the VM.
#
#   bash deploy/gcp/infra.sh plan          print each gcloud command, run none
#   bash deploy/gcp/infra.sh check         test that gcloud can act here
#   bash deploy/gcp/infra.sh apply         make the subnet, the rules and the service account
#   bash deploy/gcp/infra.sh apply --with-iap-ssh   also open TCP 22 from IAP
#   bash deploy/gcp/infra.sh secrets       make each missing secret (no value printed)
#   bash deploy/gcp/infra.sh dbuser        make the Cloud SQL user acb with its secret password
#   bash deploy/gcp/infra.sh vm            make the VM. It deploys at its first boot
#   bash deploy/gcp/infra.sh redeploy REF  point the VM at REF, then reset it
#   bash deploy/gcp/infra.sh status        read the VM, the rules and the secrets
#
# What it makes, each with the name aroh-* and the label app=aroh:
#   1. the subnet aroh-test, 10.40.48.0/20, in aroh-vpc (docs/gcp_aroh.md §3),
#   2. the firewall rule for TCP 80 and 443 to the tag aroh-app,
#   3. the service account sa-aroh-app-test, with NO role,
#   4. the VM aroh-app-test, with the startup script deploy/gcp/startup.sh,
#   5. (dbuser) the Cloud SQL user acb on aroh-sql-test, and nothing more there.
#
# What it NEVER does:
#   - give a role to anybody. The admin gives the roles (README.md §3).
#   - make a key file. The organization blocks them, and the VM needs none.
#   - change the Cloud SQL instance. AROH-1 (task 4238) owns aroh-sql-test.
#     dbuser makes or updates one user, acb, and touches nothing else there.
#   - touch DNS, Hostinger, Supabase or Metorite production.
#   - print a secret value.
#
# Fence: tests/unit/test_gcp_deploy.py.
# ════════════════════════════════════════════════════════════════════════════
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/gcp/gcp.conf
. "$here/gcp.conf"

say()  { printf '\n==> %s\n' "$*"; }
note() { printf '    %s\n' "$*"; }
fail() { printf '\n!! %s\n' "$*" >&2; exit 1; }

cmd="${1:-plan}"
shift || true
with_iap_ssh=0
for a in "$@"; do
  case "$a" in
    --with-iap-ssh) with_iap_ssh=1 ;;
  esac
done

P=(--project="$AROH_PROJECT")
SA_EMAIL="$AROH_VM_SA_NAME@$AROH_PROJECT.iam.gserviceaccount.com"

# ── The fences of the epic, checked on the settings before any call ─────────
for n in "$AROH_SUBNET" "$AROH_VM" "$AROH_VM_SA_NAME" "$AROH_FW_WEB" "$AROH_FW_IAP_SSH" \
         "$AROH_SQL_INSTANCE" "$AROH_SQL_PSC_ENDPOINT" "$AROH_NETWORK" "$AROH_SECRET_PREFIX" \
         "$AROH_FW_DENY_INTERNAL"; do
  case "$n" in
    aroh-*|sa-aroh-*) ;;
    *) fail "the name '$n' does not start with aroh-. Every resource takes the name aroh (D229)." ;;
  esac
done
case ",$AROH_LABELS," in *,app=aroh,*) ;; *) fail "AROH_LABELS must hold app=aroh" ;; esac
[ "$AROH_REGION" = "asia-south1" ] || fail "the region must be asia-south1"
case "$AROH_ZONE" in asia-south1-*) ;; *) fail "the zone must be in asia-south1" ;; esac

# run CMD...: print it in plan mode, run it in apply mode.
mode=plan
run() {
  if [ "$mode" = plan ]; then
    printf '    $'; printf ' %q' "$@"; printf '\n'
  else
    "$@"
  fi
}
exists() { "$@" >/dev/null 2>&1; }

# ── check: can this gcloud identity act in the project? ─────────────────────
# The epic's test (task 4236): sa-aroh-dev has no roles, so this read fails
# until a person signs gcloud in. A failed check stops apply and secrets.
check() {
  local who
  who="$(gcloud config get-value account 2>/dev/null || true)"
  note "gcloud account: ${who:-none}"
  if ! timeout 60 gcloud sql instances list "${P[@]}" --format='value(name)' >/dev/null 2>&1; then
    fail "gcloud cannot read Cloud SQL in $AROH_PROJECT as '${who:-none}'.
   Sign gcloud in as a person (gcloud auth login), then run this again.
   Do not give a role to a service account, and do not make a key file."
  fi
  note "gcloud can read the project. OK."
}

# The private address of aroh-sql-test, or nothing when AROH-1 has not made it.
# Private services access gives the instance a PRIVATE ipAddress. Private
# Service Connect (AROH-1b) gives it none: the address is the endpoint
# $AROH_SQL_PSC_ENDPOINT, and only when that endpoint targets the service
# attachment of THIS instance.
sql_private_ip() {
  local ip att target status net
  ip="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
    --format='value(ipAddresses.filter(type=PRIVATE).ipAddress.list())' 2>/dev/null \
    | tr ';,' '\n' | head -1 || true)"
  if [ -z "$ip" ]; then
    att="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
      --format='value(pscServiceAttachmentLink)' 2>/dev/null || true)"
    read -r ip target status net < <(gcloud compute forwarding-rules describe "$AROH_SQL_PSC_ENDPOINT" "${P[@]}" \
      --region="$AROH_REGION" --format='value(IPAddress,target,pscConnectionStatus,network.basename())' 2>/dev/null || true)
    # Compare from "projects/" on: one link may carry the API prefix. The
    # endpoint must be ACCEPTED, and in aroh-vpc.
    if [ -z "$att" ] || [ -z "$target" ] || [ "${target#*projects/}" != "${att#*projects/}" ] \
       || [ "$status" != ACCEPTED ] || [ "$net" != "$AROH_NETWORK" ]; then ip=""; fi
  fi
  case "$ip" in 10.41.*) printf '%s' "$ip" ;; *) ;; esac
}
sql_has_public_ip() {
  gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" \
    --format='value(settings.ipConfiguration.ipv4Enabled)' 2>/dev/null || true
}

# ── apply / plan ────────────────────────────────────────────────────────────
# Two parts, because the VM reads its secrets at its first boot. So the
# secrets and the admin's roles come between them (README.md §3).
infra() {
  say "1. The subnet $AROH_SUBNET ($AROH_SUBNET_RANGE) in $AROH_NETWORK"
  if [ "$mode" = apply ] && exists gcloud compute networks subnets describe "$AROH_SUBNET" --region="$AROH_REGION" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute networks subnets create "$AROH_SUBNET" "${P[@]}" \
      --network="$AROH_NETWORK" --region="$AROH_REGION" --range="$AROH_SUBNET_RANGE" \
      --enable-private-ip-google-access
  fi

  say "2. The firewall rule $AROH_FW_WEB: TCP 80 and 443 to the tag $AROH_TAG"
  if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_WEB" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute firewall-rules create "$AROH_FW_WEB" "${P[@]}" \
      --network="$AROH_NETWORK" --direction=INGRESS --action=ALLOW \
      --rules=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 --target-tags="$AROH_TAG" \
      --description="Aroh test stack: Caddy on 80 and 443 only (AROH-2, task 4239)"
  fi
  say "2a. The firewall rule $AROH_FW_DENY_INTERNAL: the other aroh ranges may not reach the tag $AROH_TAG"
  if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_DENY_INTERNAL" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud compute firewall-rules create "$AROH_FW_DENY_INTERNAL" "${P[@]}" \
      --network="$AROH_NETWORK" --direction=INGRESS --action=DENY --priority=900 \
      --rules=all --source-ranges="$AROH_INTERNAL_DENY_RANGES" --target-tags="$AROH_TAG" \
      --description="Aroh test stack: no other aroh subnet reaches the test box, the sandbox above all (AROH-2, task 4239)"
  fi
  if [ "$with_iap_ssh" = 1 ]; then
    say "2b. The firewall rule $AROH_FW_IAP_SSH: TCP 22 from IAP only"
    if [ "$mode" = apply ] && exists gcloud compute firewall-rules describe "$AROH_FW_IAP_SSH" "${P[@]}"; then
      note "exists, kept"
    else
      run gcloud compute firewall-rules create "$AROH_FW_IAP_SSH" "${P[@]}" \
        --network="$AROH_NETWORK" --direction=INGRESS --action=ALLOW \
        --rules=tcp:22 --source-ranges="$AROH_IAP_RANGE" --target-tags="$AROH_TAG" \
        --description="Aroh test stack: SSH through Google IAP only (AROH-2, task 4239)"
    fi
  fi

  say "3. The service account $SA_EMAIL (no role)"
  if [ "$mode" = apply ] && exists gcloud iam service-accounts describe "$SA_EMAIL" "${P[@]}"; then
    note "exists, kept"
  else
    run gcloud iam service-accounts create "$AROH_VM_SA_NAME" "${P[@]}" \
      --display-name="aroh-app-test VM (reads aroh-test-* secrets only)"
  fi

}

vm() {
  say "4. The VM $AROH_VM ($AROH_MACHINE, ${AROH_DISK_GB} GB) in $AROH_SUBNET"
  local sql_ip="" pub=""
  if [ "$mode" = apply ]; then
    sql_ip="$(sql_private_ip)"
    pub="$(sql_has_public_ip)"
    [ -n "$sql_ip" ] || fail "$AROH_SQL_INSTANCE has no private address yet. AROH-1 (task 4238) makes it first."
    [ "$pub" != "True" ] || fail "$AROH_SQL_INSTANCE has a public IP. The epic forbids it. Stop, and tell AROH-1."
  else
    sql_ip='<the private IP of aroh-sql-test>'
  fi
  if [ "$mode" = apply ] && exists gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}"; then
    note "exists, kept. To deploy another commit: bash deploy/gcp/infra.sh redeploy <ref>"
  else
    # No --no-address: the VM needs an external IP, because Ishaan opens it in
    # a browser and there is no load balancer. The address is ephemeral.
    # block-project-ssh-keys: a project-wide key never opens this VM
    # (docs/gcp_aroh.md §5).
    run gcloud compute instances create "$AROH_VM" "${P[@]}" \
      --zone="$AROH_ZONE" --machine-type="$AROH_MACHINE" \
      --subnet="$AROH_SUBNET" --tags="$AROH_TAG" --labels="$AROH_LABELS" \
      --image-family="$AROH_IMAGE_FAMILY" --image-project="$AROH_IMAGE_PROJECT" \
      --boot-disk-size="${AROH_DISK_GB}GB" --boot-disk-type=pd-balanced \
      --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring \
      --service-account="$SA_EMAIL" --scopes=cloud-platform \
      --metadata="block-project-ssh-keys=TRUE,aroh-repo=$AROH_REPO,aroh-ref=$AROH_REF,aroh-sql-host=$sql_ip,aroh-project=$AROH_PROJECT,aroh-secret-prefix=$AROH_SECRET_PREFIX" \
      --metadata-from-file=startup-script="$here/startup.sh"
    # --labels labels the instance only. The boot disk takes the same name.
    run gcloud compute disks add-labels "$AROH_VM" "${P[@]}" --zone="$AROH_ZONE" --labels="$AROH_LABELS"
  fi
}

# ── secrets: make each missing secret, with a generated value ───────────────
# Each name is <prefix>-<id>. A generated value is 64 hex characters, so it is
# safe in a URL, in a systemd env file and in compose. The value goes from
# openssl to gcloud through a pipe, and nothing prints it.
#   gen       a fresh random value
#   sqlca     the server CA of aroh-sql-test (a public cert, kept here so the
#             VM needs no Cloud SQL role to read it)
#   operator  a person adds it (README.md §4). The script only reports it.
SECRETS=(
  "db-owner-password:gen"
  "db-app-password:gen"
  "acb-master-key:gen"
  "gateway-internal-token:gen"
  "litellm-master-key:gen"
  "gateway-session-secret:gen"
  "auth-secret:gen"
  "cc-operator-token:gen"
  "cc-internal-token:gen"
  "cc-encryption-key:gen"
  "operator-staff-secret:gen"
  "postgres-password:gen"
  "sql-server-ca:sqlca"
  "auth-google-id:operator"
  "auth-google-secret:operator"
)

secrets() {
  local item id kind name
  for item in "${SECRETS[@]}"; do
    id="${item%%:*}"; kind="${item#*:}"; name="$AROH_SECRET_PREFIX-$id"
    if exists gcloud secrets versions access latest --secret="$name" "${P[@]}"; then
      note "$name: has a value, kept"
      continue
    fi
    case "$kind" in
      operator)
        note "$name: MISSING. A person adds it (README.md §4)." ;;
      gen)
        exists gcloud secrets describe "$name" "${P[@]}" || \
          gcloud secrets create "$name" "${P[@]}" --replication-policy=user-managed \
            --locations="$AROH_REGION" --labels="$AROH_LABELS" >/dev/null
        openssl rand -hex 32 | tr -d '\n' | gcloud secrets versions add "$name" "${P[@]}" --data-file=- >/dev/null
        note "$name: made, with a generated value" ;;
      sqlca)
        local ca
        ca="$(gcloud sql instances describe "$AROH_SQL_INSTANCE" "${P[@]}" --format='value(serverCaCert.cert)' 2>/dev/null || true)"
        if [ -z "$ca" ]; then note "$name: MISSING. $AROH_SQL_INSTANCE does not exist yet (AROH-1)."; continue; fi
        exists gcloud secrets describe "$name" "${P[@]}" || \
          gcloud secrets create "$name" "${P[@]}" --replication-policy=user-managed \
            --locations="$AROH_REGION" --labels="$AROH_LABELS" >/dev/null
        printf '%s\n' "$ca" | gcloud secrets versions add "$name" "${P[@]}" --data-file=- >/dev/null
        note "$name: made from the server CA of $AROH_SQL_INSTANCE" ;;
    esac
  done
  say "The admin gives $SA_EMAIL the role roles/secretmanager.secretAccessor on each secret above."
  note "We do not give it. README.md §3, step 3, has the one command for each."
}

# ── dbuser: the Cloud SQL user of the stack ─────────────────────────────────
# The stack owns its own user and databases on aroh-sql-test. It never uses
# AROH-1's user postgres or its databases. The user gets the value of the
# secret <prefix>-db-owner-password. The token and the body go to the Admin
# API in 0600 files and on stdin, never in argv: `gcloud sql users
# set-password --password=...` would put the password in the process list.
dbuser() {
  local name="$AROH_SECRET_PREFIX-db-owner-password" api code method url tmp
  exists gcloud secrets versions access latest --secret="$name" "${P[@]}" \
    || fail "$name has no value. Run: bash deploy/gcp/infra.sh secrets"
  api="https://sqladmin.googleapis.com/v1/projects/$AROH_PROJECT/instances/$AROH_SQL_INSTANCE/users"
  tmp="$(mktemp -d)"; chmod 0700 "$tmp"
  # EXIT, not RETURN: `fail` exits, and an exit runs no RETURN trap. The
  # token and the password must not stay on disk on an error path. The trap
  # runs after this function has returned, so it reads a global copy.
  DBUSER_TMP="$tmp"
  trap 'rm -rf "${DBUSER_TMP:-}"' EXIT
  ( umask 077
    printf 'header = "Authorization: Bearer %s"\nheader = "Content-Type: application/json"\n' \
      "$(gcloud auth print-access-token)" > "$tmp/curl.cfg"
    # The same value that render_env.sh gives the VM: no trailing newline,
    # and only the characters A-Z a-z 0-9 . _ ~ -. Else the two would differ.
    gcloud secrets versions access latest --secret="$name" "${P[@]}" \
      | python3 -I -c 'import json,re,sys
pw = sys.stdin.read().rstrip("\n")
if not re.fullmatch(r"[A-Za-z0-9._~-]+", pw):
    sys.exit(3)
print(json.dumps({"name": sys.argv[1], "password": pw}))' \
        "$AROH_SQL_OWNER" > "$tmp/user.json" ) \
    || fail "$name holds a character that render_env.sh refuses (use A-Z a-z 0-9 . _ ~ -), or the read failed"
  if gcloud sql users list --instance="$AROH_SQL_INSTANCE" "${P[@]}" --format='value(name)' 2>/dev/null \
      | grep -qx "$AROH_SQL_OWNER"; then
    method=PUT; url="$api?name=$AROH_SQL_OWNER"
  else
    method=POST; url="$api"
  fi
  case "$url" in "$api"|"$api?name=$AROH_SQL_OWNER") ;; *) fail "dbuser may call the users API only" ;; esac
  code="$(curl -sS -K "$tmp/curl.cfg" -X "$method" --data @"$tmp/user.json" -o "$tmp/out.json" -w '%{http_code}' "$url" || true)"
  rm -f "$tmp/curl.cfg" "$tmp/user.json"
  # The answer holds no secret: an Operation, or an error.
  local op msg
  msg="$(python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); print((d.get("error") or {}).get("message",""))' "$tmp/out.json" 2>/dev/null || true)"
  [ "$code" = 200 ] || fail "the Admin API answered HTTP $code to $method $AROH_SQL_OWNER: ${msg:-no message}"
  # HTTP 200 only says that the API took the request. The user exists when
  # the operation is DONE with no error (CLAUDE.md §3 rule 8).
  op="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("name",""))' "$tmp/out.json" 2>/dev/null || true)"
  [[ "$op" =~ ^[A-Za-z0-9-]+$ ]] || fail "the Admin API gave no operation name"
  gcloud sql operations wait "$op" "${P[@]}" --timeout=300 >/dev/null \
    || fail "the operation $op did not finish well. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  local st err
  st="$(gcloud sql operations describe "$op" "${P[@]}" --format='value(status)')" \
    || fail "could not read the operation $op. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  err="$(gcloud sql operations describe "$op" "${P[@]}" --format='value(error.errors[0].code)')" \
    || fail "could not read the operation $op. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  if [ "$st" != DONE ] || [ -n "$err" ]; then
    fail "the operation $op ended as '$st' ${err:+with the error $err}. Read: gcloud sql operations describe $op --project=$AROH_PROJECT"
  fi
  gcloud sql users list --instance="$AROH_SQL_INSTANCE" "${P[@]}" --format='value(name)' | grep -qx "$AROH_SQL_OWNER" \
    || fail "the user $AROH_SQL_OWNER is not on $AROH_SQL_INSTANCE after the operation"
  note "Cloud SQL user $AROH_SQL_OWNER on $AROH_SQL_INSTANCE: $([ "$method" = POST ] && echo made || echo password set again) (operation $op DONE)"
}

status() {
  gcloud compute instances describe "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --format='yaml(status,machineType.basename(),labels,tags.items,networkInterfaces[0].networkIP,networkInterfaces[0].accessConfigs[0].natIP,metadata.items[].key)' || true
  gcloud compute firewall-rules list "${P[@]}" --filter="name~^aroh-vpc-allow-.*-app" \
    --format='table(name,sourceRanges.list(),allowed[].map().firewall_rule().list(),targetTags.list())' || true
  gcloud secrets list "${P[@]}" --filter="name~$AROH_SECRET_PREFIX-" --format='value(name)' || true
}

redeploy() {
  local ref="${1:?redeploy needs a git ref, such as a commit SHA}"
  [[ "$ref" =~ ^[A-Za-z0-9._/-]+$ ]] || fail "the ref '$ref' holds a character that is not allowed"
  mode=apply; check
  gcloud compute instances add-metadata "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}" \
    --metadata="aroh-ref=$ref" --metadata-from-file=startup-script="$here/startup.sh"
  # A reset is a hard restart. The VM holds no data (the database is Cloud
  # SQL), so nothing is lost. The startup script deploys $ref at boot.
  gcloud compute instances reset "$AROH_VM" --zone="$AROH_ZONE" "${P[@]}"
  note "The VM restarts and deploys $ref. Follow it in the serial port:"
  note "gcloud compute instances tail-serial-port-output $AROH_VM --zone=$AROH_ZONE --project=$AROH_PROJECT"
}

case "$cmd" in
  plan)     say "PLAN: nothing runs. Each command that apply and vm run:"; mode=plan; infra; vm ;;
  check)    check ;;
  apply)    mode=apply; check; infra; say "Done. Next: bash deploy/gcp/infra.sh secrets" ;;
  vm)       mode=apply; check; vm ;;
  secrets)  mode=apply; check; secrets ;;
  dbuser)   mode=apply; check; dbuser ;;
  status)   mode=apply; check; status ;;
  redeploy) redeploy "${1:-}" ;;
  *) fail "unknown command '$cmd'. Use plan, check, apply, secrets, dbuser, vm, status or redeploy." ;;
esac
