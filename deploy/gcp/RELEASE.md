# A release of the Aroh VM with no downtime (AROH-REL)

<!-- ste-tier: strict -->

**Tasks:** 6345 (the build) and 6362 (the probe, the choice of design, the
production runbook). **Status:** built 2026-12-15, not yet run on a VM.
§10 says why this design and not two VMs.

`infra.sh redeploy <sha>` restarts the whole VM. The site is down for 10 to 15
minutes. `infra.sh release <sha>` builds the new commit beside the live one,
then switches. It never restarts the VM.

## 1. The commands

Run them on the operator's machine, as a person who has signed gcloud in.

```bash
bash deploy/gcp/infra.sh release <sha or branch>     # test stack
bash deploy/gcp/infra.sh rollback                    # test stack
AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh release <sha>   # production
AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh rollback        # production
```

`release` always pins the ref to a full sha. It does these steps:

1. It takes a Cloud SQL backup of the instance and waits for `SUCCESSFUL`.
   It prints `AROH-BACKUP`. A failed backup stops it, and the VM does not
   change.
2. It writes the startup script. It writes `aroh-ref` only after the run,
   from the `AROH-LIVE` line, so that a later boot deploys the sha that serves.
3. It runs `deploy/gcp/release.sh` on the VM, over IAP SSH, as a transient
   unit. A dropped SSH session does not stop the release.
4. It copies each `AROH-*` line of the VM to Cloud Logging, log `aroh-release`.

`rollback` runs `release.sh rollback`.

After each `release` or `rollback`, `infra.sh` reads the live folder from the
VM and writes `aroh-ref` for it. A boot then deploys the commit that serves,
never a refused one. A release that did not switch also puts the root clone
back.

## 2. What you need first

- The firewall rule for SSH from IAP (`infra.sh apply --with-iap-ssh`).
- An account that may make a Cloud SQL backup and write a log entry
  (`roles/logging.logWriter`). Without that role, `infra.sh` prints
  `could not write to Cloud Logging` and goes on.
- Your own SSH identity. Never use a key or a sign-in of the owner.

## 3. The layout on the VM

| Path | What it is |
|---|---|
| `/opt/acb/app` | A symlink to the live release. Each unit and Caddy name this path |
| `/opt/aroh/releases/<sha>` | One clone at one commit, with its own `.env` files, `.venv`, `node_modules` and `.next` |
| `/opt/aroh/previous` | A symlink to the release before the live one |
| `/opt/aroh/shared/data` | The `data` folder. Each release links to it |

The first `release` adopts the old layout. It moves `/opt/acb/app` to
`/opt/aroh/releases/<its sha>` in one rename, and prints `AROH-ADOPT`. The
venv of that folder named `/opt/acb/app`, so adopt changes each such path in
its scripts and `.pth` files to the folder itself.

⚠️ The `.next` builds of the adopted folder are not changed. On the test VM,
after the first release, run a rollback and check the app pages. Until that
check passes, use `redeploy <sha>` to go back to the adopted commit.
`release_dir.sh` prunes each other folder. It keeps the live one, the one
before it and the new one.

## 4. The order of `release.sh release <sha>`

1. `release_dir.sh prepare`: the folder of the new sha.
2. `bootstrap.sh`: the units and Caddy, as at a boot. ⚠️ Caddy restarts when
   its rendered file changed. That is the first release (the side ports).
   It is also the first release after each change of the template. Each
   restart is a blip of about 1 to 2 seconds on all sites.
3. `render_env.sh` for the new folder (render one).
4. `deploy.sh`, phase `build`, in the new folder. It runs `uv sync`, the
   migrations, the deployment key with render two, and the two Next.js
   builds. The live release serves the whole time. A failure stops here, and
   prints `AROH-SWITCH state=refused`.
5. `switch.sh`: the switch.
6. `deploy.sh`, phase `after`: steps 7b to 9 with their `AROH-*` lines.

⚠️ **The migrations run in step 4, while the OLD code serves.** R6
(expand/contract) makes that safe. A migration that breaks the old code
breaks the live site before the switch.

⚠️ **Step 4 also sets the password of the app role** from the new env files
(`db_init.sh`). The old gateway keeps the old password. So after you rotate
`<prefix>-db-app-password`, use `infra.sh redeploy`, not `release`.

⚠️ **Step 4 never restarts Redis.** A restart of `acb.service` restarts the
live gateway too. A change of the compose file needs `infra.sh redeploy`.

## 5. The switch

Caddy names a second upstream for `api`, `app` and `operator`: the side ports
18080, 13001 and 13002. `lb_policy first` sends each request to the first
upstream that is up.

1. The candidates start from the new folder on the side ports. The customer
   console uses 18090 and the gateway uses 18080. The app uses 13001 and the
   operator console uses 13002. The candidate gateway has the sandbox and
   the drain of the live one. It turns off the four loops that have an off
   flag. Its other loops claim each row with `FOR UPDATE SKIP LOCKED`.
2. The health check reads `/health` of the two back ends and `/signin` of the
   app. It reads `/` of the operator console and the build sha of the
   gateway. A failure stops the candidates. The live path does not change.
3. The live units stop while `/opt/acb/app` still names the OLD folder. So a
   draining process never loads a file of the new folder. The front ends
   stop first, then the gateway drains, then the customer console stops.
   Caddy sends each request to a candidate from now on.
4. `/opt/acb/app` moves to the new folder, in one rename.
5. The live units start on it, back ends first. A unit that does not come
   up moves the path back (`state=rolled-back`).
6. After 3 s, Caddy sends to the live units again. The candidates stop.
   They never stop while no live unit answers. When neither folder comes up,
   they serve with no time limit (`state=failed-candidates-serve`). The next
   release refuses until a person stops them.

⚠️ **The api site has an active health check (task 6362).** A gateway that
starts accepts on port 8080 about 10 seconds before it serves. On the test
VM on 2026-12-16, each switch held api requests for about 10 seconds in step
5. So Caddy reads `/health` of each api upstream each second, with a limit of
2 seconds for each check. It sends to an upstream only after two checks
pass. Three failed checks take it out. While no api upstream passes, Caddy
holds each request and tries again for up to 30 seconds
(`lb_try_duration`). So a false "down" costs a wait of about 2 seconds,
not an error. The side port 18080 fails its check each second outside a
release. Caddy writes each failure to its journal, and nothing reads it.

The evidence line:

```
AROH-SWITCH from=<sha> to=<sha> state=switched seconds=<n> flip_at=<n>
```

`state` is `switched`, `refused`, `rolled-back`, `unchanged` or
`failed-candidates-serve`. `seconds` counts from the start of the candidates.

## 6. Rollback

`release.sh rollback` runs the same switch with the folder of the last
release. It does no build, no render and no migration. The folder that
leaves becomes the last release, so a second rollback goes forward again.

⚠️ The folder of the last release keeps its own env files. If the new
release rotated the deployment key, render the env files again after the
rollback.

## 7. What is proven, and where

| Claim | Proof | Where |
|---|---|---|
| No VM restart, build before switch, no switch on a failed health check, rollback keeps the folder of the last release | `tests/unit/test_gcp_release.py` | CI |
| The order keeps an upstream up for each site at each moment | `bash scripts/aroh/zdr_rehearsal.sh <out>` | Any Linux machine |
| Caddy falls back to the side port, the build, the migrations, the `AROH-*` lines in Cloud Logging | The run of §8 | The test VM |

**The run of 2026-12-16 on the test VM (task 6362).** The release, the
refusal of a broken build and the rollback worked. Each `AROH-SWITCH` line
said `switched` or `refused`. The probe found two gaps:

- Each switch held api requests for about 10 seconds. The active health
  check of §5 is the fix, and a second run on the same day proved it. A
  release and a rollback each showed `failed=0 gaps=0`. The slowest second
  took 1.15 seconds. The release that installed the new Caddyfile had one failed line
  at the Caddy restart, as §4 step 2 says.
- The rollback took 92 seconds, not 30. The candidates start the whole stack
  before the switch.

The account of the run could not write to Cloud Logging
(`IAM_PERMISSION_DENIED`). The `AROH-*` lines are in the output of
`infra.sh` only.

## 8. Prove it on the test VM

Two people, or one person and the fleet. The person who has signed gcloud in
runs the release. Any machine runs the probe, because it only reads.

1. The probe. It reads `api /version`, `app /signin` and `operator /` once a
   second, and writes one line for each second:

   ```bash
   bash scripts/aroh/zdt_probe.sh 34-180-1-64.sslip.io zdt_probe.log 1800
   ```

   To stop it early, make the file `zdt_probe.log.stop`. At the end it writes
   `zdt_probe.log.summary`:

   ```
   ZDT-PROBE lines=<n> failed=<n> gaps=<n> slowest_ms=<n> slow_limit_ms=2000 first_sha=<sha> last_sha=<sha>
   ZDT-SWITCH at=<UTC time> from=<sha> to=<sha>
   ```

   A line fails on a bad code, on a curl error such as a cut body, and when a
   request takes more than 2 seconds. Caddy holds a request for up to 30
   seconds while no upstream is up, so a slow 200 counts as downtime. A gap is
   a step of more than 2 seconds between two lines. The exit code is 0 only when the run has lines,
   `failed=0` and `gaps=0`.

2. In a second terminal: `bash deploy/gcp/infra.sh release <new sha>`. The new
   sha must hold `deploy/gcp/release.sh`, because the VM runs the scripts of
   the sha that it releases.
3. For a broken build, push a branch whose `workbench/control_plane` build
   fails. Run `release` with it. Expect `state=refused`, and the old sha in
   `https://api.<base>/version`.
4. Run `bash deploy/gcp/infra.sh rollback`. Expect `state=switched` with
   `seconds` under 30. The first rollback goes to the adopted folder (§3).
   So open the app pages after it, and sign in. Write down the result. The
   production runbook (§9.3) needs it.
5. Stop the probe. The summary must say `failed=0` and `gaps=0`. It must hold
   one `ZDT-SWITCH` line for each switch. Then read the lines in Cloud Logging:
   `gcloud logging read 'logName:"aroh-release"' --project=<project> --limit=50`.

## 9. Production: `aroh-prod-1`

First, §8 must pass on the test VM. Then Ishaan must approve the production
release on task 6362.

### 9.1 What a person checks once (the operator machine)

The release needs no new VM, no load balancer and no new IAM role for the VM.
The operator account needs the rights that `redeploy` already uses, plus IAP
SSH, a Cloud SQL backup and a log write. Run these on your own machine, as
yourself. They only read:

```bash
ME="$(gcloud config get-value account)"
gcloud projects get-iam-policy aroh-prod --flatten='bindings[].members' \
  --filter="bindings.members:user:$ME" --format='value(bindings.role)'
gcloud compute firewall-rules describe aroh-prod-vpc-allow-iap-ssh --project=aroh-prod \
  --format='value(sourceRanges.list(),allowed[].map().firewall_rule().list(),targetTags.list())'
gcloud compute instances describe aroh-prod-1 --zone=asia-south1-a --project=aroh-prod \
  --format='value(machineType.basename(),status)'
```

The first command passes when it lists `roles/owner`. It also passes when it
lists both `roles/editor` and `roles/iap.tunnelResourceAccessor`. The owner
role, or the editor role, gives the backup (`cloudsql.backupRuns.create`), the
log write, the metadata write and the SSH key in the instance metadata. The
IAP role gives only the tunnel. The VM blocks project SSH keys, so
`gcloud compute ssh` puts your key in the instance metadata.

The second command passes when it shows `35.235.240.0/20`, `tcp:22` and
`prod`.

Only the Google admin grants a role. Ishaan asks. When the operator has
`roles/editor` and no IAP role, the admin runs this one grant:

```bash
gcloud projects add-iam-policy-binding aroh-prod \
  --member="user:<operator email>" --role=roles/iap.tunnelResourceAccessor
```

If the rule does not exist: `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh apply --with-iap-ssh`.
It makes only what is missing.

### 9.2 The release

1. Check out the commit to release. It must hold `deploy/gcp/release.sh`.
2. On any machine, start the probe:
   `bash scripts/aroh/zdt_probe.sh aroh.si zdt_prod.log 3600`.
3. On the operator machine:
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh release <sha>`.
   Step 1 of it takes the Cloud SQL backup and prints `AROH-BACKUP`. That is
   the backup of CLAUDE.md §3a rule 1. Without `status=SUCCESSFUL`, nothing
   changes on the VM.
4. ⚠️ The first release adopts the old layout (§3). Caddy restarts in §4
   step 2 when its file changed. That is the first release, and the first
   release after each change of the Caddyfile. Expect one gap of 1 to 2
   seconds in the probe on such a run. Write it down as expected. Each
   other release must show `failed=0`.
5. Read the output for `AROH-SWITCH ... state=switched` and `AROH-LIVE`.
   Then stop the probe and read its summary.
6. Report on the task, in one comment. Give the act and the box `aroh-prod-1`.
   Give the `AROH-BACKUP` and `AROH-SWITCH` lines. Give the sha of
   `https://api.aroh.si/version` and the probe summary.

### 9.3 When it goes wrong

| What you see | Do this |
|---|---|
| `state=refused` | The old sha serves. ⚠️ The units, Node and the Caddyfile of the refused sha stay installed (step 2 ran). If the refused sha changed a unit file, run `redeploy <live sha>` at a quiet time. Otherwise fix the build, then release again |
| `state=rolled-back` | The new units did not start. The old sha serves. Read `journalctl -u aroh-release-*` on the VM |
| `state=switched`, but the new sha is bad | `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh rollback`. It does no migration. ⚠️ On the FIRST release, the rollback goes to the adopted folder (§3). Use it only when the app-page check of §8 step 4 passed on the test VM. Otherwise use `redeploy <old sha>`, which has the old outage |
| `state=failed-candidates-serve` | The candidates serve. Ask before the next act. The next release refuses until a person stops the candidates |
| The VM does not answer at all | `redeploy <live sha>` restarts the VM and builds it. That is the old path, with its outage |

## 10. Why this design, and not two VMs (task 6362)

Ishaan asked for a deploy with no downtime on 2026-12-16. Two designs fit.

| | (a) On the box: build beside, then switch (this file) | (b) Two VMs behind a load balancer, one at a time |
|---|---|---|
| Downtime | None. Caddy sends each request to the side port while the live units restart. The first release has one gap of about 1 s. A rotation of the app database password and a change of the compose file still need `redeploy` (§4), with its outage | None, when the health check of the load balancer is right |
| Cost a month | Nothing new | About USD 130 for a second `e2-standard-4`, about USD 18 for the forwarding rule, plus the traffic. About USD 150 or more |
| New infra | None | An instance template, a managed instance group, a health check, a backend service, a URL map, an HTTPS proxy with a Google certificate, a global IP, a firewall rule for `35.191.0.0/16` and `130.211.0.0/22`, and new DNS records. All of it is the work of a person |
| New IAM | None | The admin role for the load balancer and the group, for the person who makes it |
| State on the box | `data` moves to `/opt/aroh/shared/data`, and each release links to it. Redis stays in its compose unit | `data` must move off the box first (a bucket), because two VMs do not share a disk. Redis runs on the box in docker compose, so it must move to a shared Redis (Memorystore), at more cost |
| Background loops | The candidate turns off the 4 loops with an off flag. The other loops claim with `FOR UPDATE SKIP LOCKED` | Every loop runs on two VMs all the time. Each loop must be safe to run twice, or run on one VM only |
| Memory | The build and the candidate run beside the live units. The prod box has 16 GB. The test box has 8 GB, so watch it there | Each VM builds alone |
| Built | Yes, PR 4627 | No |

**Migrations (R6), the same in both.** The migrations run once, before the
new code takes traffic, while the old code serves. So each migration must be
an expand step that the old code survives: nullable, with a default, never a
rename in place. A contract step (a drop, a NOT NULL) ships in a later
release, after no live code reads the old shape. A rollback runs no
migration. So the old code meets the new schema, and R6 makes that safe.

**The choice: (a).** It removes the outage now, with no cost, no new infra and
no IAM grant. It is one release path, the one of PR 4627.

(b) also keeps
the site up when a VM fails. But a person must make its infra. It also needs
a move of `data` off the box, and a check of each loop. Take (b) only when Aroh needs a
second VM for load or for failover. Then the switch of (a) still runs on each
VM.
