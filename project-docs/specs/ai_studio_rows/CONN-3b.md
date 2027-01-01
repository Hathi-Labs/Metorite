# CONN-3b

Tier: HIGH

Gate: AGENT-SAFE. After CONN-3. Dark behind `STUDIO_CONNECTION_READS_ORGS`. A flip is the `enforcement-flip` act. No new flag and no migration.

🔨 **BUILT, dark (2027-01-01, task 7475).** Demo: an app that reads in a loop stops with one sentence, and the chat still reads the same API.

The name CONN-3b in this file means task 7475. `integrations_console.md` §3.8.16 uses the same name for other work.

## What

Five repairs of CONN-3, from its security review.

1. **Each app has its own daily share of an API connection.**
2. `API_CONNECTIONS_ORGS` is in `EDGE_FLAGS`, so a flip writes the edge env file too.
3. A text, a number, a boolean or null from an API is an answer, and not a failure.
4. The approval screen shows the kind beside the name of a connection.
5. The approve of an API that the company added shows one warning.

The verifier of CONN-3 found three more gaps, and this slice closes them with tests.

6. The catalog test and the door test use a template with a write, so each holds the class.
7. A flag that goes off inside one call closes that call.
8. The save stays closed while `API_CONNECTIONS_ORGS` is off. Rule 6 of CONN-3 says why.

## The share of an app

**The number is a quarter of the daily budget: 125 for Zoho Books and 1875 for Salesforce.** That is half of the share of one member. `api_egress.app_budget` gives it, for all members of the app together. With the budget of 500 calls of Zoho Books, all members spend 375, one member spends 250, and one app spends 125.

1. **The key** holds the organization, the id of the connection row and the id of the app. Both ids come from the database. So a new version, a new install, another member, a reconnect and another spelling all meet one counter. An app with two connections has two shares, one for each.
2. **The share counts first**, before the minute limit and the two counters of the day. An app past its share then spends nothing that the chat or another app uses.
3. **A call that the minute limit refuses is given back. A call that the day refuses is not.** The call that the day refused took one call of the minute, and the minute is shared with the chat. So each call that passes the minute limit costs the app one call. A loop then stops at the share, also when the day of the member is spent.
   **The bound of a minute refusal.** It needs no count. The limiter refuses only in a minute that is full already, and the next minute starts at zero. So a refused loop takes nothing from others. The share bounds how many times an app passes the minute limit in a day. That is 125 for Zoho Books and 1875 for Salesforce. An app with two connections passes it for each of its two shares.
4. **When Redis does not answer, the read fails closed** with 503, as for each other counter.
5. The app shows: "This app used its part of Zoho Books for today, so try again tomorrow." The code is `api_daily_limit`.

## The warning

A GET can change data at some services. We reviewed the operations of Zoho Books and Salesforce, and nobody of us reviewed those of an added API. So the dialog of the approve shows `addedApiWarning` for an added API only.

The review screen of an added API is API-8a S5 (task 4740), and it is not built. S5 shows the same sentence.

## Known limits

- Two apps that loop can spend the day of one member. Three apps that loop can spend the day of all members. The nightly read keeps its reserve.
- Before an app reaches its share, its loop can fill the minute limit of its member. One member has 60 calls a minute. So 125 calls of Zoho Books fill about two minutes of one member in a day. The 1875 calls of Salesforce fill about 31 minutes.
- All members of an app have one share together. When the day of one member is spent, a loop of that member still spends the share. The app then stops for its other members until the next UTC day.
- A copy of an app is another app. An admin approves its account first.

## FILES

- `apps/services/gateway/gateway/connections/api_egress.py`, `connections/labels.py`
- `apps/services/gateway/gateway/routes/api_connections.py`, `routes/studio/invoke.py`, `routes/studio/connection_read.py`
- `apps/services/gateway/gateway/studio/account_queue.py`
- `scripts/flag_flip.py`, and `deploy/gcp/parity/agent_edge.env` that `scripts/aroh_parity_snapshot.py --edge-only` writes
- `apps/services/gateway/gateway/package_host/viewer.py` (a docstring only)
- `workbench/control_plane/src/lib/studio/realDoor.ts`, `approvalsModel.ts`
- `workbench/control_plane/src/app/studio/approvals/ApprovalDetail.tsx`

## VERIFY

- `uv run pytest tests/unit/test_studio_api_reads.py tests/unit/test_flag_flip.py tests/unit/test_api_call_egress.py tests/unit/test_api_call_limits.py tests/unit/test_aroh_metorite_parity.py`
- `uv run pytest tests/unit/test_studio_api_reads_r8.py` on a real Postgres, with 0 skips
- `npx vitest run src/lib/studio src/app/studio` in `workbench/control_plane`

## Done when

An app that loops stops at its share, also on a day that is spent. From then on it takes nothing of the minute limit or the day of others. Each of the eight points has a test that fails without the change.
