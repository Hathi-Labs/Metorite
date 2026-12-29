# Operator Console (CP-8)

The **staff-only, cross-organization** customer-management surface. A **separate
Next.js app** from the customer workbench (D35): it *shares the Customer
Console's tables, never its routes*, and that separation is a deployment
boundary rather than a guard.

**Ships DARK.** Not deployed, no hostname, no Caddy route, no secrets set.
Building it is agent-safe; every go-live step is OWNER-GATE.

## What slice 1 does

- **Customers list** (`/`) — every organization with plan/MRR, seats
  (assigned/purchased), credit balance, lifecycle + subscription status, trial
  expiry. Backed by the Console's `GET /orgs` (§4.1a, added with this app).
- **Customer detail** (`/customers/[slug]`) — the same numbers plus management
  **actions**: activate a subscription (pick a catalog plan, seats, credits,
  bank reference), assign/release seats, add AI credits, suspend/resume.

## How it talks to the Console (BFF)

Every call to the Customer Console goes through a server-side `/api/operator/*`
route (or a server component) that holds `CUSTOMER_CONSOLE_OPERATOR_TOKEN` and
`CUSTOMER_CONSOLE_URL`. **The operator token never reaches the browser** — same
rule as the deployment key. The routes reuse the Console's proven operator API
(`/orgs`, `/billing/summary`, `/billing/catalog`,
`/billing/subscriptions/activate`, `/billing/seats[/release]`, `/credits/grant`,
`/orgs/lifecycle`); this app reimplements none of it.

## Auth

The spec pins **our own Entra staff directory** (D35.3). That staff Entra app is
an **owner dependency not yet set up**, so access is gated behind an **interim
server-side staff secret** (`OPERATOR_CONSOLE_STAFF_SECRET`, marked
`INTERIM — replace with staff Entra, CP-8` in `src/lib/staff.ts`). It fails
closed when unset. A customer's own org-owner is **not** a platform operator —
the gate is platform-staff identity.

## Environment (all OWNER-set at go-live)

| Variable | Purpose |
|---|---|
| `CUSTOMER_CONSOLE_URL` | The Customer Console operator API base URL |
| `CUSTOMER_CONSOLE_OPERATOR_TOKEN` | The staff operator token (server-side only) |
| `OPERATOR_CONSOLE_STAFF_SECRET` | Interim staff gate; replaced by staff Entra |
| `GATEWAY_INTERNAL_URL` | The gateway operator door: the gateway's loopback base URL (e.g. `http://127.0.0.1:8080`) |
| `GATEWAY_INTERNAL_TOKEN` | The gateway operator door: the gateway's ordinary machine bearer (clears its app-level gate) |
| `GATEWAY_OPERATOR_TOKEN` | The gateway operator door: its own credential (`X-Operator-Token`) |
| `GATEWAY_OPERATOR_TICKET` | `off` (the default), `report` or `require`. Each write of the gateway door then goes with a ticket for one named person (OPC-ID-6). The gateway needs the same value. Set `report` first |
| `OPERATOR_CONSOLE_ORIGIN` | The public address of this console. Each sign-in link comes from it |
| `OPERATOR_IDENTITY_ENABLED` | A flag, default OFF. On: a person signs in with a name. The last step of the flip |
| `OPERATOR_PASSPHRASE_FALLBACK` | A flag, default OFF. On: the staff secret stays a second door. Set it before the flag above |
| `OPERATOR_SIGNIN_PROVIDER`, `OPERATOR_TOKEN_SOURCE`, `OPERATOR_GOOGLE_CLIENT_ID` | The door of the named sign-in. The Customer Console needs the same values |
| `OPERATOR_GOOGLE_CLIENT_SECRET`, `OPERATOR_GOOGLE_HD` | The secret of the Google client, and a hint for the account list |
| `OPERATOR_PROVISION_BOTH_PLANES` | A flag, default OFF. On (`1`, `true`, `yes` or `on`): "New customer" also makes the company in the app, and the People tab shows who joined and who waits (SGN-8). "Before the flag goes on" below lists what it needs |

`deploy/hostinger/operator_console.env.example` names the sign-in values for the
Hostinger box. On Aroh, the `AROH_OPERATOR_*` settings of `deploy/gcp/infra.sh`
render them (task 6968). A correct staff secret clears an old session cookie,
because the gate reads that cookie first.

The three `GATEWAY_*` variables arm the acts of the gateway operator door
(`src/lib/tenantDoor.ts`): the tenant purge from the DangerPanel, member
removal, rename, the form takedown, and, on the Aroh brand, the membership
that "Assign seat" makes (task 6348). They also arm the company that "New
customer" makes, when its flag is on. All server-side only (fenced by
`console.test.ts`). Unset, each act fails CLOSED with a 503.

**Before the flag `OPERATOR_PROVISION_BOTH_PLANES` goes on**, check each of these:

1. The three `GATEWAY_*` values are set in this app.
2. The gateway of that box names `organization_provision` in
   `GATEWAY_OPERATOR_ACTS`.
3. The deployment key of that box (`CUSTOMER_CONSOLE_DEPLOYMENT_KEY` on the
   gateway) holds the `provision` capability.

If one is missing, each create for that box stops and changes nothing.

Set `OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL` too. With no label, each create
writes the billing registry only, and the answer says so.

## Verify

```bash
npm install
npm run typecheck        # whole app (needs the Next deps)
npm run typecheck:lib    # pure lib only (typescript + @types/node)
npm run test             # vitest — the token-server-side, staff-gate, format fences
```

## Owner follow-ups (go-live is OWNER-GATE)

1. Stand up the **staff Entra app** and replace the interim secret gate.
2. **Deploy** the app and wire its **hostname** + Caddy route.
3. Set `CUSTOMER_CONSOLE_OPERATOR_TOKEN` + `CUSTOMER_CONSOLE_URL` in its env.

## Deferred to later CP-8 slices

Payment reconciliation queue (NULL-`order_id` + capture-after-terminal
`payment_event` rows), the nightly seat/subscription drift job, invoice
rendering.
