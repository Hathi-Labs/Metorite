# Operator Console

## Purpose
The staff-only, cross-organization customer-management surface (CP-8, spec
`project-docs/specs/customer_console.md` §4.1a / the CP-8 row; D35). A **separate
Next.js app** from `control_plane` — *shares the Customer Console's tables, never
its routes* (D35.2), enforced by the deployment boundary, not a guard.

## Non-negotiables (do not "fix" these — they are recorded decisions)
- **THEMING-EXEMPT (D35.4).** This app is deliberately NOT on the customer
  design system. Do **not** import `workbench/control_plane`'s DESIGN_SYSTEM,
  `@base-ui/react`, the `Icon`/`Button` primitives, the `--cat-*` ramp or the
  conformance suite. "One product, one look" is for surfaces customers see; a
  plain, clean staff UI is correct here. Plain CSS in `src/app/globals.css`.
- **Staff directory is OURS (D35.3).** Auth pins one staff directory, ours —
  the inverse of the customer product's multi-directory rule. Never gate on "any
  org owner": a customer's org-owner is not a platform operator.
  ⛔ **D70 moved the mechanism on 2026-09-01.** We hold no Entra directory.
  `hathilabs.com` is a Google Workspace domain, so the `hd` hosted-domain claim
  replaces the Entra `tid`. `OPERATOR_SIGNIN_PROVIDER` is the switch and it
  defaults to `azure`. The vocabulary lives in
  `customer_console/operators.py`, and `src/lib/identity.ts` holds the console
  half (`signinProvider`, `providerLabel`).
  ⛔ **D71 NARROWED D70.2 on 2026-09-02, and the narrowing is easy to
  over-read.** Email OTP was refused here outright. It is now admitted when
  THREE things hold together: `OPERATOR_ADMISSION_MODE=registry`,
  `OPERATOR_ALLOW_EMAIL_OTP` on, and the operator's own
  `operator.allowed_methods` row permitting it. The owner assigns operators
  Gmail and outside addresses, so a Workspace-only directory cannot describe
  the staff. **The reasoning behind D70.2 still stands.** This console reaches
  every customer organization. So inbox control must never become staff access
  for anybody the owner has not named, and the per-row pin keeps that true.
  ✅ **CP-12j built the code form on 2026-09-02.** `src/lib/otp.ts` decides
  whether to show it. `EmailCodeForm.tsx` runs the two steps against Supabase
  from the BROWSER. That is where the OAuth button already sends people, so
  this app gains no new upstream.
  🔴 **`isPublishableKey` is the fence that makes that safe, and nobody may
  weaken it.** The form receives the anon key as a prop, so rendering it
  publishes that key. The `service_role` key has the same shape and sits one
  line away in the Supabase dashboard. It bypasses row-level security on every
  table. The helper refuses it, refuses `sb_secret_`, and refuses any shape it
  cannot parse. Fence: `src/lib/otp.test.ts` and `login.test.ts`.
  ⚠️ **`OPERATOR_SIGNIN_PROVIDER` lives in TWO env files.** This app reads it,
  and the Customer Console API reads it too. Set it in one only and sign-in
  answers 401 with no message that names the cause. `OPERATOR_SUPABASE_URL` is
  the other two-container value. The table of record is
  `operator_identity_and_access.md` §4.2a, and the owner's copy is H-54.
  ⚠️ **Read an allowlist with `Object.hasOwn`, never with `in`.** `in` walks
  the prototype chain, so `constructor` and `__proto__` passed
  `PROVIDER_LABELS` until 2026-09-01 and read back an `Object.prototype`
  member as the label. Fence: `src/lib/identity.test.ts`.
- **Cross-org reads live ONLY here + on the Console.** No route of the customer
  workbench may reach one. The `GET /orgs` cross-org list is Operator-scheme on
  the Console; this app is its only consumer.

## Structure
- `src/lib/console.ts` — SERVER-ONLY Console client. Holds
  `CUSTOMER_CONSOLE_OPERATOR_TOKEN`; the token goes in the OUTGOING request's
  `Authorization` header and **never** into a browser response. No `use client`
  file may import it (fenced by `console.test.ts`).
- `src/lib/tenantDoor.ts` — SERVER-ONLY gateway operator-door client (CP-2g),
  the ONE sanctioned exception to "Console is the only upstream". It exists
  for exactly one act — destroying an organization's tenant plane after the
  Console holds it at `deleted` — and holds TWO more server credentials
  (`GATEWAY_INTERNAL_TOKEN` + `GATEWAY_OPERATOR_TOKEN`). The same
  `console.test.ts` scan fences both.
  The owner added a second act on 2026-10-15. `removeTenantMember` removes
  one member, or deletes the member permanently.
  `api/operator/members/remove` calls `removeTenantMember`. That route reads
  the caller's rank BEFORE the tenant act, because the gateway door trusts
  our token for every caller. A remove needs `editor`. A delete needs
  `admin`, and an open window when the Console requires one. It also reads
  the registry roster BEFORE the tenant act. The only active owner needs
  `new_owner_email`, which must name another active member (owner decision,
  2026-10-15). A failed roster read refuses with no write. Fence:
  `members/remove/route.test.ts`.
  The owner added a third act on 2026-10-27. `renameTenantOrg` sets the
  org's display name (`customer_console.md` CP-8 "Rename an organization").
  `api/operator/orgs/rename` calls `renameTenantOrg`. That route reads the
  caller's rank BEFORE the tenant act, and a rename needs `editor`. The
  tenant rename goes first. Then the Console rename gets the name that the
  tenant stored. `src/lib/orgRename.ts` holds the rules, and the gateway's
  `clean_display_name` is the one name check. Fence:
  `orgs/rename/route.test.ts`.
  Task 5900 added a fourth act (2026-12-11). `findTenantForm` and
  `closeTenantForm` take ONE public form off the shared forms host
  (`crm_conversational.md` CRM-M10 "The takedown"). The routes
  `api/operator/forms/find`, `state` and `close` call them, and the page is
  `/forms`. Each route reads the caller's rank BEFORE the tenant door, and
  needs `admin`. The Console writes who and why BEFORE the act, and then what
  came of it. A lost answer is never a "no": the route reads the state again.
  `src/lib/formClose.ts` holds the rules. Fences: `forms/close/route.test.ts`
  and `formClose.test.ts`.
  Task 6348 added `addTenantMember`, and task 6438 added `makeTenantOwner`
  (2026-12-22). `api/operator/members/make-owner` calls it, on the Aroh brand
  only. That route reads the caller's rank BEFORE any write, and needs
  `editor`. The Console makes the person a registry owner first. Then the
  gateway adds the tenant `owner` role. `src/lib/makeOwner.ts` holds the
  rules. Fences: `members/make-owner/route.test.ts` and `makeOwner.test.ts`.
  SGN-8 added the seventh act on 2026-12-27 (task 6621,
  `signin_and_joining.md` §4.6). `provisionTenantOrg` makes the company of one
  Console org, and `checkTenantProvision` is its no-write check.
  `api/operator/provision` calls both, behind `OPERATOR_PROVISION_BOTH_PLANES`
  (default OFF). That route reads the caller's rank BEFORE the check, because
  the check tells whether an address is in use. It needs `editor`. After the Console
  write the route always answers 200, because that body holds the only copy of
  the minted key. `src/lib/provision.ts` holds the rules. Fences:
  `provision/route.test.ts` and `provision.test.ts`.
  An eighth gateway act added here is a defect until a spec says otherwise.
  Each of the seven writes goes through `src/lib/operatorTicket.ts` (OPC-ID-6,
  task 6975, `GATEWAY_OPERATOR_TICKET`, default off). Call `askTicket` before
  the first write, and `withTicket` for each try. Ask again for a second try,
  because a ticket works one time. Fence: `api/operator/ticket.routes.test.ts`.
- `src/lib/staff.ts` — the **INTERIM** staff-secret gate
  (`OPERATOR_CONSOLE_STAFF_SECRET`), marked for replacement by staff Entra.
  Fails closed when unset.
- `src/lib/staffLimit.ts`: the limit on wrong staff secrets, and their log lines
  (task 7021). Compare first, and call it only for a wrong secret. A new check of
  the staff cookie goes through `isStaffCookie`, so it leaves a line. Fence:
  `src/app/api/operator/session/route.test.ts`.
- `src/lib/format.ts` — pure display helpers. MRR/prices are integer PAISE and
  are only formatted, never summed (mirrors the customer client's "names no
  price, sums no basket").
- `src/lib/route.ts` / `src/lib/session.ts` — BFF gate + relay helpers, and the
  page-side staff gate.
- `src/app/api/operator/*` — the BFF routes; each gates on staff and relays the
  Console's status + body verbatim (a refusal stays a refusal).
- `src/app/page.tsx` — the customers list. `src/app/customers/[slug]/` — one customer.
  `load.ts` holds its reads. `HeadActs.tsx`, `SeatCount.tsx`, `Keys.tsx` and
  `People.tsx` hold its acts. An act that takes something away goes in
  `src/app/ui/Danger.tsx`, never in a row of people or in the head (task 7049).
  `src/lib/dangerActs.ts` says which role sees it. Fences: `acts.test.ts` and
  `dangerActs.test.ts`. `src/app/forms/` takes a public form down.
  `src/app/login/` — interim sign-in.
- `src/app/login/page.tsx` — **ONE door at a time.** `usesSessions()` picks the
  path, and the gate refuses the interim cookie while `OPERATOR_IDENTITY_ENABLED`
  is on (`operator_identity_and_access.md` §8 done-when 29). So the identity
  path carries a recovery NOTE and never a passphrase form. The note names
  the variable to unset, and it shows only when sign-in is not configured or
  the directory refused the caller. A form there would answer 400 on submit, because
  `POST /api/operator/session` wants a Supabase `access_token`. The button copy
  and the `?provider=` slug both come from `signinProvider()`, so the page can
  never name one directory and link to another. `login/callback/page.tsx` names
  NO provider: it is a client component and cannot read a server-only variable.
  Fence: `src/app/login/login.test.ts`, which walks the returned element tree
  because vitest here is node-env and renders nothing.

## Rules
- Every Console call is server-side, through `src/lib/console.ts`. Never fetch
  the Console from a client component, and never expose the operator token.
- Reuse the Console's existing operator routes; reimplement none of them. The
  new backend surfaces this app consumes are `GET /orgs` + `POST /orgs/purge`
  (on the Console) and the gateway's CP-2g operator door (through
  `src/lib/tenantDoor.ts`, its one permitted use).
  `POST /registry/members/remove` and the gateway's member door joined them on
  2026-10-15 (owner request). They are the roster's Remove and Delete.
  `POST /registry/orgs/rename` and the gateway's rename door joined them on
  2026-10-27 (CP-8). They are the pencil beside the name of the customer.
  `POST /registry/seats/tier` and `POST /registry/seats/tier/cancel` joined them
  on 2026-12-25 (PLN-5b, `seat_plans.md` §11.2). They are "Change tier" and
  "Cancel change" in the roster, and only an org with two or more seat tiers
  shows them. `src/lib/seatTiers.ts` holds the rules and the words. After such a
  write the page reads `GET /billing/summary` again, and it does not reload.
  `POST /catalog/decide/try` joined them on 2026-09-23 (CP-13b). It is the
  "Test" button in the drawer of the Decisions tier on `/ai`, and it never calls the customer door.
  `POST /catalog/transcribe/try` and `POST /catalog/vision/try` joined them on
  2026-11-08 (VOX-4). They are the "Test" buttons of the Speech to
  text tier and the Read images tier. They send a multipart body through
  `callConsoleForm`, and they never call the customer door. `src/lib/voiceTry.ts`
  holds the limits, and `voiceTry.test.ts` reads `main.py` to fence them.
  `GET /admin/usage/people` joined them on 2026-12-28 (USG-1). It gives the
  Usage tab of a customer, in counts only. `src/lib/peopleUse.ts` holds the rules.
  `GET /admin/usage/status` says if the tab is there. Each other tab reads only that.
  ⛔ `GET`/`POST /orgs/apps` and `/apps/connection*` (CP-APP, task 1105) left
  this app on 2026-12-28 (OPC-1). The "Aroh" tab and the "Connect Aroh" page
  are gone. The Console keeps the routes and the tables.
- **The AI pages (OPC-3).** `src/app/ai/` holds the tier table, its drawer and
  the models by vendor. The rules are in `src/lib/`. `tierTable.ts` holds the
  words of a tier row, and `tierSave.ts` holds the one Save. `modelTable.ts`
  holds the vendor rows, and `modelForm.ts` holds the facts of a model. A test
  with the same name fences each one. One Save can send three writes. It names
  the write that failed and the write that landed.
- **The shell and the shared parts (OPC-1).** `src/lib/nav.ts` holds the four
  menu entries, and the menu, the tabs and the quick search read it.
  `src/lib/redirects.json` sends each old address to its new page. `src/app/ui/`
  holds every shared part. `DESIGN.md` §5 lists them, and `nav.test.ts` is the
  fence.
- 🔴 **Every write route has a screen that a person can reach.** The fence is
  `src/lib/writes.test.ts`. It follows what each page uses, so a component that
  is imported and not mounted does not count.
- 🔴 **One console, two brands.** Only the words, the theme layer and the
  sample data differ. A file that reads the brand is on the list in
  `src/lib/parity.test.ts`, with its reason.
- The invocation verbs and their pairing rule live in `src/lib/invocation.ts`.
  It mirrors the Console's `check_invocation_for_task`. Do not write a second
  verb list. `tests/unit/test_operator_console_invocations.py` fails when its
  three constants differ from `catalog.py`. It also fails when
  `NATIVE_PROVIDER` differs from the Console's handler table (CP-13h). That
  map lets the declare form pick the native verb from the model prefix, so
  one vendor's key never goes to another vendor's host.
- Everything server-shaped or rule-shaped is a pure `src/lib/*` module,
  unit-tested; `src/app` is composition.

## Deploy
`operator.metorite.com` serves the console. `deploy/` holds both halves. The
Caddy block is in `deploy/hostinger/caddy/Caddyfile`. The unit is
`deploy/hostinger/acb-operator-console.service`, with its drop-in
`acb-operator-console.service.d/50-hardening.conf` (WS-49 BH-2, 2026-10-09).
`scripts/vps_apply.sh` installs both, and builds and restarts the console on
each deploy. The operator-token env and the staff Google Workspace app stay
OWNER-GATE.

## Verify
`npm run typecheck` (whole app) · `npm run typecheck:lib` (pure lib only) ·
`npm run test` (vitest fences: token-server-side, staff gate, paise formatting).
