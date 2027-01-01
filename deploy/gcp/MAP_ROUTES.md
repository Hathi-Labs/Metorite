# The map routes of Aroh: the runbook (task 7196)

<!-- ste-tier: strict -->

A road route on a map comes from openrouteservice (HeiGIT), a third party.
Ishaan turned it on for every Aroh org on 2026-12-29 (D270).
`project-docs/specs/ai_studio_rows/STU-MAPS.md` (MAPS-2) owns the feature, and this page owns the steps.

## 1. The secret decides

| Secret | Kind | What it holds |
|---|---|---|
| `maps-ors-api-key` | operator, optional | The key of openrouteservice. The full name starts with `aroh-prod-` |

The render reads the secret in each release. No setting has a part in it.
For a missing secret, `infra.sh secrets` names another page. For this secret, use this page.

| The secret | What the render writes | The line in the release output |
|---|---|---|
| Good key | The key, and `MAPS_ROUTE_ORGS=*` | `the map routes are ready` |
| No secret | Two blank lines | `the map routes are off: no secret` |
| Empty, a bad character, or no answer | Two blank lines | `!! the map routes are off` |

The release goes on in all three cases. Never write `MAPS_ROUTE_ORGS` in a conf
file or in a parity overlay. It would then be on with no key.

⚠️ **The render checks the characters only.** With a key that the service
refuses, members see the route button, and each route fails. So step 3 of §2
tests the key first.

A route needs the map tiles too. The parity overlay turns those on.

## 2. Turn it on

Ishaan does the steps in order, on their own computer. Never paste the key into a chat, a task or a file.

1. Approve and publish the line in the Aroh privacy notice. It names
   openrouteservice (HeiGIT) as a processor of the points of a route. HeiGIT keeps
   the points with two decimals, about 1 km, to detect abuse. Its servers are in the EU.
2. Make an account at openrouteservice, and make one key there. Save the key in a password manager.
3. In a checkout of `main`, start `bash`. Run this block alone, and paste the key. The screen shows nothing.

   ```bash
   read -rsp 'Paste the key: ' ORS_KEY; echo
   ```

   Then test one live route. It must end with exit code 0. If it fails, stop here.

   ```bash
   MAPS_ORS_API_KEY="$ORS_KEY" uv run python tests/live/live_maps_route.py; echo "exit $?"
   ```

4. Make the secret, and put the key in it.

   ```bash
   gcloud secrets create aroh-prod-maps-ors-api-key \
     --project=aroh-prod --replication-policy=user-managed --locations=asia-south1 \
     --labels=app=aroh,env=prod
   printf '%s' "$ORS_KEY" | gcloud secrets versions add aroh-prod-maps-ors-api-key \
     --project=aroh-prod --data-file=-
   unset ORS_KEY
   ```

5. Release a NEW commit that holds task 7196 (`RELEASE.md`). A release of the
   live commit renders nothing. The release output must hold the line `the map routes are ready`.
6. Open a map with two places in Aroh, and ask for a route.

## 3. If the release says HTTP 403

The account of the VM cannot read the secret. In `aroh-prod` it reads each
secret through a role on the project, so this is not normal. An agent never gives a role.

```bash
# For a person: the Google admin. SA is the service account of the VM.
gcloud secrets add-iam-policy-binding aroh-prod-maps-ors-api-key \
  --project=aroh-prod --member="serviceAccount:$SA" \
  --role=roles/secretmanager.secretAccessor
```

Then release a new commit again.

## 4. Change the key, or turn the routes off

- **Change the key:** do step 3 of §2 with the new key. Then run the second
  command of step 4 and `unset ORS_KEY`, and release a new commit.
- **Turn the routes off:** disable each version of the secret in Secret Manager,
  and release a new commit. The release output must hold the line
  `!! the map routes are off`.
- **Block the key at once:** delete it at openrouteservice. The service then
  refuses each call, and a new route fails. A route in the cache still shows.

⚠️ **A deleted key does not stop the points.** The gateway still holds the key,
so it still sends the points of some calls. Only a release that turns the routes off stops them.

⚠️ After a change of the key, or after you turn the routes off, do not run
`infra.sh rollback`. It does no render, so it brings back the old key and
`MAPS_ROUTE_ORGS=*`. Release a new commit instead.

All orgs share the quota of the one key (task 7247).

Fence: `tests/unit/test_aroh_map_routes.py`.
