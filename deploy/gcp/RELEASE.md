# A release of the Aroh VM with no downtime (AROH-REL)

<!-- ste-tier: strict -->

**Task:** 6345. **Status:** built 2026-12-15, not yet run on a VM.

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
2. It writes `aroh-ref=<sha>`, so that a later boot deploys the same commit.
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
- An account that may make a Cloud SQL backup and write a log entry.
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
2. `bootstrap.sh`: the units and Caddy, as at a boot. ⚠️ Caddy restarts once,
   on the first release, because its file gets the side ports. That is a
   blip of about 1 s.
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

## 8. Prove it on the test VM

Run each step from your own machine, in the test project only.

1. In one terminal, start the loop. It keeps its log:

   ```bash
   while :; do printf '%s %s\n' "$(date -u +%T)" \
     "$(curl -s -o /dev/null -w '%{http_code} %{time_total}' -m 30 https://app.<base>/signin)"; \
     sleep 1; done | tee zdr_curl.log
   ```

2. In a second terminal: `bash deploy/gcp/infra.sh release <new sha>`.
3. For a broken build, push a branch whose `workbench/control_plane` build
   fails. Run `release` with it. Expect `state=refused`, and the old sha in
   `https://api.<base>/version`.
4. Run `bash deploy/gcp/infra.sh rollback`. Expect `state=switched` with
   `seconds` under 30.
5. Check that the loop log holds no code other than 200. Then read the
   lines in Cloud Logging: `gcloud logging read 'logName:"aroh-release"' --project=<project> --limit=50`.
