# A release of the Aroh VM with no downtime (AROH-REL)

<!-- ste-tier: strict -->

**Tasks:** 6345 (the build) and 6362 (the probe, the choice of design, the
production runbook). **Status:** built 2026-12-15, not yet run on a VM.
§10 says why this design and not two VMs.

`infra.sh redeploy <sha>` restarts the whole VM. The site is down for 10 to 15
minutes. `infra.sh release <sha>` builds the new commit beside the live one,
then switches. It never restarts the VM.

At the end of a redeploy, api does not answer for about 50 s more. The boot
starts the units, and then `deploy.sh` restarts the gateway with no
candidate (prod, 17 Dec). This adds to the outage of the reset, and a release
never has it. The decision of task 6378 (17 Dec): no fix. Use `release`.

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
   from the `AROH-LIVE` line. A later boot then deploys the sha that serves.
3. It runs `deploy/gcp/release.sh` on the VM as a transient unit, through
   `remote_release.sh`. The channel is `AROH_RELEASE_VIA`. On production it
   is `metadata`: the ops agent of the VM takes the request, and no SSH runs
   (§11). On the test stack the default is `ssh`, over IAP. A dropped session
   does not stop the release.
4. It copies each `AROH-*` line of the VM to Cloud Logging, log `aroh-release`.

`rollback` runs `release.sh rollback`.

After each `release` or `rollback`, `infra.sh` reads the live folder from the
VM and writes `aroh-ref` for it. A boot then deploys the commit that serves,
never a refused one. A release that did not switch also puts the root clone
back.

## 2. What you need first

- An account that may make a Cloud SQL backup and write a log entry
  (`roles/logging.logWriter`). Without that role, `infra.sh` prints
  `could not write to Cloud Logging` and goes on.
- With `AROH_RELEASE_VIA=metadata` (production): the project rights of §11.
  You need no SSH, no IAP role and no OS Login role.
- With `AROH_RELEASE_VIA=ssh` (the test default): the firewall rule for SSH
  from IAP (`infra.sh apply --with-iap-ssh`) and your own SSH identity.
- Never use a key or a sign-in of the owner.

## 3. The layout on the VM

| Path | What it is |
|---|---|
| `/opt/acb/app` | A symlink to the live release. Each unit and Caddy name this path |
| `/opt/aroh/releases/<sha>` | One clone at one commit, with its own `.env` files, `.venv`, `node_modules` and `.next` |
| `/opt/aroh/previous` | A symlink to the release before the live one |
| `/opt/aroh/shared/data` | The `data` folder. Each release links to it |
| `/opt/aroh/shared/maps` | The street map file and its stamp. `deploy.sh` step 6b places it (task 6441, `docs/street_map.md` "Aroh") |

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
2. `bootstrap.sh`: Caddy and the packages, as at a boot. It installs no
   unit. It keeps the unit files of the new sha in
   `/usr/local/lib/aroh/units/<sha>`. Each live unit gets the files of its
   own folder when it starts in the switch. So a refusal or a rollback
   keeps the unit files of the code that runs (task 6378).
   ⚠️ The first release with this change saves the units installed then
   as the set of the live sha. Check that no release was refused before it. ⚠️ Caddy restarts when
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

⚠️ For the same reason, a rollback brings back the old
`TEAM_CHATS_OFF_ORGS`. A company that support closed since then opens again.
It also brings back the old `BC_CONNECTOR_ORGS`, so an org that you took out opens again.
Check it with `infra.sh flags` (`docs/team_chats_runbook.md` §4).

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
  before the switch. The users see no downtime: the live units serve until
  the candidates are healthy. The decision of task 6378 (17 Dec): keep it.
  A warm copy of the last release would cut it to about 10 s. It costs about
  2 GB of RAM. The simplest release path wins until Aroh is live.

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

⚠️ **No step on `aroh-prod-1` uses SSH (task 6362).** The VM has OS Login,
and the operator is an account outside the organization of `aroh-prod`. SSH
would need an organization role. So production uses the ops channel of §11,
which needs project rights only:

| Right | For |
|---|---|
| `compute.instances.setMetadata` | the request, the startup script and `aroh-ref` |
| `compute.instances.getGuestAttributes` | the state, the live sha and the AROH-* lines |
| `compute.instances.getSerialPortOutput` | each output line of the run |
| `compute.instances.reset` | the one bootstrap of §9.4, and `redeploy` |
| `cloudsql.backupRuns.create` | the backup before each release |

Check the VM and its agent. These commands only read:

```bash
gcloud compute instances describe aroh-prod-1 --zone=asia-south1-a --project=aroh-prod \
  --format='value(machineType.basename(),status)'
gcloud compute instances get-guest-attributes aroh-prod-1 --zone=asia-south1-a \
  --project=aroh-prod --query-path=aroh-release/
```

The second command shows `agent  ready <version> <time>` when the agent runs.
When it shows nothing, do §9.4 once.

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
| `state=refused` | The old sha serves, with its own unit files: step 2 only stores the units of the new sha (task 6378). ⚠️ Node and the Caddyfile of the refused sha stay installed (step 2 ran). Fix the build, then release again. When the log says `change record:`, read `CHANGE_RECORD.md` first |
| `state=rolled-back` | The new units did not start. The old sha serves. Read the lines of the run in the serial port: `gcloud compute instances get-serial-port-output aroh-prod-1 --zone=asia-south1-a --project=aroh-prod --port=1 \| grep 'aroh-release\['`, and run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh status` |
| `state=switched`, but the new sha is bad | `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh rollback`. It does no migration. ⚠️ On the FIRST release, the rollback goes to the adopted folder (§3). Use it only when the app-page check of §8 step 4 passed on the test VM. Otherwise use `redeploy <old sha>`, which has the old outage |
| `state=failed-candidates-serve` | The candidates serve. Ask before the next act. The next release refuses until a person stops the candidates |
| The VM does not answer at all | `redeploy <live sha>` restarts the VM and builds it. That is the old path, with its outage |

### 9.4 The one bootstrap of the ops agent (once for each VM)

The agent comes with a boot of a commit that has it. After that, each release
installs the newest agent, and the agent restarts itself between two runs. So
this bootstrap runs ONCE for each VM. It has the old outage of about 10
minutes. Post on the task 15 minutes before it.

1. Take a backup, and check that it says `SUCCESSFUL`:
   `gcloud sql backups create --instance=aroh-sql-prod --project=aroh-prod --description="aroh bootstrap <sha>"`,
   then `gcloud sql backups list --instance=aroh-sql-prod --project=aroh-prod --limit=1`.
2. Start the probe of §9.2 step 2.
3. Run the redeploy with the newest sha of main:
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh redeploy <sha>`. It writes `aroh-ref`, `enable-guest-attributes=TRUE` and the startup
   script, and then it resets the VM.
4. Wait until `https://api.aroh.si/version` gives the new sha. Then check
   the agent with the second command of §9.1.
5. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh status`. Report the
   backup id, the sha of `/version`, the probe summary and the agent line.

### 9.5 Turn the sign-in landing on or off (task 6733)

`AROH_SIGNIN_LANDING` in the conf file is the setting. The owner of Aroh
approves the flip. Only a render reads the setting, so `configure` alone
changes nothing on the box until the next boot, which renders again.

`AROH_SEAT_WAITING` goes with it (task 6956). It renders `SEAT_WAITING_ORGS`, so
a member with no free seat sees the waiting card. `infra.sh` refuses the landing
without it. The flip release must hold SGN-7, its
migration 866 and both settings in its `render_env.sh` (tasks 6733 and 6956).

⚠️ The live release BEFORE the flip must know both settings, or neither. Check
`deploy/gcp/render_env.sh` at the live sha for `aroh-signin-landing` and
`aroh-seat-waiting`. A release that knows only the first one renders the landing
alone at a boot between `configure` and the switch, or after a rollback. If it
knows only the first one, release this file's commit first, with both off.

⚠️ Write `AROH_CONF=gcp.prod.conf` in each command. Without it, the command
acts on the test VM. Use a checkout of the newest main: `configure` writes the
whole conf file and `startup.sh`, not one key.
When the flip ships from a release branch, use the checkout of that branch until
its conf pull request is on main. A `configure` from main writes both keys `off`
until then.

**Before `on`, each of these must hold:**

1. The report ends with `CLEAN`, and its `BOX` line shows the right number of
   aliases: `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh report signin_landing`.
2. The Entra app sends `xms_edov`. One real token shows it as the JSON value
   `true`, with no quotes. The landing refuses `"1"`, `"true"` and `1`. The report cannot
   check this claim. Without it, the landing refuses each Microsoft sign-in.
3. The last release printed `AROH-CC-KEY ... state=armed`. When an `AROH-CC-AI`
   line shows `skipped` above 0, those people have a second company. Step 1 counts them.
   After a run with a wrong org key, an operator first deletes the rows that it added.

**On:**

1. Set `AROH_SEAT_WAITING=on` and `AROH_SIGNIN_LANDING=on` in `gcp.prod.conf`,
   with a pull request. `test_aroh_signin_landing_flag.py` and
   `test_aroh_seat_waiting_setting.py` name the boxes that have them on.
2. Write the metadata: `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <live sha>`.
3. Release a NEW commit at once, with no restart of the VM before it. If the
   release is refused, do steps 3 and 4 of "Off" with the sha that serves. A release of the live sha stops with
   `state=unchanged` before the render, so it does not change the flag. Keep
   the sha of its `AROH-SWITCH from=` line: that folder has the flag off.
4. Check that this release printed `AROH-CC-KEY ... state=armed`. If not, the
   render kept the landing off.
5. Read `SIGNIN_LANDING_ENABLED` and `SEAT_WAITING_ORGS` in the output of
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags`. It shows the
   gateway side. After a sign-in, a `signin.landed` line proves both sides:
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh logs 30m acb-gateway`.

**Off, at once and with no outage:**

1. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh rollback` **ONCE**.
   ⚠️ A second rollback goes back to the folder with the landing on. Do this
   only while the folder from before the flip is the one that a rollback takes.
2. Read the new `AROH-LIVE` line. Its sha must be the sha from before the flip.
3. Set `AROH_SIGNIN_LANDING=off` in `gcp.prod.conf`, set `AROH_SEAT_WAITING=off`
   too, and run
   `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <sha of step 2>`.
   With the sha of the flip release, the next boot deploys that release again.
   Do this at once: until then, a boot can turn the landing on again. The card
   goes off too, because no sign-in clears its list with the landing off.
4. Merge the `off` edit. Without it, the next `configure` writes `on` again.
   Change the two tests of "On" step 1 in the same pull request, or pr-check fails.

When a rollback does not fit, do step 3 with the live sha, merge the edit, and
release a new commit. This is slower: it takes a backup and does a full build.

If the flip release printed `minted=1`, the folder from before the flip has a
revoked key. Sign-in works there, because the old path does not call the
Console. AI and the seat pages do not work until the next release.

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

## 11. The ops channel of an Aroh VM, with no SSH (task 6362)

`infra.sh` and the VM talk through the Compute API only:

1. `infra.sh` writes the request as the metadata key `aroh-release-request`.
   It is JSON: `id`, `cmd`, `sha`, `backup`, `at` and `by`.
2. On the VM, `aroh-ops-agent.service` long-polls that key. It checks
   each field with `release_request.py`: the allow-list of commands, the
   patterns, and an age under 15 minutes. It runs each id once.
3. The agent runs the command as root. Each output line goes to serial port 1
   as `aroh-release[<id>]: ...`. The state, the live sha and the AROH-* lines
   go to the guest attributes `aroh-release/*`.
4. `infra.sh` follows the serial port and the guest attributes until the
   state says `done`. It prints the lines and copies the AROH-* lines to Cloud
   Logging. Then `aroh-ref` follows the live sha.

| Command | What it does |
|---|---|
| `infra.sh release <sha>` | The backup, then the release of §4 |
| `infra.sh rollback` | The rollback of §6 |
| `infra.sh status` | The live sha, the units, the disk, the memory and the last AROH-* lines (guest attribute `aroh-ops/status`) |
| `infra.sh logs <since> [unit]` | The allow-listed events of one unit since `30m`, `6h` or up to `7d` (default `acb-gateway`). Only their numbers and a few plain words. Rows on serial port 2 (task 6365) |
| `infra.sh sql <template>` | One fixed read-only query of `deploy/gcp/ops_sql/`: `agent_run_timings` or `agent_run_summary`. Rows on serial port 2 (task 6365) |
| `infra.sh report <name>` | One fixed read-only report of the live release: `signin_landing` (`project-docs/specs/signin_and_joining.md` §4.8). It prints counts for each org id, and no address. `ops_report.sh` drops each line of another form. Rows on serial port 2 (task 6733) |
| `infra.sh restart <unit>` | Restart one live `acb-*` unit, then wait for its health URL. It refuses while a release or its candidates run. The line `AROH-RESTART` on port 2 gives the state (task 6366) |
| `infra.sh flags` | The flag names of the app `.env`, each with `on`, `off`, `all` or `n=<count>`. Then the fixed list of Console settings in `ops_console_flags.py`, each with `on` or `off`. `OPERATOR_CUSTOMER_SCOPE` can also say `report` or `enforce`. It reads the env files, not the running services. Read-only, and it never prints a value (tasks 6366 and 7073) |

⚠️ **`restart` stops the unit for its start time.** A restart of `acb-gateway`
ends the chat runs in flight, and api answers 502 for 10 to 25 s. Use a
release when you can. Report each production restart with its line.

`flags` flips nothing. A flip stays OWNER-GATE, by `docs/flag_reload.md`.

`logs` keeps only the events of `ops_logs.py`, which are the events of the
Metorite eval. A field that lists names, such as `servers` or `tools`, leaves
only its count and its sum, because a tenant chooses those names. Of each event it keeps the fields with a number. It also keeps
a few named fields, such as `model` and `tier`, when the value is one plain word. An address, an id of a person and free text never
pass. The line `mcp.call` (task 7226) is one tool call of a connected system. It keeps the
outcome, the ms, the kind, the source, the HTTP status, the rows, `more=yes` for a part, and the reason code of a refusal.
`outcome=stopped` is a call that ended with its run, such as when the member pressed Stop. A write can still be done. `outcome=ok` with no `rows` does not prove an answer: a held chat, or the step or spend limit of one answer, prints so too. It names only
a tool of our own connector program. The tool of another server prints as `tool=other`, except when it has the same name as one of ours, such as `status`. `sql` runs as `acb`, with only the `PG*` names of the app `.env`, in a
read-only session and a `BEGIN READ ONLY` block.

`agent_run` has FORCE row level security, so the
script binds each organization in turn. A row shows the ordinal of its organization, never its id or name. A new query is a new file in
`ops_sql/` and a new name in `release_request.py`, in a reviewed pull request.

Each command writes an `AROH-OPS` line, with its id, command, operator, phase
and rc, to the journal and to the serial port. The audit log of `setMetadata`
names the Google account.

⚠️ **Project viewers read the serial port and the guest attributes.** So the
agent sends each byte through one filter. It replaces each e-mail address,
each token, and each value of a key with a name such as `SECRET`, `TOKEN` or
`PASSWORD`. The agent reads no `.env` file and prints no environment.
`tests/unit/test_aroh_release_agent.py` is the fence. It runs the real agent
against a fake metadata server, and it fails when an address, a token or a
secret value comes out.

**Why it adds no privilege.** A person who may write the instance metadata
already has root on the VM, through `startup-script` and a reset. The agent
takes only the commands of its allow-list.

`logs` and `sql` end after 300 s. `sql` sends at most 3000 lines for all the
organizations together, then the line `AROH-SQL-TRUNCATED`. Each one reaches the VM with an ordinary
release, because the release installs the new agent. No second bootstrap is
needed.
