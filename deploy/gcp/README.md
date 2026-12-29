# The Aroh test stack on Google Cloud: the runbook

<!-- ste-tier: strict -->

**Task:** AROH-2, task 4239, under the epic task 4236.
**Status:** the files are built and the fences pass. No resource exists yet,
because gcloud cannot act in the project (§8, blocker B1).
**Owner of the facts of the project:** `docs/gcp_aroh.md`. This page owns only
the test stack.

---

## 1. What this is

These files make one VM in `aroh-vpc`. Its name is `aroh-app-test`. The VM runs the
gateway, the app (the workbench), the Customer Console and the operator console.
The tenant database and the Console database are on Cloud SQL, `aroh-sql-test`,
on its private address. AROH-1 (task 4238) makes that instance.

Metorite production does not read this folder. `deploy.yml`, `scripts/vps_apply.sh`
and `deploy/hostinger/` do not name it. `tests/unit/test_gcp_deploy.py` fails
if one of them does.

The data is two made-up organizations, Kite & Co. and Northwind, as
`scripts/dev_up.sh` seeds them. It holds no real data. Mail, the WhatsApp
bridge, the meeting bot, Reach and the workflow scheduler are OFF. The
WhatsApp link service is OFF on the test stack (§5e).

## 2. The files

| File | Where it runs | What it does |
|---|---|---|
| `gcp.conf` | The operator's machine, and root on the VM | The public settings: names, sizes, ranges, labels |
| `envfile.sh` | The VM | Reads named values from an env file. No script sources an env file |
| `infra.sh` | The operator's machine | The gcloud commands. `plan` runs none of them |
| `startup.sh` | The VM, as root, at each boot | Makes two clones at `aroh-ref`: a root clone in `/usr/local/lib/aroh/src` and the app clone in `/opt/acb/app`. Runs the three scripts below from the root clone |
| `bootstrap.sh` | The VM, as root | Firewall, swap, Docker, Caddy, Node, the user `acb`, the units |
| `render_env.sh` | The VM, as root | Writes the five env files from `env/*.template` and Secret Manager |
| `deploy.sh` | The VM, as root | Redis, `uv sync`, the databases, the builds, the services, the seed |
| `db_init.sh` | The VM, as `acb` | The steps of `build_database` in `dev_up.sh`, over libpq |
| `wa_link.sh` | The VM, as root | The WhatsApp link service, behind the key `aroh-wa-link` (§5e) |
| `units/` | The VM | The metadata guard, and four drop-ins for the Hostinger units |
| `caddy/Caddyfile.template` | The VM | Five hosts: `app.`, `api.`, `operator.`, `mcp.` and `forms.` (`/f/*` only) |
| `env/*.template` | The VM | The env files, with placeholders and no value of a secret |

The VM installs the Hostinger unit files as they are. A GCP drop-in
(`60-aroh-*.conf`) changes these things only:

- `acb.service` starts Redis only, because the database is Cloud SQL.
- `acb-workbench` and `acb-operator-console` start the root-owned Node 20.20.2.
- `acb-agent-edge` cannot reach the metadata server (§7a).

## 3. The steps, in order

Do the steps in this order. Each step names who does it.

1. **Ishaan:** sign gcloud in on `aroh-dev-1` as a person. Then run
   `bash deploy/gcp/infra.sh check`. It must print `gcloud can read the project. OK.`
2. **AROH-1 (task 4238):** make `aroh-sql-test`, with no public IP and
   `--ssl-mode=ENCRYPTED_ONLY`. With `--psc`, the address is the endpoint
   `aroh-sql-test-psc` (10.41.0.10), and `infra.sh` reads it there.
3. **Ishaan:** run `bash deploy/gcp/infra.sh apply`. It makes the subnet
   `aroh-test` (10.40.48.0/20), the firewall rule and the service account
   `sa-aroh-app-test`. The account has no role. The subnet `aroh-prod` is for
   production only (AROH-7, task 4257).
4. **Ishaan:** run `bash deploy/gcp/infra.sh secrets`. It makes each missing
   secret with a random value, and it prints no value.
4b. **Ishaan:** run `bash deploy/gcp/infra.sh dbuser`. It makes the Cloud SQL
   user `acb` with the password of `aroh-test-db-owner-password`. The stack
   uses this user and its own databases, `acb` and `customer_console`. It
   never uses the user `postgres` or the databases of AROH-1.
5. **The Google admin:** give the VM's account the role to read each secret.
   We do not give a role ourselves. The command, for each secret of §4:

   ```bash
   gcloud secrets add-iam-policy-binding aroh-test-<id> --project=metorite-513907 \
     --member=serviceAccount:sa-aroh-app-test@metorite-513907.iam.gserviceaccount.com \
     --role=roles/secretmanager.secretAccessor
   ```

6. **Ishaan:** run `bash deploy/gcp/infra.sh vm`. The VM starts, and
   `startup.sh` deploys `main` at the first boot. The first boot takes about
   20 minutes, because of the two Next.js builds.
7. **Ishaan:** read the result in the serial port:

   ```bash
   gcloud compute instances get-serial-port-output aroh-app-test \
     --zone=asia-south1-a --project=metorite-513907 | grep -E 'AROH-DEPLOYED|!!'
   ```

   The line `AROH-DEPLOYED sha=<sha> https://app.<ip>.sslip.io/=200 ...` is
   the evidence. A line that starts with `!!` names the step that stopped.
8. **Ishaan:** open the two URLs of that line in a browser (§6). Post them on
   task 4239, with the captures.

To deploy another commit: `bash deploy/gcp/infra.sh redeploy <sha>`. The VM
restarts and deploys that commit. It holds no data, so the restart loses nothing.

## 4. The secrets

`infra.sh secrets` makes each `gen` secret. A person adds each `operator`
secret. Each name starts with `aroh-test-`. No value is in git.

| Secret | Kind | Used by |
|---|---|---|
| `db-owner-password` | gen, then `infra.sh dbuser` | The migrations, the Console |
| `db-app-password` | gen | The gateway, as `acb_app` |
| `acb-master-key` | gen | The provider key store |
| `gateway-internal-token` | gen | The gateway and the app |
| `gateway-operator-token` | gen | The gateway operator door, for the operator console (task 6348). Without it, "Assign seat" on an Aroh company answers 503 and changes nothing |
| `litellm-master-key` | gen | The gateway |
| `gateway-session-secret` | gen | The gateway |
| `auth-secret` | gen | The app sign-in (Auth.js) |
| `cc-operator-token` | gen | The Console and the operator console |
| `cc-internal-token` | gen | The Console |
| `cc-encryption-key` | gen | The Console |
| `operator-staff-secret` | gen | The staff gate of the operator console |
| `postgres-password` | gen | Compose only. The local Postgres does not start |
| `sql-server-ca` | made from `aroh-sql-test` | TLS to Cloud SQL (`verify-ca`) |
| `auth-google-id` | operator, optional | Google sign-in for the app |
| `auth-google-secret` | operator, optional | Google sign-in for the app |
| `auth-microsoft-id` | operator, optional | Microsoft sign-in for the app: the client ID of the Entra app (AROH-8, task 5001) |
| `auth-microsoft-secret` | operator, optional | Microsoft sign-in for the app: the client secret of the Entra app. The app reads the `email` claim. Before production, add the optional claim `xms_edov`, check `removeUnverifiedEmailClaim`, and arm `aroh-microsoft-verified-domain` (§5d) |
| `resend-api-key` | operator, optional | Email sign-in by a code. It works only when `aroh-email-otp` is `on` (§5) |
| `gmail-oauth-id` | operator, optional | Gmail mailbox connect: the client ID of the OAuth client of the mail app (task 5935). Its redirect URI is `https://app.<base>/api/email/oauth/gmail/callback`. Its scopes are `gmail.modify` and `gmail.settings.basic`. It works only when `aroh-gmail-connect-members` names a member (§5) |
| `gmail-oauth-secret` | operator, optional | Gmail mailbox connect: the client secret of the same OAuth client |
| `outlook-oauth-id` | operator, optional | Outlook mailbox connect: the client ID of the Entra app of the mail connect (task 6209). Its web redirect URI is `https://app.<base>/api/email/oauth/microsoft/callback`. Its delegated Microsoft Graph permissions are `Mail.ReadWrite`, `Mail.Send`, `MailboxSettings.ReadWrite`, `User.Read` and `offline_access`. The connect uses the authority `common`, so the supported account types are "any organizational directory and personal Microsoft accounts". It may be the Entra app of `auth-microsoft-id`, so that one publisher verification covers both: then change the supported account types of that app to the ones above (sign-in uses the tenant `organizations`, which still works). It works only when `aroh-outlook-connect` is `on` (§5) |
| `outlook-oauth-secret` | operator, optional | Outlook mailbox connect: a client secret of the same Entra app. Record its expiry date |
| `cc-org-key` | operator, optional | The AI Router: the organization key (`cc_live_`) that "New customer" on the operator console shows once (task 5952). It becomes `CUSTOMER_CONSOLE_ORG_KEY` of the gateway. It works only when `aroh-router-serving` is `on` (§5). One key names one organization, so a box with a second customer needs the deployment key instead |
| `maps-ors-api-key` | operator, optional | The map routes: the key of openrouteservice (HeiGIT). It becomes `MAPS_ORS_API_KEY` of the gateway. It also turns the routes on for every org at the next render, so read §7b before you add it (task 7196) |

To add an operator secret, pipe the value in, so that no shell history holds it:

```bash
gcloud secrets create aroh-test-<id> --project=metorite-513907 \
  --replication-policy=user-managed --locations=asia-south1 --labels=app=aroh,env=test
gcloud secrets versions add aroh-test-<id> --project=metorite-513907 --data-file=-
```

## 5. The settings on the VM

`infra.sh` writes these keys in the instance metadata. None of them is a secret.

| Key | Default | Meaning |
|---|---|---|
| `aroh-ref` | `main` | The commit or branch to deploy |
| `aroh-repo` | the Metorite repo on GitHub | It is public, so the clone needs no token |
| `aroh-sql-host` | the private IP of `aroh-sql-test` | Must be a `10.x` address |
| `aroh-secret-prefix` | `aroh-test` | The prefix of each secret |
| `aroh-base-host` | `<ip>.sslip.io`, with dashes | Set it when a domain exists |
| `aroh-tls` | `acme` | `internal` makes Caddy sign its own certificate |
| `aroh-sql-sslmode` | `verify-ca` | `require` if `verify-ca` fails on Cloud SQL |
| `aroh-demo-email` | `dev@fracktal.in` | The seeded executive, as in `dev_up.sh` |
| `aroh-email-otp` | `off` (always written) | `on` arms email sign-in, if `resend-api-key` exists. Set `AROH_EMAIL_OTP` in the conf file. The sender is `no-reply@<base host>`, so Resend must verify that domain first |
| `aroh-microsoft-verified-domain` | `off` (always written) | `on` renders `AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN=true`: the app refuses a Microsoft sign-in unless the token says that the owner of the email domain verified it (task 6349). Set `AROH_MICROSOFT_VERIFIED_DOMAIN` in the conf file. ⚠️ Do §5d steps 1 and 2 first. Without the claim `xms_edov`, `on` refuses every Microsoft sign-in |
| `aroh-router-serving` | `off` (always written) | `on` renders `ROUTER_SERVING_ENABLED=true`: the gateway sends each AI call through the AI Router of this box (task 5952). Set `AROH_ROUTER_SERVING` in the conf file. It needs the secret `cc-org-key`, and the operator console needs a vendor key and tiers. Off, or with no key, each AI call fails, because a box that is not `ACB_ENV=dev` has no direct model arm. ⚠️ The Router meters each call. An unpriced tier bills nothing |
| `aroh-outlook-connect` | `off` (always written) | `on` renders the secrets `outlook-oauth-id` and `outlook-oauth-secret` as `MSFT_OAUTH_CLIENT_ID` and `MSFT_OAUTH_CLIENT_SECRET`, and `EMAIL_SYNC_ENABLED=true` (task 6209). Set `AROH_OUTLOOK_CONNECT` in the conf file. `off` renders both blank, and the gateway then offers no Outlook connect. ⚠️ The code has no member list for Outlook: `on` lets every member of every org on the box connect an Outlook mailbox, with `Mail.Send` |
| `aroh-gmail-connect-members` | `none` (always written) | The members who may connect Gmail, separated by `;`. Set `AROH_GMAIL_CONNECT_MEMBERS` in the conf file. A list renders `EMAIL_GMAIL_CONNECT=true`, `EMAIL_GMAIL_CONNECT_MEMBERS` and `EMAIL_SYNC_ENABLED=true`. `none` renders all three off. No value turns Gmail on for every member (task 5935). ⚠️ `EMAIL_SYNC_ENABLED` applies to the whole box: it starts the sync of every mailbox of every organization at gateway start. An empty list stops that start sweep for all of them |
| `aroh-crm-orgs` | `none` (always written) | The org ids that may reach CRM, separated by `;`. Set `AROH_CRM_ORGS` in the conf file. A list renders `CRM_ENABLED=true` and `CRM_ORGS`. `none` renders CRM off. Each entry must be an org id: `infra.sh` and the render refuse `*` and a typo (task 5936). The `AROH-ORG` line of a release prints the id. ⚠️ Ignored while `aroh-metorite-parity` is `on` (§5c) |
| `aroh-knowledge-orgs` | `none` (always written) | The org ids that may reach Knowledge, the same way: `KNOWLEDGE_ENABLED` and `KNOWLEDGE_ORGS`. `KNOWLEDGE_EMBED` stays empty, so the index stays lexical and spends no embed credits (task 5936) |
| `aroh-chat-summary-orgs` | `none` (always written) | The org ids whose private chats get a summary: `ASSISTANT_CHAT_SUMMARY_ORGS` (PZ-33). `AROH_CHAT_SUMMARY_ORGS` of the settings file writes it. The summary job spends the AI credits of each org with no request of a member, so an org goes on the list only after a named approver on task 6305. `*` is refused (task 6439) |
| `aroh-team-chats-off-orgs` | `none` (always written) | The org ids that support took off Team chats, separated by `;`: `TEAM_CHATS_OFF_ORGS` of the gateway. Set `AROH_TEAM_CHATS_OFF_ORGS` in the conf file. The list wins over the `*` of the parity overlay. `*` and a typo are refused (task 6472, `docs/team_chats_runbook.md` §4) |
| `aroh-metorite-parity` | `off` (always written) | `on` merges `parity/metorite_flags.env` into the gateway env (§5c). Set `AROH_METORITE_PARITY` in the conf file |
| `aroh-agent-access` | `none` (always written) | `on` opens agent access. `none`, or a missing key, keeps it closed, with the gateway switch off. `off` closes it after an `on`: it empties `AGENT_ACCESS_ORGS` in the env of the gateway and of the MCP edge (§7a, task 7195). Set `AROH_AGENT_ACCESS` in the conf file |
| `aroh-decide` | `off` (always written) | `on` merges `parity/decide.env`: Jev decide (§5c). Set `AROH_DECIDE` in the conf file |
| `aroh-wa-link` | `off` (always written) | `on` builds and runs the WhatsApp link service, and renders its secret as `WA_GROUP_TRIAL_SECRET` of the gateway (§5e, task 6398). Set `AROH_WA_LINK` in the conf file. `off` stops and disables the unit, and renders the secret empty |
| `aroh-self-signup` | `off` (always written) | `on` renders `SELF_SERVE_SIGNUP_ENABLED=true` in the gateway and the workbench env: public sign-up, as on Metorite (task 6336). Set `AROH_SELF_SIGNUP` in the conf file. A sign-up org mirrors onto the Console with the box key, and it starts on the normal trial, with AI. The box key holds `provision` only while this key is `on` (`cc_key.sh`). The render keeps sign-up off on a boot where the deployment arm is not proven, because with the org key every org would bill Dewin. `on` also writes the marker `/etc/aroh/signup-was-on` (§5c) |
| `aroh-signin-landing` | `off` (always written) | `on` renders `SIGNIN_LANDING_ENABLED` as true in the gateway and the workbench env: the sign-in landing (`signin_and_joining.md` §4.1, task 6733). Set `AROH_SIGNIN_LANDING` in the conf file. It stays off while the deployment-key arm is not armed. `RELEASE.md` §9.5 holds the flip and the way back |
| `aroh-seat-waiting` | `off` (always written) | `on` renders `SEAT_WAITING_ORGS=*` in the gateway env: a member with no free seat sees the waiting card (`signin_and_joining.md` §4.8, task 6956). Set `AROH_SEAT_WAITING` in the conf file. `infra.sh` refuses `AROH_SIGNIN_LANDING=on` without it |

To change one: `gcloud compute instances add-metadata aroh-app-test --zone=asia-south1-a
--project=metorite-513907 --metadata=<key>=<value>`. Then run `infra.sh redeploy`.

**The brand.** `AROH_BRAND` in `gcp.conf` is the one setting. The render
writes it as `BRAND` into each env file, and `deploy.sh` gives it to each
Next.js build, which inlines it as `NEXT_PUBLIC_BRAND`. A change of brand
builds both apps again. Metorite's own deploy sets no `BRAND`.

**The follow-up cards of My Day (task 6420).** `env/app.env.template` sets
`MY_DAY_PROVIDERS=email_followups` on each Aroh box. My Day then shows the
cards `no_answer`, `promise_due` and `followup_offer`. The cards read only the
rows of the mailboxes that the member owns or may read, and they call no model.
⚠️ A tap on `followup_offer` turns on AI follow-up drafts for that mailbox, and
each draft spends AI credits. An empty value hides the cards, and it does not
turn those drafts off. After the 10 s Undo toast of the tap, only the email
settings of the mailbox turn them off. The wait is the
mailbox setting `follow_up_awaiting_days`. When it is not set, the wait is 3
business days. To turn the cards off, set the value empty, then release. The
gateway reads the value when the release restarts it. A parity overlay line
for this name wins over the template, so no overlay may hold it. Measure each
provider with `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh logs 1h
acb-gateway`. Each `shell.feed` line of a gated source gives `elapsed_ms`, and
the p95 must be
0.5 s or less (`my_day_feed.md` §5.9 item 7). Fence:
`tests/unit/test_aroh_my_day_followups.py`.

**The approval mark of a Needs Reply mail (task 6428).** `env/app.env.template`
sets `EMAIL_APPROVAL_ASK_ORGS=*` on each Aroh box. A new mail that asks for an
approval then gets a mark. My Day says "Asks for your approval", and Email shows
the chip "Approval" (`email_app_master_plan.md` §26). To turn it off, set the
value empty, then release. The old marks stay in the database. Before you turn
it on again, clear them for each org (`docs/flag_reload.md`). No parity overlay
may hold this name, because an overlay line wins over the template. Fence:
`tests/unit/test_aroh_approval_ask.py`.

## 5c. Metorite parity (task 6346)

Ishaan, 2026-12-15: "let's give Aroh the same setup as Metorite". Aroh runs
the same code as Metorite. What differs is the flags. So the overlays in
`deploy/gcp/parity/` copy the flags of Metorite production.

| Overlay | Key | What it holds |
|---|---|---|
| `metorite_flags.env` | `aroh-metorite-parity` | Each per-org flag that Metorite production opens for every org (`*`), and the AI box switches of Metorite |
| `agent_edge.env` | `aroh-metorite-parity` | The lines of `metorite_flags.env` that the MCP edge reads too, for the env of the edge (task 7195) |
| `decide.env` | `aroh-decide` | `DECIDE_ENABLED` and the decide flags (Jev) |

**The merge.** `render_env.sh` fills `app.env.template` first. Then, for each
overlay whose key is `on`, each `KEY=VALUE` line replaces the line of the same
key, or goes at the end. So with parity on, `CRM_ORGS` of the template gives
way to the `*` of Metorite. The render refuses a line that is not `KEY=VALUE`
or that holds a quote, a space or a placeholder.

**The edge gets its own overlay.** The edge reads only its own env file. So
`agent_edge.env` holds each flag of `EDGE_FLAGS` (`scripts/flag_flip.py`) that
`metorite_flags.env` holds, with the same value. It merges under the same key
and waits for the same guard. So the two services open the same orgs. Fence:
`tests/unit/test_aroh_metorite_parity.py` §9.

**Turn decide on last.** `aroh-decide` sends tenant content to TypeSafe Jev
through AI/ML API, as Metorite does (H-166). First, on the operator console:

1. On Providers, connect an AI/ML API key.
2. On `/tiers`, bind the `decide` task of `tier-decide` to
   `aimlapi/typesafe/jev`.

Then set `AROH_DECIDE=on` in `gcp.prod.conf`, merge, and run `infra.sh
configure`, then `infra.sh redeploy <commit SHA>`. With decide on and no
binding, an email feature in `on` leaves each email undecided (D-EM-8).

**Refresh the snapshot.** Run this from a machine with the support access of
Metorite production (`ssh metorite-prod`). Each call is a dry run, and it
writes nothing on the box:

    python3 - <<'PY' > /tmp/flags.txt
    import re; t = open("packages/acb_common/acb_common/flag_registry.py").read()
    print("\n".join(x.upper() for x in re.findall(r"^    ([a-z_]+): str", t, re.M)))
    PY
    ssh metorite-prod 'cd /tmp; while read f; do echo "$f|$(sudo -n -u acb \
      /opt/acb/app/scripts/flag_flip.sh "$f" --off --task 6346 --dry-run 2>&1 | head -1)"; done' \
      < /tmp/flags.txt > /tmp/dump.txt
    python3 scripts/aroh_parity_snapshot.py /tmp/dump.txt <date>

The script prints each flag that it does not copy, with the reason. It skips
a flag that Metorite opens for HathiLabs only, and a list of Metorite customer
orgs. It skips `MAPS_ROUTE_ORGS` too: the key of the routes decides it (§7b).
Two lists spend model
credits, so they stay with the owner:
`ASSISTANT_CHAT_SUMMARY_ORGS` and `EMAIL_INSIGHTS_ORGS` (task 6305).

**Aroh sets `AGENT_ACCESS_ORGS` by its own decision** (D270, task 7195). The
script writes `*` for it, whatever Metorite holds (`AROH_ORG_FLAGS`). So a list
of Metorite orgs never crosses. The key `aroh-agent-access` closes it (§7a).

After a change of `metorite_flags.env` or `EDGE_FLAGS`, run
`python3 scripts/aroh_parity_snapshot.py --edge-only <date>`. It needs no dump.
Use the date of the snapshot that `metorite_flags.env` names.

**Parity waits for the deployment arm.** Each overlay opens paid AI paths for
every org of the box. While the Router hop presents the org key of Dewin, the
Console bills Dewin for each org. So the render merges no overlay until it
presents the deployment key (task 5999). `deploy.sh` step 5b renders again
after it proves the arm.

**A flag flip on Aroh lasts until the next render.** The render writes `.env`
again at each boot and each `redeploy`. So `flag_flip.sh --off` of a parity
key comes back as `*` at the next boot. To close a flag for good, take it out
of the overlay, or turn `aroh-metorite-parity` off. To keep Team chats closed
for one org, set the key `aroh-team-chats-off-orgs` too (task 6472).

**Credit stops email triage.** With decide on, `email.rule_match` and
`email.thread_status` run in `on` for every org, as on Metorite. When the
AI/ML API key has no credit, each email stays undecided until the credit comes
back (D-EM-8). Watch the balance of that key.

**Sign-up gets each `*`, as on Metorite (task 6336, Ishaan 2026-12-15:
"keep it same as Metorite").** A sign-up org gets every parity flag, Jev
included, and the normal trial of the Console.

**Sign-up is off on aroh-prod until the Console split.** `gcp.prod.conf` sets
`AROH_SELF_SIGNUP=off`, and the workbench keeps
`CUSTOMER_CONSOLE_RESOLVE_ENABLED=false`. Dewin and the Kaveri demo share one
Console org and its Core seats. With resolve on, each member without a seat
gets a refusal at the seat limit. Sign-up goes on when each tenant has its own
Console org, with the slug of the tenant and its own seats.

**The org key fails closed once sign-up has been on.** The org key bills every
org of the box to Dewin. So on a boot where the deployment arm is not proven,
the render blanks the org key and turns the Router hop off. It does this while
one of three sources says that sign-up is or was on:

1. The key `aroh-self-signup` is `on`.
2. The marker `/etc/aroh/signup-was-on` exists.
3. The tenant database holds a sign-up org (a row with `signup_core_seats`).
   This source outlives a rebuilt VM, and a `yes` writes the marker again. A
   database that cannot answer counts as `yes`.

Only a person removes the marker, after the sign-up orgs are gone. Fence:
`tests/unit/test_aroh_self_signup.py`.

**What it does not copy.** The outbound switches stay off, as on staging
(`test_every_staging_off_switch_is_off_here`). Public sign-up is task 6336.
The look (`NEXT_PUBLIC_UI_LOOK`) is the Aroh skin. The vendor keys and the
tier bindings live in each Console database, so set them on the operator
console. Fence: `tests/unit/test_aroh_metorite_parity.py`.

## 5d. Microsoft sign-in: refuse an unverified domain (task 6349)

**The risk.** Sign-in uses the tenant `organizations`, so any Entra directory
can sign in. An admin of any directory can set the `mail` of a user to an
address of another company. Without this check, the app trusts the `email`
claim, and the gateway binds the member on that address. This is the "nOAuth"
account takeover.

**The fix.** `workbench/control_plane/src/lib/entraEmailVerified.ts` refuses
the sign-in unless the ID token holds `xms_edov: true`. Microsoft sets that
claim when the owner of the email domain verified it
([optional claims reference](https://learn.microsoft.com/en-us/entra/identity-platform/optional-claims-reference)).
The switch is `aroh-microsoft-verified-domain` (§5). It is off by default.

Do these steps in order. A person with the Application Administrator role in
the directory of the Entra app does steps 1 and 2.

1. **Add the optional claim.** In the Entra admin center, open App
   registrations, then the sign-in app (the client ID of
   `auth-microsoft-id`). Open Token configuration, then Add optional claim.
   Select the token type ID, select `xms_edov`, and save. If the portal asks,
   also add `email`. Microsoft sends `xms_edov` only when the token has an
   email claim.
2. **Remove unverified addresses at the source.** By default, Microsoft
   removes an email of an unverified domain from the token. Two kinds of app
   keep it. One is a single-tenant app. The other is a multitenant app that
   had a sign-in with an unverified email before
   ([authenticationBehaviors](https://learn.microsoft.com/en-us/graph/applications-authenticationbehaviors)).
   So check the setting, and do not assume it. In Graph Explorer, with
   `Application.ReadWrite.All`, read the value:
   `GET https://graph.microsoft.com/v1.0/applications(appId='<client ID>')/authenticationBehaviors`.
   If `removeUnverifiedEmailClaim` is not `true`, set it:
   `PATCH https://graph.microsoft.com/v1.0/applications(appId='<client ID>')/authenticationBehaviors`
   with the body `{"removeUnverifiedEmailClaim": true}`. A `204` is success.
3. **Check one token.** Sign in once with a work account of a verified domain.
   Decode the ID token (for example at `jwt.ms`) and confirm `"xms_edov": true`.
   If the token has no such claim, or its value is not the boolean `true`,
   do not flip the switch. The app refuses every other form.
4. **Flip the switch.** A PR sets `AROH_MICROSOFT_VERIFIED_DOMAIN=on` in the
   conf file. Then run `infra.sh configure` and `infra.sh redeploy`. The render
   writes `AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN=true`, and the workbench reads
   it at request time.
5. **Test the refusal.** A Microsoft sign-in with no `xms_edov: true` goes to
   `/signin?error=EntraDomainUnverified`.

**To disarm it,** set `AROH_MICROSOFT_VERIFIED_DOMAIN=off`, or remove the line.
`infra.sh` writes `off` when the name is absent.

**Metorite.** The same flag works on the Hostinger box. Set
`AUTH_MICROSOFT_REQUIRE_VERIFIED_DOMAIN=true` in
`/opt/acb/app/workbench/control_plane/.env.local`, the `EnvironmentFile` of
`acb-workbench.service`, and restart that unit. Do steps 1 to 3 on the Entra app
of Metorite first.

Fences: `src/lib/entraEmailVerified.test.ts`, `src/app/signin/signin.test.ts`
and `tests/unit/test_gcp_deploy.py`.

## 5e. The WhatsApp link service (AROH-WA, task 6398)

The service is `apps/services/wa_group_trial`. It holds one linked device for
each org. It posts only the answer to a tag. Each org connects its number on the page Team
chats, with Connect WhatsApp (`project-docs/specs/team_chats.md` §7.12). The
parity overlay opens that button for every org (`TEAM_CHATS_CONNECT_ORGS=*`
and `TEAM_CHATS_ORGS=*`).

**What the deploy does.** The key `aroh-wa-link` controls all of it. With
`on`:

1. Each render runs `wa_link.sh secret`. It makes the store key and the env
   file in `/etc/acb-wa-group-trial` (root, 0600) when they do not exist.
   Then the render writes the same secret into the gateway env as
   `WA_GROUP_TRIAL_SECRET`.
2. The render writes the secret only when the final env opens the door. After
   each overlay, `TEAM_CHATS_CONNECT_ORGS` and `TEAM_CHATS_ORGS` must each
   hold `*` or an org id. A list of commas opens no org. If not, the render
   writes the line empty, and the
   gateway answers a plain 404. So a held-back overlay or `parity=off` never
   gives a secret to a gateway that turns each message away.
3. Each deploy runs `wa_link.sh apply` after the gateway is up, as step 7c.
   It builds the binary from the root clone in the Go image that `WA_GO_IMAGE`
   of `wa_link.sh` pins by digest (task 6404).
   It builds only when the git tree of the service or the image changed. It
   installs the
   Hostinger unit with the drop-in `60-aroh-wa-link.conf`, then enables the
   unit.
4. The step restarts the unit only when the binary, a unit file or the env
   file of the service changed. It also restarts a unit that started before
   a unit file took its place, by the ctime of the file. Each restart makes
   each device connect to
   WhatsApp again, and the unit allows five starts in one hour. A unit that
   is enabled and stopped gets one start.
5. The unit runs as its own user, `acb-wa-trial`. The drop-in denies the
   metadata server, and it hides `/opt/aroh`, `/etc/aroh`, `/run/aroh`,
   `/usr/local/lib/aroh` and `/var/lib/aroh`. The VM has an external IP. On
   `aroh-prod-1` that is the static `aroh-prod-ip`, so WhatsApp sees that
   address, not Cloud NAT.

`infra.sh` refuses `AROH_WA_LINK=on` with `AROH_METORITE_PARITY=off`, because
only the parity overlay opens the door.

The shared script `deploy/hostinger/wa_group_trial.sh` does the build, the
user, the key, the env file and the unit file. `wa_link.sh` does only the
switch, the start, the stop and the evidence.

**The evidence.** Step 7c prints one line to the serial port:

- `AROH-WA state=active sha=<sha> action=<kept|restarted|started> devices=<n> connected=<n> door=open egress=ok metadata=denied`
- `AROH-WA state=degraded reason=door-<closed|missing|differs> sha=<sha> action=<...> ... door=<...> ...`
- `AROH-WA state=off`
- `AROH-WA state=failed reason=install rc=<code> sha=<sha>`
- `AROH-WA state=failed reason=start exit=<code> sha=<sha>`
- `AROH-WA state=failed reason=<switch|metadata-deny|metadata-open|enable|stop> ...`
- `AROH-WA state=failed reason=script rc=<code>`: `deploy.sh` prints it when
  `wa_link.sh` itself fails.

`door=open` means that the gateway holds the secret of the service.
`door=closed` means that a connect flag of the env opens no org, so the render
wrote no secret. `door=missing` and `door=differs` mean that the gateway env holds no
secret or another one. A door that is not open gives `state=degraded`. The
service runs and holds each message.

`egress=ok` means that a probe with the same deny got an answer from
`web.whatsapp.com`. `metadata=denied` means that the same probe got no answer
from the metadata server. `rc` is the code of the install. `exit` is the code
of the service, and exit 78 is a missing or unsafe setting. No field name
holds the word "secret", because the ops agent blanks such a value. No line
holds a secret, a key, a phone, a name or a message.

**A failure does not stop the deploy.** A failed build, a unit with no deny or
a unit that does not stay up prints `state=failed`. The app still serves.
The gateway gets no answer on `127.0.0.1:8096` (`wa_control.py`, code
`unavailable`), and Connect WhatsApp shows "We cannot reach WhatsApp now. Try
again in a minute."

The step checks the deny on each `on` path, a failed install too. A unit
with no deny is stopped and disabled, so it does not start at the next boot.
When the metadata probe gets an answer, the step stops and disables the unit.
A failed install of the drop-ins keeps the old drop-ins in place. The folder
of the drop-ins never goes away, not even for a moment, so a boot always
finds the deny.

**To turn it on.**

1. Set `AROH_WA_LINK=on` in `gcp.prod.conf`, and merge.
2. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <commit SHA>`.
3. Release that commit (§12a). Read the `AROH-WA` line.

On Aroh, step 1 and step 2 are the TR10 act (`team_chats.md` §7.12).

**To turn it off.**

1. In one pull request, set `AROH_WA_LINK=off` in `gcp.prod.conf`. In the
   same pull request, change the pin of
   `test_the_test_stack_is_off_and_production_is_on` in
   `tests/unit/test_aroh_wa_link.py` to `off`. Merge it.
2. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <commit SHA>`.
3. Release that commit (§12a). Read the line `AROH-WA state=off`.

The deploy stops and disables the unit, and the render writes the secret
empty. The store key, the secret and the state of each device stay on the
disk. The step logs out no device. So `on` again resumes each device, and
nobody scans again. A customer who wants the number gone unlinks the device
from the phone: WhatsApp, then Linked devices.

**A boot and a release keep each pairing.** The store key and the secret are
on the disk of the VM, and each step keeps a file that exists. The state of
each device is in `/var/lib/acb-wa-group-trial`, on the same disk.

**A rebuilt VM loses each pairing.** A new disk has no store key, no secret and
no state. The first deploy makes a new key and a new secret. Each org admin
must then open Team chats and scan the code again. Secret Manager does not hold
the key, on purpose: the key opens every session store, and it must stay on
the box.

**The secret does not rotate.** No step of the deploy makes a new secret while
the env file exists. Only a rebuilt VM gives a new secret, and then each org
admin scans again.

**A rollback keeps the newer binary.** `infra.sh rollback` runs no deploy step,
so the service keeps the binary of the newer release. The next release or boot
builds again.

**A rollback to a commit before task 6398.** The env file of that older
release holds no `WA_GROUP_TRIAL_SECRET`. So the gateway answers each message
of the service with a plain 404. The service then keeps each message, and each
device leaves WhatsApp and waits. WhatsApp keeps the messages that nobody
took.

A boot runs the old scripts, and they do not stop the unit. The ops channel
has no `stop` for it. A release of a newer commit with `AROH_WA_LINK=off`
stops it. A release of a newer commit with `on` gives the gateway its secret
again, and each device comes back.

**The ops channel.** `infra.sh status` shows the state of the unit. `logs` and
`restart` do not take this unit.

## 6. How to open the stack

**The operator console:** open `https://operator.<base>/`. Sign in with the
staff secret. Read it in your own terminal, and never paste it into a chat, a
task or a pull request:

```bash
gcloud secrets versions access latest --secret=aroh-test-operator-staff-secret --project=metorite-513907
```

**The app:** open `https://app.<base>/`. With no sign-in provider, the app
answers HTTP 503 on every path, with the text "Authentication is not configured
on this deployment". That is correct: the app fails closed (`proxy.ts`). A
production build ignores `DEV_SIGNED_IN_EMAIL`.

So the app demo needs a Google OAuth client. Add it as the two `auth-google-*` secrets, with the redirect URL
`https://app.<base>/api/auth/callback/google`. Then run `infra.sh redeploy`.
AROH-5 (task 4242) owns Google sign-in for real members.

## 7. Security on the VM

- **Two firewall layers.** The VPC rule `aroh-vpc-allow-web-app` opens TCP 80
  and 443 only. A source of `0.0.0.0/0` also admits the internal ranges of the
  VPC. So the rule `aroh-vpc-deny-internal-to-app` (priority 900) refuses every
  other aroh range on the internal path, `aroh-sandbox-1` included. The sandbox
  can still reach ports 80 and 443 through the internet, as any host can. `ufw` on the VM opens the same, and TCP 22 from Google IAP only.
  The gateway listens on `0.0.0.0:8080`, and both layers close that port.
- **No SSH by default.** `startup.sh` deploys at boot, so nobody needs a shell.
  `infra.sh apply --with-iap-ssh` adds a rule for IAP, which needs the IAP role (H-446).
- **The metadata guard.** The user `acb` cannot reach `169.254.169.254`, so an
  agent child of the gateway cannot take the VM's Google token. Root reads
  Secret Manager, and `acb` only reads the env files.
- **No sudo for `acb`.** The root scripts do each root step. `acb` is in no group
  that gives root (sudo, docker, lxd), and the bootstrap stops if it is.
- **Root runs no file that `acb` can change.** Root runs the scripts, the units
  and the root copy from its own clone. `acb` writes its own env files, so a
  symlink in its tree cannot point a root write at another file.
- **No secret on a command line.** The token goes to `curl` on stdin. The app
  role gets a SCRAM verifier, so no plain password reaches the server log.
- **The identity headers.** The `api.` host strips the same six headers as
  production. The fence compares the two lists.
- **No key file.** The VM uses its attached service account.

## 7a. The MCP edge and agent access (AROH-7b, task 4927)

The VM runs `acb-agent-edge`, the MCP server for outside agents, on
`127.0.0.1:8091`. Caddy serves it as `mcp.<base>`, so Caddy gets the
certificate of that host. On production, the host is `mcp.aroh.si`.

**The edge is on since 2026-12-17** (CONN-11d, task 6375). Its env file sets
`AGENT_ACCESS_ENABLED=true`. It then served the local connector only, because
the gateway had no such line and no org was on the list.

**Agent access is built for every org, for reads** (task 7195). Ishaan,
2026-12-29: "yes, turn on agent access and map route access" (D270). The metadata
key `aroh-agent-access` opens it, and it is not set yet. With `on`, two things open it:

- `AGENT_ACCESS_ENABLED=true` in the gateway env. The render writes `false`
  while the key is not set. The edge template always says `true`, for the
  connector. No other file of `deploy/gcp/` may set it.
- `AGENT_ACCESS_ORGS=*` in the two parity overlays (§5c). An empty list opens
  no org. The gateway and the edge each read their own copy.

⚠️ **The gateway switch opens one more thing.** `APP_REQUESTS_ORGS` is `*`, and
it waits for the same switch. So `on` also lets the chat create, change and
delete Studio records, and the member approves each one on a card. The key `off`
does not close that part. For that, change the line `APP_REQUESTS_ORGS=*` of
`parity/metorite_flags.env`, and release.

Writes, agent runs and box tokens stay off in both files. Each one waits for
its own decision. So an outside agent reads, and a write call gets a refusal.

- **The unit.** `bootstrap.sh` installs the Hostinger unit and its sandbox
  `50-hardening.conf` as they are. The edge runs as a systemd `DynamicUser`,
  never as `acb`, so it cannot open a 0600 file of `acb`.
- **The metadata server.** The metadata guard refuses the user `acb` only. So
  the GCP drop-in `60-aroh-no-metadata.conf` adds `IPAddressDeny` for
  `169.254.169.254` and `fd20:ce::254`. Code in the edge cannot take the VM's
  Google token.
- **The env file.** `render_env.sh` writes
  `/opt/acb/app/apps/services/agent_edge/.env` from
  `env/agent_edge.env.template`, as `acb`, mode 0600. systemd reads it as root.
  It holds the database DSN and role of the gateway, `DB_POOL_SIZE=1`,
  `DB_MAX_OVERFLOW=0`, the CA path, the public URLs of this stack and `BRAND`.
  It holds no bearer and no provider key. The edge reuses the secret
  `db-app-password`.
- **The signing key.** `AGENT_EDGE_SIGNING_KEY` comes from the secret
  `agent-edge-signing-key`, in both env files. `infra.sh secrets` makes it. The
  edge signs each call to the gateway with it, and the gateway checks the
  signature. With no value, no agent call passes. `AROH-EDGE-CONF` prints
  `signing_key=set` or `signing_key=missing`, never the value.
- **The checks.** Step 4b of `deploy.sh` runs before the migrations and the
  restarts. It stops the deploy when the venv Python is under `/home` (the
  sandbox hides `/home`), or when the unit does not deny both metadata
  addresses. A probe then runs `curl` as a `DynamicUser` with the deny. An
  answer from the metadata server stops the deploy.
- **The restart.** `deploy.sh` restarts the edge right after the gateway. In a
  release with no downtime, the switch starts the gateway, and the edge is the
  next act. The step waits up to 60 seconds for a `200` on
  `http://127.0.0.1:8091/.well-known/oauth-authorization-server`.
- **It fails closed.** With no `200`, the step prints `AROH-EDGE state=failed`
  and the journal, and the deploy stops with an error. In a release, the switch
  stands: the new gateway serves. The key `aroh-edge-required` set to `off`
  lets the deploy go on without the edge.
- **The spec checks.** On this box, four deploy checks stand in for the
  pre-enable checks 1 and 3 of `external_agent_access.md` §15.3. They are the
  `/home` Python check, the metadata deny, its probe and the wait on
  `/.well-known`.
- **The gateway.** `app.env.template` sets the same `AGENT_ISSUER`,
  `AGENT_RESOURCE` and `AGENT_AUTHORIZE_URL` as the edge. Without them, the
  gateway takes the brand host `mcp.aroh.si`, and on a test stack it then
  refuses each consent.
- **The consent page.** `/connect/authorize` of the app needs four things:
  `AGENT_ACCESS_ENABLED` in the gateway, the org of the member in
  `AGENT_ACCESS_ORGS`, the public names above, and Redis for the ticket. With
  the switch off, it says that outside agents cannot connect yet. With the org
  off the list, it says "Your organization has not turned on agent connections
  yet."
- **The AI agents view.** `/integrations?view=agents` needs
  `AGENT_ACCESS_ENABLED` in the gateway. A member sees and ends their own
  connections there. The list of the whole org needs `integrations:manage`.
- **The evidence.** The step prints `AROH-EDGE state=active http=200`.
  `AROH-DEPLOYED` also gives the code of
  `https://mcp.<base>/.well-known/oauth-authorization-server` through Caddy.
  A 200 there proves the certificate, the route and the switch of the edge. It
  does not prove that an agent can connect. For that, `infra.sh flags` must show
  `AGENT_ACCESS_ENABLED on` and `AGENT_ACCESS_ORGS all`. Then connect one agent.

### Open and close agent access

The metadata key `aroh-agent-access` has three states. Any other value stops the
render. `infra.sh configure` always writes it, from `AROH_AGENT_ACCESS` in the
conf file. Ishaan approves each flip.

| Key | Gateway switch | `AGENT_ACCESS_ORGS` in both files | Result |
|---|---|---|---|
| `none`, missing or empty | `false` | empty | Never opened. A release opens no agent access |
| `on` | `true` | from the overlays, `*` | Agents connect and read |
| `off` | `true` | empty | Closed. Members can still see and revoke |

The local connector stays open in each state.

- ⚠️ **Never set `off` before the first `on`.** `off` turns the gateway switch on,
  and that opens the Studio record writes above.
- After the first `on`, close with `off` and never with an empty line. An empty
  line hides the revoke page too.

**To open it,** after the yes of Ishaan for aroh.si:

1. Set `AROH_AGENT_ACCESS=on` in `gcp.prod.conf`, and merge.
2. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <live sha>`.
   It writes the key. It renders nothing, and it restarts nothing.
3. Release a NEW commit at once, with no restart of the VM before it.

**To close it with no downtime:**

1. Set `AROH_AGENT_ACCESS=off` in `gcp.prod.conf` in your checkout.
2. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <live sha>`.
   Give the sha that serves now. `configure` also writes the commit that the next
   boot deploys, and a boot takes no backup.
3. Release a NEW commit at once: `infra.sh release <sha>`. The release renders both
   files in the new folder.
4. Merge the edit of step 1. Without it, the next `configure` opens it again.

⚠️ **A release of the live commit does not apply the key.** It prints "is live
already" and stops before the render. For the live commit, only
`infra.sh redeploy <commit SHA>` renders again. It resets the VM, so the app is
down until the boot ends.

**What `off` does to a connection.** It revokes nothing. Each call gets 401, and
each refresh gets `invalid_grant`, but the refresh token is not spent. So a
connection works again when the key goes back to `on`.

A connection stays closed when a
person revokes it, when somebody replays a spent refresh token, or when it
passes its idle limit of 90 days. The refresh
token itself lives 30 days. After that, the member connects again. To end a
connection for good, revoke it in the AI agents view. The view still works
while the key is `off`.

**What opens it again by accident:**

- A `configure` from a conf file that says `on`, and then a render.
- `infra.sh rollback`. It renders nothing. The gateway starts on the `.env` of
  the older release, so a list that was open then is open again.

⚠️ **A rollback does not restart the edge.** The edge keeps the settings of the
newer release in memory. So after a rollback across a flip of this key, one
service can be open and the other closed. No call passes then. Check first:

1. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags`, and read
   `AGENT_ACCESS_ORGS`. It shows the env file of the gateway. The edge file of
   the same release holds the same list. No such line means closed.
2. If the line is what you want, run `infra.sh restart acb-agent-edge`.
3. If it says `all` and you want agent access closed, do NOT restart the edge.
   A restart loads the open list, and systemd restarts the edge by itself after
   a crash. So release a NEW commit at once, while the key is `off`.

A `flag_flip.sh` on the box lasts until the next render only (§5c).

## 7b. The map routes (task 7196)

A route draws the road between two points, with the distance and the time. The
gateway asks openrouteservice for it. HeiGIT runs that service. Ishaan, 2026-12-29:
"yes, turn on agent access and map route access" (D270).

**The key is the switch.** Each render reads the optional secret
`maps-ors-api-key`:

| The secret | `MAPS_ORS_API_KEY` | `MAPS_ROUTE_ORGS` |
|---|---|---|
| Readable, with a good value | the key | `*`, every org |
| Missing, refused, empty, or with a character that is not allowed | blank | blank, no org |

**The key opens three places at the same render:**

- the map screens of Studio apps
- the chat, with the tool `map_route`
- the kit for apps that a person builds outside Aroh

A bad or missing key never stops a deploy. The render prints one line that names
the secret and never the value. A good value holds only `A-Z a-z 0-9 . _ - + / =`.

- No conf file, no metadata key and no overlay holds the key or the flag. Do not
  run `flag_flip.sh` for `MAPS_ROUTE_ORGS` on the box: it can write `*` with no
  key, until the next render.
- A route needs the tiles too, and only the parity overlay opens them. While
  parity is off or waits for the deployment arm (§5c), no org gets a route.
- The render checks the characters only. It does not ask openrouteservice. With
  a key that the service refuses, the button shows and each route fails.

### Turn the routes on

⚠️ **Do the steps in this order.** After step 4, the next boot or the next release
turns the routes on for every org by itself. Nobody gets a second question.

1. **Ishaan:** publish the line in the Aroh privacy notice that names
   openrouteservice (HeiGIT) as a processor of map points. The line also says
   that HeiGIT keeps the points with two decimals, about 1 km. It says that the
   servers are in the EU. Check both on the page of HeiGIT first. Then open the
   public page of Aroh, and read the line there.
2. **Ishaan:** make an account at openrouteservice, and make a key in it. Use a
   key of its own for Aroh. Each gateway counts its own calls only, so a key on
   two boxes can go past the plan.
3. **Ishaan:** prove the key with one live route. MAPS-2 done-when 11 asks for it
   before the routes go on. Use `bash`, at the root of a checkout.

   ⚠️ Run the first line ALONE. A paste of two lines can give the second line to
   `read`, and the key then lands on the screen and in the history.

   ```bash
   IFS= read -rsp 'Paste the key: ' ORS_KEY; echo
   ```

   The line must end with `Paste the key: `. If you see the normal prompt of the
   shell, do not paste the key. Run the line again. Now paste the key, and press
   Enter. The screen shows nothing. Then run the test:

   ```bash
   MAPS_ORS_API_KEY="$ORS_KEY" uv run python tests/live/live_maps_route.py
   ```

   The last line must be `0 failure(s)`. It sends two fixed points in Bengaluru.
   If it fails, run `unset ORS_KEY`, and stop here.
4. **Ishaan:** put the key in Secret Manager, in the same terminal:

   ```bash
   gcloud secrets create aroh-prod-maps-ors-api-key --project=aroh-prod \
     --replication-policy=user-managed --locations=asia-south1 --labels=app=aroh,env=prod
   printf %s "$ORS_KEY" | gcloud secrets versions add aroh-prod-maps-ors-api-key \
     --project=aroh-prod --data-file=-
   unset ORS_KEY
   ```

   The key goes on stdin, so no command line and no shell history holds it. For a
   new key later, leave out the `create` command.
5. Release a NEW commit that holds task 7196 (`RELEASE.md` §9.2). A release of
   the live commit stops before the render, so it changes nothing. A reset or a
   `redeploy` of a commit that holds task 7196 renders too.

**No new role on production.** `sa-aroh-prod` reads each secret of `aroh-prod`
through its project role (§12).

**On the test stack, a person gives one role.** Use the names
`aroh-test-maps-ors-api-key`, `metorite-513907` and `env=test` in step 4. Then
the Google admin runs this command. An agent never runs it:

```bash
# For a person: the Google admin of metorite-513907.
gcloud secrets add-iam-policy-binding aroh-test-maps-ors-api-key --project=metorite-513907 \
  --member=serviceAccount:sa-aroh-app-test@metorite-513907.iam.gserviceaccount.com \
  --role=roles/secretmanager.secretAccessor
```

`gcp.conf` does not turn parity on, so the test stack shows no route until it does.

### Check it, with no value on the screen

1. `gcloud secrets versions list aroh-prod-maps-ors-api-key --project=aroh-prod`
   shows the state of each version. It shows no value.
2. The release prints `the map routes are ready`. When it prints
   `the map routes are off`, the same line gives the reason.
3. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags` must show
   `MAPS_ROUTE_ORGS all` and `MAPS_ORGS all`.
4. Sign in to the app, open a map screen that asks for a route, and read the
   distance. Then give the chat two coordinate pairs, and
   ask for the road route. Place names do not work: `MAPS_PLACE_ORGS` is not set.

### What the plan limits mean

One key serves every Aroh customer together. The free plan gives 2,000 routes a
day and 40 a minute (STU-MAPS MAPS-2 D2, read on 2026-12-13).

- The gateway stops at 1,900 calls in a UTC day and at 40 in a minute, for all
  orgs together. It counts in memory, so a restart or a release starts at 0
  again. Then only the refusal of openrouteservice holds the plan. Past the day count, each member reads "Road routes are used up
  for today. Try again tomorrow."
- One org may use 400 lookups a day, and one member 20 a minute. ⚠️ These caps do
  not keep a share for each customer. A few busy orgs can use the day of all.
  Task 7247 repairs that. Read it before step 4 of
  "Turn the routes on", and choose the plan with it.
- When the service refuses for the limit of the day, each member reads "not available right
  now" until the next UTC midnight.
- The same route again within 24 hours in the same org comes from the cache. It
  spends nothing.
- More than that needs another plan, or our own router (MAPS-6).

### Change the key

Do steps 3 and 4 again with the new key, and leave out the `create` command. Then
release a NEW commit. Delete the old key at openrouteservice only after that
release works. Do not roll back across
the change: the older folder holds the old key, and each route then fails.

### Turn the routes off

**Fast, with no outage.** This works only right after the first release with the
key, and only when no boot came between step 4 and that release. A boot puts the
key in the older folder too.

1. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh rollback` ONCE. It takes
   back the whole release, not only the routes.
2. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags`. It must show
   `MAPS_ROUTE_ORGS off`, or no such line. Both mean off. If it shows `all`, use
   the steps below.
3. Disable the secret at once (step 1 below). Without that, the next boot or
   release turns the routes on again.

**At any other time:**

1. **Ishaan:** disable each enabled version, or delete the secret:

   ```bash
   gcloud secrets versions disable <version> --secret=aroh-prod-maps-ors-api-key --project=aroh-prod
   ```

2. Release a NEW commit. Until that render, the gateway keeps the old key and the
   routes stay on. For the live commit, only a boot renders again, such as
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh redeploy <commit SHA>`. The app is down until the boot ends.
3. Read `MAPS_ROUTE_ORGS off` in the output of
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags`.
4. **Ishaan:** delete the key in the openrouteservice account too.

⚠️ **A rollback can turn the routes on again.** `infra.sh rollback` renders
nothing, so the gateway starts on the `.env` of the older release. When that file
holds the key, the routes are back. Step 4 makes that old key useless, but the
button then shows and each route fails. Release a new commit to close them.

## 8. Blockers, each with its owner

| # | Blocker | Owner | What clears it |
|---|---|---|---|
| B1 | gcloud on `aroh-dev-1` runs as `sa-aroh-dev`, which has no roles | Ishaan | Sign gcloud in as a person. `infra.sh check` passes |
| B2 | `aroh-sql-test` is not reachable | AROH-1, task 4238 | The endpoint `aroh-sql-test-psc` is ACCEPTED (`gcloud compute forwarding-rules describe`). With PSC, the instance shows no private IP |
| B3 | The VM's account cannot read its secrets | The Google admin, through Vijay | Step 5 of §3 is done. The render stops with HTTP 403 until then |
| B4 | The owner role on Cloud SQL may not have `BYPASSRLS` | AROH-1, task 4238 | `db_init.sh` prints `bypassrls=` for the owner. AROH-1 records the fix |
| B5 | The app answers 503 until it has a sign-in provider, so the app demo waits | Ishaan (a test OAuth client), or AROH-5, task 4242 | The two `auth-google-*` secrets |

## 9. The cost, at list price

These are estimates. Nobody read them from the console. Check them there.

| Item | USD a month |
|---|---|
| `n2d-standard-2`, on all month | about 41 (half of the `n2d-standard-4` price in `docs/gcp_aroh.md` §4) |
| 50 GB `pd-balanced` | about 6 |
| One ephemeral external IPv4 address in use | about 4 |
| **Total for the VM** | **about 51** |

Cloud SQL is on AROH-1. A stopped VM pays for its disk and nothing more.

## 10. What this box does not run

The backup timer, the health watchdog, the meeting bot,
the smoke timer and the release timer. The WhatsApp link service runs only with
`aroh-wa-link` set to `on` (§5e). The MCP edge runs, and agent access
is reads only (§7a). Cloud SQL keeps its own
backups. The release timer stays on the home server, and this box must never
hold it.

## 11. Tear it down

```bash
gcloud compute instances delete aroh-app-test --zone=asia-south1-a --project=metorite-513907
gcloud compute firewall-rules delete aroh-vpc-allow-web-app --project=metorite-513907
```

Keep the subnet, the service account and the secrets for the next stack.

## 12. Production: `aroh-prod-1` in the project `aroh-prod` (AROH-7)

Production has its own project, `aroh-prod`. The settings are in
`gcp.prod.conf`. Put `AROH_CONF=gcp.prod.conf` before each `infra.sh` command.
Task 4257 holds the describe output of each resource.

**What is different from the test stack:**

| Setting | Production |
|---|---|
| Hosts | `app.aroh.si`, `api.aroh.si`, `operator.aroh.si`, `mcp.aroh.si`, `forms.aroh.si`, on the static IP `aroh-prod-ip`. The forms host serves only after its DNS record exists |
| Network | `aroh-prod-vpc`, subnet `aroh-prod` (`10.44.0.0/20`), Cloud NAT `aroh-prod-nat` |
| Database | `aroh-sql-prod`, through the PSC endpoint `aroh-sql-prod-psc` (`10.44.0.10`) |
| Secrets | `aroh-prod-*` in `aroh-prod`. `sa-aroh-prod` reads them through its project role |
| Seed | `aroh-seed=none`: no demo organization. The ladder still makes its own org `default` ("Fracktal Works", migration 130). The owner decides what happens to it |
| First organization | Step 8c, once: the ladder's org `default` becomes Dewin (`dewin.in`). `ishaan.pilar@dewin.in` is its owner (the gateway's bootstrap, by `EXECUTIVE_EMAILS`), and `vijay.v@dewin.in` an admin. Ishaan decided this on 2026-12-02 (task 4927). No mail |
| Env label | `ACB_ENV=prod`, so `/health` reports `prod` |
| Operator Google sign-in | The client is in the env, but `OPERATOR_TOKEN_SOURCE` is unset, so it stays off |

**The steps, in order.** Each step is safe to run again.

1. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh apply`. It keeps the
   subnet, the web rule and the service account. It adds the deny rule. The IAP
   SSH rule exists already. `--with-iap-ssh` only checks it.
2. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh secrets`. It keeps each
   secret that has a value, and it names each one that a person must add.
3. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh psc`. It makes the private
   endpoint of `aroh-sql-prod`. It needs `servicedirectory` rights in `aroh-prod`.
4. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh dbuser`. It makes the
   Cloud SQL user `acb`.
5. `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure [REF]`. It
   writes the metadata of `aroh-prod-1` and attaches `aroh-prod-ip`. It does
   not start the VM. REF is `main` by default. On production, `configure` and
   `redeploy` write the commit SHA of REF, never a branch name. So a reboot
   deploys the same commit again, and never a newer one.
6. Check that the four host names resolve to the static IP:
   `getent hosts app.aroh.si api.aroh.si operator.aroh.si mcp.aroh.si`. Caddy needs this
   for its certificates. `forms.aroh.si` can come later. Until its record
   exists, Caddy retries its certificate, and the other hosts still serve.
7. Start the VM on purpose:
   `gcloud compute instances start aroh-prod-1 --zone=asia-south1-a --project=aroh-prod`.
   The first boot deploys. A later deploy is the release of §12a.

**The evidence** is in the serial port:
`gcloud compute instances get-serial-port-output aroh-prod-1 --zone=asia-south1-a --project=aroh-prod | grep -a -E 'AROH-(DEPLOYED|EDGE|ORG|CONSOLE|PROBE|WA)'`.

- `AROH-DEPLOYED` gives the commit and the HTTP code of each host.
- `AROH-EDGE` gives the state of the MCP edge. `http=200` is the
  healthy value (§7a).
- `AROH-WA` gives the state of the WhatsApp link service (§5e). `state=active`
  with `door=open` is the healthy line.
- `AROH-PROBE` gives the database read: `ssl=t`, the count of migrations,
  `orgs` (each organization except the ladder's `default`) and `default_org`.
  With `aroh-seed=none`, a new database reads `orgs=0 default_org=1`.

**The seed fails closed.** The demo seed runs only in the project
`metorite-513907`. A VM elsewhere that reads no `aroh-seed` key, or that gets an
error from the metadata server, stops the boot. It never seeds.

- `AROH-ORG` gives the first org: its id, its name, its domain, the count of
  organizations, and each active owner or admin.
- `AROH-CONSOLE` gives the row of this box in the Console registry (step 8d):
  `state=created` or `state=present`. With `state=failed`, the app still serves.
  "New customer" then answers 404, unless an earlier release made the row. The
  line above it gives the reason.

**Step 8c does the first setup only.** It renames the org while it still has
the ladder's name, and sets the domain while it is still `fracktal.in` or blank.
It makes an admin only of an address with no member row, or with the invited
admin row that an earlier boot made and did not activate. A person's later change
in the app stays. To stop the step, do both of these, or `configure` and
`redeploy` write the keys again:

1. Clear the three `AROH_ORG_*` lines in `gcp.prod.conf`.
2. Remove the keys from the VM:
   `gcloud compute instances remove-metadata aroh-prod-1 --zone=asia-south1-a --project=aroh-prod --keys=aroh-org-name,aroh-org-domain,aroh-org-admins`.

**Not done by these steps:** operator Google sign-in, which waits on a decision
of the owner. Go-live waits on nothing (§12a).

**Step 8d registers the box (task 6003).** "New customer" in the operator
console needs a `deployment` row with the label `aroh-prod`. Each release makes
the row when it is missing. It makes no key, because a deployment key is the act
of the owner (`project-docs/specs/customer_console.md` §8 gate 7).

## 12a. Release Aroh production at once (D269)

**Aroh production may go live at any time.** The owner decided it on 2026-12-10.
A release of `aroh.si` needs no release slot, no date and no new approval. The
three slots of `project-docs/specs/staging_and_daily_release.md` §4.1b bind
`metorite.com` only.

Three checks stay, because a migration cannot roll back:

- **A backup first.** Cloud SQL must show `SUCCESSFUL` before the redeploy.
- **A tested commit.** Ship the commit that `metorite.com` serves, or `green/main`.
  `green/main` is the newest commit that passed the full suite.
- **The evidence after.** A command that ends is not a release.

**Who may approve it.** Ishaan or the owner (D270, `project-docs/work_plan.md`
§3). That covers the settings, flags, secrets and Console keys of this stack.

**Who can run it.** An account with rights in the project `aroh-prod`. The login
of `aroh-dev-1` has none: it was refused on 2026-12-10.

⚠️ **The release resets the VM.** `app.`, `api.`, `operator.`, `mcp.` and
`forms.aroh.si` stop until the deploy ends. Tell the people who use it first.

1. Pick the commit. The first command gives the commit of `metorite.com`:

   ```bash
   curl -s https://api.metorite.com/version    # its "sha", or:
   git ls-remote origin refs/heads/green/main
   ```

2. Make the backup, and read that it is done:

   ```bash
   gcloud sql backups create --instance=aroh-sql-prod --project=aroh-prod
   gcloud sql backups list --instance=aroh-sql-prod --project=aroh-prod --limit=1
   ```

   Stop here when the newest row does not show `SUCCESSFUL`.
3. Release the commit:

   ```bash
   AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh redeploy <sha>
   ```

4. Read the evidence lines of §12 in the serial port. `AROH-DEPLOYED` must give
   the commit of step 1.
5. Read `curl -s https://api.aroh.si/version`. Its `sha` must be the same commit.
   Then sign in at `https://app.aroh.si`.
6. Report the release: the commit, the backup and the two versions.

**When it fails.** A boot that stops early leaves the metadata on the new
commit, and each reboot tries it again. Fix the cause on `main`, and release the
fix the same way. A release of the older commit is safe only when the new
commit adds no migration.

**The public site is separate.** `aroh.si` and `www` are a Cloudflare Worker in
the repository `Dewin-Solutions/aroh-web`. It also needs no slot: merge to its
`main`, then run `npm run deploy` from a clean, pushed `main`.
