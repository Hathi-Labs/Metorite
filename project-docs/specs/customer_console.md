# Customer Console — the subscription, seat and AI-metering engine (WS-31)

> **Dated 2026-11-11, Aroh (D143 and D204.11).** Aroh is not a separate app. Task 2611 removes the Aroh seat kind from the Console. Read the Aroh text in this spec (lines 37 to 40 and 1994 to 2100) as history.

*(Authored 2026-08-12 as the "Platform Control Plane"; renamed **Customer
Console** by **D41**, 2026-08-18 — file was `platform_control_plane.md`. The
path/env/package mapping is in D41.1.)*

🆕 **The join by domain (SGN-4b, task 6945) is BUILT, dark, on branch
`sgn-4b-console-join` (2026-12-27).** It is the one exception to R11: a
deployment key names the org. "The join by domain" in §6 is the contract.

🆕 **"Make owner" (task 6438, AROH-OPS) is BUILT on branch `aroh-make-owner`
(2026-12-22).** An operator makes a member of an Aroh company an owner, on the
Console and in the app. The gateway act is opt-in. The block after the task
6348 block is the contract.

🆕 **A stopped stream has its own fault, `client_left` (task 3638), BUILT on
branch `mt-931e347d-stopped-stream` (2026-12-26).** Console migration 046 adds
the code. CP-4b done-when 3 holds the rule, and it has no flag.

🆕 **CP-13 MINTED 2026-09-23 (D75): the `decide` task.** TypeSafe's Jev serves
fast typed decisions through a new `POST /v1/decide` door. The Operator Console
comes first, and the app layer follows. CP-13a to CP-13d are BUILT and on
main. CP-13d is the `decide` tool for every MAF agent. The facade and the tool
are dark behind `DECIDE_ENABLED`.
CP-13h, Jev through the AI/ML API reseller, is BUILT on branch `cp13-aimlapi`
(2026-09-24). CP-13e to CP-13g are SPEC ONLY. **§6A.14** is the contract.

🆕 **§6A.17d, the tier window read, is BUILT on branch
`ctx1-tier-window-5883` (task 5883, 2026-12-10).** `POST /v1/tiers/windows`
tells a box the live chat chain of each tier and the least window over it. It
has no flag, and it bills nothing. **§6A.17d** is the contract.

🆕 **CP-EMB, the embedding door, is BUILT on branch `console-embed-door`
(2026-10-17).** `POST /v1/embeddings` serves `tier-embed` on the AI/ML API
account, and `kb_index` moves onto it. Migration 037 seeds the binding.
**§6A.16** is the contract.

🆕 **§4.3a is BUILT on branch `ai-call-attribution` (2026-10-10).** A
background model call names its feature on the usage report, as
`email.rule_match`. It has no flag, because it changes metadata only.

🆕 **§6A.15 DSML is BUILT and live, with no flag (2026-10-15).** The Router
turns DeepSeek's text tool calls into real tool calls. #851 added it, #1027
made the stream linear, and #1047 found a long closing tag that a delta cut.
On 2026-10-17 the marker became tolerant of other bars and spaces, and
DeepSeek V3's token format became a region that never runs.

🆕 **Member removal by an operator or an admin: BUILT on branch
`member-remove` (2026-10-15, owner request).** The backend, the operator
console surface and the control-plane roster change are all built. The
amendment under CP-2g's non-goals holds the contract. When the removal takes
the last registry owner, the acting admin inherits (P1-b, the owner's
decision of 2026-10-15).

🆕 **The Aroh app for an organization: BUILT on branch
`mt-7d3489fd-aroh-seats` (2026-10-30, Metorite task 1105), not merged.** The
operator gives an org Aroh with N seats, and "Connect Aroh" pushes the Aroh box
key to the hub. Migration 038. The block "CP-APP · The Aroh app for an
organization", under the CP-8 block in §6, holds the contract.

🆕 **Org rename on both planes: BUILT on branch `org-rename` (2026-10-27,
owner request), not merged.** One rename sets the tenant display name and the
Console name. The block "CP-8 · Rename an organization", under the CP-8 ticket
in §6, holds the contract.

**Status:** ◐ **CP-0 · CP-1 · CP-2 · CP-2a · CP-2b · CP-3 · CP-4 BUILT · 🆕 **CP-10 MINTED 2026-08-26 (D56) — the operator
model-management plane; CP-5 is re-scoped as its removal half · 🆕 **CP-11 MINTED
2026-08-26 (D57)** — the SERVING HOP, the first-caller ticket §6 (d) has waited for
since 2026-08-18. ⭐ **§6A** is CP-10's refactor inventory; ⭐ **§6B** is CP-11's.
**Order: CP-10 s1 → CP-11 → the rest of CP-10** (D57.5). ✅ Credit ASSIGNMENT from the
Operator Console already works end to end — §6B.1, do not rebuild it** · CP-2d
SLICES 1+2 of 2 BUILT (slice 1 2026-08-22 — passwordless email OTP via Resend,
the Auth.js provider + `EMAIL_OTP_ENABLED` flag, DARK; **slice 2 2026-08-23 — the
Auth.js DB adapter (tenant-plane migration 186 `auth_email_otp_token`,
RLS-EXEMPT), the gateway-side token routes with the server-side rate limit, the
`session: { strategy: "jwt" }` pin, the `/signin/code` entry page, and
`EMAIL_OTP_ADAPTER_READY = true` — OTP is now ARMED BY THE FLAG, still DARK
because the flag and the key are unset everywhere**; the RESEND_API_KEY secret +
the live flag flip are OWNER-GATE; **slice 2 REVIEWED and REPAIRED 2026-08-23
(round 1) on one P0, two P1s, one P2 and four accuracy findings — the adapter is
now STATELESS-TRANSPARENT rather than "minimal" (the five-method shape would
have taken Google and Microsoft sign-in down on the flag flip,
`callback/index.js:56-62`), the OTP identifier is canonical at both browser write
sites and echoed as requested, the send budget is enforced by an atomic slot
claim rather than an in-flight exclusion, and the consume statement takes exactly
one row**; **slice 2 RE-REVIEWED and REPAIRED 2026-08-23 (round 2) on three
findings — (P1) the `/signin/code` fallback arm was UNUSABLE, because `known`
derived from the live input and `"a"` canonicalises to `"a"`, so the first
keystroke unmounted the field being typed into; the decision is now the pure
`codeEntryState` helper keyed on the mount-time stash ALONE. (P2) the burst's one
mailed code could be CLOBBERED by the send loser's token leg — `Promise.all`
cancels nothing, so refusing the mail did not refuse the write — and the claim
now carries the winner's hash while `record_token` is first-writer-wins, so the
row's hash at mail time is the slot winner's under every interleaving. (P2) the
`updateUser` trap's fence is now STRUCTURAL (an identity comparison against the
exported constant-null implementation) rather than a three-address value
check**) · CP-2c
SLICES 1+2+3+4 of 4 BUILT (slice 1 2026-08-19 — the deployment-key provision arm;
slice 2 2026-08-20 — the gateway `POST /signup/provision` route + the
Console-provision client; slice 3 2026-08-20 — the `signIn` callback
self-serve-signup "limbo" branch (zero-org-only, keyed on the gateway's additive
`signup_eligible` signal), BUILD+TEST only; slice 4 2026-08-20 — the `/signup`
form UI + its `/api/signup` Next hop, BUILD+TEST only; **AMENDED 2026-08-24 by
WS-29 MT-1f slice 1 — done-when 4a, the `ReservedSlug` refusal (owner ruling B7,
a live-defect fix: `api`/`app`/`www` were registrable through the public form),
and done-when 8a, `/signup` with no session redirects to `/signin`; **repair round
1 the same day** — the reserved set extended additively to 21 labels, 8a re-worded
to name `currentIdentity()` and its defence-in-depth motivation**; **AMENDED AGAIN
2026-08-24, onboarding UX (owner directive: "take a customer step by step … the
side panel will confuse the customer")** — `/signin` + `/signup` render CHROMELESS
(`isChromeless` in `lib/nav.ts`, the AppShell early-return; fenced in `nav.test.ts`
incl. a segment-not-prefix pin and a no-pane-is-chromeless sweep), the Sidebar
returns `null` for a signed-in org-less member (the D51 chooser is full-screen),
the signup card carries a three-step narration (email verified ✓ with the session
address → company details → start) — narration, not new mechanism: verification
already precedes the page — and the post-create redirect lands `/?welcome=new-org`,
arming the one-time `WelcomeDialog` (the ONE Modal primitive) that names
Settings → Organization as where the team gets invited) · CP-2e BUILT 2026-08-20
(the signup Console-mirror reconciler — build + R8 fence; RUN/deploy/key/flag
owner-gated) · **CP-2f MINTED + BUILT 2026-08-24** (the Console member-write door
— `POST /registry/members` on the `member_admin` capability, plus D50.3's
`invited→active` promotion in the deployment resolve arm; **no migration**, the
`001` CHECK already carries `invited`. Dark by construction: no live key holds
the capability. Grant/deploy/live-write owner-gated) · **CP-2g MINTED + BUILT
2026-08-24** (organization offboarding end to end: Console `POST /orgs/purge`
reachable only in `deleted`, gateway operator door
`DELETE /internal/operator/organizations/{slug}` on `GATEWAY_OPERATOR_TOKEN`
— 503 ship-dark — driving `acb_auth.offboard`'s single cascade DELETE, and
the operator console's cancel/delete edges + type-the-slug DangerPanel;
env + live-purge owner-gated) · **CP-2h MINTED 2026-08-24, SLICE 1 of 5 BUILT
2026-08-24** (seat-assignment UX, both personas — §6's CP-2h section; D-SEAT-1…7
recorded on the owner's instruction 2026-08-24. **Slice 1 = the D-SEAT-4 reroute
and it is BUILT**: the Console's deployment-key seat READ
`POST /registry/seats/overview` on the existing `seat_admin` capability
(composing `SeatsView`'s grid and `MembersView`'s roster — no new SQL, no second
seat vocabulary, no migration), `acb_auth.seat_overview_on_console`, the gateway
`GET /seats/overview`, the ONE new `/api/org/seats` READ hop (the writes stay on
the pre-existing gateway-backed `/api/billing/seats/{assign,release}` pair), and
`SeatsTab.tsx` swung onto them — so the customer Seats tab works on a SHARED
deployment with NO per-org env **for an admin who is `owner|admin` in the Console
registry AND whose email holds a membership in exactly ONE organization placed on
that box**. Repair round 1, 2026-08-24: the read's 403 and multi-org 409 were
rendering as "the seat plane did not answer" — a refusal drawn as an outage, for
what is in fact most admins — and a byte-identical twin write pair was deleted.
**The honest residual belongs to slice 2**: a person who JOINED two organizations
is permanently 409. An invitation alone no longer does that (task 7052, the dated
note in CP-2b). Slices 2-5 remain: **the SESSION-org thread (slice 2, which fixes
the 409 and the registry-vs-tenant org mismatch)**,
the waiting card, Awaiting-seat, the blocked count, buy-more-files-a-request, and
remove-releases/suspend-does-not. Still DARK
by construction — no live key holds `seat_admin`; granting it and landing the
deployment key/URL are OWNER-GATE §8 gates 7/8) · CP-6
mechanism BUILT (refusals ship OFF) · CP-8 SLICES 1+2 BUILT 2026-08-22 (the
Operator Console — slice 1 the live customer-management surface, slice 2
provision-a-new-customer create-only; a SEPARATE Next.js app
`workbench/operator_console/`, DARK; deploy + operator-token env + staff Entra
owner-gated) · CP-9 SUBSTRATE HALF BUILT** —
**CP-9's substrate half BUILT 2026-08-18**, the same day it was minted and
twice audited: migration `007_payments.sql`, `customer_console/payments.py`
(the seam, the order state machine, integer paise, the one `fulfil`),
`lifecycle.can_pay`, `credits.LEDGER_REASONS`, six routes, and **WS-30 SC-4g
(i)–(v) server-side** — then **INDEPENDENTLY VERIFIED, FAILED on two blocking
findings, REPAIRED, then ADVERSARIALLY REVIEWED and REPAIRED AGAIN on a P0 and
two P2s (2026-08-19)**: **115** tests in
`tests/unit/test_customer_console_payments.py` against a real Postgres 16,
**0 skipped**, every load-bearing fence shown red first.

**§6 item (j) — the MANUAL / bank-transfer activation
(`POST /billing/subscriptions/activate`) BUILT 2026-08-21 (`cc-manual-activate`)**:
the Operator-only offline twin of `payments.fulfil` — `org_subscription`
`provider='manual'` + the paid seat grant + an optional `manual`-reason credit,
one transaction over the existing store seams (no new seam), refusing **409** on
an org that already holds an active subscription (the double-grant guard). The
check-then-grant is serialised by an org-keyed advisory lock
(`store.lock_org_activation`, the seat/discount-cap idiom), so the one-grant
guarantee holds under CONCURRENCY, not merely for a sequential repeat — a real
two-thread race is the fence (`test_two_concurrent_activations_grant_exactly_once`,
red-first without the lock). Suite **145/145** against a real Postgres 16, 0
skipped; the authz 401 mutation-proved.
Ships **DARK** — the Console deploys nowhere, and both the operator token and
issuing it stay **OWNER-GATE** (§8). `credits.LEDGER_REASONS` grew one member
(`manual`); no migration.

**CP-8 SLICE 1 BUILT 2026-08-22 (`cp-8-operator-console`) — the Operator
Console's live customer-management surface.** Two halves, both DARK. **Backend:**
the §4.1a cross-org read `GET /orgs` (`store.cross_org_summary` + `OrgListView`),
the one read that spans organizations — Operator-only (a `cc_live_` customer key
is 401), returning per company its plan/seat grid (folded through the ONE
`seat_counts` vocabulary, byte-identical to `GET /billing/summary`), credit
balance, lifecycle + subscription status, trial expiry, and MRR (paise, the one
`payments.paise` denomination, **zero unless the subscription is active** — an
agent-proposed default, D16/D17). No new seam, no migration.
`tests/unit/test_customer_console_operator_list.py` — R8 against a real Postgres
16, **0 skipped**, joined to §7's command block and `pr-check.yml`'s skip-guard
(Console hand-list 7 → 8) in this same change. **App:** a SEPARATE Next.js app
`workbench/operator_console/` (D35 — its own package.json/build, NOT a route in
the customer workbench; theming-exempt per D35.4), with a customers list + a
customer-detail surface wiring the management ACTIONS (activate subscription,
grant seats, add AI credits, suspend/resume) through **server-side BFF routes**
that hold `CUSTOMER_CONSOLE_OPERATOR_TOKEN` + `CUSTOMER_CONSOLE_URL` — the token
NEVER reaches the browser. Staff auth is gated behind an **interim server-side
staff secret** (`OPERATOR_CONSOLE_STAFF_SECRET`, clearly marked); the staff
Entra directory (D35.3) is an OWNER dependency, not built. **DEFERRED to later
CP-8 slices:** the payment-reconciliation queue (NULL-`order_id` +
capture-after-terminal `payment_event` rows), the nightly seat/subscription
drift job, invoice rendering. **OWNER-GATE go-live:** deploy the app, wire a
hostname/Caddy route, set the operator token in its env, stand up the staff
Entra app.

◐ **Updated 2026-12-15, task 6336 (built on branch
`aroh-signup-6336-mt-ef2fc8be`, not merged): two changes to CP-2c and
§6(k).** A refused sign-up now leaves no tenant org, and a Console 409 answers
`SlugTaken`. The sign-in resolve no longer inserts a membership. It writes only
for an `active` or `invited` member, and it repairs a missing shadow row only
for an `app_user` of that org. The dated notes at CP-2c done-when 5 and at
§6(k) give the detail.

**CP-2c (the self-serve signup flow — the form over CP-2a's API) MINTED
2026-08-19 (D46, owner directive); CP-2d (passwordless email OTP via Resend)
MINTED + FIRST SLICE BUILT 2026-08-22 (owner directive) — the provider + flag
(`EMAIL_OTP_ENABLED`) ship DARK; the DB-adapter + code-entry-page prerequisites
are named-deferred and the two runtime flips are OWNER-GATE.** CP-2c's hard
dependency —
MT-1j slice 4 (`saas_multitenancy.md` §11), the Console↔tenant seam it
orchestrates — is **✅ MET on the operator arm as of 2026-08-19**: the
`org_placement` write and the `provision_local_organization` seam both ship.
◐ **CP-2c SLICE 1 BUILT 2026-08-19 — the deployment-key provision arm**
(done-when 6 + 8's Console half): a key holding `{resolve, provision}`
provisions an organization onto itself, one holding only `{resolve}` is refused
403 and the refusal is logged, and the D46.6-item-1 amendment landed with it
(`deployment_label` → `str | None`, both arms' rules in the handler, operator
missing-label **422→400**, slice 4's no-inference fence amended red-first).
Zero migrations, zero new engine sites; 409 passed / 0 skipped; six mutations
killed. ◐ **CP-2c SLICE 2 BUILT 2026-08-20 — the gateway `POST /signup/provision`
route + the Console-provision client** (done-when 2–5): a NEW
`access.membership_of(email)` tenant read (beside slice 7's `org_owner_of`); the
route mounted in `gateway/main.py` mirroring `routes/signin.py`'s posture
(BFF-internal bearer, session-email-only, IDENTITY-ONLY — never binds a tenant);
the two-plane orchestration **tenant plane FIRST** (step 0 read-only pre-flight
`membership_of` → `AlreadyMember` / `org_owner_of` → `SlugTaken`; step 1 the
hard one-email-one-org guard, its two typed raises the TOCTOU backstop mapped to
the same two codes; step 2 the Console deployment-key arm, which cannot
permanently refuse a fresh tenant-born slug so only transient failures →
`ConsoleUnavailable`); the flag `SELF_SERVE_SIGNUP_ENABLED` minted as a GATEWAY
settings field (exact-`"true"`, default OFF → `SignupDisabled`); slug shape
validated at the route (`MissingSlug`/`InvalidSlug` 400s, a DNS-label-safe
`fullmatch` — agent-proposed default, D16/D17); GST validated at the route
(`MissingState`/`InvalidGstin` 400s) and threaded to the Console org row; the
Console-provision client added to `acb_auth.console_resolve` (the ONE Console
httpx client) and `test_console_dependency_boundary.py`'s allow-list grown from
ONE importer to EXACTLY TWO (`signin.py` + `signup.py`). Zero migrations, zero
new engine sites; **39 route tests / 97 in the verify set, 0 skipped on both
ladders**; every auth/tenancy clause mutation-proved (drop the flag →
`SignupDisabled` red; trust a body email → the R11 400 red; map the wrong
exception → the code red; skip `org_owner_of` + uncaught step-1 raise → the
`SlugTaken` path red; drop the slug shape gate → a blank slug returns the false
`ConsoleUnavailable`/a spaced slug 200-admits, red). ◐ **CP-2c SLICE 3 BUILT
2026-08-20 — the `signIn` callback self-serve-signup "limbo" branch, NARROWED to
zero-org-only after a P1 security review** (done-when 7 / §6(j) row vii): under
`SELF_SERVE_SIGNUP_ENABLED === "true"` (Next-side env) the callback admits an
org-less session ONLY for the genuinely org-less person, keyed on the gateway's
new load-bearing `signup_eligible` signal (True for the zero-org
`console-empty` outcome ALONE), so the ordinary redirect lands them where
`/signup` is reachable; caches nothing (the callback writes no cache, the
gateway's zero-org `invalidate` still fires); flag unset/any-other-value → row
iv verbatim, byte-identical to today. ⚠️ **The funnel does NOT key on the
`AccessDenied` code** — a SUSPENDED/non-paying org (`console-refused`,
`cache-dead`) and a seat-capped one (`console-error`) carry that code too and
must KEEP being refused, since registry suspension is enforced only at the
resolve door; keying on the code would readmit a non-paying customer. **The
repair DOES touch the gateway, additively** — `console_resolve.py`
(`ResolveDecision.signup_eligible`, set True on the zero-org return alone),
`gateway/routes/signin.py` (passes it through) and
`test_deployment_resolve_cache.py` (R8 fence that the three suspended/seat-cap
outcomes are `signup_eligible=False` against the LIVE DB) all changed;
`console_resolve.py` still reads NO signup flag and the admit decision stays the
callback's. Build+test only; the live `SELF_SERVE_SIGNUP_ENABLED` flip stays §8
gate 8. Zero migrations, zero new engine sites; source-regex pins in
`signin.test.ts` (positive trigger + negative no-`AccessDenied`-key pin) plus the
R8 suspended→False assertions. ◐ **CP-2c SLICE 4 BUILT 2026-08-20 — the
`/signup` form UI** (done-when 1 + done-when 4's client half; BUILD+TEST only,
dark). A NEW Next route `workbench/control_plane/src/app/signup/` mirroring
`signin/`: a server `page.tsx` (`export const dynamic = "force-dynamic"`,
providers derived from the one `configuredProviders` seam) that REDIRECTS to
`/signin` when `SELF_SERVE_SIGNUP_ENABLED` is not exactly `"true"` (redirect, NOT
a 404 — audit B4a) and otherwise renders a dark client form (org display name ·
slug · registered state required · GSTIN optional), rendering the outcome codes
through the ONE `errorCopy` seam (`signInErrorMessage` — no duplicated copy).
Because the gateway's `POST /signup/provision` is BFF-internal-bearer and
session-email-only, the form POSTs to a NEW `/api/signup` Next hop
(`src/app/api/signup/route.ts`) that attaches the acting identity through the one
door (`lib/gateway.ts` — `requireIdentity` + `gatewayHeaders`, mints no bearer of
its own) and forwards ONLY `{slug, display_name, registered_state, gstin}` —
never `email`/`org`/`deployment_label` (R11; the owner is the session email,
resolved server-side, and the gateway 400s those as `InvalidBody`). The slug and
GSTIN regexes are mirrored client-side as advisory UX (`signup.py` stays the
fence); the state list is an agent-proposed default (D16/D17). Design-system
primitives only (`Input`/`Select`/`Button`/`Icon`, semantic tokens —
conformance-clean, theme-switch-ready). Zero migrations, zero new engine sites;
source-regex fence `src/app/signup/signup.test.ts` (both flag positions + the
three `errorCopy` codes + the hop's forbidden-key drop, shown red-first) and the
behavioural `tests/unit/test_signup_provision_route.py` unchanged and green. **The
full self-serve signup flow now exists in code, dark.** **Issuing or widening a
REAL deployment key stays §8 gate 7; flipping `SELF_SERVE_SIGNUP_ENABLED` live is
§8 gate 8; the Console is still deployed nowhere.** ◐ **CP-2e — the out-of-band
Console-mirror reconciler that closes CP-2c done-when 5's named un-metered-org
gap — is BUILT 2026-08-20 (this file's CP-2e ticket; build + R8 fence).** The
owner-decided mechanism is a SWEEP plus the new `organization.console_mirrored_at`
marker (with `gstin`/`billing_state` persisted tenant-side so the sweep can
re-drive faithfully — they lived nowhere on the tenant plane before): the
`reconcile` function (`acb_auth.console_resolve`), the tenant migration
(`181_signup_console_mirror.sql`), the signup step-1 GST-profile write + step-2
marker write (`acb_common.provisioning` seam), the `scripts/reconcile_console_mirror.py`
CLI, and the R8 fence (`tests/unit/test_signup_reconciler.py`, both ladders, 0
skips) are BUILT, dark. RUNNING the sweep against a live Console is owner-gated
(§8 gates 2 + 8): `is_wired()` is False until then, so the CLI is a logged no-op.
The code is built where the acts are the agent's; the acts that go live are the
owner's.

⚠️ **The 2026-08-19 review round, because its P0 was a money-losing defect that
all 110 tests were green over.** **P0 — a failed payment ATTEMPT permanently
bricked the ORDER.** One Razorpay order accepts many attempts until one
captures, but `payment.failed` transitioned the order to `failed`, which is
terminal — so the retry the customer made inside the same Checkout arrived, the
capture succeeded, and `fulfil` refused: **₹1,416 taken, zero grants, a false
`payments.already_fulfilled` info line, and a 200 that stopped Razorpay
retrying**. Repaired in both halves: **(a)** a failed attempt is recorded and
logged and transitions nothing (9.5; `failed` keeps its place on 9.2's graph
with **no writer**, for a surface-half customer cancel), and **(b)** the single
`except TransitionRefused` arm is split on the order's status — `captured` keeps
the benign info line, **anything else is an ERROR** carrying the amount and both
provider identifiers, which is the same class as
`payments.webhook_unknown_order` and is now owned by **CP-8** alongside the
NULL-`order_id` receipts. **P2-1** — the redeem-attempt log sat *below*
`_verified_code`, so the "measured attempt rate" 9.3(6) defers the rate-limit
decision to was **zero under probing**; it now runs first, prefix-only.
**P2-2** — a non-ASCII byte in `x-razorpay-signature` reached
`hmac.compare_digest(str, str)` and raised `TypeError`, i.e. an unhandled
**500** on the one route with no bearer token; the comparison is over bytes.
Five new fences, each shown red against `5acad0c1` first, including a structural
`test_no_code_path_drives_an_order_to_failed` (mutation-proved). Three further
findings are recorded rather than fixed (§6 CP-9).

**The five findings of the 2026-08-19 verification round and
where each is answered** (every behavioural probe had passed; these are fence,
doc and severity defects): **F1** — clause 2's parametric transition test
asserted nothing for the ten non-terminal source pairs, so three off-graph edges
were fenced nowhere; it now compares all 25 against a transcribed graph and the
clause carries its mark (done-when 2) · **F2** *(blocking)* — the replaced
provider order was recorded as *"the harmless orphan direction"* and **the
orphan has a PAID direction**: a capture with no matching order is money
received with nothing granted, restated in both specs, given an owner in **CP-8**
and an `ERROR`-level alert in the code (§6 CP-9 decision 2) · **F4** — the
declared `METERING_EXEMPTION` deviation is now an owner-ratification item (§9
item 6) rather than an agent's standing amendment to §9.3(4) · **F5** — the
transitive walk's **depth** was unfenced (narrowing it to one hop left all 105
green); two fences now feed it graphs whose answer is known and non-empty ·
**F7** — the allow-listed pair licenses the whole subtree under
`payments.fulfil`, so that subtree's writer set is contents-pinned (§9.3(4)).
Its **surface half
remains held back** (SC-4a's UI and its two write proxies, the operator
code-issue surface, the invoice document, the four-item flip set), and **no
Razorpay account exists or may be created by an agent** — the whole seam runs
against a fake provider carrying the real HMAC signer, so **SC-4g clause 2's
test-mode capture rehearsal is NOT met and is not claimed**. Three build-time
decisions no clause named — including **a declared deviation from 9.3(4)'s
"exactly one edge"**, forced by CP-6's pre-existing metering draw on the
org-key Router route — are recorded in the CP-9 ticket rather than in a commit
message. · **CP-2b BUILT 2026-08-18 (both
halves)**, the deployment half landing the same day the Console half did, after
two audit rounds (B1–B7 + two drift items, then B-a…B-g + one mis-anchor) whose
answers are in §6(d)–(k) — **271** Customer Console tests against a real
Postgres 16 per R8 (219 + the **52** of `test_customer_console_resolve.py`),
plus **50** in `test_deployment_resolve_cache.py` against a real **tenant**
Postgres, **4** database-free structural fences in
`test_console_dependency_boundary.py` and **7** in
`test_signin_resolve_route.py` · CP-3 was **rejected by independent
verification once** and rebuilt (see its ticket) ·
**CP-5 ✅ BUILT 2026-08-27** (the customer's model picker is deleted) ·
**CP-7 ◐ SLICE 1 BUILT 2026-08-28** — the two spend READS. The cap ENGINE
stays unwired, because the member identity it would rest on is a request
header (**H-73**) · CP-8 spec only ·
**⚠️ THE MIGRATION LADDER AND THE §6A SECTIONS, REFRESHED 2026-08-30.**
`infra/customer_console/` holds **001–019** on this branch. The next free
number is **020**. ⚠️ **§8.1 (slice 5) of `ai_metering_and_analytics.md`
claims 020**, and a sibling branch builds it. Re-check at merge (R1). R1 also
says an agent lists the directory at build time. `014` is
the vendor price feed plus `feed_sync_log` (§6A.11). `015` is `tier_catalog`,
`tier_rate_card`, the eleven-tier slate and the `video` and `music` task rows
(§6A.12, D67). `016` adds `tier_catalog.task` (D68). `017` adds `credit_price`,
the rupee side of H-42 (§6A.13). `018` adds the credit-reference unique index.
`019` adds the six columns for per-unit vendor cost (§6A.11a).
Four §6A sections carry the 2026-08-30 work. They are **§6A.11** the vendor
feed, **§6A.11a** the per-unit vendor costs, **§6A.12** tier pricing and the
slate, and **§6A.13** the credit's own price.
**§6A.11a is BUILT, 2026-08-31.** It holds the per-unit vendor costs (H-78).
Clauses 5, 6 and 7 landed on 2026-08-31, beside clauses 1 to 4 and clause 8.
The projection in the feed read does the one conversion. The profile write
passes the price through, and the board reads the profile. ⚠️ The
sentence further down that reads *"the ladder is 001–007 … the next free number
is 008"* was true on 2026-08-18. This line supersedes it. ·
**CP-4b (streaming pass-through) ✅ BUILT 2026-08-27** — it carried the
half of CP-4's done-when that was never met (`stream: true` returned 501).
The 501 and its two fences are gone, and CP-4's ✅ now stands whole ·
**CP-9 (the `payment_provider` seam — Razorpay) MINTED 2026-08-18, spec only.**
It is the ticket **three documents already cited and nobody had written**: §2's
non-goal, `work_plan.md` §6(b) and §3 D35.5/D42.1 all pointed at **CP-8** for
payments, and CP-8 is the **Operator Console and reconciliation**. The seam
existed in neither code nor ticket — a repo-wide search on 2026-08-18 returned
one hit, `org_subscription.provider CHECK (…'razorpay'…)`
(`001_customer_console.sql:163`). All four citations are corrected in the same
change. CP-9 answers the question that blocked WS-30's checkout dispatch —
**a customer-authenticated write path into a service whose customer key is
read-only by design** — with **no fifth auth scheme**: the org key gains exactly
two writes that cannot move value (§6 CP-9 §9.3), value moves only on a
signature-verified webhook or an operator-issued code, and the CP-3 fence class
widens to *"no org-key route writes an entitlement or ledger row"*. One
code-derived correction rides with it: `can_use_ai` is the **wrong** lifecycle
gate for paying (`auth.py:217` shuts the door on exactly the `suspended`
customer who needs to pay), so `lifecycle.OrgCapabilities` gains `can_pay` —
in the **one** state machine, never a second frozenset ·
**CP-9 was then RE-AUDITED for dispatch and returned GO-NARROWED with nine
blocking doc corrections (B1–B9) + six nits — all answered 2026-08-18 in this
same file and in `subscription_console.md`, still spec-only, no code touched.**
The four that changed the design rather than the wording: **B1** — redeem
**does** grant when a verified code brings the total to 0, and 9.3(4)'s fence is
transitive with **one** carve-out allow-listed by name (as minted, the fence was
red by construction and an implementer would have narrowed it — the CP-6 failure
mode) · **B4** — the ₹0-vs-paid equivalence fence was **unsatisfiable** ("only
the reference differs" is false against `gen_random_uuid()` ids and `now()`
defaults); it now names the carrier (`seat_grant.reason`), the excluded field
*classes*, and the one difference that is **expected and asserted** ·
**B6** — nothing could read an order back, so SC-4a's *"a failed payment says
so"* was unbuildable; `GET /billing/orders/{id}` and `GET /billing/orders` are
minted in 9.3a · **B8** — duplicate-safety was attributed to
`provider_event_id`, but Razorpay sends **different** event ids for one capture;
the money guard is the terminal-state rule, and the event-id key is transport
dedup. The narrowed dispatchable slice (substrate half) and the held-back
surface half are written into §6's sequencing note ·
**§6's held-back list gained TWO ENTRIES on 2026-08-19**, from WS-30 SC-4a's own
NO-GO dispatch audit and recorded here because both are **this service's** to
answer: **(e)** the browser→provider **hand-off** (`SC-4h`, jointly owned) —
`create_order` returns no payment link, the seam is two methods, and browser
Checkout's `key_id` + `order_id` are exposed by no route, `OrderView` being
pinned to an exact 14-name set; and **(f)** a small **customer-key read of the
priced `plan_catalog`**, without which SC-4a's launch done-when 1 has no data
source. Both were named so the next WS-31 slice would not have to rediscover
them — and **(f) is now ✅ BUILT, 2026-08-19**: `GET /billing/catalog` on the
`can_pay` door, active rows only, integer paise through the one
`payments.paise`, two red-first fences, **no migration**, carried by **done-when
18**. The suite is **117** against a real Postgres 16, **0 skipped**; the
ten-suite Console block **395**. **(e) stays held back** — it needs a
capability decision and the owner-gated Razorpay account · **(g) is now ✅ BUILT,
2026-08-20 (WS-31 `ws-31-seats-mvp`)** — a customer-key **seats read**
(`GET /me/seats`, `can_pay` door), item (g) / done-when 19, so the post-signup
MVP's seat grid (`subscription_console.md` SC-1a) has a customer-reachable
source: the ONE shared `_seat_grid(conn, org_id)` helper (extracted from
`billing_summary`'s plan loop; both routes now call it) with the org id from
`caller.organization_id`, the four counts folded from `store.seat_rows` through
`seats.seat_counts` (no second SQL, no recompute), a `SeatsView`/`SeatPlanView`
pair mirroring the catalog pair, two red-first R8 fences, **no migration**. The
suite is now **119** against a real Postgres 16, **0 skipped**. The seat WRITES
stay owner-gated (§8 gate 4) · **(h) is now ◐ BUILT 2026-08-21 (WS-31
`ws-31-seat-assign`)** — the write-side twin of (g): a
**customer-authenticated seat WRITE** on a new deployment-key `seat_admin`
capability door (console-authoritative — org from placement∩membership, actor
`org_membership.role`/`status` read on the resolved pair, no oversubscription via
self-serve), reusing the `deployment_or_operator` seam and the operator
`assign_seat` composition (no fork, no second seat SQL), **no migration**. Endpoint
+ door + **seven** red-first R8 fences (`TestTheSeatAdminWrite`) green against a
real Postgres 16, 0 skipped; ships dark (no live key carries `seat_admin`). The
live write against a real customer org and adding `seat_admin` to a real key stay
owner-gated (§8 gate 4 / gate 8); the "manage seats" SURFACE is WS-30's. See §6
item (h) and §9 residual 7 (the surface transport) · **(i) is now ✅ BUILT
2026-08-21 (WS-31 `ws-31-members-read`)** — the customer
**member-list read** the manage-seats surface (SC-2b) needs to pick WHOM to seat:
`GET /me/members`, the exact sibling of item (g)'s seats read (org-key `can_pay`
door), returning `email · role · status` per member from the ONE new
membership-list read `store.org_members` (the `org_membership ⋈ user_identity`
join idiom), org-scoped by `caller.organization_id`, two red-first R8 fences on
item (f)/(g)'s suite, **no migration**. Member EMAILS are PII → rides item (g)'s
"any signed-in member" hardening ticket; per-member seat summary DEFERRED;
admin-gating the roster recorded as an owner-overrulable alternative. Carried by
done-when 20; a separate agent built it and an independent audit validated the
clause first. See §6 item (i) ·
⚠️ **CP-2b's deployment half then FAILED independent verification on one
blocking finding, F1, and was REPAIRED the same day (2026-08-18).** The
ship-dark guarantee was false in the half-configured case — the `signIn`
callback gated on `CUSTOMER_CONSOLE_URL` alone while `is_wired()` requires that
*and* the deployment key, and `CUSTOMER_CONSOLE_URL` is already set on any
Console-connected box for the billing surface, so the hop would have armed
itself at merge and refused sign-ins during ordinary deploy windows. The repair
is a **dedicated Next-side flag, `CUSTOMER_CONSOLE_RESOLVE_ENABLED`, default
unset = OFF**, which the callback now gates on alone (§6(f)/§6(g); flipping it
on a live deployment joins §8 gate 7). Every other acceptance probe passed. ·
⚠️ **The repaired half was then REVIEWED ADVERSARIALLY and came back
REQUEST-CHANGES on five defects — all five REPAIRED 2026-08-18, each shown red
first.** They are recorded here because four of them are in the *failure*
semantics, which is the part of this ticket nobody exercises until an incident:
- **F5 (P0) — a half-provisioned gateway SILENTLY ADMITTED.**
  `resolve_for_signin` fails open when `is_wired()` is false (correct for the
  module: that is what ships dark means) and `POST /signin/resolve` passed the
  answer through. The two switches sit in **different containers with different
  env files**, so "Next flag on, gateway env empty" is the ordinary topology —
  every sign-in admitted, no seat allocated, nothing asked, and **no log line at
  all**. The route now checks `is_wired()` itself and refuses with
  `ConsoleUnavailable`, logging `signin.resolve_unwired` at error. Fence:
  `tests/unit/test_signin_resolve_route.py` (**new** — nothing tested the route
  at all, which is how this survived).
  ✅ **This also closes finding F4**, raised by the same verification round: the
  header sentence below (*"gateway env half-filled → refuses"*) was **false**
  whenever the gateway was reachable, because the box answered `admit: true`.
  It is true now, and it is true by construction rather than by intention —
  re-verified 2026-08-18 against the route, not against this paragraph.
- **P1-1 — a Console 5xx or 401 showed the WRONG refusal.** Everything that was
  not 200/403 mapped to `AccessDenied`, so an nginx 502 told cache-fresh users
  *"your account isn't authorized"* and a rotated `cc_depl_` key told every user
  of every tenant the same — while the identical outage over a closed port
  degraded gracefully. 5xx/401/408/429 now take the unreachable path (§6(j) row
  v narrowed accordingly).
- **P1-2 — a 403 wrote a PERSON fact onto an ORG row and locked out every
  member, permanently.** The dead-state short-circuit outranked every freshness
  bound at any age forever, and the only thing that could clear it was a 200 it
  prevented from being requested; recovery was a manual `UPDATE` on the tenant
  database. It is now bounded by `MAX_STALENESS` — self-healing within 24h, and
  still fail-closed while the Console is unreachable.
- **P1-3 — an org MOVE left a live admission behind.** The unprovisioned-slug
  branch returned before `_forget_others`, so a person moved to an org placed
  here but not yet bootstrapped was admitted back into the org they LEFT for up
  to 24h on the next outage.
- **P2 — `_age_seconds`'s `max(0.0, …)` floor was documented fail-closed and was
  fail-open**: a record stamped in the future read as maximally fresh. Age is
  honest now, with a **measured** 60s skew tolerance (the tenant container's
  `now()` runs 0.40 s ahead of the app process, so a hard zero floor turns the
  read-through cache off entirely).
Two review notes were taken in the same round: the refusal code is
`encodeURIComponent`-ed into `/signin?error=`, and the R8 fixture disposes the
engine it strands on setup. ·
✅ **CP-2b is BUILT on both sides of the wire (2026-08-18), and the split is
still the thing to understand.** The **Customer Console side**: the fourth auth
scheme (`cc_depl_…`, capability set exactly `{resolve}` *as CP-2b shipped it —
`provision` exists beside it since CP-2c slice 1, 2026-08-19, per-capability
enforced, issuance still gate 7*, `auth.py`), migration
`006_deployment_key.sql`, `POST /registry/resolve` answering **two schemes with
two shapes** chosen by the credential (`main.py`), and — added with the
deployment half — the per-organization **`capabilities` block** computed by the
one `lifecycle.capabilities_of()` at `main.py:771` (`_capability_block`), on the
deployment arm alone. The **deployment side**: `packages/acb_auth/acb_auth/
console_resolve.py` (the client, the read-through cache, `invalidate()`, the
projection read/write), its ONE caller
`apps/services/gateway/gateway/routes/signin.py` (`POST /signin/resolve`), the
four settings fields, the **new `signIn` callback** in
`workbench/control_plane/src/auth.ts` with the two refusal codes in
`errorCopy.ts`, and tenant migration **`177_console_resolve_projection.sql`**
(`org_membership.resolved_at`, `organization.registry_status`,
`organization.registry_capabilities`; number taken by listing `infra/postgres/`
at build time per R1 — the next free number is now **178**).
**Every done-when clause is met**; 8, 10 and 12 were split per half by the
audits and both halves of each are now closed. *The seat cap is consulted by
the product*: the box asks before admitting anybody.
**The whole path SHIPS DARK, and each side has its OWN switch** *(rewritten
2026-08-18 — repair of finding **F1**; the previous sentence claimed one
guarantee for two halves that did not have the same one)*:
- **Next side** — the `signIn` callback gates on **`CUSTOMER_CONSOLE_RESOLVE_ENABLED`
  alone**, default unset = OFF. Anything but the exact string `"true"` returns
  `true` before doing anything at all: no fetch, no latency, no new failure
  mode, **regardless of what `CUSTOMER_CONSOLE_URL` is set to** — that variable
  keeps serving the billing surface and is not read by the callback at all.
- **Gateway side** — `console_resolve.is_wired()` still requires **both**
  `CUSTOMER_CONSOLE_URL` and `CUSTOMER_CONSOLE_DEPLOYMENT_KEY`, and with either
  unset `resolve_for_signin` admits without a call, a query or a write.

Four fences pin it: `test_half_configured_is_not_wired` and
`test_an_unwired_deployment_admits_without_asking_anything` (Python), and
`signin.test.ts`'s *"is inert until `CUSTOMER_CONSOLE_RESOLVE_ENABLED` is
exactly `true`"* plus *"does not arm itself off `CUSTOMER_CONSOLE_URL` (F1)"*.
**Flag ON is a claim that the box is wired, so it fails CLOSED like one:** every
transport or provisioning failure — the gateway unreachable during a deploy
window, or the gateway's own env half-filled — refuses with
`ConsoleUnavailable`. A deployment that says it is wired while half-provisioned
is a provisioning error, and silently admitting there would give back exactly
the fail-open posture CP-0 removed.
⚠️ **That sentence was FALSE until 2026-08-18 (finding F4, closed with F5's
repair).** With the flag on and the gateway *reachable* but its own env empty,
`POST /signin/resolve` answered `admit: true` and the BFF admitted — the
half-provisioned case was the one case that did **not** refuse. What makes it
true is a check in the **route**, not in the module: reaching `/signin/resolve`
at all means somebody declared the box wired, so an unwired box refuses there
(`signin.resolve_unwired`, error level). The module's own unwired branch still
admits, deliberately, because ship-dark is a statement about a box nobody
configured — and that split is exactly what F5 was: two true statements one hop
apart, composing into a false one. Fence:
`tests/unit/test_signin_resolve_route.py`.
Issuing a real `cc_depl_` key, writing
either gateway variable into a live deployment's env, **or flipping
`CUSTOMER_CONSOLE_RESOLVE_ENABLED` on a live deployment**, remains 🔴
**OWNER-GATE** (§8 gate 7).
*(The deployment half was audited for dispatch twice on 2026-08-18 — NO-GO on
B1–B7 plus two status-drift items, then GO-NARROWED on B-a…B-g plus one
mis-anchor. All fifteen are answered in §6(d)–(k) and in the clauses, as
agent-proposed defaults the owner may overrule (D16/D17), and all fifteen are
built as answered.)*
⚠️ **One thing was decided during the build that no clause named, recorded here
rather than in a commit message: what the box does with the Console's `409` at
the seat cap.** §6(j)'s table has four outcomes and the 409 is a fifth. It is
handled as a **refusal that caches nothing**, carrying **`AccessDenied`** — at
the cap the person genuinely holds no seat and *"ask your admin"* is exactly the
remedy — and **no third refusal code was minted**, because the ticket names two
and a third is the owner's call rather than a build's. Fence:
`test_a_seat_cap_refusal_fails_closed_and_caches_nothing`. Agent-proposed
default, owner may overrule (D16/D17).
⚠️ **The amended ticket was then RE-AUDITED the same day and came back
GO-NARROWED on seven further blockers B-a…B-g plus one mis-anchor — all eight
answered 2026-08-18 in §6(g)/(i)/(j)/(k) and in clauses 5/6/7/8/11/12, again as
agent-proposed defaults (D16/D17).** What a reader must carry away from that
round, because each one changes what gets built: the tenant-side CI database
answers to **`TENANT_LADDER_DATABASE_URL`** and **never** to `DATABASE_URL`,
which would arm two existing tenant-coverage tests that fail by construction in
this job (§6(i)(2)) · the box branches on the **resolve OUTCOME** (200-with-one /
403 / 200-with-many / 200-with-none), never on a lifecycle string, and
`capabilities.sign_in` is **always `true` in a 200 body** — clause 6's dead-state
rule and clause 12's fence had been written against an input the shipped Console
cannot produce (§6(j)) · the projection write's join key is the **org SLUG**,
because the Console's `organization_id` is a UUID in a different database
(§6(k)), and that answer adds a **third** projection column,
`organization.registry_capabilities` · the internal-token residual in clause 11
is **one credential, not two**. Its earlier
re-audit history, kept because it is what made the ticket
dispatchable — **five blocking corrections C1–C5 landed 2026-08-18**:
the freshness bound was restated honestly as a **pair** (TTL while the Console is
reachable, `MAX_STALENESS` while it is not) with a cached **dead state** applying
immediately at any freshness (clauses 6/7) · seat allocation is fenced to the
**sign-in path only** with the residual internal-token blast radius recorded as a
named accepted risk (clause 11) · clause 1's exempt route set is now **exact**
(`/health` plus FastAPI's four doc routes) · the deployment-key **response schema
is specified in full and carries no `role`**, and §5.2's code block no longer
documents the forbidden shape (clause 12) · **multi-org sign-in fails closed**
with honest copy, allocating nothing (clause 9) · plus C6 housekeeping: migration
159's projection named the **cache of record**, `cc_org_status` renamed and moved
off `tenant_placement` to `organization.registry_status` (D15 — placement is
placement), the R6 no-default choice argued rather than cited, §7's R8 line
refreshed ·
two acceptance clauses are annotated rather than struck: **CP-2a's step-kill
test is OWED** and **CP-1 clause 3 was unmeetable as written** (both dated
2026-08-18 in §6) · **where it runs is an open owner decision —
[`customer_console_infrastructure.md`](customer_console_infrastructure.md)** ·
**Date:** 2026-08-18 · **verified against code 2026-08-18 by WS-31 CP-6 audit**
— the four §3.4 tables (`usage_event`, `credit_ledger`, `model_rate_card`,
`usage_rollup`) and the rest of the commercial substrate all exist today in
`infra/customer_console/001_customer_console.sql`; the ladder is 001–**007**
(`006_deployment_key.sql` taken by CP-2b's Console half, `007_payments.sql` by
CP-9's substrate half on 2026-08-18) and the next free number is **008** — R1
says list the directory at build time and re-check at merge rather than
trusting this sentence. ⚠️ **`main.py` line anchors below
moved again with CP-2b** (`resolve` gained a second scheme and two helper
functions); re-derive them at dispatch. *(The previous header's "repo-wide grep: zero
hits … none of the commercial substrate exists" was true at authoring on
2026-08-12 and false from CP-1 onward; likewise "CP-2 … spec only" — CP-2 is
**✅ BUILT**: `main.py:1283` `GET /billing/summary`, `:1315` `POST /billing/seats`,
`:1355` release *(three anchors re-measured 2026-08-20 on `ws-31-seats-mvp` from
`:603`/`:635`/`:675` — they drifted ~680 lines as CP-9/CP-2c/CP-2e landed; match
by handler name, not by number)*, pinned by `test_customer_console_seats.py:59`
(409 + buy-more, never an auto-upgrade), `test_customer_console_api.py:142`
(the cap over HTTP) and `test_customer_console_sql.py:183,217` (the partial
unique index and the cap against a real database). Line anchors re-derived
2026-08-18 **after** CP-6's edits to `main.py`; re-verify at dispatch.)*
· **Owner:** WS-31 (this spec) ·
**Decisions:** **D32** (work_plan.md §3, 2026-08-12 — eight calls, owner-directed
in session). D15, D19.2, D19.3, D22, D23, D24 are carried unchanged and must not
be re-litigated here.

🆕 **Three sections gained a build contract on 2026-08-30. ONE of the three
is now BUILT, and TWO stay SPEC ONLY.** **§6A.10a** held H-46's ten clauses,
which build `POST /v1/audio/transcriptions`. **H-46 landed on 2026-08-31.**
**§6A.10b** holds H-47's seven clauses, which build the provider-handler seam.
**§6A.11a** gained an addendum, because a re-audit found that its clause 5
named a copy seam the tree does not hold.

**Order: we prefer H-78 first, then H-46 with H-47 folded in as its dispatch
clause.** §6A.10a clause 5 holds that preference. H-46 landed ahead of H-78,
which clause 5 permits.

⚠️ **A diff review then corrected SIX statements in those sections, also on
2026-08-30.** §6A.10a clause 2 and clause 4 each stated as built a behaviour
no code holds. §6A.11a named the wrong home for the ×60, and the wrong route
for the capability body. It also gave one spelling to two frontend types, and
it credited `015_tier_pricing.sql` for a refusal `catalog.py` makes. Each
correction carries its own date. Re-verify every anchor at dispatch.

⚠️ **A second re-audit then changed §6A.10a again on 2026-08-31.** It added
clause 10 for the refusal rows, it rewrote clause 3 around the
`verbose_json` rule, and it made clause 5's ordering a preference. It also
re-measured the `main.py` anchors on branch `ws-31-slice5-refusals`.

🆕 **§6A.10c arrived on 2026-08-31, and it is now BUILT.** It holds the
build contract for `POST /v1/images/generations` and `POST /v1/audio/speech`,
in twelve clauses with their own fence table. §6A.10a clause 2 named both
routes as non-goals of the transcribe slice, and that clause now cites
§6A.10c. **So §6A.10b is the one section that stays SPEC ONLY.**

⚠️ **§6A.10c seeds NO `tier_binding` row**, because the choice of the vendor
model we resell is a commercial act. Its clause 4 holds that argument. So
both routes answer 400 until the owner writes one binding row for each.

✅ **HANDOFF H-83 and H-84 are CLOSED, 2026-08-31 — three suites stopped
lying.** `store.usage_by_org` gained a `slug` filter, and the operator-spend
fences now read one organization by name. They asked for a page of 10,000
before that. Somebody sized the bound at 563 organizations, the scratch
database reached 25,959, and seven tests had become a steady red that read as
volume noise.

Two fixture leaks went with it. The Router's orphan-tier fence goes through
`bound_tier`, and `test_provider_keys.py` deletes only the credential rows it
owns. 📌 **Migration 010 backfills `model_capability` from every chat
binding**, so a leaked binding declared its own capability on the next ladder
replay and then hid itself. A sweep must take both rows. **Fences (R7):**
`test_customer_console_sql.py::test_the_slug_filter_holds_a_page_of_ONE_against_richer_rows`,
`test_customer_console_router.py::_binding_watch`
and
`test_provider_keys.py::test_the_slate_this_suite_wipes_is_only_its_own`.

📌 **AMENDED 2026-08-31 — the Router fence now watches the DATABASE.** The
first version read the source of its own file for the text
`INSERT INTO tier_binding`. Verification defeated it twice. Lower case got
past it. A keyword split over two adjacent string literals also got past it,
and that split is this repository's house style for multi-line SQL. Both
evasions leaked a real row while the fence read green.

`_binding_watch` is a module-scoped fixture. It reads `tier_binding` and
`model_capability` before the module and again after it. It names every row
that the module leaves behind, whatever SQL wrote it. It sees no sibling
suite, and its own docstring says so.
`test_the_binding_watch_over_this_file_is_armed` goes red if somebody removes
the watch.

The 25,959 figure above is a MEASUREMENT taken on 2026-08-31. The scratch
database has been reset since then, so it is not the size today.

> ### `The Customer Console is one central service. Tenancy is still a ROW.`
> ### `Customers buy seats and credits. They never see a model.`

⚠️ **Name disambiguation, read once.** Three near-neighbours are NOT this
system: **(a)** `workbench/control_plane/` — the tenant-side Next.js workbench,
whose directory name predates this service and deliberately keeps its path
(D41.1; renaming it is out of scope — CLAUDE.md §5: do not refactor the tree to
conform); **(b)** migration `159_control_plane.sql` — the tenant catalog inside
each Metorite deployment, which under this spec becomes a **local projection**
of the service defined here (an applied migration is never renamed);
**(c)** WS-30's **Subscription Console** — the *customer-facing* billing
surface, a client of this service. This document means the operator-side
**service**, and says "the Customer Console" for it throughout.

---

## 1. What this is, and why it is not a new idea

`saas_multitenancy.md` §0.9.2 already names three planes and defines the first as:

> **Control** — organizations, identities, placement, entitlements, subscriptions,
> usage, credit ledger. **Shared, cross-tenant by design. No RLS — it must read
> across tenants.** It is the operator's view. Never holds tenant business data, so
> a compromise exposes contracts, not customers' mail.

That plane is currently **co-resident inside each Metorite deployment**
(migration 159). With §5.1's silo rollout that means N copies, each knowing about
exactly one customer, and no place that knows all of them. This spec extracts it
into **one central service** and gives it the two jobs it did not previously have:
**selling seats** and **metering AI**.

Nothing about D15 changes. Tenancy inside Metorite remains
`organization_id` + FORCE ROW LEVEL SECURITY bound at the `get_db()` seam; the
deployment remains a *placement*. Whether a customer sits alone on a database or
pooled with fifty others is a `tenant_placement` row, exactly as migration 159
already built it. **This spec is what makes that placement indirection worth
having** — a central plane can move a customer between placements; N sovereign
deployments cannot.

## 2. Scope and non-goals

**In scope.**
1. The Customer Console service — a new deployable in this monorepo.
2. The **organization registry**: orgs, deployments, placement, and the global
   `user_identity` / `org_membership` authority.
3. The **subscription engine**: plan catalog (Center packages per D23/D24),
   subscriptions, **seats purchased vs assigned vs available**, and the hard cap.
4. The **AI Router**: tier→model binding, provider keys, the rate card,
   `usage_event`, the credit ledger, the balance gate, per-member caps.
5. The **Metorite-side rework**: `/v1` becomes a forwarder; customer-facing
   model selection is removed; tiers become the only model vocabulary.
6. The **Operator Console** surfaces backing `saas_multitenancy.md` §4.1a.
7. The **`payment_provider` seam and the money→entitlement path** — **CP-9**,
   minted 2026-08-18: `payment_order`, the provider call behind a seam, the
   signature-verified webhook, and the **one fulfilment function** through which
   both the paid and the ₹0 discount paths write `org_subscription` /
   `seat_grant` / `credit_ledger`. It lives here because those three tables live
   here, and a payment that does not write them is a receipt, not a purchase
   (`saas_multitenancy.md` §4.3: *"both writing the same tables"*).

**Non-goals.**
- ~~Payment processing itself — Razorpay integration is **CP-8**~~ ⚠️ **Wrong,
  and corrected 2026-08-18.** CP-8 is the **Operator Console and reconciliation**
  (read its body in §6); it has never been the payment ticket. The
  `payment_provider` seam D19.5 fixed and `saas_multitenancy.md` §4.3 designed
  had **no ticket body anywhere in the corpus and no code** — a repo-wide search
  on 2026-08-18 returned exactly one hit, `org_subscription.provider CHECK
  (provider IN ('razorpay','manual'))` at
  `infra/customer_console/001_customer_console.sql:163`. It is now **CP-9**,
  in scope above. Two other places carried the same mis-citation and were fixed
  in the same change: `work_plan.md` §6(b) and §3 **D35.5** / **D42.1**.
- What genuinely stays out of this spec: the **customer-facing checkout UI**
  (WS-30 SC-4a / SC-4g — this service exposes the endpoints, the workbench
  renders them) and the **tax-invoice document** (WS-30 SC-5b/SC-5c — CP-9
  records gross · discount · net · GST on the order, and issues no document).
- The customer-facing billing UI — that is **WS-30** (`subscription_console.md`),
  which becomes a *client* of this service rather than a reader of tables local to
  the Metorite deployment (migration 159's projection). *("CC-local" expanded
  2026-08-18: pre-D41 "CC" meant CommandCenter, i.e. the tenant deployment, and it
  now collides with Customer Console — the last ambiguous use in this file.)*
- Module entitlement *enforcement* — the `intersect()` seam, `ModuleGate` and the
  402-vs-403 split stay in Metorite (MT-2). This service is authoritative on
  what was **bought**; Metorite stays authoritative on what is **enforced**.
- The execution-plane sandbox (§0.9.3 / MT-0c) — untouched, still OWNER-GATE.
- Any change to the D12 visibility ladder. Tenancy is *which company*; visibility
  is *who inside it*. Two axes, no third.

## 3. The domain model

### 3.1 The three questions the engine answers

| Question | Answer lives in | Authoritative |
|---|---|---|
| *Which companies exist, and where does each one's data sit?* | `organization`, `deployment`, `org_placement` | Customer Console |
| *How many seats did they buy, how many are used, how many are free?* | `plan_catalog`, `org_subscription`, `seat_grant`, `seat_assignment` | Customer Console |
| *How much AI have they burned, and what is left?* | `usage_event`, `credit_ledger`, `model_rate_card` | Customer Console |

### 3.2 Registry and placement

```sql
organization(id UUID PK, name TEXT, slug TEXT UNIQUE, status TEXT,
             created_at TIMESTAMPTZ);            -- status: trial|active|past_due|
                                                 --   suspended|cancelled (§4.1d)
deployment(id UUID PK, label TEXT, base_url TEXT, version_sha TEXT,
           health_checked_at TIMESTAMPTZ, status TEXT);
org_placement(organization_id UUID PK, deployment_id UUID NOT NULL,
              database_target TEXT, moved_at TIMESTAMPTZ);

user_identity(id UUID PK, email CITEXT UNIQUE NOT NULL, display_name TEXT,
              created_at TIMESTAMPTZ);           -- one row per HUMAN, globally
org_membership(organization_id UUID, user_identity_id UUID, role TEXT,
               status TEXT, joined_at TIMESTAMPTZ,
               PRIMARY KEY (organization_id, user_identity_id));
```

`user_identity` and `org_membership` mirror migration 159's shapes deliberately.
**159's tables are not dropped and not renamed** (R6): they remain in each
Metorite deployment and become the **local projection** of this registry,
refreshed on sign-in and cached. That is why 159 shipping "ADDITIVE AND INERT" is
now an asset — the projection target already exists and nothing has to migrate.

`deployment.version_sha` exists because §5.1 condition 3 warns that per-box drift is
how version skew arrives. One place that knows what every box is running is the
cheapest possible defence.

### 3.3 Subscriptions and seats — "purchased, assigned, available"

```sql
plan_catalog(slug TEXT PK, name TEXT, kind TEXT, price_inr NUMERIC,
             active BOOLEAN);   -- kind: center|addon|bundle (D23/D24 shapes;
                                --   prices are DATA, never code)
org_subscription(organization_id UUID PK, status TEXT, trial_ends_at TIMESTAMPTZ,
                 current_period_start DATE, current_period_end DATE,
                 provider TEXT, provider_customer_id TEXT,
                 provider_subscription_id TEXT);
seat_grant(id UUID PK, organization_id UUID, plan_slug TEXT,
           quantity_purchased INT NOT NULL, effective_from TIMESTAMPTZ);
seat_assignment(id UUID PK, organization_id UUID, plan_slug TEXT,
                user_identity_id UUID, source TEXT, assigned_at TIMESTAMPTZ,
                released_at TIMESTAMPTZ,
                UNIQUE (organization_id, plan_slug, user_identity_id)
                    WHERE released_at IS NULL);
```

The three counts the owner named, defined once so no surface recomputes them
differently:

- **purchased** = `SUM(seat_grant.quantity_purchased)` for `(org, plan)` as of now
- **assigned** = `COUNT(seat_assignment)` for `(org, plan)` where `released_at IS NULL`
- **available** = purchased − assigned

**Membership is the Core seat (D19.3, unchanged).** A person joining an
organization consumes one Core seat; Center packages and add-ons stack on top as
`source ∈ center|plan|alacarte`. Seat consumption happens at the **first successful
identity resolution** (§5.2), not at invitation — an invited person who never signs
in costs nothing, which is the behaviour an admin expects.

**The hard cap (D19.3, verbatim and non-negotiable):** an assignment beyond
`purchased` returns **409 with a buy-more payload**. It never auto-upgrades, never
silently over-assigns, and never bills for a seat the admin did not choose to buy.
Auto-upgrade on a seat cap is how a customer discovers a charge they did not
authorise, and it is the single fastest way to lose a small business account.

`UNIQUE … WHERE released_at IS NULL` is not decoration: it is what makes double
assignment impossible under a concurrent admin action, rather than merely unlikely.

### 3.4 AI credits

```sql
llm_api_key(id UUID PK, organization_id UUID NOT NULL, prefix TEXT UNIQUE NOT NULL,
            key_hash TEXT NOT NULL, label TEXT, scopes TEXT[],
            created_by TEXT, created_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ);

-- CP-4. The Router's OWN provider accounts — deliberately not acb_llm's store,
-- which reads the TENANT database (see the CP-4 ticket).
provider_credential(id UUID PK, provider TEXT, organization_id UUID NULL,
                    secret_enc TEXT, api_base TEXT, revoked_at TIMESTAMPTZ);
                    -- organization_id NULL = the platform's account;
                    -- non-NULL = a BYOK organization (§3.4)

tier_binding(tier TEXT, model TEXT NOT NULL, effective_from TIMESTAMPTZ,
             PRIMARY KEY (tier, effective_from));   -- THE tier→model map, central

model_rate_card(model TEXT, input_credits_per_1k NUMERIC,
                output_credits_per_1k NUMERIC, cached_input_credits_per_1k NUMERIC,
                effective_from TIMESTAMPTZ, PRIMARY KEY (model, effective_from));

usage_event(id UUID PK, organization_id UUID NOT NULL, user_email TEXT, agent TEXT,
            module_slug TEXT, model TEXT, tier TEXT,
            prompt_tokens INT, completion_tokens INT, cached_tokens INT,
            provider_cost_usd NUMERIC(14,8), billed_credits NUMERIC(14,4),
            request_id TEXT UNIQUE NOT NULL, created_at TIMESTAMPTZ);

credit_ledger(id UUID PK, organization_id UUID, delta NUMERIC, reason TEXT,
              ref TEXT, balance_after NUMERIC, created_at TIMESTAMPTZ);
              -- APPEND-ONLY. Balance is SUM(delta), cached in Redis.

usage_rollup(organization_id UUID, period DATE, dimension TEXT, quantity NUMERIC,
             PRIMARY KEY (organization_id, period, dimension));

member_ai_cap(organization_id UUID, user_identity_id UUID,
              monthly_credits NUMERIC, on_exhaustion TEXT,
              PRIMARY KEY (organization_id, user_identity_id));
              -- on_exhaustion: 'degrade' | 'block'  (department_centers Phase E)
```

**Carried from D19.2, unchanged and not re-openable here:** a credit is the ₹10
purchase and display unit; each call draws **fractionally at provider cost × 2**
through the rate card; the card is denominated **natively in INR** with no runtime
FX; `provider_cost_usd` is bookkeeping only; **LLM calls and per-minute STT are
metered, embeddings and WhatsApp per-number fees are not** (they are absorbed into
the Center package prices).

**`request_id UNIQUE` is load-bearing.** Retries, stream reconnects and the
streaming usage-rebuild path in `v1_compat.py` all create double-write
opportunities. A customer billed twice for one call is a credibility event, and the
constraint is what makes it impossible rather than unlikely.

**Never `UPDATE` a balance column.** Balance is `SUM(credit_ledger.delta)`. The
audit trail is worth most at exactly the moment a customer disputes a charge, which
is exactly when a mutable balance column has already destroyed it.

**Rollover (D32.6).** Purchased credits **roll over indefinitely while the
subscription is active** — they are a ledger balance, so rollover is the default and
expiry would be the thing requiring machinery. They are not refundable in cash, and
they expire only at `cancelled` + export window (§4.1d). Draw order is FIFO by
purchase only if a future promotional grant carries an expiry; until then a single
balance needs no lot tracking, and building lot tracking before a lot exists is
speculative work.

## 4. The AI Router

### 4.1 Why the Router is the metering point

The Router sits in the provider call path, so it **already sees the tokens**.
Metering there costs one row write and no extra network hop. Metering anywhere else
means either trusting a client's self-report or adding a synchronous round trip to
every completion.

More decisively: with §5.1's silo rollout, "meter inside Metorite" means the
meter, the rate card and the credit balance all live **on the customer's own box**.
That is not a meter, it is a suggestion — and it puts your margin on hardware you do
not control. This is the argument that reverses `saas_multitenancy.md` §3.1, and it
is an argument §3.1 never weighed because it was written imagining a single pooled
deployment (see D32.1 and the banner now on §3.1).

### 4.2 The tier contract — model access, reworked

**Tiers are the only model vocabulary that exists outside the Router.** The current
four (`tier-fast`, `tier-balanced`, `tier-powerful`, `tier-stt` —
`acb_llm/client.py:86`) are kept exactly as they are; what changes is that
`_TIER_ALIAS_MAP` stops being *truth* and becomes a *cache* of what the Router
publishes.

```
GET /v1/tiers → {
  "version": "<opaque>",
  "tiers": [ { "id": "tier-balanced", "context_window": 128000,
               "max_output": 8192, "supports_tools": true,
               "supports_vision": false, "supports_cache": true } ]
}
```

**This document is not optional and it is the one genuinely new piece of
engineering.** `v1_compat.py` does real work that needs model knowledge:
`_fit_context_window` (`:168`), `_clamp_max_tokens` (`:56`), the provider-aware
prompt-cache breakpoints in `acb_llm/prompt_cache.py`, and per-provider message
sanitization (`:281`). If the Router picks the model and publishes nothing, the
gateway silently loses the context window and long conversations start failing at
the provider instead of degrading gracefully. Keep the fitting in Metorite —
it needs the messages — and drive it from this document.

A pleasant consequence: **adding a tier later is a Router data change plus a
capabilities-document entry, not a code change in every consumer.** `tier-vision`,
`tier-embed` and `tier-voice` therefore do not need to be decided now, which is why
this spec does not decide them.

**A bare model name is rejected, not coerced.** Today `_byok_default_model`
(`_model_resolution.py:35`) silently coerces an unknown model to `tier-balanced` and
logs it. Under this spec the Router returns **400** for a non-tier model id. Silent
coercion was correct for a personal application where the operator was the user; it
is wrong for a platform, where it hides a misconfigured agent behind a bill.

**A schema has a size budget (task 4367, BUILT).** The Router counts the JSON
size of each tool schema and each response schema, with each `$ref` resolved.
The cap is 1,000,000 bytes for one request, and 50,000 objects and lists (task
7080). One list of choices has 2,000 entries at most (task 7075). Above a cap, `POST
/v1/chat/completions` answers 400 after the gates and before any provider
call. The 400 names the rule and the caps, and quotes nothing from the request.
It writes no usage row, and it gives the credit hold back.

The count runs once, on a worker thread, and never on the event loop. It reads
the schema as Bedrock sees it and as Gemini sees it after its passes. A count
that fails refuses the request.

The count is a prediction, and the bound is the guarantee. `main` replaces
each litellm resolver of a `$ref` at each binding with a bounded copy. These
are `unpack_defs` and OCI's `resolve_oci_schema_refs`. Each
expansion runs with a byte budget and is measured, and past the cap no body
is sent. `packages/acb_schema_budget` holds both, and
`tests/unit/test_router_schema_budget.py` is the fence.

**The tenant side gets the bound too (task 4949, BUILT).** The gateway `/v1`
door and the direct arms of `acb_llm` call litellm with no Console in the
process. So the count and the bound moved, unchanged, into
`packages/acb_schema_budget`, a package with no dependency. The Console and
`acb_llm` both depend on it. `acb_llm` installs the bound when it loads.
Fence: `tests/unit/test_schema_budget_tenant_bound.py`.

### 4.3 Identity and attribution

The **organization key resolves the tenant**; headers only refine attribution
*within* it.

```
Authorization: Bearer cc_live_<prefix>_<secret>   → pins organization_id
X-CC-Member:  person@customer.com                 → refines, cannot cross orgs
X-CC-Agent / X-CC-Module / X-CC-Run               → attribution only
```

**The security property, stated so it can be tested:** a forged header can
misattribute usage inside one organization; it can never bill, expose or attribute
across organizations, because the org never comes from request input — only from the
key. This is `user_management_contract.md` R11 applied at the LLM layer, and CP-3's
done-when pins it.

> 🔴 **Hard prerequisite, and it is an existing OWNER-GATE.** On the running box
> `GATEWAY_INTERNAL_TOKEN` is **byte-identical** to `LITELLM_MASTER_KEY` (work_plan
> §6, measured 2026-08-05): the `/v1` key *is* the service identity. Per-organization
> keys mean nothing until those are split, because anything holding the `/v1` key
> today holds the service identity too. The rotation is a redeploy (delivery
> recovered 2026-08-09, WS-25) and it is the **owner's** act. **An agent must not
> perform it.**

### 4.3a A background model call names its feature

**Status: BUILT 2026-10-10, branch `ai-call-attribution`.** It ships with no
flag. It changes metadata only: the `agent` value of a usage row. It changes no
call, no price and no route.

**The defect.** On production, the Operator dashboard showed 97% of the email
model calls as "not attributed". In 7 days, about 8,500 email calls had `agent`
NULL, and about 175 named `email-assistant`. The dashboard groups by
`COALESCE(agent, 'unattributed')` (`store.py`). A background job bound a member
and an app, and it bound no agent.

**The rule.** Each model call names an agent, by these steps in order:

1. An agent that the caller passes explicitly wins.
2. A bound agent comes next. A chat agent, such as `email-assistant`, keeps its
   own name. No automation name replaces it.
3. A background call names its feature as `<app>.<feature>`, for example
   `email.rule_match`. The feature name is a code constant and never member text (R5).
4. A background call with no feature names `<app>.automation`.
5. **The backstop.** A call with no agent bound and a known module reports
   `<module>.automation`. A call with no module reports no agent. The backstop
   never invents an app.

**A chat agent cannot claim an automation name.** An agent name may hold a dot
(`agent_paths.AGENT_NAME_RE`), and so may a MAF manifest slug. So a chat agent
name of the shape `<app>.<feature>` reports as `agent:<name>`, unless the
automation seam bound it. `acb_common.chat_agent_label` is the one rule.

**The seams.** `chat_agent_label` serves every place that names a chat agent.

- `acb_common.attributed_agent` uses it, and both readers use
  `attributed_agent`. `acb_llm.routed.run_attribution` feeds the in-process
  Router and `decide`. `acb_llm.attribution.attribution_headers` feeds the
  HTTP agents.
- `acb_llm.attribution.attributed_openai` applies it to the FIXED
  `X-CC-Agent` header of each MAF client, because `_stamp` never overwrites
  that header. `orchestrator/agents.py::_make_openai_client`, the four app
  agents, `apis-config` and `code_session` all build their client there.
  The Copilot session takes its headers from `attribution_headers`.
- `acb_skills.system_one` and `acb_skills.decide_tools` apply it to the
  calling agent of the run binding.
- `acb_common.automation_agent_scope` binds a name for one block and restores
  the earlier name on exit. `job_member_scope(agent=)`,
  `llm_cap.automation_scope`, `acompletion_with_fallback(feature=)`,
  `acompletion_stream_text(feature=)`, email `core._llm_json(feature=)` and
  `decide_features.ask` and `shadow` all use it.

**The names.** The email features are `rule_match`, `thread_status`,
`cold_check`, `sender_pin`, `draft`, `compose_assist`, `draft_consult`,
`reply_memory`, `voice_profile`, `digest`, `template_fill`, `rules_generate`,
`insights_screen` and `notify` (`core.EMAIL_AI_FEATURES`). The six `decide`
features keep their names. A `notify` question that rides on another request
counts under the name of that request. The background jobs bind `email.automation`,
`whatsapp.automation` and `workflows.automation`. WhatsApp names
`whatsapp.draft`, `whatsapp.group_summary` and `whatsapp.nudge`. Tasks names
`tasks.capture_email`. Notes, Shell and the custom apps rely on the backstop.

**What it does not fix.** Three paths write no usage row at all, so no name
can reach the dashboard. `HANDOFF.md` H-287 holds them.

**Known limits (review P3, 2026-10-10). Not built.**

1. **The vouch is an exact string match.** A member agent named
   `workflows.automation` that runs inside a workflow job matches the name
   that the job bound. So the readers do not prefix it. `attributed_openai`
   prefixes a fixed MAF header in every case.
2. **The scan matches a callee by its bare name.** An aliased import, or a
   `functools.partial`, of `_llm_json` or `acompletion_with_fallback` escapes
   it.
3. **"automation" is approximate for an interactive call.** The backstop
   names an interactive call in Notes, Tasks, Shell or a custom app
   `<app>.automation`, although a member started it. The name says which app
   spent the credits. It does not say that no person was present.

**Fences.** `tests/unit/test_usage_attribution.py` holds the backstop, the
scope, the chat-agent rules, the fixed MAF header and the scan. The scan fails when an email model
call names no known feature and has no allowlist reason.
`tests/unit/test_background_ai_member.py` holds the real seam, through
`as_mailbox_owner` and `automation_scope` to the Router and `decide`.

### 4.4 The balance gate and failure semantics

Pre-flight in Redis, ledger in Postgres — the gate is on the hot path of every
token, and Postgres is not where a hot-path check belongs.

Carried from §3.3, unchanged: **soft-block with a ~10% grace overdraft.** At zero,
LLM calls return a specific **402** the UI renders as "out of credits — top up", and
**the non-AI parts of every module keep working**. Alert at 80%. A hard cut-off
mid-workflow generates a support ticket and a refund request that together cost more
than the overdraft.

**Per-run circuit breaker.** An agent in a tool loop can burn a large amount in
minutes, and this codebase has retry loops and a 32k default output ceiling
(`v1_compat.py:_DEFAULT_MAX_OUTPUT_TOKENS`). A per-run spend ceiling is not
optional.

**Router unavailable ≠ Metorite down.** Metorite holds a short credit
lease and settles against it, so a Router outage degrades to "spend continues
against the lease, settlement catches up" rather than "the product stops". A
platform whose every LLM call hard-depends on a second service has traded a billing
problem for an availability problem.

**BYOK stays a tier, not an exception (§3.4, unchanged).** A BYOK organization is
**metered but not charged for tokens** — you charge the platform fee only. It
becomes an attribute of the org's Router key rather than a per-deployment key store,
and it caps your financial exposure on your largest accounts.

### 4.5 Per-member metering

The owner's requirement — *"multiple users within an organization can also be
metered"* — and `department_centers.md` Phase E (WS-16) are **the same mechanism**,
and the board already says so: *"MT-3's credit gate lands on the same choke points —
design once, serve both."* This spec is where that happens.

- Credits are an **organization pool**. `member_ai_cap` is a *policy against the
  pool*, not a sub-wallet — so unallocated headroom is never stranded.
- Default `on_exhaustion` is **`degrade`**: the member drops to `tier-fast` rather
  than stopping. The tier vocabulary is what makes that expressible, which is a
  concrete argument for keeping tiers rather than exposing models.
- Soft-warn at 80%, per Phase E. Exec exemption is a cap absent, not a special case.

## 5. What changes in Metorite

### 5.1 The LLM path

| File | Change |
|---|---|
| `apps/services/gateway/gateway/routes/v1_compat.py` | Becomes a **forwarder**: local policy + context fitting, then POST to the Router. Loses direct `acompletion`, provider selection, `ensure_model_registered` |
| `packages/acb_llm/acb_llm/client.py` | `_TIER_MODEL` init from `config.yaml` and `_compute_cost` (`:517`) move to the Router. `_emit_usage` (`:552`) stops *computing* cost and records what the Router **reported** |
| `packages/acb_llm/acb_llm/model_limits.py` | Static table replaced by the cached tier-capabilities document |
| `packages/acb_llm/acb_llm/key_store.py` | LLM provider keys move Router-side. Keeps non-LLM credentials (`credential_type`/`service` paths untouched) |
| `apps/services/orchestrator/orchestrator/_model_resolution.py` | BYOK-by-default logic survives structurally; "BYOK" now means "the Router". Coercion becomes rejection (§4.2) |
| `infra/litellm/config.yaml`, `infra/enabled_models.json`, `infra/provider_models_cache.json` | Retired — Router-managed |
| `workbench/control_plane/src/app/settings/models/page.tsx` | Provider/model/tier tabs **removed from the customer product**; the surface becomes credits, burn and per-member caps |

Net new logic in the Router is small — key lookup, rate-card multiply, ledger write,
balance check. The LLM machinery itself is **moved**, not rewritten: it is today's
`acb_llm`, which already works.

### 5.2 Identity resolution and seat consumption (D32.4)

Metorite **keeps issuing its own sessions** — NextAuth Google SSO in
`workbench/control_plane`, forwarding a verified `X-User-Email`, exactly as today. No
authentication server is built and nothing on the live auth path is cut over.

What changes is **who is authoritative for "this person exists and belongs here"**.
On sign-in, Metorite resolves the person against the Customer Console:

*(Shapes corrected 2026-08-18. The single line that stood here —
`POST /registry/resolve { org, email } → { identity_id, role, seats, status }` —
documented the **forbidden** shape for the caller this section is about: a
deployment naming its own org in the body is R11's violation, and `role` is
registry/billing vocabulary that must never cross into the tenant's permission
ladder (D12). It described the operator scheme and read as if it described both.)*

**Two callers, two shapes.** The full contract is **CP-2b** in §6; this section
points at it rather than carrying a second copy that can drift:

```
# Operator scheme — SHIPPED (main.py:525). A staff act on a NAMED customer.
POST /registry/resolve      Authorization: Bearer <operator token>
     { org_slug, email, display_name? }
  → 200 { identity_id, organization_id, role, status, seats: [...] }
  | 409 { reason: "seat_cap_exceeded", buy_more: {...} }
  | 403 "organization is deleted"

# Deployment scheme — CP-2b, BUILT on both sides 2026-08-18. The Console
# answers this shape (main.py `_resolve_for_deployment`) and the caller that
# presents the key is `acb_auth/console_resolve.py`, reached from the gateway's
# `POST /signin/resolve` and from nowhere else.
# A box asking about a person it is authenticating. It names no org: the
# org is the ANSWER, not the assertion (R11).
POST /registry/resolve      Authorization: Bearer cc_depl_<prefix>_<secret>
     { email, display_name? }              # an org_slug field here is 400
  → 200 { identity_id, organizations: [ { organization_id, slug, placement,
                                          status, seat,
                                          capabilities: {sign_in, write_seats,
                                                         use_ai} } ] }
                                           # never `role`
  | 200 { "organizations": [] }            # invisible — exactly this body
  | 409 { reason: "seat_cap_exceeded", buy_more: {...} }
  | 403 "organization is <state>"
```

*(`capabilities` added 2026-08-18 with CP-2b's B1 answer — §6(d), and built
the same day: the three booleans come from the one
`lifecycle.capabilities_of()` Console-side (`main.py:771`), and the box stores
and applies **them**, never the `status` string, because `capabilities_of` lives
in the Console package and the tenant deployable must not depend on it —
`tests/unit/test_console_dependency_boundary.py` is what keeps that true.
`status` rides along for refusal copy only.)*

⚠️ **`sign_in` is always `true` in the 200 above** *(2026-08-18, §6(j) — B-d)*.
The arm filters to admissible organizations before building the array
(`main.py:695-700`, `:755-769`), so a state that cannot sign in arrives as the
**403** line, never as a 200 entry. **The box therefore branches on the resolve
OUTCOME** — 200-with-one admits, 403 refuses, 200-with-many refuses
(`WorkspaceChooserRequired`), 200-with-none refuses (`AccessDenied`) — and on the
booleans for seat/feature behaviour. It never branches on `status`. §6(j) is the
full table; do not restate it here.

Metorite caches the answer into migration 159's `user_identity` /
`org_membership` projection **(migration 177 adds the three columns that carry
the freshness clock and the cached outcome)**, **joined on the org SLUG** — the tenant
`organization.id` is a local UUID and the Console's is a different one in a
different database (§6(k), B-e) — plus `organization.registry_status` /
`registry_capabilities`. **That projection is the cache of record *for this
entry point's fallback decision***, and for nothing wider: `159:107-109` keeps
`app_user` authoritative for identity at large until WS-29 MT-1 **H6** cuts the
general path over, and CP-2b does not touch `_ACCESS_SQL` or `resolve_identity`
(§6(h), scoped 2026-08-18). Then it proceeds. **This is what makes the seat cap
real**: a person cannot become a user
of an organization without the Customer Console allocating them a seat, because
the box asks before admitting them.

Honest cost: while the Customer Console is **reachable**, deprovisioning is as
fast as `CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS`; while it is **not**, a cached
person proceeds up to `CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS` unless the
cached record already carries `sign_in: false` — which is what a **403** outcome
writes, at any freshness (CP-2b clause 6, §6(j)). Neither is an
architectural limit, and the pair buys not having to build and secure an identity
provider in the same quarter as everything else here.

## 6. Tickets

Each is an acceptance unit. **All are 🟢 AGENT-SAFE to build**; the OWNER-GATE items
are in §8 and are all *operational*, never *constructional*.

**CP-0 · Auth that a customer can actually use.** ✅ **BUILT** *(`8f6eb79`; the file's
own status header has said so since — this ticket body was left in the present tense and
still read 🔴 until 2026-08-26, which is the R4 failure: the header and the ticket a
dispatched agent actually reads disagreed, and four other passages in this same file
already referred to “the fail-open posture CP-0 removed”).* **What shipped:** the Entra
issuer defaults to `organizations` — any work/school directory, not ours — and pinning a
tenant GUID is now the deliberate act rather than the default (`auth.ts:103`); the three
posture predicates moved into a pure `@/authPosture` module fenced by
`authPosture.test.ts`, so an unconfigured **production** deployment refuses traffic
instead of allowing all of it. ⚠️ **One consequence to carry forward, not a defect:**
`authPosture` grants its dev bypass only when `NODE_ENV` is not production, which is what
made the whole `e2e/` suite time out under `next start` — see **H-27**.

**Kept below as the record of what it removed** — the reasoning is the reusable part, and
this is the shape D33.1 will re-enter by if anyone “simplifies” the posture module:

~~🔴 **Ordered FIRST by D33 — it did
not exist when this spec was written and it blocks customer #1, not customer #2.**
Today sign-in is pinned to **one Microsoft Entra directory** (`workbench/control_plane/
src/auth.ts`: *"the tenant-level app registration ensures only users in the Fracktal
Microsoft 365 directory can sign in"*), and auth **fails OPEN** when unconfigured
(*"if no AUTH_MICROSOFT_ENTRA_ID_ID is set, middleware allows all traffic"*). A paying
customer's staff are not in your directory. Scope: accept identities from directories
we do not control; fail **closed** in every non-dev environment; correct the
`acb_auth/deps.py` docstring, which still describes a Google/`fracktal.in` mechanism the
code does not implement. **Done when:** a sign-in from a directory other than Fracktal's
succeeds against a fixture; a deployment with auth env unset **refuses traffic** in a
non-dev environment and a test pins it (verified-red-first — the current behaviour must
fail the new test before the fix); the docstring names the mechanism actually in force;
`npx tsc --noEmit && npx vitest run` green. **Registering any real IdP application is
🔴 OWNER-GATE** — build against fixtures and hand it over.~~ *(struck 2026-08-26; the
OWNER-GATE clause on registering a real IdP application is **not** struck and still binds
— `work_plan.md` §6.)*

**CP-1 · The service skeleton and registry.** ✅ **BUILT 2026-08-12.**
`infra/customer_console/001_customer_console.sql` (its OWN migration ladder — not
`infra/postgres/`, which `apply_migrations.sh` replays into the *tenant*
database and `gen_tenant_migration.py` scans to demand RLS; both would be wrong
for a deliberately cross-tenant plane) · `002_seed_catalog.sql` (the D23/D24
catalog as data, with `rnd`/`support` seeded INACTIVE because their Centers are
not registered yet, and the rate card seeded UNPRICED so `rate_call` raises
rather than billing a guess as free) · `apps/services/customer_console/` ·
`tests/unit/test_platform_{seats,credits,keys,sql,api}.py`. The new engine site
is declared in `test_db_engine_seam.py::_ALLOWED_SYNC` with its reason (R5(b)). New deployable
`apps/services/customer_console/` following the existing service pattern (FastAPI, `uv`
workspace member, `infra/docker-compose.yml` entry beside `gateway`). Its own
database, no RLS (§0.9.2 — it reads across tenants by design). Tables from §3.2.
**Done when:** the service starts under compose and answers `/health`; a two-org
fixture returns both orgs from one query (proving cross-tenant reads work, which is
the *opposite* of every other plane's requirement); **R5(a) is satisfied
explicitly and reviewably** — the plane's separateness is *declared*, in
`tests/unit/test_db_engine_seam.py::_ALLOWED_SYNC`, with the §0.9.2 citation as
its written reason, and `tests/unit/test_tenant_coverage.py` stays green because
this plane's tables sit on their own ladder where the tenant scan cannot reach
them.

> ⚠️ **Clause 3 corrected 2026-08-18 — it was unmeetable as written, and meeting
> it would have made things worse.** It asked for the Customer Console's tables
> to be recorded in `gen_tenant_migration.EXEMPT`. That generator discovers
> tables from `infra/postgres/[0-9]*_*.sql` **only**
> (`scripts/gen_tenant_migration.py:63` `_MIGRATIONS`, `:175`, `:200`), so a
> Customer Console table name added to `EXEMPT` matches no discovered table,
> prints under *"exempt names that match no discovered table (stale entry, or
> the table moved)"* (`:402-407`), and pushes a map that holds **12** entries
> today through `test_tenant_coverage.py:77`'s ≤15 tripwire — a map whose whole
> purpose is to be the security review. R5(a)'s requirement is *"tenant-scoped
> or exempted with a reason"*, and what CP-1 actually shipped satisfies it by a
> stronger route: a ladder the tenant scan cannot see (`infra/customer_console/`,
> replayed by nothing in `apply_migrations.sh`) plus one declared engine site
> carrying its argument. Annotated rather than struck, because the original
> clause's *intent* — no exemption by omission — is the part that binds.

**CP-2 · Plan catalog, subscriptions and seats.** §3.3 tables plus
`GET /billing/summary` and `POST /billing/seats`. **Done when:** purchased/assigned/
available compute from the definitions in §3.3 and no surface recomputes them
locally; assignment beyond `purchased` returns **409 with a buy-more payload** and a
test pins it; unassignment frees the seat immediately; the partial UNIQUE index
makes a concurrent double-assign fail rather than duplicate; every write lands an
audit row. **R8: run against a real Postgres** — the partial-unique and the
as-of-now `seat_grant` sum are exactly the kind of SQL a hermetic fake agrees with
and a real database rejects.

**CP-3 · Per-organization keys and attribution.** ✅ **BUILT 2026-08-12, after
one FAILED verification.** §4.3. `llm_api_key` with prefix-match + hash-verify.

⚠️ **What the first attempt got wrong, recorded because the mistake is
instructive.** It put `/usage/record` under *organization-key* auth. Two
consequences, both measured on a live database by the verifier: a negative
`billed_credits` became a **positive** ledger delta (a customer-reachable
credit-minting endpoint — 989 credits became 100,989), and more fundamentally it
made **the metered party the reporter of its own usage**, contradicting §4.1's
*"trusting a client's self-report… is not a meter, it is a suggestion"* — the
argument D32.1 rests on. Now: three schemes (operator / **internal** / org key),
the org key is **read-only** (`/me`), the Router's internal token writes the
meter, every quantity is floored at zero in both the API model and a CHECK
constraint, and idempotency is scoped `(organization_id, request_id)` because a
globally-unique `request_id` let one tenant suppress another's charge and turned
`recorded:false` into a cross-tenant existence oracle (migration 003). **Done when:** a request bearing org A's key and a forged
`X-CC-Member`/`X-CC-Org` header for org B writes its `usage_event` under **org A**;
a revoked key 401s; the key secret is never logged (assert over the log record, not
by reading the code).

**CP-4 · The Router, pass-through only.** ✅ **BUILT 2026-08-12.**
`POST /v1/chat/completions` on the Customer Console, authenticated by the
organization key: resolves the tier from `tier_binding`, calls the provider,
returns the response **unchanged**, and writes one `usage_event` with
`billed_credits = 0`.

⚠️ **It does NOT reuse `acb_llm`, and that is deliberate.** This ticket said "using
today's `acb_llm` machinery", but that package's key store imports `acb_common`
and reads the **tenant** database — pointing the Router at it would put our
provider credentials on a customer's box, the precise thing D32.1 moved metering
here to avoid. So the Router carries its own encrypted `provider_credential`
table (migration 004) and calls litellm directly. The seam this must not
duplicate is the *tenant* one; it is not on that seam at all.

**Deliberately unpriced.** `billed_credits` is zero and no balance is checked —
CP-6 sets the rate card against the burn this slice measures. Metering is
best-effort and never fails the completion: an unmetered call is a revenue
problem, a failed call is a product problem, and the product problem is worse.

The provider call sits behind `router.set_provider_call` so the pass-through is
testable without a provider account — otherwise the only way to test it is to
spend money at DeepSeek on every run, which means nobody does.
Ships dark (CLAUDE.md §4) — see the amendment below for *how*. **Done when:** a
non-streaming completion through the Customer Console's `/v1` is byte-identical
for the client to one made directly against the provider; one `usage_event` row
exists per completion; a retried `request_id` writes **one** row, not two.

> ⚠️ **Done-when AMENDED 2026-08-18** — annotation, not a rewrite. Two of the
> original clauses could not be met as written, and one of them named a thing
> that does not exist.
>
> **(1) "Behind a flag, default OFF" — no such flag was ever built.** A
> repo-wide search on 2026-08-18 finds no Router-exposure flag in any Python,
> TypeScript, compose or env file. Ship-dark is nonetheless real, and is
> achieved by **absence of a caller**: nothing in Metorite posts to the Customer
> Console's `/v1`, and the only Metorite→Customer Console call anywhere in the
> tree is the workbench's read-only billing proxy
> (`workbench/control_plane/src/app/api/billing/summary/route.ts:58`, which
> calls `/me/billing`). The flag that *does* exist is CP-6's
> **`CUSTOMER_CONSOLE_SPEND_GATE`** (registered in `work_plan.md` §6), and it
> gates the two spend *refusals*, not the route. **The Router-exposure flag
> arrives with the first caller ticket**, because a flag with no caller to gate
> is a config value nobody reads and a false sense of a control. §8 gate 5
> ("flipping CP-4's Router flag ON for a real customer") is therefore that
> ticket's gate, not this one's — it is correctly registered and currently
> ungrounded in code.
>
> **(2) "the streaming path included" — UNMET, and now its own ticket.**
> `stream: true` returns **501** (`main.py:818-828`). Deliberately: CP-4
> forwarded the flag and handed litellm's `CustomStreamWrapper` to FastAPI,
> which failed to serialise it — the client got "Internal Server Error" **and** a
> phantom zero-token `usage_event` was committed for a completion nobody
> received. An explicit refusal is the honest state, and it is pinned
> (`test_customer_console_router.py:548` — 501, not 500; `:557` — a refused
> stream writes no usage row). The streaming half is **CP-4b** below, and it is
> the half that matters most: every agent runtime streams through this choke
> point, so CP-4 as it stands cannot carry a single real caller.

**CP-4b · Streaming pass-through.** ✅ **BUILT 2026-08-27**
(`ws31-cp4b-streaming`) — CP-4's owed
second half, carved out of its done-when rather than left as an unmet clause
under a ✅. Make `stream: true` work end to end on the Customer Console's
`POST /v1/chat/completions`: relay the provider's SSE frames to the client
unaltered, and meter the completion from the usage the stream reports, not from
a guess.

Two hazards decide the shape, and both are already recorded rather than
theoretical. **(a)** The provider's stream object is not JSON-serialisable — the
501 exists because returning it produced a 500. The relay is therefore a
`StreamingResponse` over an explicit iterator, and the route's `def`-not-`async
def` rule (`main.py:30-36`) has to be re-argued for a streaming route rather
than assumed: the engine is synchronous and a streaming handler holds its
connection for the life of the stream. **(b)** Usage arrives *last* (or not at
all) on a stream, and §3.4 already names this: *"Retries, stream reconnects and
the streaming usage-rebuild path in `v1_compat.py` all create double-write
opportunities."* A client that disconnects mid-stream has still cost us the
provider call.

**Done when:**
1. The frames the client receives are **byte-identical** to the frames the
   provider emitted — frame boundaries, ordering and the `[DONE]` sentinel
   included, with nothing re-serialised in between. Fence:
   `test_the_relayed_frames_are_byte_identical_to_the_providers`, driven through
   the existing `router.set_provider_call` seam (the same seam CP-4 added) so no
   provider account is spent — `main.py`'s CP-4 argument stands: a test that
   costs money at DeepSeek on every run is a test nobody runs.
2. **Exactly one `usage_event` per stream**, written after the final frame, with
   the token counts the stream reported. Fence:
   `test_one_stream_writes_one_usage_row`.
3. **A client that disconnects mid-stream still writes exactly one row**
   (rewritten by task 3638, 2026-12-26). The counts that the provider reported
   decide the bill, and we never estimate (`credit_pricing.md` §3.2a).
   - The usage frame arrived before the client left. The call bills as usual.
   - It did not arrive. The call bills zero, and the row says `client_left`.
   - The provider ended or broke with no usage. The call bills zero, and the
     row says `usage_unreadable`.

   The first text of this clause said "metered for what the provider actually
   delivered". The owner's rule of 2026-09-05 overrides it. Fences:
   `test_an_abandoned_stream_is_metered_once` and
   `test_customer_console_stream_left.py` (R8).
4. **A stream that fails before its first frame writes NO usage row** — the
   phantom-row defect that produced the 501, restated as a permanent fence:
   `test_a_stream_that_never_starts_writes_no_usage_row`.
5. **The balance gate and the per-run breaker refuse BEFORE the first frame**,
   with the same 402/403 bodies the non-streaming path returns — a refusal
   delivered inside an SSE frame is one every client renders as content. Fence:
   `test_a_refused_stream_never_opens_the_stream`, run with
   `CUSTOMER_CONSOLE_SPEND_GATE` on.
6. **R8** — the metering clauses run against a real Postgres 16 through
   `tests/unit/_customer_console_ladder.py`, and the new suite is added to §7's
   command list and to `pr-check.yml`'s skip-guard. A skipped R8 test proves
   nothing (CP-3's finding: CI silently skipped every DB-gated fence while
   reporting green).
7. The 501 branch and its two fences are **removed in the same change**, so the
   tree never carries a refusal and its replacement at once.

🟢 **AGENT-SAFE in full** — the provider seam makes it testable without a
provider account. 🔴 Nothing new is gated: exposure to a real customer remains
§8 gate 5.

**Non-goals:** the Metorite-side forwarder (that is CP-5 plus the first caller
ticket) · the tier-capabilities document · any rate-card price.

**CP-5 · Tier capabilities and the model-access rework.** 🔴 **UNBUILT — specced
2026-08-12 by D32.7, still unbuilt 2026-08-26, and the picker it removes is still in
the customer product.** ⚠️ **Re-scoped by D56: CP-5 is now the REMOVAL half of CP-10
and ships as its slice 4.** Removing the picker without giving the operator somewhere
to do the job would leave the product with **no** way to manage models at all — which
is why this sat unbuilt for a fortnight and why the two are now one piece of work.
`GET /v1/tiers`, the
**Metorite-side** cache, `_fit_context_window` / `_clamp_max_tokens` driven from
it, and removal of the customer-facing model picker. **Done when:** a tier whose
window shrinks in the Router causes **Metorite (the tenant deployment)** to fit
to the smaller window without a **Metorite** deploy; a bare (non-tier) model id
returns 400 rather than being coerced; the Settings→Models provider/model/tier
tabs are gone from the customer product and
`npx tsc --noEmit && npx vitest run` is green.

*(Disambiguated 2026-08-18: this ticket read "the CC-side cache … causes CC to
fit … without a CC deploy", where "CC" meant CommandCenter, i.e. the tenant
product. Post-**D41** the same two letters read as **C**ustomer **C**onsole —
the exact opposite party, since §4.2's whole point is that the fitting stays in
the tenant deployment because it needs the messages. Expanded, not reinterpreted.
`X-CC-Member` / `X-CC-Agent` / `X-CC-Module` / `X-CC-Run` and the `cc_live_` /
`cc_depl_` key prefixes are **wire identifiers of this service** and are
untouched.)*

**CP-10 · The operator model-management plane — models, tiers, rate cards, provider
accounts, provider keys and their subscriptions.** ⭐ **The artefact-by-artefact
refactor inventory is §6A** — read it before writing a line: it carries the measured
disposition of every file (MOVE / REUSE / REWRITE-AS-PROXY / DELETE), the serving
chain end to end, and the four decisions this ticket must take deliberately. 🆕 **MINTED 2026-08-26 by D56 — and
it is the NEXT ticket built** (owner-directed). Sibling of **CP-5**, which is the removal
half and lands with it.

🔴 **The finding that makes this urgent, measured repo-wide 2026-08-26.**
`router.provider_credential()` (`customer_console/router.py:165`) SELECTs from
`provider_credential`, and **nothing writes that table** — not `001`, not `004`, not
`002_seed_catalog.sql`, no route, no script. On a fresh Console database it returns
`None` every time, so **the Router cannot make a provider call on the platform's account
at all.** The AI product is not blocked on pricing or on metering; it is blocked on there
being no way to put a key in. CP-10 is the missing half of CP-4's Router, not a
convenience surface.

**Two more measurements that shape the ticket:**

- `tier_binding` and `model_rate_card` are written **exactly once**, by
  `002_seed_catalog.sql`. So today, adding a model, re-pointing a tier or re-pricing one
  is a **hand-run SQL statement against the live Console database** — an owner-gated
  production one-off, per change, forever.
- The surface already exists **on the wrong side of the boundary**:
  `workbench/control_plane/src/app/settings/models/page.tsx` is a complete three-tab
  model-operations console (Providers with key entry · Models with per-provider
  enable/disable · Tiers with model assignment) living in the **customer** product,
  hidden only by D49's `preview`. The **operator** console has `activate · catalog ·
  credits · lifecycle · orgs · provision · purge · seats · session` and no model surface
  at all.

⚠️ **So this ticket RELOCATES a capability across the tenancy boundary. It does not build
a second one.** Re-point that UI at the Console's own tables, behind the operator door,
and delete the tenant-side copy per CP-5. Authoring a fresh operator UI while that one
exists is the CLAUDE.md §5 second-implementation defect, and it is the obvious wrong turn
here because the new home is a different app.

### What the operator manages — four objects, one of which is new

| Object | Table | State |
|---|---|---|
| **Models** — what we can call, per provider | *(derived from `tier_binding` + `model_rate_card` today; a first-class `model` row is a design call inside this ticket)* | ⚠️ implicit |
| **Tier bindings** — which model serves a `(task, tier)` pair | `tier_binding` (+ a `task` column) | exists, seed-only. ⚠️ **D60 re-shapes this — see §6A.9**: resolution becomes `(task, tier) → model` then `(model, task) → invocation`, so a multimodal model needs no special case |
| **Rate cards** — what a `(model, task)` costs, **in its own unit** | `model_rate_card` (+ `task`, + `unit`) | exists, seed-only, all zero by fence. 🔴 **And tokens-only: `credits.rate_call` knows no other unit, so `tier-stt` — which ships — cannot be priced** (D60.5) |
| 🆕 **Model capabilities** — what each model can do, and the litellm **verb** for each task | 🆕 `model_capability` | 🔴 **none — today it is `_STT_TIER_IDS: frozenset({"stt"})` in `acb_llm/client.py:95`**, so `tier-image` would be sent to `acompletion` and rejected (D60.2) |
| **Provider accounts + API keys** — ours, and BYOK orgs' | `provider_credential` | exists, **zero writers** |
| **Provider subscriptions** — vendor plan, quota, rate limits, spend to date, renewal | 🆕 **none — new work** | D56.3 |

### The write contract — INSERT with an `effective_from`, never UPDATE

`resolve_tier` and `resolve_rate_card` both take *the newest row whose `effective_from`
has passed*. That is already the shape, and it is load-bearing: **re-pointing a tier and
re-pricing a model are both appends**, so a past invoice is never recomputed and the
history of what a customer was charged against stays intact.

🔴 **CP-10 must not add an UPDATE path to `tier_binding` or `model_rate_card`.** A mutable
rate card is the same defect as a balance column (CP-6) — it destroys the audit trail at
exactly the moment a customer disputes a charge. Revocation of a `provider_credential` is
the one exception and it is already modelled: set `revoked_at`, which the partial unique
index is built for.

### Slices — the order is load-bearing

| # | Slice | Why here |
|---|---|---|
| **1** | ◐ **BUILT 2026-08-27** (`ws31-cp10s1-provider-keys`). `provider_keys.py`, three store functions and three routes: `GET`/`POST` `/providers/credentials` and `POST /providers/credentials/revoke`. Rotation is the install route, because the partial unique index allows one live credential per (provider, org). 40 R8 tests, **17 mutations killed and 0 survived**. ⚠️ **No new migration** — 004 already holds the table. Done-whens 1 and 2 are met | **This is the one that unblocks the product.** Everything else is management of a thing that currently cannot exist |
| **2** | **The access model + the write routes** — INSERT-with-`effective_from` routes over bindings and rates, plus a read showing what is in force now and what is scheduled. 🆕 **Plus D60's `model_capability` table, the `task` column, the two-step resolution, and the rate-card `unit`** (§6A.9) | Turns hand-run SQL into an operator act; makes image/TTS/vision a **data** change as D32.7 promised; and 🔴 **closes the live pricing hole** — without `unit`, three of six tasks cannot be billed at all |
| **3** | **The operator UI** — relocate the three-tab surface, re-pointed at slices 1–2 | Move, do not rebuild |
| **4** | **CP-5's removal half** — delete `/settings/models` from the customer product, stop writing `model_config` and the `/api/settings/llm/*` write routes | R6: stop writing before dropping |
| **5** | **Provider subscriptions** — the new object: vendor plan, quota, rate limits, spend to date, renewal date, and an alert when headroom runs low | New work; last because it is the only slice nothing is blocked on |
| **6** | **Contract (R6): drop `model_config`** and the retired routes, a release after slice 4 | The tightening half is always a second, later migration |

### Done when

1. An operator with a valid operator token can install a provider API key through a
   route, and `router.provider_credential()` returns it — **proven on a real Postgres
   (R8), on a database where the key was installed through the route and not seeded**.
2. The plaintext secret is **never** returned by any read route and never logged — a
   structural fence (grep the response models), not an example test.
3. Re-pointing `tier-balanced` to a different model takes effect for the next call and
   **leaves the previous binding row intact**; a `usage_event` rated before the change
   still rates against the old card. Verified red-first.
4. No route UPDATEs `tier_binding` or `model_rate_card` — structural fence over the tree.
5. `/settings/models` is gone from the customer product; `nav.ts` no longer carries the
   pane; `npx tsc --noEmit && npx vitest run` green in **both** workbenches.
6. `test_the_rate_card_ships_unpriced` **still passes** — CP-10 builds the mechanism to
   price, and prices nothing.

### Gates — unchanged, restated so they are refused by name

- 🔴 **Installing a REAL provider API key against the live Console** — the credential
  class of §8 gates 6/7 (`work_plan.md` §6 (e)/(f)). Minting keys against fixtures and
  scratch databases is AGENT-SAFE and is the whole of an agent's mandate here.
- 🔴 **Setting a real price on the rate card** — D19.2, §8 gate 4. Price live, never via
  migration.
- 🔴 **Re-pointing a tier on a live system** — it changes what every customer's next call
  costs us and them. Same class as the above.

**CP-11 · The serving hop — the tenant plane calls the Router, and the operator issues the
key that lets it.** 🆕 **MINTED 2026-08-26 by D57.** ⭐ **Detail in §6B.** This is the
**first-caller ticket** `work_plan.md` §6 (d) has been waiting for since 2026-08-18:
*"CP-4 ships dark by having no caller, and this gate binds the first caller ticket, which
is where the flag arrives."*

🔴 **Why it is the whole point.** Measured 2026-08-26:
`apps/services/gateway/gateway/routes/v1_compat.py` serves `/v1/chat/completions` and its
own header says it *"routes through the litellm SDK directly (no proxy)"*. Repo-wide,
`CUSTOMER_CONSOLE_URL` is read by `console_resolve.py`, `seats.py` and `signin.py` — and
by nothing that makes an LLM call. **So every model, tier binding, rate card and provider
key an operator configures is inert as far as the product is concerned.** CP-10 gives the
operator the controls; CP-11 connects them to anything.

**Done when:** an operator issues an organization key from the Operator Console; a tenant
deployment holding it serves a real completion **through the Router**; the call appears in
`usage_event` stamped with that organization's id; and **re-pointing the tier in the
Console changes the next call with no tenant deploy**.

🔴 **Gates, unchanged:** wiring a live deployment's `CUSTOMER_CONSOLE_ORG_KEY` and
flipping the Router flag ON for a real customer is §8 gate 5 / `work_plan.md` §6 (d).
Issuing a `cc_live_` key against a real organization is §8 gate 6 / §6 (e). Building
against fixtures and scratch is AGENT-SAFE and is the whole of an agent's mandate.

**CP-13 · The `decide` task — fast typed decisions through the Router.** 🆕 **MINTED
2026-09-23 by D75.** ⭐ **Detail in §6A.14.** TypeSafe's Jev returns a choice, a score
or a yes-or-no probability, each with a calibrated confidence, and never free text.
Seven slices, in order:

| Slice | What | Gate |
|---|---|---|
| CP-13a | The task, the tier, the handler seam and `POST /v1/decide` | 🟢 AGENT-SAFE |
| CP-13b | ✅ BUILT 2026-09-23. The Operator Console learns the task, and "Try a decision" | 🟢 AGENT-SAFE. The live key is §8 gate 9 |
| CP-13c | ✅ BUILT 2026-09-24. The tenant client on the per-box deployment key, and the one facade, `acb_llm.decide` | 🟢 AGENT-SAFE. Needs H-152's tenant slice. Ships dark behind `DECIDE_ENABLED`, an owner-only flag |
| CP-13d | ✅ BUILT 2026-09-24. A `decide` tool for every MAF agent, the main chat included | 🟢 AGENT-SAFE to build. 🔴 a real tenant is §8 gate 9 |
| CP-13e | Email triage adopts it, shadow first | 🔴 real tenant content is §8 gate 9 |
| CP-13f | The inline gates: commitment, meeting copilot, draft consult | 🔴 same |
| CP-13g | The Tasks decisions, split from the drafted text | 🔴 same |
| CP-13h | ✅ BUILT 2026-09-24. Jev through the AI/ML API reseller, `native_aimlapi` (D75 amendment) | 🟢 AGENT-SAFE to build. 🔴 the account is §8 gate 3, the key is §6.0 B1 |
| CP-13i | The door logs the dated model id of each answer for the operator (§6A.14 CP-13i) | 🟢 AGENT-SAFE |

**Done when:** §6A.14's table is green, and an operator binds `tier-decide` and gets an
answer from "Try a decision" with no code change. The `usage_event` row must carry
task `decide` and a non-zero `prompt_tokens`.

**CP-6 · Rate card, ledger and the balance gate.** ◐ **MECHANISM BUILT
2026-08-18 — the two refusals ship OFF.** §3.4 + §4.4. **Done when:**
balance equals `SUM(credit_ledger.delta)` in a fixture and no code path UPDATEs a
balance column (structural fence — grep the tree, per R7's preference for
structural over example tests); a zero-balance org gets **402** with the top-up
payload while a non-AI endpoint on the same org still returns 200; **the
overdraft grace is a named config value with a test at both edges** *(corrected
2026-08-18 — the shipped policy is ABSOLUTE, `OverdraftPolicy.grace_credits =
100` with `grace_for_trial = False`, not the "~10%" this clause and §4.4
originally said; the shipped docstring's argument stands — a percentage grows
the exposure on your largest accounts forever)*; the per-run circuit breaker
trips a runaway loop.

**What shipped.** `router.resolve_rate_card` (newest card whose `effective_from`
has passed — the same shape as `resolve_tier`, so a re-price is an INSERT and a
past invoice is never recomputed) folded into the existing pure
`credits.rate_call`; the rated cost passed to `store.record_usage`, which
negates it into `credit_ledger` **in the same transaction as the usage row**, so
a retried write that inserts nothing also charges nothing; the balance gate on
`POST /v1/chat/completions` **before** the provider call, via the existing
`credits.decide_spend`, returning 402 with a `top_up` payload; the per-run
circuit breaker over `SUM(usage_event.billed_credits)` for
`(organization_id, run_id)` — migration 003's partial index, no new schema —
returning **403** (not 402: topping up does not fix a runaway loop, and not 429:
a breaker a retry loop can wait out is not a breaker).

**Both refusals are behind `CUSTOMER_CONSOLE_SPEND_GATE`, default OFF** (ship
dark). The reason is §9.2: a newly provisioned organization is `trial` with a
zero balance and **how many credits a trial starts with is still an open owner
input**, so enforcing today would refuse the first AI call of every new
customer. **Flipping it for a real customer is an owner act**, on the same
footing as §8's gate 5. Rating and the ledger draw are *not* flagged — they
compute zero until the card is priced, which is the owner's commercial act.

**The overdraft is absolute, not a percentage.** `OverdraftPolicy.grace_credits
= 100`, `grace_for_trial = False`. The §4.4 line says "~10%"; the shipped
docstring argues the percentage form grows the exposure on your largest accounts
forever. Tested at both edges of the shipped value, pure and over HTTP.

**Named values introduced:** `credits.RunCeiling.max_credits = 500` (a tripwire
on one loop, never a budget — budgets are CP-7's) and `credits.CREDIT_QUANTUM =
0.0001`, which is both the rounding step for a rated cost and the probe the
pre-flight spends, because the true cost of a completion is unknowable before
the provider answers and the only honest pre-flight question is *"is there any
headroom left at all?"*.

⚠️ **Two honest limits, recorded rather than left to be discovered.**
**(a) BYOK is not zero-rated yet** — §3.4 says a BYOK organization is metered
but not charged for tokens, and `_rate_completion` does not yet know which
credential served the call. Harmless while every card is zero; **it must be
closed before any real price is set.** **(b) The run id is an attribution
header the caller sets**, so a caller that rotates it escapes the breaker; the
balance gate is the backstop that depends on nothing the caller says. The
breaker stops the *accident*, which is what a runaway loop is.

**The tripwire that keeps both inert** — and a third, that the pre-flight
spends one `CREDIT_QUANTUM` rather than an estimate, so a single large priced
call can vault the overdraft floor in one step — is
`test_customer_console_sql.py::test_the_rate_card_ships_unpriced`, which counts
non-zero rows across the **whole** `model_rate_card` table as the ladder
applies it (R7). A migration that prices a card fails it; pricing stays an
owner act on a live system (§8 gate 4, D19.2). Do not narrow it to the seed's
`effective_from` — suites that need a price insert one inside a rolled-back
transaction or delete it in teardown.

**Deliberately not built** (each excluded for a stated reason): the Redis
balance cache of §4.4 — balance stays `SUM(credit_ledger.delta)` in Postgres, and
this plane is cross-tenant so R5(c)'s tenant-prefix wrapper does not apply; a
`balance_after` column — it would defeat the structural fence; the Metorite-side
credit lease — there is no Metorite-side Router caller yet; CP-7's per-member
caps — `credits.decide_member_cap` exists and stays unwired; alert *delivery* at
80% (D37.2 gives it to WS-30 SC-4); any real rate-card price.

**CP-7 · Per-member caps.** §4.5 + `department_centers.md` Phase E. **Done when:**
a member at 100% with `on_exhaustion='degrade'` completes on `tier-fast`; with
`'block'` receives 402; a member with no cap row is unaffected; the 80% warning
fires once, not per call.

**Scope extended 2026-08-27 (D66, owner call).** CP-7 held the cap ENGINE and
named no surface. The owner asked for the surface, and asked to record it
instead of building it.

Three additions follow, all still **unbuilt**.

**(a) The member's own view — activity and cost, never a model.** A member sees
what they ran and what it cost. The row names the **activity**, which is the
app, the agent or the run. The row names no model. This executes D32.7.

⚠️ **The Live Activity app is not this view and cannot become it.** It reads a
tenant-local Redis rollup through `GET /observability/cost`. It reports **USD**,
and it groups **by model**. We sell **₹10 credits** (D19.2), and the Console
holds the number we bill on. A customer who reads one number and pays another
opens a support ticket every month.

**(b) The admin's per-member read.** An org admin sees usage and cost for each
member. The period is the month the cap already uses. `usage_event` carries the
member attribution today, so this is a read. It records nothing new.

**(c) Raising one member's budget mid-month.** The admin edits
`member_ai_cap.monthly_credits` upward.

⚠️ **This is a cap edit, and it moves no credits.** A cap is a policy against
the org pool (D32.8). So raising one member takes nothing from another.
An implementation that debits a second member has built the sub-wallet D32.8
refuses.

**Done when** *(these join the four above)*:

- a member sees their own spend, and no model name appears on the page.
- an admin sees the same figures for each member.
- an admin raises a cap, and the member continues without a new sign-in.
- the org balance does not change when a cap changes.

**Slice 1 — the two spend READS — BUILT 2026-08-28**
(`ws31-cp7s1-spend-reads`). `GET /my/usage/activity` serves (a).
`GET /my/usage/members` serves (b). The `cc_live_` key scopes both to one
organization.

Neither read selects a model. Two independent fences hold that line. One
reads the SQL through the AST (`test_customer_console_spend_reads.py`). The
other reads the response body
(`test_customer_console_key_auth.py::TestTheSpendReads`).

**R8 caught two live bugs. Every hermetic assertion had passed them both.**
A bare `:member IS NULL` gives Postgres no type to infer. The statement then
fails to PREPARE, which breaks *every* call and not only the filtered one.

The second bug is worse. `usage_by_member` grouped by `user_email::text`,
and that cast strips the CITEXT collation. So `Alice@Corp.com` and
`alice@corp.com` became two rows. One person's spend then split across both
lines of the admin's report. A named test now covers each bug.

⚠️ **(c) — raising a cap — is NOT built. The cap ENGINE stays unwired. See
H-73.** `decide_member_cap` and `member_ai_cap` both exist already.

The missing part is a member identity that the member cannot choose.
`Caller.member` comes from the `X-CC-Member` header (`auth.py:497`).
`v1_compat.py:490` forwards that header from the inbound request, unchanged.

A member who omits the header therefore has no cap row, and no cap row means
no limit. **Attribution is good enough to REPORT. It is not good enough to
ENFORCE.** That is why the reads shipped and the engine did not. Migration
005 states the same rule for the invoice — *the party we bill must not
control whether the row exists.*

⚠️ **Do not dispatch the CAP ENGINE before H-73.** The reads above did not wait
for it, and they did not need to.

⚠️ **CP-4b (H-68) closed on 2026-08-27.** The streaming objection below blocks
nothing now. It stays because it records why the reads waited.
A streamed call is not routed, so
the Console does not meter it. Most traffic streams. A usage view that omits
most traffic is worse than no usage view, because the customer believes it.

**CP-8 · Operator Console and reconciliation.** The §4.1a read surfaces (per company:
plan and MRR, seats purchased vs assigned, credit balance and burn, trial expiry,
last-login/actives) plus the nightly drift job — **and the
`payment_event` rows whose `order_id` is NULL** *(added 2026-08-18 with CP-9's
finding F2)*. Those rows are **captures this database cannot attribute to an
order**: money received with nothing granted, most plausibly a customer paying a
provider order that a redemption replaced or detached (CP-9 §6 decision 2). They
are kept, never cleaned up, because they are the only record that the money
arrived; **CP-8 owns surfacing and clearing them**, and the webhook's `ERROR`
line (`payments.webhook_unknown_order`, carrying the amount and both provider
identifiers) is the interim alert until this console exists.

**Scope extended 2026-08-19 (adversarial-review P0(b)): the SECOND
money-received-nothing-granted shape belongs here too — a capture that lands on
an order this database has already **abandoned**.** The receipt *does* name an
order in that case, so it is not a NULL-`order_id` row and a query written for
those would miss it; what it has in common is the thing that matters, namely a
signature-verified payment of the correct amount with no entitlement written.
The interim alert is `payments.capture_after_terminal` at **ERROR**, carrying
the same three fields plus the order's status (9.5 guard 2). CP-8 surfaces both
shapes on one queue: `payment_event` rows that fulfilled nothing. The expiry sweep of
`created` orders belongs here too — CP-9 enforces `expires_at` lazily on purpose,
since a scheduler minted there would have no surface to report to.

**Shape fixed by D35:** a **separate Next.js app** in this monorepo at its own
hostname — not a gated route tree inside the workbench — so "shares tables, never
routes" is enforced by the deployment boundary rather than by a guard. It pins
**our own Entra directory** (staff-only; D33.1's multi-directory rule binds the
*customer* product and this is its inverse), and it is **exempt from the theming
engine** (`workbench/control_plane/AGENTS.md`) because "one product, one look"
exists for surfaces customers see. Both exemptions are recorded in D35.3/D35.4
precisely because a later agent would otherwise read them as defects and "fix"
them.

**Done when:** the console renders from the Customer Console alone with no
per-deployment round trip on the request path; the reconciler alerts on a seeded
drift between seat counts and subscription items; no route of the customer
workbench can reach a cross-org read.

> **Slice 1 — the live customer-management surface — BUILT 2026-08-22
> (`cp-8-operator-console`, DARK).** ✅ *renders from the Customer Console alone,
> no per-deployment round trip* — the app's BFF calls only `CUSTOMER_CONSOLE_URL`
> (the operator API), never a tenant box. ✅ *no route of the customer workbench
> can reach a cross-org read* — the cross-org read is `GET /orgs` on the Console
> behind the `Operator` scheme, and its sole consumer is `workbench/
> operator_console/` (a DIFFERENT app), so the customer workbench has no route to
> it by construction (D35's deployment boundary). ⏳ *the reconciler alerts on a
> seeded drift* — the nightly seat/subscription drift job is DEFERRED to a later
> slice, with the reconciliation queue and invoice rendering. The management MVP
> (list every customer; activate a subscription, allocate seats, grant AI
> credits, suspend/resume) is the whole of slice 1.

> **Slice 2 — provision a new customer (create-only) — BUILT 2026-08-22
> (`cp-8-provision-customer`, DARK).** A "New customer" CTA + form on the
> operator console's customers list (`workbench/operator_console/`) creates an
> organization through the Console's **operator** provision arm. A NEW BFF route
> `POST /api/operator/provision` MIRRORS `/api/operator/activate` exactly: it
> gates on staff (`gateStaff` via `proxyToConsole`) and relays the Console `POST
> /orgs/provision` status + JSON **verbatim**, through the same server-side
> Console client (`provisionOrg` in `src/lib/console.ts`) that holds the operator
> token. Body: `{slug, name, owner_email, deployment_label, gstin?,
> billing_state?, core_seats}`. `deployment_label` is **operator-named, never
> inferred and never hardcoded** (D46.6 items 1 & 3): the field is editable
> free-text, prefilled from a new server env
> `OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL` (the box's value is `gateway`) and
> required client-side; a wrong label is the Console's relayed **404**.
> Create-only by design — activate / seats / lifecycle already live on the
> customer-detail Actions, and a two-call provision+activate wizard has a
> half-provisioned failure mode. **Done when:** ✅ the BFF relays the Console's
> **200 / 400** (missing `deployment_label` under the operator scheme) **/ 404**
> (unknown label) **/ 409** (already placed on another deployment) unchanged to
> the operator; ✅ the operator token appears ONLY on the outgoing Console
> request, never in a browser response (the source-scan fence in
> `src/lib/console.test.ts`); ✅ the route is behind `gateStaff()` (unconfigured
> → 503, non-staff → 401) like every `/api/operator/*` route; ✅ after a 200 the
> new org appears in `GET /orgs`. `npm run typecheck` · `typecheck:lib` · `test`
> green — the verbatim-relay + token-not-bundled vitest fences. The Console
> provision contract itself is already R8-proven
> (`tests/unit/test_org_provisioning.py` et al.), so no new Python. 🔴
> **OWNER-GATE go-live:** deploy the app · set the operator-token env · set
> `OPERATOR_CONSOLE_DEFAULT_DEPLOYMENT_LABEL` on the box · provision a REAL
> customer through the finished UI.

**CP-8 · Take a public form down (task 5900, 2026-12-11).** The fourth gateway act of the operator console, and it needs ADMIN. `crm_conversational.md` CRM-M10 "The takedown" owns it.

**CP-8 · Rename an organization (owner request, 2026-10-27).**

**Status: BUILT 2026-10-27 on branch `org-rename`, not merged.** The two
gateway doors, the Console door, the admin mirror and the operator panel are
built. The rename of the live DEWiN organization is not done. It waits for the
merge and the deploy.

**Non-goals.** No slug change. No `legal_name` column. No drift sweep. No logo
change.

**Gate: AGENT-SAFE to build.** The act on a live organization is not. Renaming
the live DEWiN organization is a production write. Section 3a of `CLAUDE.md`
allows it, because it is neither membership nor credit. The session reports it
in the same message.

**Why.** The DEWiN customer renamed its organization to "Shaurrya Tele" in the
app. The Operator Console still shows "Dewin". The two planes each keep a name,
and nothing connects them. The tenant name is `organization.display_name`
(`infra/postgres/130_org_access_control.sql`). The Console name is
`organization.name` (`infra/customer_console/001`, line 53).

**Owner call, 2026-10-27.** One rename changes the display name on both planes.
The slug does not change. A customer admin rename also updates the Console name.

**Names.**
- The Console `organization.name` is the only name the Console stores. It has no
  legal-name column.
- No invoice exists yet, so no printed document changes today.
- When SC-5 builds the invoice, it adds a `legal_name` column and copies it onto
  each invoice. A later rename then never changes a past invoice.

**The operator path.** The operator BFF `POST /api/operator/orgs/rename`
takes `{org_slug, name}`.
- The Console session gives the rank. Rename needs EDITOR.
- The route checks the tenant door first. If the door is not configured, it
  answers 503 and changes nothing.
- The tenant act runs before the Console act, as in member removal. The gateway
  door is `PATCH /internal/operator/organizations/{slug}`. It uses the two tokens
  of the org purge, and the slug comes from the path.
- The Console act is the operator arm of one Console door,
  `POST /registry/orgs/rename`. It writes `organization.name`.
- A tenant refusal is relayed with its own status and `refused_by: "tenant"`.
  If the Console gives no answer or a 5xx, the route answers 502 and the caller
  can retry. A retry is safe, because both writes set the same value.

**The admin path.** `PATCH /admin/organization` commits first. A post-commit
mirror then calls the same Console door, deployment arm. The mirror is
best-effort, like `apps/services/gateway/gateway/routes/admin/members.py:575`.
- The deployment arm uses `_MEMBER_ADMIN_ROLES`. An admin with two organizations
  on one deployment gets 409, and the mirror logs the refusal.
- The gateway validates with `clean_display_name` on both paths, before any
  write. The Console door checks only that the name is not empty and is 80
  characters or fewer. The Console has no gateway dependency.
- Both gateway doors call one shared UPDATE body.
- The Console door reuses the `member_admin` capability. It adds no new one.

**The drift rule.** A Console outage during an admin rename leaves the two names
different. `reconcile()` sweeps only `console_mirrored_at IS NULL`, so it does
not repair this. The rule is:
- The admin mirror logs `org_rename_mirror_failed` with the slug and the name.
  It logs only when the Console is wired and the call fails. When `is_wired()`
  is false, it stays silent, so a dev box logs nothing.
- The Console derives the org from the actor. An admin who is an active Console
  member of a different org on the same deployment renames THAT org. So a 200
  must name the slug that the tenant renamed. A different slug logs
  `org_rename_mirror_wrong_org` at error, with both slugs, the name and the
  name that the Console replaced (review round 2, 2026-10-27).
- An operator rename repairs the drift, because it writes both planes.
- A drift sweep is not built. Build it only if the log line ever fires.

**The audit actor.** The Console half names the staff member (`staff.actor`).
The gateway door writes the literal `operator`, as member removal does. The admin
half calls `record_admin_change(admin.email, "org.renamed")`.

**Tenancy.** No new connection site and no new HTTP client. The tenant comes
from the path slug, never from the body. D64.5 allows the act: the organization
name is a commercial-record field, and the purge and member-removal doors
already write the tenant plane.

**No migration.** Both columns exist (R6).

**Done when.**
1. In a test, an operator rename sets `organization.name` (Console R8) and
   `organization.display_name` (gateway R8). The BFF test shows the tenant call
   goes first.
2. A customer admin rename updates both. With the Console down, it logs
   `org_rename_mirror_failed` and the tenant rename still succeeds.
3. The slug is the same before and after.
4. A name that is empty, over the limit or not printable gets 422 on both paths.
5. A viewer gets 403. An unknown slug gets 404.

**Fences.**
- Add `gateway/routes/admin/organization.py` to `_ALLOWED_CALLERS` in
  `test_console_dependency_boundary.py`, with a reason.
- Add an EDITOR row for the rename in `operator_roles.py`. The matrix fails
  closed, and `test_operator_role_matrix_source.py` checks it.
- Add the R8 suite `tests/unit/test_customer_console_org_rename.py` for the
  Console door. It uses `_DB_GATE`. Add it to the `pr-check.yml` hand-list.
- Add an order fence in the BFF `route.test.ts`: the tenant call comes first.

**Verify with.**
```
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_operator_door.py tests/unit/test_admin_organization_rename.py tests/unit/test_console_dependency_boundary.py tests/unit/test_operator_role_matrix_source.py tests/unit/test_customer_console_org_rename.py -q
uv run ruff check . --select F821,F601,F602,F502,F7,B006
cd workbench/operator_console && npx tsc --noEmit && npx vitest run src/lib/tenantDoor.test.ts src/app/api/operator/orgs/rename/route.test.ts
```

**Files.** All under `apps/services/` unless a path says otherwise.
- `gateway/gateway/routes/operator.py`: the new tenant door.
- `gateway/gateway/routes/admin/organization.py`: the admin path and the mirror.
- `customer_console/customer_console/main.py` and `store.py`: the Console door.
- `customer_console/customer_console/operator_roles.py`: the EDITOR row.
- `packages/acb_auth/acb_auth/console_resolve.py`: the mirror call.
- `workbench/operator_console/src/lib/tenantDoor.ts` and `src/lib/console.ts`.
- `workbench/operator_console/src/app/api/operator/orgs/rename/route.ts`: the BFF.
- `workbench/operator_console/src/app/customers/[slug]/Actions.tsx`: the button.
- The model to copy is `src/app/api/operator/members/remove/route.ts`.

**Board.** WS-31, CP-8. `organization_identity.md` OI-4 links here.

**CP-APP · The Aroh app for an organization (Metorite task 1105, 2026-10-30).**

**Status: BUILT 2026-10-30 on branch `mt-7d3489fd-aroh-seats`, not merged.**
Nobody applied migration 038 to a real database or minted a real key.

**Dated 2026-12-19 (Aroh, task 6395, Ishaan).** BUILT on branch
`aroh-fix-live-6395a`, dark. With `CUSTOMER_CONSOLE_APP_RESOLVE_ACTIVATES_INVITED`
on, resolve on an app box promotes an invited member (D50.3). It acts for a
single org only, and it takes no seat. The flag is off by default.

**Owner call, 2026-10-30.** The operator gives an organization the Aroh app
with N seats, for example 2 Aroh users beside its Metorite users. A member of
that organization signs in to Aroh with Metorite and gets a seat at once. There
is no second approval. Aroh's AI use comes from the organization's own AI
credits, so the operator gives no separate credits.

**The model.** Each part reuses a seam that exists.
- **The seat plan `aroh`** (kind `app`, inactive, price 0). An Aroh seat is a
  `seat_assignment` row with `plan_slug = 'aroh'` and `source = 'app'`. The count
  is the `seat_grant` sum for the plan. So `seats.py`, `lock_seat_capacity` and
  the partial unique index serve it. The plan is inactive, so the checkout does
  not sell it and the seat grid and the MRR do not count it.
- **`deployment.app`** names the app a box serves. NULL is a Metorite box. A
  unique partial index allows one box for each app.
- **`org_app`** is the app twin of `org_placement`: the organization has the app
  on a box, on or off. An organization keeps its ONE `org_placement` row on its
  Metorite box. The Aroh box never takes that row.
- **The Aroh box key** has `{resolve, seat_admin, serve}`. One key serves every
  organization and every member.

**The doors on the Aroh box.** The box the key belongs to decides the path,
never a header. `customer_console/apps.py` holds the rules.
- `POST /registry/resolve` reads `org_app`, not `org_placement`. It writes
  nothing: no Core seat, no app seat, no promotion of an invited member. The
  exceptions are the flag of task 6395 above, and the note of a sign-in that
  found no customer (task 711, `operator_console_redesign.md` §6.1, dark). A
  `removed` or `suspended` membership is invisible, because the Aroh box has no
  tenant plane to refuse that person.
- `POST /registry/seats` with `plan_slug: "aroh"` takes the member's seat. A
  member acts on their OWN seat with any role. An active owner or admin acts on
  any member's seat. `POST /registry/seats/release` frees a seat.
- The Router (`serve`) charges the member's organization. It refuses a member
  who holds no Aroh seat. When the box sends no `X-CC-Agent` or `X-CC-Module`,
  the Router meters the call as `aroh` for both.
- Every other door refuses an Aroh seat: the staff `POST /billing/seats` and the
  seat door of a Metorite box answer 400. A Metorite box may still free one.

**The hub contract.** The Aroh hub (`apps/hub` in the Aroh repo) calls these.
The credential is the Aroh box key: `Authorization: Bearer cc_depl_…`.

1. **Resolve.** `POST /registry/resolve`, body `{"email": "<member>"}`, with an
   optional `display_name`. Do not send `org_slug` (400).
   - 200, entitled: `{"identity_id", "app": "aroh", "organizations": [{
     "organization_id", "slug", "placement": null, "status", "seat":
     "already_held" | "not_allocated", "capabilities": {"sign_in",
     "write_seats", "use_ai"}, "trial_ends_at", "app_seats": {"purchased",
     "assigned", "available"}}]}`. The hub learns the org id here, from
     `organizations[0].organization_id`. It never sends an org id.
   - 200, **not entitled**: `{"organizations": [], "app": "aroh"}`. One answer
     for "not a member", "the org has no Aroh" and "Aroh is off".
   - 403 `organization is deleted`.
   - More than one organization in the list: the Console takes no seat for the
     hub. The hub shows a chooser or a refusal.
2. **Take a seat.** `POST /registry/seats`, body `{"actor_email": "<member>",
   "member_email": "<member>", "plan_slug": "aroh"}`. Send no `org_slug`. Leave
   out `source`, or send `"app"` or the default `"alacarte"`. The door writes
   `app`.
   - 200 `{"assigned": true, "plan_slug": "aroh", "seat": "allocated" |
     "already_held", "app_seats": {…}}`. It is idempotent.
   - **403 org not entitled:** `{"detail": {"reason": "app_not_entitled", "app":
     "aroh"}}`.
   - **409 seats full:** `{"detail": {"reason": "seat_cap_exceeded",
     "buy_more": {"plan_slug": "aroh", "purchased": 2, "assigned": 2,
     "additional_seats_required": 1, "price_inr": null}}}`. The hub shows "All
     2 Aroh seats are in use".
   - 403 `organization is suspended; seats are locked`, 404 for a target who is
     not a member, 409 for a member of two organizations with Aroh, 400 for a
     body the door refuses.
3. **Free a seat.** `POST /registry/seats/release`, the same body. 200
   `{"released": true | false, "app_seats": {…}}`. The hub frees the seat of a
   member by naming that member as `actor_email`.
4. **AI.** `POST /v1/chat/completions` and the other serving doors, with
   `X-CC-Member: <member>`, `X-CC-Member-Proven: 1` and `X-CC-Agent: aroh`.
   The Router charges the call to the member's organization. 403 when the
   member holds no Aroh seat.

**The operator doors.**
- `GET /orgs/apps?org_slug=` (`viewer`): the switch, the box, the seats, who
  holds them, and the Aroh AI use (calls, credits, our cost, per member). A call
  is Aroh use when `usage_event.agent = 'aroh'`.
- `POST /orgs/apps` (`admin`, elevated), body `{org_slug, app, enabled, seats,
  reason}`. The first ON takes the box that `deployment.app` names. A count
  below the seats in use is a 409. OFF keeps the seats. A locked lifecycle is a
  403. No box is a 409. It shares `_write_seat_count` with
  `POST /billing/seats/count`.
- The operator frees a seat with `POST /billing/seats/release` and
  `plan_slug: "aroh"`.

**Connect Aroh (owner request, 2026-10-30).** The owner assigns Aroh's router
key from the Operator Console, on the `/aroh` page. `customer_console/app_hub.py`
is the client. It is the one outbound call from the Console to a box, and only
these operator doors call it.
- **Settings.** `app_connection.base_url` (default
  `https://aroh.dev.metorite.com`) and `app_connection.operator_token_enc`, the
  hub's operator token encrypted with `CUSTOMER_CONSOLE_ENCRYPTION_KEY`. Door:
  `POST /apps/connection/settings`, body `{app, base_url, operator_token}`.
  No read returns the token. The page shows its last four characters.
- **Connect, and Rotate.** `POST /apps/connection/connect`, body `{app,
  confirm: "aroh"}`. The Console mints a new Aroh box key with exactly
  `{resolve, seat_admin, serve}` and commits it. Then it sends
  `PUT <base_url>/hub/api/router-key`, body `{"key": "cc_depl_…"}`, header
  `Authorization: Bearer <hub operator token>`. If the hub accepts, the Console
  revokes the key the hub held before. If the hub refuses, the Console revokes
  the new key and answers 502.
- **Disconnect.** `POST /apps/connection/disconnect`. The Console revokes the key
  first, then sends `DELETE <base_url>/hub/api/router-key`.
- **Status.** `GET /apps/connection?app=aroh&probe=true` reads
  `GET /hub/api/router-key`. `app_hub.py` also has clients for
  `GET /hub/api/orgs`, `GET /hub/api/seats?org=` and
  `POST /hub/api/seats/{id}/suspend|resume|release`. No page uses them yet.
- 🔴 **OWNER-GATE in the UI flow.** Settings, Connect and Disconnect each need
  `admin` with an elevation window, and Connect and Disconnect need the typed
  name `aroh`. These are the only HTTP routes that mint a deployment key, and
  they mint only the Aroh box key with its fixed set.

**The mint CLI.** `python -m customer_console.deployment_keys` mints a key for
any box (`mint`) and adds capabilities to a live key (`grant`). The runbook
`deploy/hostinger/CUSTOMER_CONSOLE.md` step 4 uses it.
Its third command, `register`, writes the row of a box and mints nothing (task
6003). Each Aroh release runs it, because "New customer" needs the row.

**Gate.** Building and testing all of it is AGENT-SAFE. Applying migration 038,
minting a real key, growing a real key and turning Aroh on for a real
organization are OWNER-GATE (§8 gates 4, 7 and 8).

**Fences.**
- `tests/unit/test_customer_console_aroh_app.py` (R8, in the `pr-check.yml`
  must-run list): the migration, the operator doors, resolve, the seat, the
  Router meter and the credit draw, the mint CLI, and Connect Aroh against a
  mock hub.
- `tests/unit/test_customer_console_apps.py`: the pure rules, the role matrix
  rows and the static shape of 038.
- `workbench/operator_console/src/lib/aroh.test.ts`: the Aroh tab and `/aroh`.

**Verify with.**
```
export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1:5442/cc_platform
uv run pytest tests/unit/test_customer_console_aroh_app.py tests/unit/test_customer_console_apps.py -q
cd workbench/operator_console && npx tsc --noEmit && npx vitest run src/lib/aroh.test.ts
```

**CP-9 · The payment-provider seam (Razorpay), and the money→entitlement path.**
◐ **SUBSTRATE HALF BUILT 2026-08-18** (minted the same day) — the ticket three
documents already cited and nobody had written.

> ### What is built, and what is deliberately not — 2026-08-18
>
> **Built (the substrate half the GO-NARROWED re-audit cleared):** migration
> `007_payments.sql` (`payment_order`, `payment_order_line`, `payment_event`,
> and SC-4g's `discount_code` + `discount_redemption` — one migration, because
> a redemption references an order and splitting them would create a window in
> which the FK has no target; number taken by listing the directory at build
> time, R1) · `customer_console/payments.py` (the paise conversion, the order
> state machine, the GST and discount arithmetic, the `PaymentProvider`
> protocol, `RazorpayProvider` over `httpx` with **no SDK dependency**,
> `FakeProvider` with the **real** HMAC-SHA256 signer, and the one
> `fulfil()`) · `lifecycle.can_pay` appended **last** with `STATES` converted
> to keyword construction · `credits.LEDGER_REASONS` · the order/discount SQL
> in `store.py` · `auth.organization_for_payment` (**not** a fifth scheme —
> the same key resolution, a different lifecycle gate) and
> `auth.razorpay_webhook_event` (the signature verifier, registered in
> `AUTHENTICATING_DEPENDENCIES`) · six routes in `main.py`: `POST
> /billing/orders`, `GET /billing/orders/{id}`, `GET /billing/orders`, `POST
> /billing/orders/{id}/redeem`, `POST /billing/webhooks/razorpay`, `POST
> /discounts` · **115 tests** in `tests/unit/test_customer_console_payments.py`
> (105 at the build, **+5 from the 2026-08-19 verification repair** — F1's
> completed cross product, F2's paid-orphan fence, F5's two walk-depth fences
> and F7's contents pin — **+5 from the 2026-08-19 adversarial-review repair**:
> the failed-then-captured P0 fence, the failed-attempt-leaves-the-order-open
> fence, the capture-after-abandonment ERROR fence, the failing-redeem-attempt
> log fence and the structural `test_no_code_path_drives_an_order_to_failed`;
> two existing fences were rewritten because they pinned the P0 rather than the
> design)
> against a real Postgres 16, **0 skipped**, joined to §7's command block and
> to `pr-check.yml`'s skip-guard (6 Console suites → **7**) in this same
> change. Every load-bearing fence was shown **red first** under a recorded
> mutation.
>
> **Not built, and named rather than left to drift:** SC-4a's checkout UI and
> its two write proxies · the operator code-issue *surface* (the API is here;
> rendering it is CP-8) · the invoice document (SC-5b/5c) · the four-item flip
> set. All four are the held-back surface half of §6's sequencing note.
>
> **Three decisions taken during the build that no clause named** — recorded
> here rather than in a commit message, all three agent-proposed defaults the
> owner may overrule (D16/D17):
>
> 1. ⚠️ **9.3(4)'s fence needed a SECOND exemption, and it is a deviation from
>    "exactly ONE edge is permitted".** Built against the tree, the transitive
>    fence is red on a **pre-existing** edge this ticket did not know about:
>    `POST /v1/chat/completions` is organization-key authenticated (CP-3) and
>    **CP-6 made it write the metering draw** — `chat_completions →
>    store.record_usage → store.add_credit` → `credit_ledger`. That shipped on
>    2026-08-12, six days before CP-9. It is **not** what CP-3's lesson forbids
>    (there, the metered party *reported its own usage* and a negative figure
>    minted 100,000 credits; here the customer's key opens the route but **our**
>    infrastructure decides the amount, from tokens the Router counted). The
>    fence was **not narrowed** — that is the CP-6 failure mode B1 names. The
>    edge is exempted **by name**, in a **separate** constant
>    (`METERING_EXEMPTION`) with its **own** count-and-contents fence, so
>    `test_the_fulfil_allow_list_has_exactly_one_entry` still pins exactly one
>    entry and the deviation is visible rather than smuggled into the list the
>    ticket counts. A second fence asserts the exemption is still *needed*, so
>    it is deleted rather than inherited when the draw moves behind the internal
>    token. **A finding for the board**, in the sense CLAUDE.md §5 means:
>    recorded, not refactored.
> 2. **The provider order is created at `POST /billing/orders` and REPLACED by
>    a partial redemption.** §9.4 requires the create route to 503 without
>    credentials, which means it reaches the seam; SC-4g (iv) requires the ₹0
>    path to make **zero provider calls**. Both hold: the redemption path calls
>    the provider only when money is still owed (and then for the **discounted**
>    amount — a provider order created once for the pre-discount total would
>    collect it, overcharging the customer and failing our own amount check),
>    and a 100% redemption calls nothing, sets `provider='none'` and NULLs
>    `provider_order_id`.
>
>    🔴 **Named residual — and it is NOT harmless. Corrected 2026-08-18
>    (verification finding F2).** This read *"an unpaid provider order to expire
>    at Razorpay — the harmless orphan direction"*. **The orphan has a PAID
>    direction**, and that sentence would have been read as reassurance by
>    whoever builds SC-4a. Detaching or replacing a provider order does not
>    retract it *at the provider*: order #1 keeps a live payment link, and a
>    customer who pays it produces a signature-verified capture whose
>    `order_id` matches **no row here** (the ₹0 path NULLs
>    `provider_order_id`; a partial redemption overwrites it). Measured against
>    the built code: webhook → **200** `{recorded: true, fulfilled: false}`, a
>    `payment_event` row with `order_id` NULL, **nothing granted**, and the 200
>    is precisely what stops Razorpay retrying. **A capture with no matching
>    order is money received with nothing granted** — say it that way, because
>    "orphan" makes it sound like a stray row.
>
>    Why it is nonetheless **unreachable in this slice**, stated so the severity
>    is not over-read either: nothing writes `attempted`, there is no checkout
>    UI, and no Razorpay account exists (§9.7). It becomes reachable the moment
>    SC-4a renders a payment link. What answers it, in order:
>    - **CP-8's reconciliation OWNS the NULL-`order_id` receipts** — added to
>      its scope in §6 rather than left implied. They are the only record that
>      the money arrived, so they are kept deliberately, never cleaned up.
>    - **The webhook's unknown-order arm alerts at `ERROR`**, carrying the
>      amount and both provider identifiers in its structured fields so the
>      payment is findable at the provider from the log line alone. It logged at
>      `warning` with only the event id until F2. Fence:
>      `test_a_capture_with_no_matching_order_is_kept_and_alerted_at_error`.
>    - **SC-4a must never expose a replaced order's payment link** — one
>      sentence added to its ticket, because the surface is where this is
>      actually prevented.
>
>    **Consequence worth stating:** because the create route 503s without
>    credentials, even the ₹0 flow needs the three Razorpay variables set —
>    which is an owner act (§8 gate 3).
> 3. **`CreditGrantRequest.reason` is now validated against `LEDGER_REASONS`.**
>    SC-4g (v) says the narrowing "comes first" and the `CHECK` constraint is a
>    later contract-phase migration (R6); without the narrowing the structural
>    call-site fence would have had a hole exactly where the free-form reason
>    lives. Operator-only surface; every existing caller already passed a
>    member. A non-member is now 422.
>
> Two smaller notes: `attempted` has **no writer in this slice** (the surface
> half writes it when the customer opens the provider's checkout; the edges
> exist now so that slice needs no graph change), and `expires_at` is enforced
> **lazily**, at the next write that touches the order — the sweep belongs with
> CP-8's console rather than with a scheduler that has nowhere to report. It is the seam D19.5 chose and `saas_multitenancy.md` §4.3
designed; §2's non-goal that pointed at CP-8 for it is corrected there. Every
decision below is an **agent-proposed default the owner may overrule** (the
D16/D17 convention), taken 2026-08-18 against the code rather than from the
corpus, because the corpus was the thing that was wrong.

**Why it is a whole ticket and not a wire.** The three interesting parts are not
the provider call. They are: (1) a customer-authenticated **write** path into a
service whose customer credential is read-only *by design* (CP-3's lesson);
(2) an **idempotent** capture, because a webhook is delivered more than once by
contract; (3) **one** fulfilment function, because the ₹0 discount path (WS-30
SC-4g, D42) must write byte-identical records to the paid one, and two
implementations of "grant what was bought" is how a customer ends up paying for
something the free path gave away.

**9.1 · What is sellable through it at launch: the seeded, priced subscription
ladder — and nothing else.** `002_seed_catalog.sql` is the source of the line
items: `core` ₹600, the app-bearing Centers ₹600, the slices-only Centers ₹300,
`company` ₹0, `builder` ₹500, `workflows` ₹300, `all_centers` ₹1,800,
`complete` ₹3,000 (D23/D24). **Credit packs are NOT sellable at launch** —
`plan_catalog.kind` is `CHECK (kind IN ('core','center','addon','bundle'))`
(`001_customer_console.sql:144`), no pack row exists, and no pack ladder is
priced anywhere in the corpus. Pricing one is the owner's commercial act
(D19.2 fixes the ₹10 credit *unit*, never a pack ladder; §8 gate 4, §9 item 4).
An order line whose `plan_slug` is not an **active** `plan_catalog` row is
refused **400**, so the checkout cannot sell a thing the catalog does not price.

**9.2 · `payment_order` and its state machine.** A new table on **this service's
own ladder**, `infra/customer_console/` — **the migration number is taken by
listing that directory at build time and re-checked at merge (R1)**. *(On
2026-08-18 the ladder was 001–006 and the next free number was 007. That is a
measurement of that day, not an instruction; R1 exists because three collisions
in two weeks came from sentences exactly like the one in these brackets.)*

```sql
payment_order(id UUID PK,
  organization_id UUID NOT NULL REFERENCES organization(id),
  status TEXT NOT NULL CHECK (status IN
      ('created','attempted','captured','failed','abandoned')),
  provider TEXT NOT NULL CHECK (provider IN ('razorpay','none')),
      -- 'none' = the ₹0 redemption path, which deliberately never reaches a provider
  provider_order_id TEXT UNIQUE,            -- NULL on the 'none' path
  gross_paise BIGINT NOT NULL CHECK (gross_paise >= 0),
  discount_paise BIGINT NOT NULL DEFAULT 0 CHECK (discount_paise >= 0),
  taxable_paise BIGINT NOT NULL,            -- gross - discount, the GST base
  gst_paise BIGINT NOT NULL, total_paise BIGINT NOT NULL,
  gst_split TEXT CHECK (gst_split IN ('cgst_sgst','igst')),
  customer_gstin TEXT, place_of_supply TEXT,     -- snapshot, see 9.6
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  terminal_at TIMESTAMPTZ);

payment_order_line(id UUID PK, order_id UUID NOT NULL REFERENCES payment_order(id),
  plan_slug TEXT NOT NULL REFERENCES plan_catalog(slug),
  quantity INT NOT NULL CHECK (quantity > 0),
  unit_price_paise BIGINT NOT NULL);

payment_event(provider_event_id TEXT PRIMARY KEY, order_id UUID, kind TEXT,
  received_at TIMESTAMPTZ NOT NULL DEFAULT now(), body JSONB);
```

**The state machine, with its terminal states named:**
`created → attempted → captured | failed | abandoned`. **`captured`, `failed`
and `abandoned` are terminal** — no edge leaves them, and the transition
function refuses anything not on the graph, exactly as
`lifecycle.can_transition` does for organizations (**extend that idiom, do not
invent a second one**). `abandoned` is written by **expiry**, never by the
customer: a customer who walks away tells you nothing, and an order that stays
`created` forever is the state that makes "how many orders are open" unanswerable.

⚠️ **`failed` has NO writer in this slice** *(2026-08-19, review P0(a) — see
9.5)*. It is on the graph for an explicit customer **cancel** the surface half
may add; a failed payment **attempt** is attempt-level and closes nothing,
because one provider order accepts many attempts until one captures. Two states
therefore sit on the graph unwritten today — `attempted` and `failed` — for the
same reason: the edges exist now so SC-4a needs no graph change.

**Every money column is integer paise, and the conversion happens once.**
`plan_catalog.price_inr` stays `NUMERIC(12,2)` in rupees — prices are data and
the D23/D24 ladder is denominated in rupees — and exactly one named function
(`payments.paise(price_inr) -> int`) converts, at order creation, from the
catalog row. Rationale: Razorpay's API is denominated in paise, and a rupee
amount that round-trips through JSON as a float is how ₹1,800.00 becomes
₹1,799.99 in a place nobody looks. **Fence:** a structural test that no column
in these tables is `NUMERIC`/`REAL`/`DOUBLE` and no route in the checkout path
builds an amount from a `float`.

**9.3 · The auth answer: NO fifth scheme. The org key gains exactly two writes,
neither of which can move value.** This is the question the audit stopped on —
`main.py:5-24` declares four schemes, the `cc_live_` organization key is
**read-only by design** (it reaches `/me` and `/me/billing`), every write route
takes `Operator`, and `main.py:1621-1634` (`my_billing` — *re-anchored 2026-08-20
on `ws-31-seats-mvp` from `:1386-1397`; earlier `:1213-1224`*) forbids the
workbench from holding the operator token. A checkout is a customer write, so something had to give. The
answer that gives least:

1. **The org key stays read-only for every existing route.** Nothing already
   shipped changes.
2. It gains **two** checkout writes, chosen because **neither can move value by
   itself**:
   - `POST /billing/orders` — creates a **pending intent**. It writes
     `payment_order` + `payment_order_line` and nothing else. **No entitlement,
     no seat, no ledger row, no subscription change.**
   - `POST /billing/orders/{id}/redeem` — **presents** a discount code. It
     writes `discount_redemption`, updates the order's money columns, and
     **GRANTS when — and only when — a verified operator-issued code brings
     `total_paise` to 0**, by calling the same `payments.fulfil()` the capture
     path calls (9.6). It grants nothing on its own authority.
     > ⚠️ **Corrected 2026-08-18 (repair round, B1).** This read *"it grants
     > nothing"*, and that was wrong in a way that would have been resolved by
     > the implementer in the worst direction. It contradicted **9.6's
     > two-call-site rule** — redemption **is** one of the two call sites — and
     > it made **9.3(4)'s fence red by construction**, because that fence is
     > transitive and `redeem → payments.fulfil → store.grant_seats` writes
     > `seat_grant`. An implementer who meets a fence that cannot pass narrows
     > the fence; that is the **CP-6 failure mode**, and a fence narrowed to fit
     > is worth less than no fence at all. What is true is narrower and is
     > already argued in (3): **the code is the pre-authorization.** The org key
     > still cannot mint value — it can only present a bearer secret that
     > somebody holding `Operator` issued, against an order that the key's own
     > organization owns (7).
3. **Value moves on exactly two events, and both carry an authority the caller
   does not hold:** (a) a **provider webhook whose signature verifies**, or
   (b) redemption of a **valid operator-issued code** — where the code itself
   *is* the pre-authorization, issued under the `Operator` scheme (WS-30 SC-4g
   clause 4). A customer cannot mint either.
4. **The CP-3 fence class extends — transitively, with exactly ONE named
   carve-out.** CP-3's lesson was that the org key must not reach the meter.
   The new, wider fence: **no route reachable by the organization key writes
   `org_subscription`, `seat_grant`, `seat_assignment` or `credit_ledger`** —
   and **transitively**: over `app.routes` × their dependency trees × the call
   graph of the `store`/`payments` functions those routes reach, not just the
   route body. Structural, not an example test. Fence name:
   `test_no_org_key_route_writes_an_entitlement_or_ledger_row`.

   **The carve-out, allow-listed BY NAME** *(added 2026-08-18 with B1's
   answer)*: exactly **one** edge is permitted, and it is written as a
   `(route function, callee)` **pair** —
   `("redeem_discount_code", "payments.fulfil")`. A pair rather than a
   sentence like *"redeem may write seats"*, because the sentence is a general
   licence and the pair is not: every other callee on that route, and every
   other org-key route, stays red. The allow-list lives beside the fence, in
   the test module, never in application code — a production allow-list is a
   switch somebody flips under deadline.

   **The carve-out's own fence:**
   `test_the_fulfil_allow_list_has_exactly_one_entry` — it asserts the count
   **and the pair's contents** (exactly `("redeem_discount_code",
   "payments.fulfil")` — a count-only assertion would pass on a swapped pair
   such as `("create_order", "payments.fulfil")`; hardening added 2026-08-18
   at re-audit). Mutating the list to add **any** second path goes **red**,
   and its failure message names the two authorised ways to move value (issue
   a code, or capture a payment) so the next agent reads a decision rather
   than an obstacle. An allow-list that grows quietly is the fence deleting
   itself one entry at a time.

   ⚠️ **The pair licenses a SUBTREE, so `fulfil`'s contents are pinned too**
   *(added 2026-08-18, verification finding F7)*. The walk **stops descending**
   at an allow-listed callee — that is what "permitted" means — so everything
   reachable *inside* `payments.fulfil` is unfenced **from that route**: a
   fourth entitlement writer added inside `fulfil` would land under the
   customer's own key with no fence going red anywhere. Closed by a second
   contents pin, `test_fulfil_reaches_exactly_the_three_named_writers`:
   `fulfil`'s transitively reachable writer set is **exactly**
   `{store.activate_subscription, store.add_credit, store.grant_seats}` — §9.6's
   three, no more. Red-first evidence: a transient `store.release_seat` call
   inside `fulfil` fails it with `store.release_seat` in the difference. If a
   fourth is ever wanted, the question is not whether to widen the set; it is
   whether a customer-presented discount code should be able to cause that
   write.

   ⚠️ **The walk's DEPTH is fenced separately** *(added 2026-08-18, finding
   F5)*. The transitive claim rides one loop, and that loop's depth was
   unfenced: narrowing it to direct callees left all 105 tests green, because
   the fence above asserts an **empty** list and a walk that goes nowhere
   returns one. Two fences now feed the walk graphs whose answer is known and
   non-empty — `test_the_walk_reports_a_three_hop_chain_on_a_graph_we_built`
   (three synthetic modules parsed by the real graph builder, writer three hops
   out) and
   `test_the_real_walk_crosses_intermediates_when_nothing_is_permitted` (the
   real tree with the permitted set emptied, where both licensed edges reappear
   through an intermediate). Both go red under the depth-1 narrowing; the fence
   they defend does not.
5. **The lifecycle gate for paying is NOT `can_use_ai`.** Measured 2026-08-18:
   `auth.organization_from_key` 403s when
   `lifecycle.capabilities_of(status).can_use_ai` is false
   (`auth.py:217`), so a `suspended` or `cancelled` organization cannot present
   its key at all — i.e. the customer who most needs to pay is the one the door
   is shut on. That contradicts `lifecycle.py`'s own stated doctrine (*"a
   suspended customer who cannot log in cannot pay you"*). CP-9 therefore adds
   **`OrgCapabilities.can_pay`** to the **one** state machine (never a second
   frozenset beside it): true for `trial | active | past_due | suspended |
   cancelled`, false for `deleted` only. The checkout dependency reuses
   `organization_from_key`'s key resolution and gates on `can_pay`.
   **Fence:** `test_a_suspended_org_can_create_an_order_and_a_deleted_one_cannot`.

   ⚠️ **HOW `can_pay` is added matters, and the trap is positional** *(recorded
   2026-08-18, repair-round nit 3)*. `lifecycle.STATES` is built with
   **positional** arguments — `OrgCapabilities("trial", True, True, True, True)`,
   six rows at `lifecycle.py:64-78`. A field inserted anywhere but **last**
   silently re-maps every existing row's booleans, and every existing test keeps
   passing while `suspended` quietly becomes AI-enabled. **Rule: append
   `can_pay` LAST in the dataclass AND convert the six `STATES` rows to
   keyword construction in the same edit**, so the field after this one cannot
   be added wrongly. Two comments in the tree count *"four booleans"* and go
   stale the moment it lands; they are listed under *Build-slice edits* below.

   **What `can_pay` buys — and what it deliberately does NOT** *(answered
   2026-08-18, B9; agent-proposed default, D16/D17)*. It grants **exactly**:
   create an order, read your own orders (9.3a), redeem a code. Nothing else,
   and in particular:
   - **Capture does NOT transition `organization.status`.** A suspended org
     that pays is still `suspended` the microsecond after the webhook returns
     200. Fulfilment writes `org_subscription`, `seat_grant` and (later)
     `credit_ledger`; it never touches the `organization` row.
   - **The reason is CP-2a's transition-graph discipline.** `POST /orgs/lifecycle`
     is `Operator`-only (`main.py:637`, `set_lifecycle` — *re-anchored
     2026-08-19 from `:500`*) and `assert_transition` refuses every
     off-graph move precisely so the lifecycle has one writer. Letting a
     **webhook** drive it makes an *outside system* the writer of our account
     state: a replayed capture, a provider bug, or a captured-then-refunded
     payment would reinstate an account nobody decided to reinstate. An
     unattended callback must not drive a state machine whose whole value is
     that a human is on every edge.
   - **Reinstatement stays a manual operator act**, and the expected flow is
     the deliberate **two-step**: *customer pays → the operator sees a
     `captured` order for that org → the operator posts `suspended → active`
     through `POST /orgs/lifecycle`.* Today the operator sees it through the
     `Operator` scheme's reads; **CP-8 is the console that renders it and CP-8
     is UNBUILT** — so at launch step 2 is a query, not a screen. Said plainly
     rather than implied.
   - **Named residual:** a customer who pays at 2am stays suspended until an
     operator acts. Accepted at one-customer volume (D36) and revisited by
     giving the operator an **alert/queue** (CP-8), never by wiring the webhook
     into `lifecycle`.
6. **Named residual, not hidden:** an organization-key holder can create
   **unlimited pending orders** — and, extended 2026-08-18 (repair-round nit 4),
   make **unlimited redeem attempts** against those orders. Both are bounded by
   construction: an order has no value effect and expires, so its cost is table
   rows; a redeem attempt is a guess at a **bearer secret** whose prefix and
   256-bit secret come from `keys.py`'s `mint_key`, answered by a refusal shape
   that is the same for unknown and wrong-org (7, and SC-4g done-when 4), so it
   is neither an existence oracle nor a feasible search. **Rate limiting is
   deliberately deferred for both** and named here rather than discovered
   later; it belongs with the first abuse signal, and inventing a limiter with
   no data is how you pick the wrong number. What would change that call is a
   *measured* attempt rate — so the redeem route logs refusals with the
   presented **prefix only**, which is the signal a limiter would later be
   sized from.
   ⚠️ **The log line therefore runs BEFORE the code is verified** *(corrected
   2026-08-19, adversarial-review P2-1)*. As shipped it sat *below*
   `_verified_code`, which raises on all four refusal shapes — malformed,
   unknown prefix, wrong secret, wrong organization — so the "measured attempt
   rate" this clause defers the decision to was **zero under exactly the
   probing traffic a limiter would be sized against**; the only attempts
   counted were the ones that succeeded. Prefix-only still binds: the secret
   never lands in a log. **Fences:**
   `test_a_redeem_attempt_logs_the_prefix_and_only_the_prefix` (the success
   case) · `test_a_failing_redeem_attempt_is_logged_and_carries_no_secret`.
7. **Every order route resolves the organization FROM THE KEY, and a foreign
   order is indistinguishable from a missing one** *(added 2026-08-18, B5 —
   there was no ownership predicate anywhere in this ticket)*.
   `POST /billing/orders/{id}/redeem` and **every** order read (9.3a) take the
   organization from `organization_from_key`'s resolution — never from the
   path, the body or a header (R11) — and answer **404 with a byte-identical
   body** for both *"that order belongs to another organization"* and *"no such
   order"*. One shape, one status, one body: `{"detail": "no such order"}`,
   naming nothing. A 403-for-foreign / 404-for-unknown split is a membership
   oracle over other tenants' order ids, which is CP-3's lesson in the one
   place order ids are guessable (they are UUIDs, but the refusal shape is the
   control, not the entropy). The operator-side idiom stays as it is —
   `_org_id`'s 404 names the slug (`main.py:449-455` — *anchor re-measured
   2026-08-19 at the slice-4 re-audit to `:436-442`, then shifted +13 by the
   same PR's `ProvisionRequest` insert and re-corrected at review; it
   originally said `:276-282`, an unrelated order-read model*) because the
   operator is cross-org **by design**; that is the contrast, not the
   precedent.
   **Fence:** `test_a_foreign_order_and_an_unknown_order_refuse_identically` —
   two organizations, org A attempts to read and to redeem against org B's
   order id and against a random UUID, and the four responses are compared
   **status and body bytes**, not merely "both are 4xx".

**9.3a · Reading an order back — the two routes B6 found missing.** *(Added
2026-08-18. As minted, this ticket wrote orders and gave nothing the power to
read one, so **WS-30 SC-4a done-when 5** — "a failed or abandoned payment grants
nothing and **says so** on the page, naming what to do next" — was unbuildable:
the page had no way to learn a state that only exists in this service. These are
**reads on a credential that already reads** (`/me`, `/me/billing`), so they mint
no scheme, need no carve-out, and touch 9.3's "exactly two writes" not at all.)*

| Route | Auth | Answers |
|---|---|---|
| `GET /billing/orders/{id}` | organization key, `can_pay` | one order — **own org only**, 9.3(7)'s predicate |
| `GET /billing/orders` | organization key, `can_pay` | that org's orders, newest first |
| `GET /billing/catalog` | organization key, `can_pay` | the **active** catalog rows, `sort_order` — §6 item (f), built 2026-08-19 |

*(The third row is §6 item **(f)**'s catalog read, not an order read. It lives
in this table because this is where the customer-key **read** surface is
written down, and a second table would be a mirror. Same credential, same
`can_pay` door, same "mints no scheme" argument; its shape and its two fences
are in item (f) itself.)*

**Response shape — the single order.** `{ id, status, provider, gross_paise,
discount_paise, taxable_paise, gst_paise, total_paise, gst_split, expires_at,
created_at, terminal_at, lines: [{ plan_slug, quantity, unit_price_paise }],
discount: { code_prefix, discount_paise } | null }`. Integer paise on the wire,
as everywhere else (9.2) — the browser formats, it never arithmetics.
**Deliberately absent:** `provider_order_id` and any provider payload. The
customer's browser has no use for the provider's identifiers, and a field
nothing reads is a field somebody eventually reads (`_capability_block`'s
argument, `main.py:791`). `code_prefix` never carries the code's secret, per
SC-4g (i).

**The list.** Same objects without `lines`, ordered `created_at DESC`, capped at
a **named** page size (50) with an explicit `next` cursor — never an unbounded
`SELECT *` on a table a customer can grow without limit (9.3(6)'s residual is
exactly that). Filter parameters are `status` only, validated against 9.2's
state set; an unknown value is **400**, not silently ignored.

**Fences:**
- `test_an_order_read_is_scoped_to_the_key_and_refuses_identically` — 9.3(7)'s
  shared fence covers both routes; the list of org A **never** contains an order
  of org B, asserted by seeding both and comparing ids, not counts.
- `test_the_order_read_carries_no_provider_identifiers` — structural over the
  response model, so a later field addition has to argue with a red test.

**9.4 · The provider seam, and what ships without an account.**
`customer_console/payments.py`: a `PaymentProvider` protocol with
`create_order(...)`, `verify_webhook(raw_body, headers) -> Event | None`, and a
`RazorpayProvider` implementing it **over the HTTP API with `httpx`** — the
service's existing HTTP client. **No `razorpay` SDK dependency is added**: the
integration is two endpoints and one HMAC, and adding a package to a
*cross-tenant* service is a supply-chain decision rather than a convenience. If
the build finds an HTTP call genuinely insufficient, add the dependency then and
say why in the PR.

Credentials come from env with **no defaults** —
`CUSTOMER_CONSOLE_RAZORPAY_KEY_ID`, `_KEY_SECRET`, `_WEBHOOK_SECRET`, following
D41.1's naming — and **absent means the seam REFUSES**: `POST /billing/orders`
returns **503** naming what is missing (the `route.ts:34-36` posture, not a
localhost default), and the webhook route 503s rather than accepting a body it
cannot verify. That, plus `purchaseEnabled` staying `False` at `main.py:1438`
(*re-anchored 2026-08-19 from `:1266`, then again the same day for §6 item
(f)'s route*),
is how this ships dark: **absence of credentials and absence of a UI**, both
observable, neither a flag nobody reads (CP-4's amendment is the precedent).

**The agent-safe half is everything:** a `FakeProvider` with **recorded response
fixtures** and a **fake signer that computes the real HMAC-SHA256 signature over
the raw body** with a test secret. Only the network is fake — the signature
algorithm under test is the shipped one. Same shape as `router.set_provider_call`
(CP-4), for the same reason: a test that needs a real account is a test nobody
runs, and here it is worse — nobody may *create* the account (9.7).

**9.5 · The webhook: signature first, idempotent second.**
`POST /billing/webhooks/razorpay`.

- **Signature verification is MANDATORY and happens before the body is parsed as
  anything but bytes.** Unsigned or mis-signed ⇒ **400**, logged, nothing read,
  nothing written. Never 200-and-ignore: a provider that receives 200 stops
  retrying, so "accept and drop" silently loses captured payments.
  ⚠️ **The comparison is over BYTES, not over `str`** *(corrected 2026-08-19,
  adversarial-review P2-2)*. `hmac.compare_digest` on two `str` arguments is
  **ASCII-only** and raises `TypeError` otherwise, and Starlette decodes header
  bytes as latin-1 — so a single byte above 0x7F in `x-razorpay-signature` was
  an unhandled **500** on the one route that carries no bearer token by design
  (reachable the moment credentials are configured). A hostile header is a
  refusal, because a non-hex value cannot equal a hex digest. **Fence:**
  `test_a_non_ascii_signature_header_is_refused_not_a_crash`.
- ⚠️ **It must register its verifier in `auth.AUTHENTICATING_DEPENDENCIES`**
  (`auth.py:344-349`; the set is declared at `:344` and a new entry goes inside
  it, at `:345-348` — anchor re-measured 2026-08-18). The webhook is a door with
  no bearer token, so expressed naively it would make CP-2b clause 1's fence
  (`test_the_unauthenticated_route_set_is_exactly_health`) go red — correctly.
  The signature check **is** this route's authenticating dependency; express it
  as one and the existing fence covers it on the day it lands.
- **Two guards, and they are NOT the same guard.** *(Rewritten 2026-08-18, B8.
  The previous text attributed duplicate-safety to `provider_event_id` alone,
  which is wrong for the provider D19.5 chose — and wrong in the direction that
  double-grants.)*
  1. **`payment_event.provider_event_id` PRIMARY KEY = TRANSPORT-level dedup.**
     It makes the *same* delivery, delivered twice, a no-op. That is the retry
     case and nothing more. This is CP-3's `(organization_id, request_id)`
     idempotency applied one layer out.
  2. **The terminal-state rule = the MONEY guard.** **Razorpay sends DIFFERENT
     event ids for one capture** — `payment.captured` and `order.paid` are two
     events, two ids, one payment — so the primary key does not see them as
     duplicates and never will. What makes the second one harmless is 9.2's
     state machine: `captured` is **terminal**, so a fulfilment attempt against
     an already-`captured` order is a **no-op that returns 200** and logs at
     info. Both events are *recorded*; exactly one *fulfils*.

     🔴 **The no-op clause is scoped to `captured` and to NOTHING else.**
     *(Corrected 2026-08-19, adversarial-review P0(b). As written it said
     "terminal", and the code took it literally: one `except TransitionRefused`
     arm logged `payments.already_fulfilled` at **info** for every terminal
     state.)* A fulfilment refused because the order is `captured` is the
     benign duplicate. A fulfilment refused for **any other** reason means a
     signature-verified payment of the correct amount arrived and **nothing was
     granted** — the same class as the NULL-`order_id` receipt, and it takes
     the same severity and the same three structured fields
     (`amount_paise`, `provider_order_id`, `provider_payment_id`):
     `payments.capture_after_terminal` at **ERROR**. Reachable today only via
     `abandoned` — a capture landing after the TTL sweep ran. **Fence:**
     `test_a_capture_after_abandonment_alerts_at_error`.

  Together these are what SC-4a's *"a duplicate webhook credits once"* actually
  rests on — the event-id key alone does not deliver it.
  **Fence:** `test_two_different_event_ids_for_one_order_fulfil_exactly_once` —
  deliver `payment.captured` and `order.paid` for one order and assert **two**
  `payment_event` rows and **one** set of written records. ⚠️ A fence that
  delivers the *same* event id twice does not test this at all, and is the
  fence this ticket would otherwise have shipped; keep both, they answer
  different questions.
- 🔴 **A failed payment ATTEMPT is not a failed ORDER.** *(Added 2026-08-19,
  adversarial-review P0(a) — the shipped code had it the other way and it was
  a money-losing defect, not a wording one.)* **One Razorpay order accepts many
  payment attempts until one captures**: a UPI collect that times out, a card
  the issuer declines, a 3DS step the customer abandons. `payment.failed` is
  therefore an **attempt-level** event — it is **recorded** (the receipt is what
  SC-4a's *"a failed payment says so"* reads) and **logged at info**
  (`payments.attempt_failed`), and it **transitions nothing**. The order stays
  open for the next attempt until it is captured or the TTL abandons it.
  **Order-level failure is `abandoned`, written by the clock** (9.2).
  Consequently **nothing in this slice drives an order to `failed`**: the state
  stays on 9.2's graph because an explicit *customer cancel* is a real
  order-level failure the surface half (SC-4a) may add, and the edges exist now
  so that slice needs no graph change — the same reason `attempted` has no
  writer here. **Fences:**
  `test_a_failed_attempt_then_a_successful_capture_fulfils` (the behaviour:
  deliver `payment.failed` then a correct `payment.captured` for one provider
  order → captured, granted, exactly once) ·
  `test_a_failed_attempt_does_not_close_the_order` ·
  `test_no_code_path_drives_an_order_to_failed` (AST over the package's
  `transition_order` call sites; the only two targets anything writes are
  `captured` and `abandoned`).
  *What it cost as shipped:* the customer retried inside the same Checkout, the
  capture succeeded, and the second webhook found a **terminal** order — ₹1,416
  taken, zero grants, a false `payments.already_fulfilled` info line, and a
  **200** that stopped Razorpay retrying. No test in the suite delivered
  failed-then-captured for one order, which is how it shipped green.
- **Order-state coupling:** a webhook for an order already in a terminal state
  fulfils nothing — and **which** terminal state decides whether that is benign
  or an incident (guard 2 above). A capture whose amount disagrees with
  `payment_order.total_paise` is **refused and alerted**, never fulfilled — an
  amount mismatch is either a bug or an attack and it must not be resolved in
  the customer's favour silently.

**9.6 · Capture → the ONE fulfilment function.**
`payments.fulfil(conn, *, order_id, reference)` — one function, one transaction,
called by **both** the webhook capture path and SC-4g's ₹0 redemption path. It
writes exactly what the order's line items imply:

- `org_subscription` — status/period for the purchased term;
- one `seat_grant` per package line (`store.grant_seats`, the existing seam);
- one `credit_ledger` row per credit-pack line — **zero rows at launch**, since
  9.1 sells no packs; the branch exists so packs are a catalog row later and not
  a second code path. ⚠️ **Because that count is zero, the ledger cannot be what
  the ₹0-vs-paid distinguishability contract rides on at launch** — it rides on
  `discount_redemption` + `seat_grant.reason` instead (below, and WS-30 SC-4g
  done-when 6, both corrected 2026-08-18 with B3).

**The reference, its CARRIER, and what "identical" excludes.** *(Answered
2026-08-18, B4. As first written — "`reference` is the only difference" — the
fence was **unsatisfiable**: `seat_grant.id`, `seat_assignment.id` and
`credit_ledger.id` are `gen_random_uuid()` defaults and every timestamp column
defaults to `now()`, so two runs of the same path already differ. A fence that
cannot pass gets narrowed by whoever meets it.)*

1. **The carrier is `seat_grant.reason`** — it exists today
   (`001_customer_console.sql:178`) and `store.grant_seats(...)` already takes
   `reason` as a keyword (`store.py:103-104`), so nothing new is minted to hold
   it. `payments.fulfil` passes it through.
2. **The format is `<reason>:<ref>`, composed from SC-4g (v)'s ONE vocabulary**:
   `purchase:order:<uuid>` on the paid path, `discount_redemption:redemption:<uuid>`
   on the ₹0 / partial path. Symmetric and mechanical — the left half is a
   `LEDGER_REASONS` member, the right half is exactly the string that would go
   in `credit_ledger.ref`, and `reason.split(":", 1)` recovers the pair. One
   vocabulary spanning both tables, so a packs-era `credit_ledger` row and a
   launch-era `seat_grant` row say the same word for the same event.
3. **Excluded from the comparison, by CLASS and not by field list** — because
   the database writes them, not the code under test:
   **(a) surrogate ids** (`gen_random_uuid()` primary keys: `seat_grant.id`,
   `seat_assignment.id`, `credit_ledger.id`) · **(b) clock columns**
   (`created_at`, `updated_at`, `effective_from`, `assigned_at`). Stated as
   classes so a column added later is covered by the rule instead of quietly
   escaping a hand-list.
4. **`org_subscription`'s provider columns differ, and that difference is
   EXPECTED and ASSERTED — never excluded.** The paid path writes
   `provider='razorpay'` plus `provider_customer_id` / `provider_subscription_id`;
   the ₹0 path leaves **all three NULL**, because no provider was involved and
   NULL is the honest record of that. ⚠️ **Do not write `'none'` here**: that
   value belongs to `payment_order.provider` (9.2); `org_subscription.provider`
   is `CHECK (provider IN ('razorpay','manual'))`
   (`001_customer_console.sql:163`) and `'none'` violates it.

**The equivalence fence, restated** —
`test_the_free_path_and_the_paid_path_write_identical_records` runs both paths
over an identical basket and compares the written `org_subscription`,
`seat_grant`, `seat_assignment` and `credit_ledger` rows field by field, minus
class (3), and asserts **exactly two** differences: the `seat_grant.reason`
prefix (2) and `org_subscription`'s three provider columns (4). **A third
difference fails** — that is still the whole point, D42's failure mode is two
paths that drift into two products; it is now a comparison that can actually
hold.

**GST is captured at order time**, from the organization's CP-2a fields (GSTIN +
registered state, D33.4a), snapshotted onto the order row: split
`cgst_sgst` when the customer's state equals ours, `igst` otherwise; computed on
`taxable_paise`, i.e. **after** any discount (WS-30 SC-4g). Snapshotted rather
than joined, because SC-5e lets an admin edit the billing state and *"changing
the state changes the tax treatment of the NEXT invoice and never a past one"*.

**9.7 · Gates — and the one that constrains the build.**
🔴 **Creating the Razorpay account is OWNER-GATE — the TEST account too.** Any
external commercial account is the owner's act
(`customer_console_infrastructure.md` §7 gates "creating any cloud account" and
"Razorpay credentials"; §5 item 5 lists the account itself). 🔴 **Live keys are
`work_plan.md` §6(b)**; **test-mode keys reach CI or a deployment's env only by
the owner**. 🟢 **Everything else is AGENT-SAFE** — the tables, the state
machine, the seam, the signature verifier, the webhook, the fulfilment function
and every fence, all against the fake provider. ⚠️ Consequently **the
capture-against-real-test-mode rehearsal WS-30 SC-4g clause 2 requires is not
in an agent's reach**: build it green against the fake, then hand the owner a
named, scripted rehearsal. Say so in the PR rather than reporting a rehearsal
nobody ran.

**Done when:** *(**every clause below carries its own mark** — the fence that
carries it is named beside it, and each load-bearing fence was shown red first
under the mutation recorded in the PR. ⚠️ This read *"every clause is ✅ MET
unless marked otherwise"* until 2026-08-19, and clause 2 was the one clause of
17 with **no** mark: an unmarked clause then read as met, which is the reading
finding F1 found to be false. An absent mark is now a defect in this list, not a
default.)*
1. ✅ `payment_order`/`payment_order_line`/`payment_event` exist on the Customer
   Console ladder with the CHECK constraints above, the migration number taken
   at build time (R1); replaying the whole ladder twice is a no-op
   (the `_schema` fixture's existing discipline). — `007_payments.sql`; the
   ladder was 001–006 on disk and on every branch, so **007**, re-checked at
   merge. Next free number: **008**. Fences: `TestTheSchema`,
   `TestTheMigrationFile`. Three CHECKs beyond the sketch enforce the
   arithmetic (`taxable = gross − discount`, `total = taxable + gst`,
   `discount ≤ gross`) in the database.
2. ✅ The transition function refuses every edge not on 9.2's graph, and **no edge
   leaves `captured`/`failed`/`abandoned`** — proven by parametrising over the
   state set, not by three examples. — `test_every_state_pair_agrees_with_the_specs_graph`,
   over the **full 5 × 5 cross product**, each pair compared against
   `SPEC_ORDER_GRAPH`: a transcription of this graph that lives in the test
   module, so widening *or* narrowing the shipped dict goes red (reading
   `payments._ORDER_TRANSITIONS` would assert the graph equals itself).
   ⚠️ **This clause was the one clause of 17 carrying no mark, and the
   preamble's *"every clause ✅ unless marked otherwise"* made that read as met
   when it was not** *(repaired 2026-08-18, finding F1)*. As first built the
   test asserted only inside `if state in ORDER_TERMINAL_STATES`, so the **ten**
   pairs with a non-terminal source asserted **nothing** — `created → created`,
   `attempted → created` and `attempted → attempted` were fenced nowhere in the
   tree, and the parametrisation reported 25 green cases while testing 15.
   Red-first evidence: admitting `created → created` in
   `payments._ORDER_TRANSITIONS` now fails exactly `[created-created]`, and
   nothing else.
3. ✅ `POST /billing/orders` under the **organization key** creates an order for a
   priced, **active** catalog line and **changes no balance, no subscription and
   no seat** — asserted by snapshotting `credit_ledger`, `seat_grant`,
   `seat_assignment` and `org_subscription` before and after and diffing.
   A non-existent or inactive `plan_slug` is **400**. — `TestCreatingAnOrder`;
   `rnd`/`support` are in the parametrisation, since INACTIVE is the case a
   slug-existence check would miss. An order whose total is **0** at creation
   is also 400: the ₹0 path is reached by *redeeming*, never by ordering only
   free rows.
4. ✅ `test_no_org_key_route_writes_an_entitlement_or_ledger_row` — structural and
   **transitive** per 9.3(4), and it must go **red** under a deliberate mutation
   that points a grant-writing route at the key dependency. Its **one**
   allow-listed pair (`redeem_discount_code` → `payments.fulfil`) is pinned by
   `test_the_fulfil_allow_list_has_exactly_one_entry`, which goes **red** when a
   second pair is added. — Red-first evidence: pointing `POST /billing/seats`
   at the key dependency fails with
   `[('assign_seat', ('main.assign_seat', 'store.try_assign_seat'))]` — **two
   hops**, which a route-body scan would have missed; swapping the pair to
   `("create_order", "payments.fulfil")` fails **both** fences.
   ⚠️ **A SECOND exemption was needed and is a declared deviation** — CP-6's
   pre-existing metering draw on `POST /v1/chat/completions`. It is named in a
   separate constant with its own count-and-contents fence rather than added to
   the allow-list this clause counts; the full argument is in the build box
   above.
5. ✅ A **suspended** organization can create an order; a **deleted** one is
   refused (9.3(5)), and `can_pay` lives in `lifecycle.py` with the rest —
   **appended LAST**, with `STATES` converted to keyword construction in the
   same edit. — `TestTheLifecycleGate`, which also asserts the AI door is
   *still shut* for the same key (one machine, two questions, and they must not
   have converged) and reads the six rows' construction from the **source**,
   because nothing behavioural can see a positional argument.
6. ✅ **A mis-signed webhook is refused before its body is parsed** — proven by
   sending a body whose parsing would itself be observable (a malformed JSON
   payload that returns 400-for-signature, not 422-for-schema), with **no**
   `payment_event` row written. — plus a substitution case: a *correct*
   signature over a *different* body is refused, which a fake signer returning
   a constant would have passed.
7. ✅ **A duplicate webhook is a no-op**: two deliveries of one `provider_event_id`
   ⇒ one `payment_event`, one fulfilment, one set of records. Re-delivered after
   the order is terminal ⇒ still one. **And the case that key does not cover
   (B8):** `payment.captured` **and** `order.paid` for one order ⇒ **two**
   `payment_event` rows, **one** fulfilment —
   `test_two_different_event_ids_for_one_order_fulfil_exactly_once`. — Both
   fences kept, as the ticket asks. Red-first: deleting the terminal-state
   check inside `fulfil` fails the second one and not the first.
8. ✅ A **capture whose amount ≠ `total_paise`** does not fulfil and raises an alert.
   — 409 with `payments.amount_mismatch` at ERROR, asserted over the log
   record. The refusal deliberately rolls its own receipt back, so a corrected
   re-delivery is evaluated afresh rather than deduped into silence.
9. ✅ `payments.fulfil` is called from **exactly two** call sites (webhook capture,
   SC-4g redemption) — structural fence, so a third path cannot quietly appear.
   — `main._handle_webhook_event` and `main._apply_redemption`, asserted as an
   exact list.
10. ✅ With **no Razorpay env set**, `POST /billing/orders` is **503** naming the
    missing variables and the webhook is **503**; no code path invents a default
    endpoint or key. Fence at both positions.
11. ✅ **R8** — 9.2's constraints, the partial/unique indexes, the idempotency key
    and the fulfilment transaction run against a **real Postgres 16** through
    `tests/unit/_customer_console_ladder.py`. The new suite
    (`tests/unit/test_customer_console_payments.py`) is added to §7's command
    block **and** to `pr-check.yml`'s hand-maintained skip-guard list in the
    **same PR** — a skipped R8 test proves nothing (CP-3). — **115 tests, 0
    skipped.** The suite additionally reads `pr-check.yml` and both owning
    specs and fails if its own name is ever dropped from them, which is the
    closest a hand-list gets to defending itself.
12. ✅ `uv run ruff check .` clean; the existing Console suites stay green,
    `test_the_unauthenticated_route_set_is_exactly_health` included. — Ruff's
    **blocking** selection (`F821,F601,F602,F502,F7,B006`, `pr-check.yml:51`)
    passes repo-wide, and the full report gains **zero** new findings for the
    touched files. All ten Console suites green: **387 tests** (382 at the
    build, **+5 from the 2026-08-19 verification repair**), **0 skipped**.
    ⚠️ **One existing fence was AMENDED, minimally and with the argument in
    place**: `test_a_deployment_key_reaches_resolve_and_nothing_else` asserted
    **401** for every non-resolve route, which was exactly right while every
    door was a bearer-token door. The webhook is not one — it authenticates by
    HMAC over the raw body — so it is named in a
    `_SIGNATURE_AUTHENTICATED_ROUTES` set of one and asserted to refuse as
    `{400, 503}`. The property (*a deployment key is not admitted*) is
    unchanged; relaxing it to "anything but 2xx" would have passed on a 500.
    `test_the_unauthenticated_route_set_is_exactly_health` is untouched and
    green — which is the point of registering the verifier in
    `AUTHENTICATING_DEPENDENCIES`.

*Clauses 13–17 added 2026-08-18 with the repair round's answers.*

13. ✅ **Ownership is a predicate, not a convention (B5, 9.3(7)):** org A reading
    or redeeming against org B's order id and against a random UUID gets four
    responses that are **byte-identical** in status and body —
    `test_a_foreign_order_and_an_unknown_order_refuse_identically`. — A fifth
    case rides along: a **malformed** id is the same 404, not a driver 500 and
    not a third distinguishable shape. Red-first: resolving the order without
    the org scope and 403-ing a foreign one fails the fence.
14. ✅ **An order can be read back (B6, 9.3a):** `GET /billing/orders/{id}` and
    `GET /billing/orders` answer under the organization key, scoped to that org,
    carrying no provider identifiers, with `failed` and `abandoned` visible —
    which is what makes WS-30 SC-4a done-when 5 buildable at all. —
    `test_the_order_read_carries_no_provider_identifiers` is structural over
    `OrderView.model_fields` and pins the field set exactly, so an addition
    argues with a red test.
15. ✅ **The ₹0 and paid paths differ in exactly two places (B4, 9.6):** the
    `seat_grant.reason` prefix and `org_subscription`'s three provider columns.
    The excluded classes are surrogate ids and clock columns, expressed as
    classes; a third difference fails. — Both classes are **predicates over the
    value's type**, not name lists: a name rule would have swallowed
    `provider_customer_id` and `provider_subscription_id`, the two columns the
    fence exists to assert. Building it found a third clock column the ticket
    did not list (`trial_ends_at`), which the class covers without an edit —
    which is what stating classes buys. The two fixtures share one owner
    identity so `seat_assignment.user_identity_id` is equal **by construction**
    rather than by exclusion, and the period columns are asserted equal
    separately so the excluded class cannot hide a difference in the term.
    ⚠️ **Named residual on the paid path:** `provider_customer_id` carries
    whatever the capture payload does. Razorpay sends `customer_id` only when a
    Customer object exists there, so a real capture may write NULL and the
    difference then narrows to two columns. Recorded rather than papered over
    with an invented identifier — a payment id in a customer column is worse
    than a NULL. `provider_subscription_id` carries the provider's **order**
    id, since a one-time order sells the term and there is no Razorpay
    Subscription object until SC-5f's mandates.
16. ✅ **Capture does not move the lifecycle (B9, 9.3(5)):** a `suspended` org
    whose order is captured is **still `suspended`** afterwards — asserted
    directly on `organization.status` — and the only writer of that column
    remains `POST /orgs/lifecycle` under `Operator`.
    `test_a_capture_does_not_transition_the_organization`. — The test also
    asserts the *purchased term* landed (`org_subscription.status = 'active'`):
    the two rows disagreeing is the expected intermediate state, and the
    two-step is the operator's.
17. ✅ **A discount code is minted through `keys.py` and never stored in the
    clear** (SC-4g (i)): the issue response is the only place the token exists,
    and no audit row, log line or read route contains anything but the prefix.
    — Asserted by feeding the issued token back through the shared
    `split_key`/`hash_secret` seam and searching the stored row, the audit rows
    and the read route's response for the secret.

*Clause 18 added 2026-08-19 with §6 item (f)'s build — the held-back item that
turned out to be this ticket's, and the only one of the six a fake provider and
a real Postgres can close on their own.*

18. ✅ **A customer credential can read the priced catalog (§6 item (f)):**
    `GET /billing/catalog` answers the **active** `plan_catalog` rows as
    `slug · name · kind · price_paise · sort_order` under the organization key
    on the `can_pay` door — so WS-30 SC-4a's launch done-when 1 (*no hard-coded
    price ladder in TypeScript*) has a data source, and a **suspended**
    organization can read the thing it must buy. — Two fences, both shown red
    first: `test_the_catalog_read_never_boards_an_inactive_row` (a seeded
    inactive row plus the two seeded INACTIVE Centers are absent, and three
    active slugs are present so an empty answer cannot pass) and
    `test_the_catalog_read_carries_no_per_org_state_and_paise_only` (the field
    set pinned exactly on the model *and* on the wire; `price_paise` compared
    against the NUMERIC rupees in the database, not a constant; two different
    organizations get a byte-identical answer; a `deleted` org 403s).
    `active` sits in `store.active_plans`'s WHERE clause, not in the caller —
    `priced_plan`'s rule stated once more — and the ONE `payments.paise` does
    the conversion, so quote and charge cannot drift into two denominations.
    **No migration:** a read over tables 001 and 007 already ship.

*Clause 19 authored 2026-08-20 (WS-31, `ws-31-seats-mvp`) with §6 item (g) — the
customer seats read the post-signup MVP needs. **✅ BUILT 2026-08-20**: `GET
/me/seats` (`main.py`, `my_seats`), the `SeatsView`/`SeatPlanView` pair, and the
two red-first R8 fences below; suite 119/119 against a real Postgres 16, 0
skipped. Seat WRITES / Console deploy / flags stay owner-gated (§8 gate 4).*

19. ✅ **BUILT — A customer credential can read its OWN seats (§6 item (g)):**
    `GET /me/seats` answers, for each plan the calling organization holds a grant
    or a live assignment on, `plan_slug · purchased · assigned · available ·
    oversubscribed` under the organization key on the **`can_pay`** door — so the
    post-signup MVP's seat grid (`subscription_console.md` SC-1a) has a
    customer-reachable data source, and a **suspended** organization can see the
    seats it is deciding whether to pay for; a **deleted** one 403s. The four
    counts come from the ONE seat vocabulary — `store.seat_rows` folded through
    `seats.seat_counts` (§3.3, D32.5), the same computation `billing_summary`
    runs — never a second SQL, and the frontend renders them verbatim. — Two
    fences, both to be shown red first, both R8 against a real Postgres on the
    Console ladder, beside `TestTheCatalogRead` in
    `tests/unit/test_customer_console_payments.py` (already on §7's list and
    pr-check's skip-guard, so the read rides item (f)'s suite):
    `test_the_seats_read_is_scoped_to_the_key` (two orgs; org A's read never
    carries org B's rows) and
    `test_the_seats_read_carries_the_seat_vocabulary_and_nothing_else` (the field
    set pinned exactly on the `SeatPlanView` model *and* on the wire; the counts
    equal `seat_counts` fed the same `seat_rows`; a `suspended` org reads it, a
    `deleted` org 403s). **No migration:** a read over the seat tables in `001`
    already ships.

*Clause 20 authored + ✅ **BUILT** 2026-08-21 (WS-31, `ws-31-members-read`) with
§6 item (i) — the customer member-list read the manage-seats surface (SC-2b)
needs; a separate agent built it against these done-whens and an independent
audit validated this clause first. The READ is agent-safe (fixtures / real
Postgres); Console deploy / flags / a live key carrying it stay owner-gated
exactly as item (g)'s, and the owner ratifies the door (the PII/gating note
below) at flip-time.*

20. ✅ **BUILT — A customer credential can read its OWN members (§6 item (i)):**
    `GET /me/members` answers, for each membership row in the calling
    organization, `email · role · status` under the organization key on the
    **`can_pay`** door — the exact sibling of item (g)'s `GET /me/seats` — so the
    manage-seats surface (SC-2b, `subscription_console.md` SC-2) has a
    customer-reachable roster to assign seats against, and a **suspended**
    organization can see whom to seat while it decides whether to pay; a
    **deleted** one 403s. The roster comes from the ONE new membership-list read
    `store.org_members` (the established `org_membership ⋈ user_identity` join
    idiom, `store.org_owned_by_other`/`deployment_visible_orgs`' own join),
    org-scoped by `caller.organization_id` — never a second SQL, no per-member
    recompute, no `org_slug` on the wire (R11). Member EMAILS are PII: this read
    rides the same "any signed-in member" hardening posture item (g) flags
    (`seats/route.ts:26-28`, its own ticket); admin-gating the roster is a
    recorded owner-overrulable alternative (§6 item (i)). No per-member seat
    summary (a second `seat_assignment` query — DEFERRED). — Two fences, both to
    be shown red first, both R8 against a real Postgres on the Console ladder,
    beside `TestTheSeatsRead` in `tests/unit/test_customer_console_payments.py`
    (already on §7's list and pr-check's skip-guard, so the read rides item
    (f)/(g)'s suite): `test_the_members_read_is_scoped_to_the_key` (two orgs; org
    A's read never carries org B's members) and
    `test_the_members_read_carries_the_membership_triple_and_nothing_else` (the
    field set pinned exactly `{email, role, status}` on the `MemberView` model
    *and* on the wire; the roster equals `store.org_members`; a `suspended` org
    reads it, a `deleted` org 403s). **No migration:** a read over `org_membership`
    + `user_identity` in `001` already ships.

*Clause 21 authored + ✅ **BUILT** 2026-08-21 (WS-31, `cc-manual-activate`) with
§6 item (j) — the MANUAL / bank-transfer activation, the offline twin of
`payments.fulfil`. R8 against a real Postgres 16; the Console deploy, the operator
token and issuing it stay owner-gated (§8), and the route ships DARK.*

21. ✅ **BUILT — An operator can activate a PAID plan a customer paid for OUT OF
    BAND (§6 item (j)):** `POST /billing/subscriptions/activate` (Operator-only,
    `main.py` `activate_subscription_manual`) writes `org_subscription`
    `status='active'` with `provider='manual'` (the value
    `001_customer_console.sql:163`'s CHECK pre-provisioned and nothing wrote
    until now, NULL provider ids), grants the plan's PAID seats
    (`grant_seats`, `reason='manual'`), and — when the request carries AI credits
    — adds them (`add_credit`, `reason=credits.LEDGER_REASON_MANUAL`, the bank
    reference as `ref`), all in ONE transaction over the SAME store seams
    `payments.fulfil` uses, minus the order — no new seam. It does **not** touch
    `organization.status` (like `fulfil`, a suspended org that pays holds an
    active term and stays suspended until an operator posts the transition,
    done-when 16). The operator's free-text `reference` and `reason='manual'` land
    in the `control_audit` detail (the table has no `reason` column). **The
    double-grant guard:** activating grants paid capacity and `grant_seats` /
    `add_credit` are append-only, so an org that already holds an **active**
    subscription is refused **409** (an operator adjusts a live term through the
    seat/credit routes, never by re-activating) — a `trial` (or any non-active)
    org, and one with no subscription row, activate. The 409 is a
    check-then-grant, so it is **serialised by an org-keyed advisory lock**
    (`store.lock_org_activation`, the `lock_seat_capacity` / `lock_discount_capacity`
    idiom — `pg_advisory_xact_lock(hashtext('activation:<org_id>'))`, taken as the
    first statement of the transaction, before the status read, auto-released at
    txn end): without it two concurrent activations of one fresh org would both
    pass the 409 and both grant (the append-only INSERTs have no conflict target),
    so the one-grant guarantee holds under **concurrency**, not merely a sequential
    repeat. Per-org key, so different orgs never serialise. An unknown/inactive
    `plan_slug` is **400** (priced active rows only, as the checkout), an unknown
    org **404**. Not an org-key route, so
    `test_no_org_key_route_writes_an_entitlement_or_ledger_row` stays green — this
    grant never rides a customer credential. — Fences in
    `tests/unit/test_customer_console_payments.py::TestTheManualActivation`
    (already on §7's list and pr-check's skip-guard), all R8 against a real
    Postgres: the happy path (active + `provider='manual'` + period; paid seats;
    credits; the audit reference), idempotency (a repeat activate 409s and
    double-grants nothing) **and its concurrency proof** (two threads activating
    one fresh org, released on a barrier, land exactly one grant / credit /
    subscription — red-first without `lock_org_activation`, the
    `test_a_concurrent_double_redeem` idiom), authz (Operator required — org key / deployment key /
    no auth each 401, mutation-proved via `dependency_overrides`, and the
    operator IS admitted), plan validation (unknown/inactive → 400, nothing
    written), and the provider + ledger-reason fences unweakened
    (`credits.LEDGER_REASONS` gains exactly `'manual'`). **No migration:** the
    `'manual'` provider value already ships in `001`; the ledger reason is not
    CHECK-constrained (R6, `credits.py`).

**Build-slice edits this repair round could NOT make — it is docs-only.** Listed
so the implementer does not have to rediscover them, and because **nothing tests
a comment**. *(All three ✅ made 2026-08-18 in the build.)*

1. ✅ `customer_console/lifecycle.py` — append `can_pay` **last**; convert the
   six `STATES` rows (`:64-78`) to keyword construction (9.3(5)). The field
   takes **no default**, so a state row that forgets it fails to construct
   rather than inheriting the permissive answer; fenced by
   `test_the_states_table_is_keyword_constructed`, which reads the source
   because nothing behavioural can see a positional argument.
2. ✅ `customer_console/main.py` — `_capability_block`'s docstring now says
   **five**, and says why `can_pay` is not on the deployment's wire (it is a
   Console-side door; a deployment decides nothing with it).
3. ✅ `tests/unit/test_customer_console_resolve.py` — the same count in a
   comment, same edit, same reason.

**CP-9 findings recorded rather than fixed** — *2026-08-19, raised by the
adversarial review that produced the P0/P2 repairs above. None is decided by any
clause of this ticket, so none was decided in the repair; each is a line for the
board rather than a drive-by.*

1. **`store.activate_subscription` resets `current_period_start` on every
   capture** — a second purchase **restarts** the term instead of extending it.
   Which of the two is correct is a commercial call (SC-5's problem, and the
   renewal/proration ticket is where it belongs); at one-customer volume with
   one purchase there is no observable difference yet. *(2026-08-19)*
2. **`CreateOrderRequest`'s `quantity` and `lines` are unbounded** — nothing
   caps either, so a customer-authenticated route can be handed a quantity that
   overflows `BIGINT` on the paise arithmetic and returns a **driver 500**
   rather than a 400. No value moves (an order grants nothing) and the row is
   never written, so it is a refusal-shape defect, not a money one. *(2026-08-19)*
3. **`GET /billing/orders` runs `store.redemption_for_order` once per row** —
   51 queries for a full page. Harmless at launch volume; it is on the list
   before it becomes a page nobody can load. *(2026-08-19)*

**Non-goals of CP-9:** the checkout **UI** (WS-30 SC-4a) · the **discount-code**
tables and their semantics (WS-30 SC-4g — CP-9 consumes a validated redemption,
it does not define codes) · the **tax-invoice document** and its gapless serials
(WS-30 SC-5b/5c) · **dunning** and mandates (SC-5f) · **credit packs** (9.1) ·
Stripe as the seam's second implementation (D19.5 — when the first international
customer appears, not before).

**CP-2a · Signup and provisioning.** ✅ **BUILT 2026-08-13** — lifecycle state machine (`customer_console/lifecycle.py`), `POST /orgs/lifecycle` (transitions only, never free-form status writes), trial subscription + resumable `provisioning_run` at provision, and lifecycle enforcement on sign-in, seat writes and the AI path. ⚠️ **Fracktal signs up through this same flow (D36)** — there is no first-party bypass, because a bypass makes the customer path the one nobody tests. Still open: the self-serve signup *form* (this is the API beneath it) and certified deletion. *(Added by D33 — §4 finding 4: no signup route
exists anywhere in the app tree; the only way in is `ensure_owner_bootstrap()` promoting
an `EXECUTIVE_EMAILS` address.)* Self-serve signup creating the org, its first owner, its
placement and its trial, plus **GST fields captured at signup** (GSTIN + registered
state — `saas_operations_doctrine.md` §3.1: retrofitting a GSTIN onto an already-invoiced
org is a customer conversation, not a migration). **Done when:** provisioning is
**idempotent and resumable** — a run interrupted after any step and re-run produces one
org, not two, and **⚠️ a test kills it at each step — OWED, see below**; the
lifecycle states of §4.1d are enforced with `suspended` keeping **login working**
while features lock; an org reaching `cancelled` retains data through a named
export window.

> ✅ **A second, larger gap — CLOSED 2026-08-19 by `saas_multitenancy.md` §11
> MT-1j slice 4 (operator arm).** The record is kept rather than deleted,
> because CP-2a's ✅ and this fact contradicted each other for a day and the
> next reader needs to know which way it resolved.
>
> *The gap, as measured 2026-08-19:* **`POST /orgs/provision` did not write
> `org_placement`, and nothing else in the tree did either.** The route wrote
> `organization`, `user_identity`, seats, `org_membership`, `org_subscription`,
> `provisioning_run` and an audit row — and no placement. The only
> `INSERT INTO org_placement` anywhere was a test fixture
> (`tests/unit/test_customer_console_resolve.py`), whose docstring named the gap
> and correctly declared closing it a non-goal *of CP-2b*. **The consequence
> composed with CP-2b's inner join** (`store.py`,
> `JOIN org_placement p … WHERE p.deployment_id = :dep`): an organization
> provisioned through this route could never be resolved by any deployment key,
> so a provisioned customer's sign-in failed closed in a way that read as a
> Console outage. Under **D36.1** — Fracktal onboards through this same route —
> that was customer zero's path. Neither CP-2a nor CP-2b was wrong to leave it:
> each disclaimed it to a ticket that, until that date, did not exist.
>
> *How it closed:* `ProvisionRequest` gained a **required `deployment_label`**
> and the route writes exactly one `org_placement` row for the named deployment,
> `database_target` NULL, `ON CONFLICT (organization_id) DO NOTHING` —
> provisioning places, it never moves (409 on a different label, 404 on an
> unknown one, ~~422~~ **400** on a missing field even with exactly one
> deployment seeded).
>
> ⚠️ **AMENDED 2026-08-19 by CP-2c slice 1 — the missing-field answer is now
> 400, not 422** (D46.6 item 1 as amended below in CP-2c; landed with slice 1's
> PR). A two-arm route cannot keep `deployment_label` required AT THE MODEL,
> because the deployment-key arm has to *refuse* a presented label and a
> required field makes that unexpressible. So the field is `str | None` on the
> `ResolveRequest.org_slug` precedent, both arms' rules moved into the handler,
> and the operator arm's missing-label refusal moved with them. **What was lost
> is a property, not just a status code:** the 422 meant *pydantic refuses
> before the handler runs, so no code path can consult a count*. That is gone;
> the handler now runs with no label. Slice 4's mutation-proved no-inference
> fence was amended red-first in the same PR to pin the weaker property — *the
> handler refuses without consulting a count* — and re-mutated both ways
> (a working sole-deployment guess in the handler, and the original
> `count(*) = 1` fallback in `deployment_by_label`); both go red.
>
> This is a **breaking change to `POST /orgs/provision`**, free because the
> Console is deployed nowhere; the six CP-2a-era suites were updated in the same
> PR. The end-to-end clause — *provision, then a deployment key resolves that
> org* — is fenced by
> `test_customer_console_resolve.py::TestProvisioningIsWhatPlacesAnOrg`.
> The **deployment-key arm** (the key names itself) was CP-2c's and **BUILT
> 2026-08-19 as CP-2c slice 1**; *issuing or widening a REAL key* stays behind
> §8 gate 7 / §6 gate (f), which is the act, not the code.
>
> ⚠️ **One acceptance clause is OWED, not met — recorded 2026-08-18 rather than
> struck.** "a test kills it at each step" is **not implemented**.
> `tests/unit/test_customer_console_lifecycle.py` proves *re-provision
> idempotence* — `test_re_provisioning_does_not_create_a_second_run_or_org`
> (`:155`), plus `test_provisioning_records_a_resumable_run` (`:147`) — which is
> the whole-run replay case. What no test does is **interrupt the run between
> steps and resume it**, which is the case the clause was written for and the
> only one that can leave a half-provisioned org: a `provisioning_run` row
> exists precisely because a run can die in the middle. The ✅ stands for what
> shipped; this clause is a **known gap with a name**, closed by a future
> `test_a_run_killed_after_each_step_resumes_to_one_org` parametrised over the
> step list (so a step added later is covered without anyone remembering).
> Deliberately not struck: an acceptance criterion that turns out to be
> unbuilt is evidence about the build, and deleting it deletes the evidence.

**CP-2b · Sign-in resolve: the product calls the registry.** ✅ **BUILT
2026-08-18 — CONSOLE HALF then DEPLOYMENT HALF, the same day.** §5.2's wiring —
prose since 2026-08-12, and now code on both sides of the wire.

**What is built (the Console side of the wire).** The fourth auth scheme
`cc_depl_<prefix>_<secret>` beside the three that existed, with a capability set
of exactly `{resolve}` *(as this ticket shipped it — CP-2c slice 1 minted
`provision` beside it 2026-08-19; a key holds only what its issuer granted,
enforcement stays per-capability)* enforced as a dependency
(`customer_console/auth.py` — `DeploymentCaller`, `deployment_or_operator`,
`AUTHENTICATING_DEPENDENCIES`); the sibling table
`infra/customer_console/006_deployment_key.sql`; and `POST /registry/resolve`
answering **two schemes with two response shapes chosen by the credential**
(`customer_console/main.py` — `_resolve_for_operator`,
`_resolve_for_deployment`, `_allocate_member_seat`), with the visibility predicate
in `store.deployment_visible_orgs` and the key lookup in
`store.resolve_deployment_key`; and — landed with the deployment half —
`_capability_block` (`main.py:771`), which puts the three
`lifecycle.capabilities_of()` booleans on the **deployment arm's** wire and only
there. Fenced by `tests/unit/test_customer_console_resolve.py` (**52** tests, was
45) against a real Postgres 16, every fence shown **red first** by reverting the
behaviour it pins — including a real two-thread race against the seat cap.

**What is built (the deployment side).** ✅ *2026-08-18.*
`packages/acb_auth/acb_auth/console_resolve.py` — the HTTP client, the
read-through cache in front of the projection, `invalidate(email=None)`, and the
projection read/write, branching on the **resolve outcome** and never on a
lifecycle string. Its **one** caller,
`apps/services/gateway/gateway/routes/signin.py` (`POST /signin/resolve`),
mounted in `gateway/main.py`, covered by the app-wide `require_authenticated`
and absent from `PUBLIC_ROUTES` — and, since the 2026-08-18 review, **refusing
by itself when the gateway is not wired** (F5; the route is not inert, the BFF
flag is). The four settings fields. Tenant migration
`177_console_resolve_projection.sql`. The **new `signIn` callback** in
`workbench/control_plane/src/auth.ts` reaching hop 3 through
`headersActingAs()`, with `ConsoleUnavailable` and `WorkspaceChooserRequired` in
`errorCopy.ts`. **The seat cap is now consulted by the product**, which is the
claim §5.2 rests on (*"the box asks before admitting them"*).

**Every clause is met.** 1, 2, 3, 4, 5, 6, 7, 9, 11 · 8 (both halves) · 10 (both
ladders) · 12 (shape **and** the `capabilities` block), plus the two R7 fences
the Console implementation itself owes and the ones the deployment half owes.

**The deployment half's artifacts, each with a path** *(named 2026-08-18 in
answer to blocker B6 — "primary artifacts homeless" is not a dispatchable
ticket; ✅ marks what landed)*:

| Artifact | Path | New or changed |
|---|---|---|
| Resolve client + cache | `packages/acb_auth/acb_auth/console_resolve.py` | ✅ **new module**; added `httpx>=0.27` to `packages/acb_auth/pyproject.toml` — §6(e) |
| The one caller | `apps/services/gateway/gateway/routes/signin.py`, `POST /signin/resolve` | ✅ **new route module**, mounted in `gateway/main.py` beside the others; authenticated by the app-wide `require_authenticated` and **not** added to `PUBLIC_ROUTES` (`main.py:487`) — §6(e). The existing `test_default_deny_auth.py` sweep covers it without a new entry, which is what "auth by construction" is for |
| Tenant-side config | `packages/acb_common/acb_common/settings.py` — `customer_console_url`, `customer_console_deployment_key`, `customer_console_resolve_ttl_seconds`, `customer_console_resolve_max_staleness_seconds` | ✅ **four new fields**, beside `crm_auto_lead` — §6(f) |
| Projection columns | ✅ **`infra/postgres/177_console_resolve_projection.sql`** — number taken by listing `infra/postgres/` at build time (R1; `176_people_skills.sql` was the highest on disk) and re-checked at commit. **Next free number: 178** | `org_membership.resolved_at`, `organization.registry_status`, and — **added 2026-08-18 by §6(j)** — `organization.registry_capabilities JSONB`, because B-d's cached outcome needs a durable carrier and a *string* must never be one. All three nullable with **no default**; zero rows added to `gen_tenant_migration.EXEMPT` |
| BFF hop | `workbench/control_plane/src/auth.ts` — a **new `signIn` callback**, gated by **`CUSTOMER_CONSOLE_RESOLVE_ENABLED`** (Next-side env, read by the workbench only — **not** an `acb_common` settings field; default unset = OFF, and only the exact string `"true"` arms it) | ✅ §6(g), flag added 2026-08-18 by the F1 repair |
| Refusal copy | `workbench/control_plane/src/app/signin/errorCopy.ts` | ✅ two new keys — §6(g) |
| R8 suite (tenant DB) | `tests/unit/test_deployment_resolve_cache.py` | ✅ **new (31 tests; 50 after the 2026-08-18 review repairs)**, + `tests/unit/_tenant_ladder.py`, + one line in `tests/conftest.py` beside `:16` snapshotting `TENANT_LADDER_DATABASE_URL` at launch — §6(i) |
| Structural fences (no DB) | `tests/unit/test_console_dependency_boundary.py` | ✅ **new (4 tests)** — §6(d) manifest + import scan, §6(e)/clause 11's single-caller ratchet, §6(j)'s no-lifecycle-string scan |
| **Route fences (no DB)** | `tests/unit/test_signin_resolve_route.py` | ✅ **new (7 tests), 2026-08-18 — finding F5's repair.** The unwired refusal, its `signin.resolve_unwired` error line, the module NOT consulted, the wired pass-through, the 401 for an anonymous caller, and R11 (the address comes from the context, never the body). ⚠️ Before it, **nothing in the tree tested this route** — which is how a P0 shipped on it |
| Frontend fence | `workbench/control_plane/src/app/signin/signin.test.ts` (extended) | ✅ five new fences — §6(g) |
| CI | `.github/workflows/pr-check.yml` — a second Postgres service on **`pgvector/pgvector:pg16`** exporting **`TENANT_LADDER_DATABASE_URL`** (⚠️ **never `DATABASE_URL`** — §6(i)(2)), plus a skip-guard entry | ✅ §6(i), with its own reachability assertion **and a second `grep`**: the guard's single hard-coded grep on the *Console's* skip string would have stayed green while the tenant suite skipped, which is the CP-3 failure class one layer up |

**One slice or two — implementer's choice, both fenced identically.** *(Added
2026-08-18 with the B-a…B-g answers: the re-audit confirmed a dispatchable
narrow slice inside this table. **Built as six commits**, beginning with exactly
the boundary-and-config commit described below.)* The deployment half may land
as **one** change, or it may **begin** with a boundary-and-config commit — the
two structural fences of §6(d) (`test_console_dependency_boundary.py`), the four
settings fields of §6(f), the `httpx>=0.27` addition to
`packages/acb_auth/pyproject.toml` and the
two `errorCopy.ts` strings of §6(g) — which touches no database, mints no
credential, changes no runtime behaviour, and is green on day one by
construction. Nothing in the acceptance list is relaxed either way: the
boundary commit satisfies the parts of clauses 6/11/12 whose fences are
structural and leaves every DB-gated clause open and named. Splitting is a
review-size choice, not a scope choice.

**Findings recorded rather than fixed** (none is decided by any clause, so none
was decided in the build): `org_membership.status` is **not** consulted by the
visibility predicate — clause 4 states the criterion as *holds a membership* and
clause 5 enumerates three invisible cases, none of which is "membership was
removed", so a `removed` member still resolves; and `deployment.status`
(`active|draining|retired`) does not affect its keys.

**Dated 2026-12-29 (task 7052).** The first finding is decided for ONE case: an
invitation that the person never accepted. `lifecycle.drop_unaccepted` holds the
rule, and `store.deployment_visible_orgs` and `store.app_visible_orgs` apply it.

- An `invited` row goes beside an `active` row in an organization that can sign in.
- A `removed` or `suspended` row with no `joined_at` is an invitation that ended.
  It goes beside an `active` or an `invited` row.
- Two organizations that the person joined still answer 409. So do two open
  invitations. The Console never picks one.

Task 7052 holds the reason of this rule and what comes after it.

Fences: `TestAnUnacceptedInvitationIsNotASecondOrganization`
(`test_customer_console_member_write.py`) and
`TestAnUnacceptedInvitationOnBothBoxes` (`test_customer_console_aroh_app.py`).

**Dated 2026-12-29 (task 7079). A person who left one organization can start in
another.** `CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS` is off by default. With it on:

- A `removed` row goes beside an `active` or an `invited` row in an organization
  that can sign in, when `X-CC-Session-Org` names that better row and the row
  stays. With no name, or with another name, nothing changes and the doors
  answer 409.
- **The name still chooses nothing.** Two better rows stay two.
- At a sign-in, the gateway sends the slug of the person row
  (`console_resolve._person_org_headers`). Only the landing reads that row, so a
  box with `SIGNIN_LANDING_ENABLED` off sends no name. With the flag of this task
  off, the Console does not use the name.
- A `suspended` row of a joined person still counts, because a pause is no end.
- Two `active` rows still answer 409. So do two open invitations.
- The app read does not change. It never returned a `removed` row.

Fences: `test_a_person_who_left_a_can_start_in_b`
(`test_customer_console_member_write.py`) and
`test_the_rule_when_the_box_names_the_better_row`
(`test_customer_console_unaccepted.py`), `TestAPersonWhoLeft`
(`test_customer_console_session_org.py`) and
`test_the_seat_step_names_the_org_of_the_person_row` (`test_signin_landing_r8.py`).

**Dated 2026-12-29 (task 7084). A member who comes back reaches the Console.**
`MEMBER_RETURN_MIRROR_ENABLED` of the gateway is off by default. With `true`:

- `PATCH /admin/members/{email}` calls `invite_member_on_console` after the commit,
  when a `removed` or `suspended` member is `active` or `invited` again.
- The Console sets a `removed` row to `invited`. The gateway forgets the kept
  answer of an older sign-in. So the next sign-in goes as after an invitation.
- When the Console is down at that sign-in, the person reads that the service is
  not available. The sign-in works again when the Console answers.
- The Console never stops the act in the app. Each refusal is one log line. A new
  invitation sends the person again.
- `PATCH` with `status: removed` runs `remove_member_rows` and tells the Console,
  as `DELETE` does (task 7138).
- A removal ends each `allow` row of `user_permission_override` and each team
  membership (`org_group_member`). A `deny` row stays.
- A `removed` member who comes back by `PATCH` has the role `member` only.
  An invitation of a `removed` member ends the `allow` rows and the teams too
  (task 7138). So the person starts with no team, as a new person does.
- An admin who may not assign the role `member`, because of a custom role with a
  higher rank number, gets 403 on that `PATCH`. An invitation has the same rule.
- When a `removed` member comes back, by `PATCH` or by an invitation, the gateway
  sends the removal first and then the invitation (task 7138). The Console accepts
  a repeat of a removal. An invitation sends the removal only for an admin with
  `admin:members:manage`.

Turn on in this order: `SIGNIN_LANDING_ENABLED`, then
`CUSTOMER_CONSOLE_RETURN_AS_MEMBER` (task 7134), then `MEMBER_RETURN_MIRROR_ENABLED`, then `CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS`. Run `scripts/signin_landing_report.py`
before the last one. It asks with the organization of the person row.

Fences: `test_a_member_who_comes_back_is_sent_after_the_commit`
(`test_admin_member_offboarding.py`),
`test_a_person_who_comes_back_takes_a_seat_at_the_next_sign_in`
(`test_customer_console_member_write.py`) and
`test_the_report_asks_with_the_org_of_the_person_row` (`test_signin_landing_r8.py`).

**Dated 2026-12-30 (task 7300). The arm proof of an Aroh box counts a person who
has two organizations.** `scripts/aroh_console_ai_arm.py` sorts each member of a
named organization:

- **Resolved:** the member resolves to exactly that organization, with AI.
- **Skipped:** the member has a row in it, and also a second organization on the
  box. The proof gives no right. The Router decides at each call, and it answers
  409 while both organizations are open.
- **Neither:** the proof holds the arm.

The organization of the key may have a skipped member only when
`GATEWAY_OPERATOR_ORG_ALIASES` pairs it with the Console organization of that key,
and when at least one member resolves. With no such pair, each member must
resolve, as before. No member
is skipped when the organization itself may not use AI. Only the organization of
the key can hold the arm. A demo organization that does not pass gets one
`not-proven` line. But its members must first leave the organization of the key,
and a failure of that step holds the arm. The `AROH-CC-AI` line
ends with `skipped=<n>`.

Fences: `test_mirror_counts_a_member_with_a_second_row_and_arms`,
`test_mirror_needs_the_pair_to_count_a_member`,
`test_mirror_holds_when_the_key_names_another_company`,
`test_a_slug_org_that_does_not_pass_never_holds_the_box` and
`test_the_router_still_refuses_a_counted_member` (`test_aroh_console_ai_arm.py`).

**Dated 2026-12-29 (task 7058). The box says where the person works, and the
Console compares.**

- The gateway reads the one `active` organization of the person from its own
  identity tables (`access.active_org_of`). It sends the Console slug in
  `X-CC-Session-Org`. It never reads this from the request (R11).
- Each Router call, member door, billing door and sandbox admit sends it. A box
  with an organization key does not, because that key fixes the organization.
- `auth.check_session_org` compares it with the answer of the Console. **The
  header never selects an organization.** It can only stop a call.
- **The person has a row in the named organization: 409, always.**
- **The named organization is another one: a flag decides.**
  `CUSTOMER_CONSOLE_SESSION_ORG_REFUSES` is off by default, and then the Console
  only logs. The two planes can give one organization two slugs, and a refusal
  would then stop each AI call of that customer.
- Each mismatch writes `deployment_key.session_org_mismatch`, with our
  organization id and no person. `known` says if the person has the row. The
  values are in the message, because the journal shows no other field.
- The read uses the one database pool, and a pooled connection belongs to its
  event loop. So `routed.embed_on_router_sync` runs on the loop of its caller.
- A box with no answer sends no header, and the Console decides alone. So an old
  box, an app box and a directory that is down keep their behaviour.

After a refusal, an operator corrects the row. The sandbox record door has no
check, because the admit fixed the organization already.

**Before the flip:** read the log line for a week on the box. A line with
`known=false` is an invitation that did not reach the Console, or a slug that
needs an alias.

Fences: `test_customer_console_session_org.py` (R8),
`test_console_session_org_header.py` and `TestActiveOrgOfUnderForceRls`
(`test_signup_membership_under_rls.py`, R8).

📌 **Named follow-up, opened 2026-08-18 by the P1-2 repair — record a refusal
where the FACT lives.** `{"sign_in": false}` is a statement about a **person**,
and today it is written onto `organization.registry_capabilities`, because the
403 names no organization and the org row is the only thing the box can join to.
The consequence is collateral by construction: the org-scoped fallback read
serves that refusal to **every** member of the organization. The P1-2 repair
time-bounds the damage (`MAX_STALENESS`, so it self-heals within 24h); it does
not remove it. **Removing it means moving the boolean to `org_membership`**, the
person↔org row — an expand/contract migration plus a read-path rewrite (R6), so
it is a ticket of its own rather than a drive-by. Until it is taken, the
interim is the ceiling and the blast radius is written down here rather than
discovered during an incident.

⚠️ **Two pre-existing defects on shipped surfaces, found by the CP-2b review
(2026-08-18) and deliberately NOT fixed here.** Both are inherited, both are
recorded so the next reader does not discover them in a billing incident:

1. **The operator arm of `POST /registry/resolve` ignores `can_write_seats`.**
   `POST /billing/seats` refuses a `suspended`/`cancelled` organization with
   403 (`main.py`, `capabilities_of(state).can_write_seats`); the operator
   resolve does not, so it allocates NEW seats to an organization whose seats
   are supposedly locked. Its current behaviour is pinned by
   `test_customer_console_lifecycle.py:170`, so changing it is a behaviour
   change to a shipped surface and wants its own ticket. **The CP-2b deployment
   arm does consult it** — a suspended org returns `seat: "not_allocated"` and
   writes nothing, login still open — fenced by
   `test_a_suspended_org_allocates_no_new_seat_on_sign_in` and
   `test_an_existing_seat_survives_suspension_reporting`. The two arms therefore
   differ on purpose and the difference is this line.
2. **`POST /billing/seats` does not take the seat-capacity advisory lock.** The
   cap was check-then-insert everywhere: `seat_rows` reads at READ COMMITTED and
   the partial unique index enforces one seat per *person*, not N per
   *organization*, so two concurrent first assignments with one seat left both
   landed (measured, 10 races on a real server). CP-2b adds
   `store.lock_seat_capacity` — `pg_advisory_xact_lock` on
   `(organization_id, plan_slug)`, taken before the count — and routes **both
   arms of resolve** through the single `_allocate_member_seat` path that takes
   it, fenced by
   `test_two_concurrent_first_resolves_cannot_oversubscribe_the_cap`.
   ~~`POST /billing/seats` remains unserialised; closing it is one call and one
   ticket, and `seats.py`'s `oversubscribed` docstring names the gap rather than
   claiming a guarantee the tree does not have.~~ **Closed 2026-12-16 (task
   6348).** `POST /billing/seats` takes `lock_seat_capacity` before the count.

The 2026-08-18 audit found **three undecided questions** blocking dispatch, and
the **second** audit that day — of the deployment half alone, after the Console
half shipped — found **seven blockers B1–B7**. All ten are answered below as
**agent-proposed defaults, owner may overrule** — the
D16/D17 convention (`work_plan.md` §3: *"proposed defaults, adopted unless the
owner objects"*). They are named as proposals because each has a defensible
alternative; none of them is a commercial call, so none needs to wait.
**(a)–(c) answer the first audit; (d)–(i) answer B1–B7 and are dated
2026-08-18.** Where a proposed default was *overturned* during the write-up
because the code contradicted it, the argument is in the text rather than in a
commit message — there are two, in (e) and (g), and both are flagged
⚠️ **DEVIATION**.

**(a) Which credential — a FOURTH scheme: the deployment key (`cc_depl_…`).**
The endpoint is Operator-auth today (`main.py:526`, `_: Operator`), and the
service itself says why a tenant deployment must not hold that token
(`main.py:946`): *"the workbench must **not** hold the operator token — a tenant
deployment holding a cross-organization credential is the whole thing D32/D35
are arranged to avoid."* Neither other existing scheme fits either: `Internal`
(`auth.py:108`) is the Router's meter-writing token and is equally
cross-organization, and the **organization key is org-scoped**, which is right
for `/me/billing` and wrong here — a **pooled** deployment must resolve *any*
email to *its* org, and the org is not known before the answer.

So mint `cc_depl_<prefix>_<secret>`: issued **per deployment** by the operator in
the Customer Console, stored in that deployment's env, with a capability set of
**exactly `{resolve}`** — one endpoint, nothing else, enforced as a dependency
rather than a per-route `if`. *(⚠️ Updated 2026-08-19, CP-2c slice 1: the
capability VOCABULARY now also carries `provision` — the signup arm of
`POST /orgs/provision` — so "one endpoint, nothing else" describes what a
DEFAULT-issued key reaches, not the vocabulary's ceiling. A key reaches exactly
the endpoints its issued set names; widening a real key's set stays §8 gate 7 /
§6(h).)* What it can learn about an organization is bounded
to what sign-in needs: **org id, slug, placement, lifecycle status, and
seat-existence for the presented email.** Never a balance, never a credit
figure, never an invoice, and never the existence of an organization this
deployment does not serve.

*Storage and verification reuse `keys.py` verbatim* — `mint_key` (`keys.py:50`),
`hash_secret` (`:62`, SHA-256 over a 256-bit machine secret, with its written
argument against a KDF on the hot path), `verify_secret` (`:74`) and
`split_key` (`:84`, split from the LEFT with a bounded count — the flaky-auth
bug that function's docstring records). `mint_key` already takes `env=`, so
`cc_depl_` is a parameter, not a fork.

**A sibling table, not a column on `llm_api_key`:** that table's owner is an
`organization` (`001_customer_console.sql:212-214`, `organization_id UUID NOT
NULL`), and a deployment key belongs to a **`deployment`** (`:82`) — hanging it
off a nullable org id would make "which kind of key is this" a property of a
NULL, and every query would have to remember. So:

```sql
deployment_key(id UUID PK, deployment_id UUID NOT NULL REFERENCES deployment(id),
               prefix TEXT NOT NULL UNIQUE, key_hash TEXT NOT NULL,
               label TEXT, capabilities TEXT[] NOT NULL DEFAULT '{resolve}',
               created_by TEXT, created_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ);
```

⚠️ **R1 — take the migration number at build time.** ✅ **Written as
`infra/customer_console/006_deployment_key.sql`**, the number taken by listing
`infra/customer_console/` at build time (`001`–`005` on disk) and re-checked at
commit; the ladder's own duplicate-number guard
(`tests/unit/_customer_console_ladder.py:62-71`) is the tripwire. Nothing had to
be added to any suite's ladder list — that module reads the directory. The next
free number is **007**, and the next ticket must re-derive it rather than trust
this sentence.

**(b) The R11 shape — the request carries the EMAIL and the KEY, and no org.**
The deployment has already run its own OAuth flow and verified the address
(`workbench/control_plane/src/auth.ts:80-103`, the NextAuth jwt/session
callbacks); what it asserts to the Customer Console is *"this verified person is
signing in"*. It asserts **nothing about which company they belong to** — that
is the answer, derived server-side from `org_membership` intersected with
`org_placement`. This is `user_management_contract.md` **R11** satisfied at its
strongest available reading: not "the tenant claim is validated against the
caller" but **"the caller makes no tenant claim at all"**, which is the same
property `organization_from_key`'s docstring already argues for the org key
(`auth.py:147-157`: *"there is no `X-CC-Org` parameter and no `org_slug` body
field"*).

*Why the existing body-slug shape stays legal — for the operator scheme only.*
`ResolveRequest` (`main.py:119-122`) carries `org_slug`, and under **operator**
auth that is not an R11 violation: R11 forbids taking the tenant from *request
input* when a caller has a tenant of their own to be inferred from. The operator
credential has no tenant — it is cross-organization by design and by §0.9.2 —
so there is nothing for the slug to override; naming the org is the operator
*performing an act on a named customer*, exactly as `POST /billing/seats`
(`main.py:1315`, `assign_seat`) and `POST /credits/grant` (`main.py:1370`,
`grant_credits`) already do *(both re-measured 2026-08-20 from `:635`/`:690`)*. Under a
**deployment** key the same field is the forbidden shape, because that caller
*does* have an identity from which the answer must be derived. **One endpoint,
two schemes, one shape rule:** a deployment key presenting `org_slug` is
refused **400**, never silently ignored — an ignored field is a caller who
believes it worked. A second endpoint is refused for the CLAUDE.md §5 reason: it
would be a second way to do an existing thing.

*One exception, approved by the owner on 2026-12-27:* the join by domain. Its
door takes an `org_slug` from a deployment key. "The join by domain" below
holds the rule and its bounds. No other door has the exception.

**(c) Failure semantics — fail closed, degrade bounded.** What happens when the
Customer Console is unreachable at sign-in is the question that most needs
deciding before a line is written, because the tempting answer ("admit them,
we'll sort it out") recreates **D33.1** — auth that fails **open** — which CP-0
existed to remove.

- **No cached resolution → REFUSE.** Fail closed. The refusal page says the
  service is **temporarily unavailable**, not "access denied": the person has
  done nothing wrong, and a wrong-looking denial generates a support ticket and
  a password reset that fix nothing.
- **A cached resolution → PROCEED on the cache.** A successful resolve is cached
  in the deployment, with two named bounds:
  - **`CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS`** — freshness. *Agent-proposed
    default `900` (15 minutes).* Past it, a reachable Customer Console is
    re-consulted; an unreachable one falls through to the ceiling below.
  - **`CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS`** — the hard ceiling.
    *Agent-proposed default `86400` (24 hours).* Past it sign-in **fails
    closed even for a cached person**. A cache with no ceiling is not a cache,
    it is a second identity system that never expires — and the day it matters
    is the day an account is suspended for non-payment.
  Both are named config values living beside the existing settings
  (`packages/acb_common/acb_common/settings.py`, the
  `crm_auto_lead: bool = False` shape at `:140`), so a test pins the number by
  reading it rather than by re-deriving it.
- **A cached DEAD state is a fact, not a stale hint — it applies immediately,
  at any freshness.** *(Added 2026-08-18. The clause that stood here said
  "`suspended`/`deleted` take effect no later than the TTL", which is **false**
  and contradicted the bullet directly above it: the TTL only bounds anything
  while the Customer Console is **reachable**. On a partitioned box the real
  bound is `MAX_STALENESS`, so as written a `deleted` organization's user could
  keep signing in for 24 hours.)* The rule that closes it: a cached answer whose
  recorded capabilities are more restrictive than "admit" is applied **at once,
  without re-consulting and without any freshness grace**. Staleness may only
  ever make the cache *more* restrictive — a record can be relaxed by a
  successful re-consult and never by expiry.
  ⚠️ **Re-stated in outcome terms 2026-08-18 (B-d, §6(j)), because the previous
  wording — *"a cached answer whose lifecycle state is `suspended`, `cancelled`
  or `deleted`"* — described the box reading a lifecycle STRING, which (d)
  forbids by name, and named two states that do not refuse anything.** The
  carrier is concrete now: a **403** outcome writes `{"sign_in": false}` into
  `organization.registry_capabilities`, and **that boolean** is what refuses at
  any freshness **up to `MAX_STALENESS`** *(bound added 2026-08-18 — review
  finding P1-2; unbounded it locked out every member of the organization
  permanently, and §6(j) row ii carries the argument and the follow-up)*.
  `suspended`/`cancelled` arrive in a **200** with
  `sign_in: true`; what they cache is `write_seats: false` / `use_ai: false`,
  which change no sign-in decision in this ticket (clause 7, B5).
  - ⚠️ **Applied through the ONE state machine, not a second copy of it.**
    `lifecycle.capabilities_of()` is authoritative and CP-2a shipped it that way
    on purpose (`lifecycle.py:10-28,64-78`): `deleted` is the only state with
    `can_sign_in=False`, so it is the state that **refuses sign-in**;
    `suspended` and `cancelled` keep the door open deliberately (a customer who
    cannot log in cannot pay you, and `cancelled` *is* the export window) while
    `can_use_ai` / `can_write_seats` go false — and **those locks** are what
    land immediately off the cache. Writing "cached `suspended` refuses" into
    this ticket would have minted the permissive-copy-drifts failure that
    module exists to prevent, in the restrictive direction.
  - Fences: `test_a_cached_dead_org_refuses_without_asking_the_console` (drive a
    **403** first — `deleted` placed here — then make the Console unreachable and
    assert the refusal inside *and* outside the TTL),
    `test_a_cached_suspended_org_keeps_login_and_loses_write_seats`
    (a **200**; login still works, `use_ai`/`write_seats` false), and
    `test_staleness_never_relaxes_a_cached_state`. *(Second fence renamed
    2026-08-18 from `…_locks_features_without_asking_the_console`: the box
    records the booleans, it does not lock features — B5, clause 7.)*
- **So the honest bound is a pair, not a number.** **Console reachable →
  `CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS`.** **Console unreachable →
  `CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS`**, with the dead-state rule
  above cutting the `deleted` case to *immediate* inside that ceiling. §5.2
  states the same pair; the two must be edited together. The two TTLs are
  **settings fields, not bare env reads** — see (f) for their names.
- ⚠️ **"Unreachable" is a BEHAVIOUR, not a socket** *(2026-08-18 — review
  finding P1-1, §6(j) row vi)*. A 5xx, a `401`, a `408` or a `429` means no
  answer was produced, so it takes the unreachable path above. Only a status in
  which the Console *decided* (403, 409) is a refusal. Reading a transport
  failure as a refusal is how one nginx hiccup told every user of every tenant
  their account was not authorized.
- ⚠️ **Freshness is measured across TWO CLOCKS, and the arithmetic says so**
  *(2026-08-18 — review finding P2)*. `resolved_at` is the **database's**
  `now()`; the comparison happens against the **app process's** clock, and in
  the ordinary deployment those are different machines (measured against this
  suite's own containers: 0.40 s apart). So the age function is honest about
  sign — a record stamped materially in the FUTURE is **stale**, never
  "maximally fresh" — with a named `_CLOCK_SKEW_TOLERANCE_SECONDS = 60` for
  ordinary jitter, because a hard zero floor makes every freshly-written record
  read as stale and silently disables the read-through cache. Fences:
  `test_a_record_stamped_in_the_future_is_not_treated_as_fresh`,
  `…_is_RE_CONSULTED`, and
  `test_ordinary_sub_minute_skew_does_not_disable_the_cache` for the other side
  of the bound.
- **Org re-placement is an explicit `invalidate()` trigger.** Moving an
  organization off this deployment must revoke promptly rather than wait out a
  ceiling, so the resolve cache exposes `invalidate(email=None)` in the same
  shape the access cache already does (`acb_auth/access.py:73-98` — "*every
  admin write path calls this. Without it the 60s TTL becomes the latency of a
  permission change*"), and it is called on **(a)** any resolve answer that no
  longer lists an organization this deployment previously served, and **(b)** the
  operator's placement-move runbook, against the **losing** deployment. Stated
  honestly: **(a)** needs the Console reachable, and **(b)** is an operator act
  — there is no Console→deployment push channel in this ticket and building one
  is a non-goal. Absent both, the bound is `MAX_STALENESS`. Fences:
  `test_invalidate_drops_a_cached_resolution`,
  `test_an_org_no_longer_placed_here_is_dropped_from_the_cache`.

---

**(d) The response carries CAPABILITY BOOLEANS; the box never interprets a
status string.** *(2026-08-18 — answers **B1**, and **B5** with it.)* Clause 6
mandated `lifecycle.capabilities_of()` as the one state machine, and
`capabilities_of` lives in `customer_console/lifecycle.py:101` — inside the
Console package. The deployment must **not** import it, so as written the clause
mandated something with no buildable path: either a second copy of the state
machine (forbidden by name in clause 6) or a dependency the tenant deployable
must not have.

*The answer, and it is the one that keeps the single state machine:* the
capability decision is made **where the state machine is**, and only its
**result** crosses the wire. Clause 12's per-organization entry gains

```json
"capabilities": {"sign_in": true, "write_seats": false, "use_ai": false}
```

computed Console-side by the one `capabilities_of()` (`lifecycle.py:64-78` is
the table; `:72-75` is `suspended`/`cancelled`). The box **stores the three
booleans and applies them**. `status` stays in the response, and its only job on
the deployment is **refusal copy** — it is the word the person is shown, never
the input to a decision. A deployment that branched on the string would be a
second copy of the state machine spelled as an `if`, which is exactly what
clause 6 forbids; a deployment that branches on `sign_in` cannot drift, because
there is nothing to drift from.

*This is an ADDITIVE change to a surface that shipped hours earlier the same
day,* and the deployment-half slice therefore carries a **small Console-side
commit**: `_resolve_for_deployment` in `customer_console/main.py` adds the block,
and `tests/unit/test_customer_console_resolve.py` gains its fence. Clause 12's
schema block below is updated now and dated, so the two halves cannot be built
against different shapes. Additive because every existing key keeps its meaning
and no consumer exists yet outside the fences.

⚠️ **B5, answered here because it is the same mistake in the other direction.**
Clause 7 promised that a cached `suspended` *"locks features on the
deployment"*, and the non-goals two screens below forbid *"**enforcing** seats
or lifecycle in product surfaces beyond sign-in"*. Both cannot be true, and
there is no enforcement point on the box to make the first one true. **The
deployment RECORDS the booleans and its SIGN-IN behaviour follows them; nothing
else on the box reads them in this ticket.** Feature enforcement stays MT-2's
`intersect()` seam (§2), unchanged and still a non-goal. The words "locks
features" are struck from clause 7's deployment side.

**A new fence, and it is the one that keeps the dependency honest**
(`tests/unit/test_console_dependency_boundary.py`, R7):

1. **The tenant deployable's dependency closure excludes the Console.** Read
   `apps/services/gateway/pyproject.toml` and `packages/acb_auth/pyproject.toml`
   as TOML and fail on a `customer-console` requirement.
   Fence: `test_the_gateway_does_not_depend_on_the_customer_console`.
2. **No module under `packages/` or `apps/services/gateway/` imports
   `customer_console`.** A source-level scan in the established style of
   `tests/unit/test_db_engine_seam.py` — the failure mode is a *new* import,
   which no runtime assertion sees until the container is built.
   Fence: `test_no_tenant_module_imports_customer_console`.

   *Edge note (task 4949, 2026-12-04).* Both sides use the schema budget of
   §4.2, so it lives in `packages/acb_schema_budget` and not in the Console.
   The gateway reaches it through `acb_llm`, and no tenant module imports
   `customer_console` for it. The two fences above still pass unchanged.

Both are **ratchets** in the established style of `test_db_engine_seam.py`, so
they pass on day one — that is the point, and it is not evidence they work.
Show each **red first** the way this spec's other fences were: add the offending
`customer-console` requirement (and the offending `import customer_console`),
watch it fail, take it back out.

⚠️ **Why a fence at all, when the import would obviously fail at runtime — the
root-venv trap, recorded so the fence's reason survives.** It would **not**
fail. `pyproject.toml:27-30` installs `customer-console` into the **root**
workspace venv on purpose (*"the root test suite imports `customer_console`, so
it must be installed into the shared venv by `uv sync` or CI fails with
ModuleNotFoundError"*). So `from customer_console.lifecycle import
capabilities_of` inside `acb_auth` is **green in pytest and broken in the
deployable** — the gateway image installs the gateway's own closure, which does
not contain it. That is the single most likely way this ticket gets built wrong,
and it is invisible to every test that does not look at the packaging.

**(e) The resolve client is `packages/acb_auth/acb_auth/console_resolve.py`,
and it has exactly one caller.** *(2026-08-18 — answers **B6(i)**.)* Identity
resolution is `acb_auth`'s job: the seam that already owns *"somebody is
knocking at the front door"* is that package, and putting the decision in a
gateway-service module would place an identity decision outside the identity
seam. The module owns the HTTP call, the read-through cache, the
`invalidate(email=None)` escape hatch and the projection read/write. `httpx>=0.27`
is added to `packages/acb_auth/pyproject.toml` — today that package declares
only `fastapi`, `acb-common` and `sqlalchemy` and pulls **no** HTTP client, so
this is a real dependency addition and not a transitive freebie. (The gateway
service already has `httpx>=0.27`; relying on that would make `acb_auth`
importable-but-broken anywhere else, which is the same class of trap as (d).)

⚠️ **DEVIATION from the proposed default, and the code is why.** The default
offered to this ticket read *"wired behind `resolve_access` at
`access.py:249`"*. **Refused.** `resolve_access` is not the sign-in path — it
has **six** production call sites, and one of them is
`gateway/routes/rooms.py:215`, `{e: await resolve_access(e) for e in emails}`,
which fans it over every participant of a room. The others are
`gateway/routes/chat.py:605`, `orchestrator/executor.py:1644`,
`access.py:466`, `access.py:526` (`resolve_session_access`, folding over session
subjects) and `deps.py:281`. Hanging a seat-allocating cross-service call there
would fire one Console request **and one seat allocation** per participant per
room load — precisely the farmable cap clause 11 exists to prevent, and
precisely what the module's own docstring warns about for `record_request`
(`access.py:258-271`: *"neither is somebody knocking at the front door"*). So:
`console_resolve` is called from `apps/services/gateway/gateway/routes/signin.py`
and from nowhere else; `resolve_access`, `_with_resolved_access` and `_ACCESS_SQL`
are **untouched**.

*What "the resolve cache extends `access.py`'s rather than duplicating it"
means, now that it has to be built.* Not the same dict: `_cache`
(`access.py:47`) maps email → `EffectiveAccess`, and a second value type in it
would break `_cache_get`. It means the same **idiom and the same escape hatch** —
a module-level dict keyed on `lower(email)` with a monotonic deadline and a
public `invalidate(email=None)` in the shape of `access.py:73-98` — living in
`console_resolve.py`, with the **projection row as the authoritative store** and
the dict as a read-through in front of it. These are two caches of two different
things, on the two axes D12 already separates: `access._cache` caches *what this
person may do inside a tenant*; `console_resolve`'s caches *which tenant, and
what the registry last said about it*. One cache for both would be the second
scoping doctrine root `AGENTS.md` §11 forbids.

**(f) Tenant-side config: four fields in `acb_common/settings.py`, no bare env
reads.** *(2026-08-18 — answers **B6(ii)**.)* `Settings` declares **no**
`env_prefix` (`settings.py:15-20` — `env_file`, `env_file_encoding`, `extra`,
`case_sensitive` and nothing else), so a field name maps directly to the
upper-cased environment variable:

| Field | Env var | Default |
|---|---|---|
| `customer_console_url: str = ""` | `CUSTOMER_CONSOLE_URL` | `""` — unset means *not wired*, and the box says so rather than guessing a host |
| `customer_console_deployment_key: str = ""` | `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` | `""` |
| `customer_console_resolve_ttl_seconds: int = 900` | `CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS` | 15 minutes, per (c) |
| `customer_console_resolve_max_staleness_seconds: int = 86400` | `CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS` | 24 hours, per (c) |

They sit beside the existing `crm_auto_lead: bool = False` shape (`:140`), so a
test pins a default by **reading the field**, not by re-deriving the number.

`CUSTOMER_CONSOLE_URL` is **deliberately the same name the BFF already uses**
(`workbench/control_plane/src/app/api/billing/summary/route.ts:34`) — one
Console, one address, two readers. The **key** is a different name from the
BFF's `CUSTOMER_CONSOLE_ORG_KEY` (`route.ts:36`) because it is a different
credential with a different scheme and a different blast radius: `cc_live_` is
org-scoped and read-only, `cc_depl_` is deployment-scoped with capability
`{resolve}`. Reusing one name for two credentials is how a deployment ends up
presenting the wrong one and getting a 401 nobody can explain.
`CUSTOMER_CONSOLE_DEPLOYMENT_KEY` is read on the **gateway**, never in Next, so
`workbench/control_plane/src/lib/gateway.test.ts:191`'s allow-list gains
**nothing** — a fourth entry there would mean the key had reached the browser
tier, and that test failing is the correct alarm.

⚠️ **A fifth variable exists and it is deliberately NOT in the table above:
`CUSTOMER_CONSOLE_RESOLVE_ENABLED`** *(added 2026-08-18 by the F1 repair;
agent-proposed default, owner may overrule — D16/D17)*. It is a **Next-side
environment variable read by the workbench only** — `auth.ts`'s `signIn`
callback and nothing else — so it is not an `acb_common` settings field and
must not become one: `acb_common.Settings` describes the **gateway's**
configuration, and a field there would be a second, silent switch for a
decision the workbench makes. Default **unset = OFF**, and the gate is an
equality against the exact string `"true"`, so
`CUSTOMER_CONSOLE_RESOLVE_ENABLED=false` — what an operator writes while
debugging a sign-in outage — is OFF rather than a truthy string.

**Why it had to exist**, stated once so nobody re-derives the one-liner it
replaces: the callback's original gate was `CUSTOMER_CONSOLE_URL` alone, while
`is_wired()` requires **two** variables. `CUSTOMER_CONSOLE_URL` is *already* a
live Next-side variable on any Console-connected deployment (the billing proxy
reads it, `app/api/billing/summary/route.ts:34`), so **"URL set, key unset" is
what this deployment looks like the moment the hop merges** — measured, that
combination issued a fetch and, with the gateway momentarily unreachable,
refused sign-in with `ConsoleUnavailable` where the pre-CP-2b code admitted.
The hop armed itself during an ordinary deploy window with nobody flipping
anything. **Reading the deployment KEY in `auth.ts` is the other obvious fix
and is forbidden** by this section and by `signin.test.ts`'s
`not.toContain("CUSTOMER_CONSOLE_DEPLOYMENT_KEY")`: that credential is
gateway-only. Hence one variable in the callback, and it is the flag.

**(g) The BFF hop is a NEW `signIn` callback in `auth.ts`, and it carries the
refusal.** *(2026-08-18 — answers **B4** and **B6(iii)**.)*

⚠️ **DEVIATION from the proposed default, and again the code is why.** The
default named the **`jwt`** callback's `account`-present branch
(`workbench/control_plane/src/auth.ts:85-93`, verified exact). That branch does
fire once per fresh sign-in — but it **cannot refuse**. It runs *after* the
sign-in decision is already made, and there is no return value from it that
produces an error code the sign-in page can render. Clauses 6, 7 and 9 all end
in a refusal with **honest copy**; a call site that cannot refuse cannot satisfy
them, and the fallback (return `null` from `jwt` to invalidate the session)
drops the person back on the sign-in page with no explanation at all — the
wrong-looking denial D33.1 exists to remove.

*Re-verified against the installed version, as the default instructed.*
`next-auth@5.0.0-beta.31` / `@auth/core@0.41.2`. The `signIn` callback's type is
`(params: {user, account, profile, email, credentials}) => Awaitable<boolean |
string>` (`@auth/core/index.d.ts:198` — the **return type**; `:177-197` is the
parameter object, and the earlier citation of the range for the return type was
cosmetically wrong, corrected 2026-08-18), its doc comment says *"Returning a
string will redirect the user to the specified URL"* (`:161`), and the
implementation confirms it: `handleAuthorized`
(`@auth/core/lib/actions/callback/index.js:393-409`) returns `await redirect({
url: authorized, baseUrl: config.url.origin })` when the callback returned a
string, and throws `AccessDenied` when it returned falsey. **The mechanism is
available**, so it is what this ticket writes.

`auth.ts` today has **no** `signIn` callback — only `jwt` and `session`
(`auth.ts:84-103`, verified 2026-08-18). The ticket adds one, and it is the
right home on four counts, each of which the `jwt` branch gets only partially:

- It runs **only** in the sign-in flow, never on a token refresh — structurally,
  not by an `if (account)` condition somebody can widen later.
- It receives the provider-verified `profile.email`, the same value the existing
  `jwt` callback already trusts (`auth.ts:86-88`, `if (profile?.email)`). Never
  request input — `user_management_contract.md` R11.
- It is the **only** callback whose return value can both admit and refuse, so
  the resolve call and the decision it drives are one function rather than two
  that have to agree.
- It fires **before** a session exists, which settles how it reaches the
  gateway: `gatewayHeaders()` (`lib/gateway.ts:160`) calls `auth()` and would
  find nothing. The correct existing seam is **`headersActingAs(email)`**
  (`lib/gateway.ts:137-152`) — *"Internal bearer + identity headers for an
  ALREADY-VERIFIED member … for library code that was handed an email by a route
  which established it"*, which is exactly this case. No new bearer is minted,
  so `gateway.test.ts`'s two fences (the no-second-`GATEWAY_INTERNAL_TOKEN`-reader
  test and the `:191` allow-list) stay green untouched.

⚠️ **Hop 2 closes an import CYCLE, it is survivable, and the workaround an
implementer will reach for is FORBIDDEN by name.** *(2026-08-18 — answers
**B-g**.)* `lib/gateway.ts:54` already imports `{ auth, isAuthEnabled }` from
`@/auth`, so `auth.ts` importing `headersActingAs` from `lib/gateway.ts` makes
`auth.ts ⇄ lib/gateway.ts` a **cycle**. It is survivable as-is and this ticket
takes it deliberately: ESM hoists both module records, neither module uses the
other's binding at **top level** (`gateway.ts`'s `auth()` calls are inside
`currentIdentity()`; `auth.ts`'s new call is inside the `signIn` callback), so
whichever module the bundler evaluates first finds a live, initialised binding by
the time either function runs. `src/proxy.ts:31` pulls `auth.ts` into the proxy
bundle, which is the one place the cycle is most visible — and it is already
there today, because `proxy.ts` imports `@/auth` and `@/auth` is what
`lib/gateway.ts` imports.
**FORBIDDEN: inlining `GATEWAY_INTERNAL_TOKEN` (or an `Authorization: Bearer`
built from any secret) inside `auth.ts` to back away from the cycle.** That is
the tempting fix, it works, and **`gateway.test.ts` cannot see it** — its sweep
is built from `API_DIR = ../app/api` (`gateway.test.ts:137-152`), so both the
"mints no gateway bearer of its own" fence (`:161-167`) and the `:191`
allow-list scan `src/app/api/**` and nothing else. `auth.ts` is outside both.
So the fence is **extended in this ticket**: `gateway.test.ts`'s two route-surface
checks gain `src/auth.ts` (and `src/proxy.ts`) to the file set they sweep, under
the new name `"no module outside lib/gateway.ts mints a gateway bearer"` — the
second bearer-reader is the thing being fenced, not the directory it lives in.
If the cycle ever does bite, the sanctioned answer is to lift `headersActingAs`
and `INTERNAL_TOKEN` into a leaf module that imports `@/auth` from nowhere and
have both sides import *that* — one seam, moved; never a second copy of the
bearer.

**The two new refusal codes**, carried as `/signin?error=<code>` in the string
the callback returns, with copy added to
`workbench/control_plane/src/app/signin/errorCopy.ts` — the one refusal-copy
seam, keyed on the `?error=` value and already carrying a `default` arm, so an
unmapped code degrades to `Sign-in failed (<code>). Try again…` rather than crashing
(task 1529 changed that text, and set `pages.error` to `/signin`):

| Code | When | Copy (D33.1: never blame the person) |
|---|---|---|
| `ConsoleUnavailable` | clause 6 — Console unreachable and nothing cached, or cached past `MAX_STALENESS` | *"Sign-in is temporarily unavailable. This is a problem on our side, not with your account — please try again in a few minutes."* |
| `WorkspaceChooserRequired` | clause 9 — the resolve returned more than one visible organization | *"Your account belongs to more than one organization on this deployment, and there is no way to choose between them yet. Please contact your operator."* |

*(Minor deviation, stated rather than smuggled: the proposed default asked the
multi-org copy to **name the organizations count**. `errorCopy.ts` maps a code
to a **static** string and the count would have to ride the query string to
reach it — a second field on a public URL, for a number that changes nothing the
person can act on. The copy names the **cause** instead, which is what D33.1
actually asks for. If the owner wants the count, it is one more query parameter
and a signature change to `signInErrorMessage`.)*

⚠️ **Auth.js's own vocabulary is fixed, and that is why these are custom codes
rather than reused types.** v5 emits error **types** — `OAuthCallbackError`,
`Configuration`, `AccessDenied` — and returning `false` from `signIn` produces
`AccessDenied` and nothing else. `AccessDenied`'s shipped copy is *"Your account
isn't authorized for this workspace. Ask your admin for an invite."*
(`errorCopy.ts`), which is **the exact phrasing D33.1 forbids for both of these
cases**: a person refused because a service is down has not been denied access,
and a person in two organizations has not failed an authorization check. Two
distinguishable reasons therefore need two codes Auth.js does not define, and
the string-return path is the mechanism that carries them. `deleted` (clause 6's
dead state) keeps `AccessDenied` — there the copy is true.

⚠️ **The Next side ships dark on its OWN flag, `CUSTOMER_CONSOLE_RESOLVE_ENABLED`**
*(2026-08-18 — repair of finding **F1**, raised by independent verification;
agent-proposed default, owner may overrule per D16/D17)*. The callback gates on
**that variable alone**: unset, or anything but the exact string `"true"`, and
it returns `true` as its first statement — no fetch, no latency, today's
behaviour byte for byte, **whatever `CUSTOMER_CONSOLE_URL` holds**. The full
argument for a dedicated flag (rather than gating on the URL, or on the
gateway-only deployment key) is in §6(f) under the settings table.

**Flag ON is a claim, and the box is held to it.** With the flag on, every
failure fails **closed** with the D33.1-compliant `ConsoleUnavailable` copy —
that is the intended behaviour of a deliberately-wired deployment, clause 6's
contract unchanged, and it **includes the deploy-window case** where the
gateway is briefly unreachable. It also includes the *half-provisioned* case:
flag on in Next while the gateway's own `CUSTOMER_CONSOLE_URL` /
`CUSTOMER_CONSOLE_DEPLOYMENT_KEY` are missing, where `/signin/resolve` cannot
answer. **That is a provisioning error and it refuses like any other transport
failure** — a box that claims to be wired while it is half-provisioned must not
silently admit, because "admit when unsure" is precisely the fail-open posture
CP-0 removed. The consequence is stated plainly so nobody is surprised by it:
turning this flag on is an act with an availability cost, which is why it is
🔴 OWNER-GATE (§8 gate 7).

⚠️ **Where that refusal actually lives, and why it is not where you would look**
*(2026-08-18 — repair of findings **F4** and **F5**; F5 was a P0)*. The
paragraph above described the intent and the code did the opposite: with the
gateway *reachable* and its env empty, `resolve_for_signin` returned
`admit=True, source="unwired"` — its ship-dark contract, correct for a module
nobody configured — and `POST /signin/resolve` passed it through, so the BFF
admitted. Every sign-in succeeded with **no seat allocated, no Console
consulted and no log line**, because the route logged only refusals. Two true
statements one hop apart composed into a false one, and the topology makes it
the *likely* misconfiguration rather than an exotic one: the Next flag and the
gateway's env are in different containers with different env files, so flipping
one does not imply the other.

The rule, and it is a rule about the ROUTE:

> **Reaching `POST /signin/resolve` at all means somebody declared this box
> wired.** So the route checks `is_wired()` **itself**, before calling the
> module, and answers `{"admit": false, "code": "ConsoleUnavailable", "source":
> "unwired"}` with a `signin.resolve_unwired` line at **error** level.

Ship-dark is untouched: with `CUSTOMER_CONSOLE_RESOLVE_ENABLED` off the BFF
never calls the route, so a deployment that has not opted in is unaffected. The
module's fail-open branch stays as it is — it is the module's contract, not the
product's guarantee, and reading it as the latter is precisely what F5 was.
Fence: **`tests/unit/test_signin_resolve_route.py`** (new; before it, nothing
in the tree tested this route at all, which is how a P0 lived on a shipped
surface for a day).

Fences (extend `workbench/control_plane/src/app/signin/signin.test.ts`, which
already reads a sibling as source and already tests `signInErrorMessage` — a new
file would be a second home for one subject):
`"resolve fires only from the signIn callback"` (source-level over `auth.ts`:
the resolve call appears inside the `signIn` callback and in neither `jwt` nor
`session`, and appears in no route file), `"the resolve email comes from the
provider profile, never from request input"`, `"errorCopy speaks the two
CP-2b codes"` asserting neither new string matches
`/access denied|isn't authorized/i`, `"is inert until
CUSTOMER_CONSOLE_RESOLVE_ENABLED is exactly \"true\""` (the flag is read FIRST,
before the call, and by equality not truthiness) and — the F1 repair's own
fence — `"does not arm itself off CUSTOMER_CONSOLE_URL (F1)"`, a scan of the
callback's body for the arming-by-accident channel. Added 2026-08-18 with the
review notes: `"encodes the code it puts in the redirect URL"` — `answer.code`
arrives from another service and lands in a URL, so **every** interpolation into
`/signin?error=` must go through `encodeURIComponent`, swept rather than
asserted once.

⚠️ **All of these are source-regex fences, and that is forced rather than
chosen** *(measured 2026-08-18)*: vitest in `workbench/control_plane` is
node-env, and `import("@/auth")` fails inside `next-auth/lib/env.js` — *"Cannot
find module …/node_modules/next/server"* — before any callback can be invoked.
So **no test in this tree executes the callback**; what is pinned is the gate's
shape. F1 is what that blind spot cost once (a shape that read plausibly and
armed itself), so the behavioural half is a **review** check and is recorded
here as one rather than left to look covered.

**(h) This entry point reads the projection ITSELF; `app_user` stays
authoritative everywhere else.** *(2026-08-18 — answers **B2** and status-drift
item 2.)* The audit is right that migration 159's tables are a shadow copy
nothing reads, and that the sign-in decision path reads `app_user`
(`access.py:191`, `_ACCESS_SQL` ends `FROM app_user u`; `access.py:369-372`,
`resolve_identity` queries `app_user`). 159 says so in its own words at
`159:107-109`: *"app_user remains authoritative until MT-1a-2 cuts the auth path
over; **this is a shadow copy, not a replacement**."*

The scope that makes this buildable without colliding with WS-29:

- **CP-2b writes the projection** (`user_identity`, `org_membership.resolved_at`,
  `organization.registry_status`) on every fresh answer from the Console, and
  **reads it only on its own fallback path** — Console unreachable, or inside
  the TTL window — to answer *one* question: *may this sign-in proceed, and with
  what capabilities*.
- **CP-2b does not touch `_ACCESS_SQL`, `resolve_identity`, or any general
  identity read.** After this ticket, `app_user` is still what
  `resolve_identity` returns and still what every authenticated request
  resolves against.
- **The general cutover is WS-29 MT-1 H6 and stays there, by name.** Wiring the
  projection into the identity path at large is H6's ticket, it is open, and
  this ticket must not pre-empt it. One owner per topic (`work_plan.md` §4).

⚠️ **Status-drift item 2, fixed.** The heading below named 159's projection *"the
CACHE OF RECORD"* full stop, while 159 itself declares those tables a shadow
copy — the spec and the migration disagreed about which table decides sign-in.
They do not disagree any more, because the claim is now scoped: **"cache of
record" means *the store against which THIS entry point's freshness bounds and
fallback decision are evaluated*, and nothing wider.** It is not a claim about
identity, it is not a claim about `app_user`, and it does not move the authority
159 reserves for H6.

**(i) Clause 10 splits per half, and the tenant half has a named mechanism.**
*(2026-08-18 — answers **B3** and status-drift item 1.)* Clause 10 was marked
met, and it was met **for the Console ladder only**: its mechanism is
`tests/unit/_customer_console_ladder.py`, which reads `infra/customer_console/`
and can never build a tenant schema. `pr-check.yml` provisions **one** Postgres
(`platform-postgres`, `:113`) exporting **one** DSN
(`CUSTOMER_CONSOLE_DATABASE_URL`, `:127`); `DATABASE_URL` is set **nowhere** in
that job, so a tenant-side R8 suite written today would skip in CI and report
green — the CP-3 disarmed-gate failure class, which is the one thing this spec
has already been burned by once. Four things, all in the build slice:

⚠️ **First, the correction that outranks all four: tenant-ladder machinery
ALREADY EXISTS in CI, and this ticket adds a second mechanism on purpose.**
*(2026-08-18 — answers **B-c**. The sentence below clause 10 read "it needs
machinery that does not exist", and that was **false**.)* `pr-check.yml:235-291`
is a whole job called **`migrations`** that replays the entire tenant ladder:
`pgvector/pgvector:pg16` (`:240`), `createdb ladder` + `psql -f
infra/postgres/01_schema.sql` (`:269-272`), then `scripts/apply_migrations.sh`
three times (`:274-291`) to prove the ledger makes repeats no-ops. It is the
same ladder, applied in the same order, and it is *not* the thing this ticket
needs. The divergence, argued rather than assumed, per root `CLAUDE.md` §5 (*do
not invent a second way to do an existing thing*):

- **A pytest fixture cannot shell out to `psql` mid-suite.** The `migrations`
  job's replayer is a bash script driving the `psql` client through
  `docker exec`/local modes, with a ledger table, a pre-migration backup hook and
  its own environment contract (`PG_MODE`, `PG_USER`, `PG_DB`, `APP_DIR`,
  `MIGRATIONS_DIR`). A test suite needs a **programmatic** schema on a
  SQLAlchemy connection it already holds, inside the transaction it controls.
- **The two answer different questions.** `migrations` proves the ladder is
  **idempotent against a real server** — replay it, replay it again, assert 0
  applied. `_tenant_ladder.py` proves a suite's assertions run against **the
  schema the ladder produces** rather than against a fake. Neither substitutes:
  a green `migrations` job says nothing about whether
  `test_deployment_resolve_cache.py` skipped.
- **One ladder, two readers, and the ladder is discovered by both.** Neither
  transcribes a file list. That is the property that matters, and it is why this
  is a second *mechanism* and not a second *source of truth* — the failure
  `_customer_console_ladder.py`'s docstring records (five hand-copied lists,
  three stale) is structurally impossible for either reader.
- **The order is mirrored, not re-invented.** `_tenant_ladder.py` applies
  `01_schema.sql` FIRST and then the numbered ladder sorted on the leading
  integer, which is exactly what `apply_migrations.sh` does across its
  init-only skip (`:222-226`, `case 00_*|01_*) continue`) and its numeric sort
  (`:206-211`, `sort -V`, whose comment records the "100 before 99" bug that
  makes lexical sorting wrong). Same R1 refusals as the Console ladder — empty
  ladder and duplicate number (`_customer_console_ladder.py:55-60`, `:62-71`).
  If the two ever disagree about order, the bash script is the fact and the
  Python is the defect.

1. **`tests/unit/_tenant_ladder.py`** — the tenant analogue of
   `_customer_console_ladder.py`, discovered and never transcribed: list
   `infra/postgres/`, match `^(\d+)_.*\.sql$`, sort on the **leading integer**
   (not the string — `010` sorts before `002` lexically), and carry the same two
   R1 refusals, `RuntimeError` on an empty ladder and `RuntimeError` on a
   duplicate number (`_customer_console_ladder.py:55-60`, `:62-71` — anchors
   re-derived 2026-08-18, was `:56`/`:63-71`).
   ⚠️ **Two differences from the Console ladder, both load-bearing.** The tenant
   ladder is **176 numbered files** (counted 2026-08-18; highest is
   `176_people_skills.sql`, and R1 says re-derive it rather than trust this
   sentence), and `00_create_databases.sql` /
   `01_schema.sql` are **init-only and not re-runnable** — `apply_migrations.sh`
   skips them for exactly that reason (its comment at `:195-201`, the skip itself
   at `:222-226`) because initdb
   lays them down on first boot. So `apply_ladder(conn)` applies `01_schema.sql`
   once against the empty database, then `02+` in numeric order.
   **`00_create_databases.sql` is applied NEVER** — it is a
   `docker-entrypoint-initdb.d` script for creating sibling databases (its own
   header, `:1-3`) and has nothing to say to a connection already inside one.
   And
   `schema.generated.sql` must **never** be replayed (a raw `pg_dump` snapshot,
   non-idempotent) — the numbered-prefix regex already excludes it, and the
   `generated/` subdirectory is not read.
   *Rejected alternative, named so it is not re-proposed:* seeding CI from
   `schema.generated.sql` is faster and proves the **snapshot**, not the
   migrations — and the column this ticket adds arrives in a file newer than any
   snapshot, so the suite would test a schema without it.
2. **A second Postgres service in `pr-check.yml`'s `test` job, on
   `pgvector/pgvector:pg16`, exporting `TENANT_LADDER_DATABASE_URL` — and
   `DATABASE_URL` is set NOWHERE in that job.** *(Both halves of this item were
   rewritten 2026-08-18: the image answers **B-b**, the variable name answers
   **B-a**, and the second is the load-bearing one.)*

   **The image.** `postgres:16` — what the existing `platform-postgres` service
   uses (`:114`) — **cannot build this schema**: `infra/postgres/01_schema.sql:5-6`
   is `CREATE EXTENSION "uuid-ossp"` **and** `CREATE EXTENSION vector`, and stock
   Postgres ships neither pgvector nor a vector type. The repo already answers
   this: the `migrations` job runs `pgvector/pgvector:pg16` (`:240`) for exactly
   this file. Name the same image; do not discover the failure at first red.

   ⚠️ **The variable, and why it must NOT be `DATABASE_URL`.** The `test` job
   runs `uv run python -m pytest tests/unit/ -x -v` (`:157`) — the **whole
   directory**. Setting `DATABASE_URL` in that job's `env:` block would arm
   `tests/unit/test_tenant_coverage.py`'s `_needs_db` gate (`:200-205`, reading
   the launch snapshot `_ACB_DATABASE_URL_AT_LAUNCH` seeded at
   `tests/conftest.py:16`) and turn ON **two tests that fail by construction in
   this job**, neither of which is CP-2b's to make pass:
   - **`test_app_role_cannot_bypass_rls`** (`:241-258`) asserts
     `NOT rolsuper` for `current_user`. A GitHub Actions Postgres service
     container's `POSTGRES_USER` **is** the superuser — that is what initdb
     creates — so the assertion is red for the runner's own DSN, whatever the
     schema. Making it green needs a second, non-superuser application role and
     a grant plan, which is **MT-1c**'s work, not a sign-in ticket's.
   - **`test_live_catalog_has_column_force_and_policy`** (`:208-238`) walks
     `pg_class` and demands `organization_id` + `relrowsecurity` +
     `relforcerowsecurity` + a policy on every non-`EXEMPT` table. Those come
     from `infra/postgres/generated/04_policies.sql`, which covers **140 tables**
     (`04_policies.sql:9`) and which `apply_migrations.sh` deliberately does not
     replay — its own header says so (`:19-22`: *"NOT a numbered migration …
     Promoting it is a deliberate act taken against a database in a maintenance
     window"*), and `test_tenant_coverage.py:169-182` fences that separation. So
     the replayed ladder produces a schema with **no** FORCE-RLS policies and the
     test lists every one of those tables. Promoting `04_policies.sql` is
     **MT-1b/MT-1c**'s owner-gated cutover — the file's own comment calls it *a
     cliff* — and a sign-in ticket that arms it would either turn CI red or
     pressure somebody into promoting it to go green.

   Both tests skip in CI **today** and must keep skipping **exactly as today**.
   Hence a separate name, `TENANT_LADDER_DATABASE_URL`, which nothing else in
   the tree reads. The job's `env:` block gains it beside
   `CUSTOMER_CONSOLE_DATABASE_URL` (`:126-127`), and the reachability assertion
   (`:146-154`) gains its twin — that step exists because *"the job would go
   back to silently skipping the moment the service container failed to come
   up"*, and one DSN proven reachable says nothing about the other.

   **The gate idiom is extended, not forked.** `tests/conftest.py` gains one
   line beside `:16` snapshotting `TENANT_LADDER_DATABASE_URL` at launch
   (`_ACB_TENANT_LADDER_URL_AT_LAUNCH`), for the identical reason the first
   snapshot exists — `import litellm` calls `load_dotenv()` mid-collection and a
   dev machine's `.env` must not be able to point an R8 gate at a local
   database. One idiom, two variables; **never** a raw `os.environ` read at
   module scope.

   ⚠️ **The suite still has to reach the seam, and that is the subtle part.**
   `console_resolve.py`'s projection write goes through `acb_common.db`, whose
   `async_database_url()` reads `os.environ["DATABASE_URL"]` first
   (`db.py:50-58`). So the suite's session-scoped fixture sets `DATABASE_URL`
   **in-process** from `TENANT_LADDER_DATABASE_URL` via `monkeypatch.setenv`,
   and resets `acb_common.db._ENGINE` / `_SESSION_FACTORY` on teardown so no
   later test in the same process inherits a live engine. **This does not re-arm
   `test_tenant_coverage.py`, for two independent reasons** — its gate reads the
   launch snapshot `_ACB_DATABASE_URL_AT_LAUNCH`, which `conftest.py:16` set to
   `""` before any test module imported, and `_needs_db` is a module-scope
   `skipif` evaluated at collection. That snapshot exists to stop exactly this
   class of mid-run mutation from reaching a gate, which is what makes the two
   disciplines separable at all. Fence:
   `test_the_ladder_dsn_does_not_leak_out_of_this_suite` — after the fixture
   tears down, `acb_common.db._ENGINE is None` and `os.environ.get("DATABASE_URL")`
   is what it was before.
3. **A skip-guard entry.** The R8 assertion step (`pr-check.yml:167-178`) is
   hand-maintained and says so in its own comment (*"⚠️ This list is
   HAND-MAINTAINED and nothing discovers it … Add the file in the same commit
   that creates it"*). `tests/unit/test_deployment_resolve_cache.py` is added
   there, and its skip reason must be greppable the same way the Console suites'
   is.
4. **The suites are NAMED.** `tests/unit/test_deployment_resolve_cache.py` is
   the R8, tenant-Postgres-gated suite (clauses 6, 7, 8's `resolved_at` half, 9's
   deployment half, 12's `capabilities` half), gated on
   `TENANT_LADDER_DATABASE_URL` through the launch snapshot of item 2 — **not**
   on `DATABASE_URL`, which stays unset in that job by design. The structural
   fences of (d) and (g) live in `tests/unit/test_console_dependency_boundary.py`
   and `signin.test.ts` **and take no database**, deliberately: folded into the
   R8 suite they would skip whenever the DSN is unset, which is the failure this
   whole clause is about.

§7's command block is updated in the same change with the suite and the second
DSN — and the two exports are shown **separately**, because collapsing them into
one variable is precisely the mistake item 2 exists to prevent.

*(**B7** — four Console-side anchors this ticket's own Console half moved under
it were refreshed in the clauses below on 2026-08-18, each re-derived against
the tree rather than copied from the audit: `main.py:542-547` → **the OPERATOR
arm's** dead-org gate is now `main.py:598-603` (`:542` is the `/orgs/lifecycle`
response's `capabilities_of` call) — ⚠️ **and that is the whole of what B7
measured; the DEPLOYMENT arm's gate is `main.py:702-711`, which is the one every
CP-2b clause means. The sentence that stood here read "the dead-org gate is now
`main.py:598-603`" full stop, and the block below had to correct it in five
places. Struck and restated at source, 2026-08-18**; `main.py:594-600` → the
operator response shape is now
`main.py:645-651`; `seats.py:135-146` → the buy-more payload is now
`seats.py:147-158`; `seats.py:129-130` → the `already_assigned` no-op is now
`seats.py:141-142` (`:129-130` is docstring prose about it).
`lifecycle.py:64-78` and `:72-75` were re-verified and are unchanged.)*

⚠️ **That B7 refresh fixed the number and lost the ARM, and clauses 5 and 12
inherited the mistake.** *(Corrected 2026-08-18, answering the re-audit's
mis-anchor finding; re-derived line by line against the tree, old recorded
beside new.)* `POST /registry/resolve` has **two** arms and **two** dead-org
gates, and they are 100 lines apart:

| Arm | Its lifecycle gate | What it is |
|---|---|---|
| **Operator** (`_resolve_for_operator`, `main.py:580-651`) | `main.py:594-603` — read `organization.status`, `capabilities_of(state)`, `raise 403` when `not caps.can_sign_in` | the arm B7 measured |
| **Deployment** (`_resolve_for_deployment`, `main.py:662-769`) | **`main.py:702-711`** — `if not admissible: if refused: raise HTTPException(403, f"organization is {refused[0]['status']}")` | **the arm CP-2b's clauses are about** |

So: clause 5's ⚠️ and clause 12's *"Dead org placed here"* row both cited
`main.py:598-603` — **the operator arm's gate** — for a refusal only the
deployment arm can produce. Both are corrected below to `main.py:702-711`
(**was `:598-603`, and before that `:542-547`**). Clause 12's operator-shape row
also claimed `:594-600` "is now the deployment arm's lifecycle capability gate";
it is not — `:594-600` is the **operator** arm's own status read and
`capabilities_of` call, three lines above its own raise. Corrected there too.
The two gates return the **same** 403 body shape, which is why a wrong citation
survived a review: the shapes agree and the code paths do not.

---

**(j) The box branches on the RESOLVE OUTCOME, never on a lifecycle string —
and `capabilities.sign_in` is ALWAYS `true` in a 200 body.** *(2026-08-18 —
answers **B-d**. Agent-proposed default, owner may overrule; D16/D17.)*

The shipped Console makes `capabilities.sign_in: false` **unreachable in a 200
body**, and clause 6's dead-state rule plus clause 12's parametrised fence were
written against an input that cannot occur. Re-derived: `_resolve_for_deployment`
partitions `visible` into `admissible` / `refused` on `capabilities_of(status).
can_sign_in` (`main.py:695-700`); when `admissible` is empty and anything was
refused it raises **403** (`:702-711`); and the 200 body is built **from
`admissible` alone** (`:755-769`). A `deleted` organization therefore never
appears in a 200 — it is either the 403, or it is not in the list. Adding the
`capabilities` block of (d) does not change that: in a 200 body `sign_in` is
`true` for every entry, by construction.

*The answer, and it is the one that needs no lifecycle string anywhere on the
box:* **the deployment branches on the outcome of the HTTP call**, in four
cases, and the booleans it stores gate seat/feature behaviour rather than
admission:

| # | Resolve outcome | Sign-in | What is cached |
|---|---|---|---|
| i | **200**, exactly **one** organization | **admit** | `{organization_id, slug, capabilities{…}, registry_status, resolved_at}` — the whole record |
| ii | **403** (`main.py:702-711`) | **refuse** — **`AccessDenied`** *(code named 2026-08-18: this row left it blank, and §6(g) had already supplied `AccessDenied` for `deleted`. Carried in so the table is complete — the copy is TRUE here, exactly as in row iv)* | `{capabilities: {"sign_in": false}}` + `resolved_at`, on the org row this box previously resolved this person into. **No `registry_status`** — see below |
| iii | **200**, **more than one** organization | **refuse** — `WorkspaceChooserRequired` | **nothing written** |
| iv | **200**, **zero** organizations | **refuse** — `AccessDenied` | **nothing written**, and `invalidate(email)` fires |
| **v** | **409 at the seat cap, or any other status in which the Console ANSWERED and the answer was not an admission** (400, 404, 422 — a request this box built wrong) | **refuse** — `AccessDenied` | **nothing written** *(added 2026-08-18 during the build: §6(j)'s four rows did not cover the 409 clause 12 documents. At the cap the person genuinely holds no seat and "ask your admin" is the remedy, so the shipped copy is true; a THIRD refusal code was deliberately not minted. Agent-proposed default, owner may overrule. Fence: `test_a_seat_cap_refusal_fails_closed_and_caches_nothing`. ⚠️ **Wording narrowed 2026-08-18** — it used to read "any other status this box cannot read", which is row vi's job)* |
| **vi** | **5xx · 401 · 408 · 429** — the box got **no answer**: the Console or something in front of it is broken, or *this box's own credential* is wrong | **the UNREACHABLE path** — degrade on the cache up to `MAX_STALENESS`, else refuse with `ConsoleUnavailable` | **nothing written** *(added 2026-08-18, repair of review finding **P1-1**. Row v used to sweep these in and answer `AccessDenied`: an nginx 502 told even cache-fresh users "your account isn't authorized" — their cache was never consulted — and a rotated `cc_depl_` key told **every user of every tenant** the same, which is the wrong-looking denial D33.1 forbids by name. The identical outage over a **closed port** already degraded gracefully, so one event had two spellings and two opposite behaviours. The line is now drawn on **whether an answer was produced**, never on whether a status was recognised. Fences: `test_a_console_5xx_degrades_to_the_cache_like_any_other_outage`, `test_an_unreadable_status_with_nothing_cached_says_unavailable` (parametrised over 500/502/503/504/408/429), `test_a_rotated_deployment_key_is_an_outage_not_a_denial`, and `test_a_403_and_a_409_still_mean_what_they_meant` as the control)* |
| **vii** | **row iv's outcome ALONE (`console-empty`, `signup_eligible=True`), seen by the `signIn` CALLBACK while `SELF_SERVE_SIGNUP_ENABLED === "true"` (Next-side env)** | **admit an ORG-LESS session** — the callback keys on the gateway's `signup_eligible` signal (NOT on the `AccessDenied` code) and returns `true`; the user lands where `/signup` is reachable and every tenant-bound surface stays behind the gateway's per-request resolution + fail-closed tenant binding | **nothing written** — row iv's cache-nothing rule intact, `invalidate(email)` still fires; rows i–vi are behaviourally unchanged under both flag positions save for one ADDITIVE field *(NARROWED to zero-org-only 2026-08-20 by CP-2c's slice-3 repair, review P1. The first slice keyed the funnel on `code === "AccessDenied"` alone — which rows ii/v and the `cache-dead` short-circuit ALL carry — so a SUSPENDED/non-paying or seat-capped org, which the registry suspension keeps out at THIS door alone, would have regained access via an org-less session. The fix adds a purely-additive, load-bearing gateway signal `ResolveDecision.signup_eligible`, True on the zero-org return ALONE and set directly there (never inferred from `source`, which stays log-only), surfaced by `gateway/routes/signin.py`. `console_resolve.py` reads NO signup flag; the admit decision stays the CALLBACK's. Fences: the callback branch pinned in `signin.test.ts` (positive `signup_eligible === true` trigger + a NEGATIVE pin that `answer?.code === "AccessDenied"` is absent from the guard); and — because the security half must RUN — `test_deployment_resolve_cache.py::TestSignupEligibleIsZeroOrgOnly` asserts against the LIVE DB that `console-empty` is the ONLY `signup_eligible=True` outcome while `console-refused`, `cache-dead` and `console-error` are all False)* |

Case by case, because each carries a decision:

- **(i) Admit.** `sign_in` is true and the box knows it without reading it; what
  it stores the booleans *for* is clause 7's record and, later, MT-2's
  `intersect()` seam. `registry_status` is stored as **refusal/UI copy only** —
  it is the word a person is shown, never an input to a branch ((d)).
- **(ii) Refuse, and this is the dead-state rule's concrete carrier.** The 403
  proves exactly one thing — *no organization this box can see admits this
  person* — so exactly that is recorded: `sign_in: false`. **`write_seats` and
  `use_ai` are NOT written**, because the 403 body does not carry them and a
  value the Console never sent is minted information. A missing key means *not
  observed*, never *false*. **A cached `sign_in: false` refuses immediately at
  any freshness *up to the staleness ceiling*** — inside the TTL, outside it,
  Console reachable or not — which is what §6(c)'s dead-state rule asked for and
  now has a row to live in.
  ⚠️ **Bounded by `MAX_STALENESS`, 2026-08-18 — repair of review finding
  **P1-2**, and the unbounded version was an unrecoverable lockout of every
  member of the organization.** Read the two facts together: the 403 names no
  organization, so the write targets the **org row** this box last resolved the
  person into; and the fallback read is org-scoped, so it serves that
  `{"sign_in": false}` to **every member with a non-NULL `resolved_at`**. A
  person fact written on an org row, applied ahead of every freshness bound at
  any age forever, and clearable only by a successful 200 that the
  short-circuit itself prevented from being requested — recovery was a manual
  `UPDATE` on the tenant database. (`lifecycle.capabilities_of` returning
  `STATES["deleted"]` for any **unrecognised** status string is the amplifier: a
  typo in the Console's column 403s a paying customer.) Past the ceiling the
  record is re-consulted like any other, which relaxes **nothing** — an
  unreachable Console refuses on the uncached path anyway, and a genuinely dead
  organization 403s again and re-arms the record. What it buys is that a wrong
  one heals within 24h instead of never. Fences:
  `test_a_dead_record_past_the_ceiling_is_re_consulted_and_heals`,
  `…_still_refuses_with_no_console`, `…_re_arms_on_a_second_403`, and
  `test_one_persons_403_does_not_lock_their_COLLEAGUES_out_forever`.
  📌 **Named follow-up, deliberately NOT done in the repair round: record the
  refusal where the fact lives.** `{"sign_in": false}` is a statement about a
  *person*, and its home is `org_membership` (the person↔org row), not
  `organization`. Writing it there removes the collateral blast radius
  altogether rather than time-bounding it. That is a schema change with an
  expand/contract migration and a read-path rewrite (R6), so it is a ticket of
  its own; the ceiling is the correct interim and is what ships today.
  ⚠️ **`registry_status` is NOT written on a 403 either, and the reason is the
  same discipline one level down.** The body is
  `{"detail": "organization is <state>"}` — a **human sentence**, not a field.
  Parsing a word out of it to populate a column documented as
  `trial|active|past_due|suspended|cancelled|deleted` couples this box to the
  Console's message wording, and the day somebody improves that sentence the box
  writes garbage into a typed column. The refusal copy the person sees comes from
  `errorCopy.ts`, not from the Console's `detail`, so nothing needs it.
  ⚠️ The 403 also **names no organization**, so the write targets the org row this
  box previously resolved this person into (§6(k)'s slug key, joined through the
  projection). When there is **no** prior row there is nothing to write and
  nothing is lost: a person this box never admitted has no cached admission to
  fall back on either, so the next unreachable-Console sign-in refuses anyway.
  Fence: `test_a_403_records_only_the_fact_it_proved` — asserts `sign_in` is
  `false` and that `write_seats`, `use_ai` and `registry_status` are all
  **untouched**, not set to a default.
- **(iii) Refuse, cache nothing — and do NOT invalidate.** The answer still
  lists organizations this deployment serves, so §6(c)'s invalidate trigger does
  not fire. Stated honestly rather than glossed: a person who has *since* become
  multi-org keeps an older single-org admitted row, so if the Console later goes
  unreachable they are admitted into the one organization this box last resolved
  them into, bounded by `MAX_STALENESS`. That is deliberate — it admits them
  somewhere they demonstrably belong, never somewhere they do not, and the
  alternative (poisoning the cache on a refusal that is about *ambiguity*, not
  about entitlement) locks a paying user out on a Console outage. Fence:
  `test_a_multi_org_refusal_does_not_poison_the_cache`.
- **(iv) Refuse with `AccessDenied`, and the shipped copy is CORRECT here.**
  This is the genuine not-authorized case: no membership visible to this
  deployment at all. D33.1 forbids *"Your account isn't authorized for this
  workspace"* for the **unreachable-Console** and **chooser** cases — where the
  person did nothing wrong and the sentence is a lie — and it is simply true
  here. §6(g) already says so for `deleted`; it is the same reasoning. This
  outcome is also §6(c)'s named `invalidate()` trigger *(a)*: an answer that no
  longer lists an organization this deployment previously served.

**Consequences for the clauses, all applied below.** Clause 6's fence list is
rewritten against outcomes. Clause 12's `deleted` fence asserts **the 403**, not
a 200 body carrying `sign_in: false`. And
`test_the_deployment_never_branches_on_a_lifecycle_string` remains satisfiable
and remains worth having, because the branch inputs are now (a) the HTTP status,
(b) `len(organizations)`, and (c) three booleans — no tenant-side module compares
against `"suspended"` / `"cancelled"` / `"deleted"`, and the only place
`registry_status` is read is the string handed to refusal copy.

**(k) The projection write's join key is the org SLUG, and creating the local
`organization` row is PROVISIONING's act, not this ticket's.** *(2026-08-18 —
answers **B-e**. Agent-proposed default, owner may overrule; D16/D17.)*

The write had no key. Re-derived: tenant `org_membership.organization_id`
REFERENCES the tenant `organization(id)` (`159:83-96`, the FK at `:84`), whose
rows are **local** UUIDs (`130:37-38`, `id UUID PRIMARY KEY DEFAULT
gen_random_uuid()`) seeded with exactly one row, `slug='default'`
(`130:49-51`). The Customer Console's `organization_id` is a **different UUID in
a different database on a different plane** (§0.9.2). Writing one into the other
would either violate the FK or, worse, insert a second `organization` row and
split the tenant in half.

- **The key is `slug`.** The resolve answer carries it — `store.
  deployment_visible_orgs` returns `"slug": r[1]` (`store.py:537-548`) and
  `_resolve_for_deployment` puts it on the wire (`main.py:760`) — and the
  tenant's `organization.slug` is **`TEXT UNIQUE NOT NULL`** (`130:39`),
  **verified before writing this line**, so the lookup is
  `SELECT id FROM organization WHERE slug = :slug` resolving through the implicit
  unique index Postgres creates for that constraint. One row or none; never two.
- **The Console `organization_id` is NOT persisted, and that is deliberate.** It
  rides the in-process read-through record (§6(j) row i) because the client has
  it in hand, and it is **never** written to the projection: `organization`
  already carries two identifiers (`id`, `slug`) and a third — from another
  database, joinable by nothing local — is a foot-gun the next reader will
  mistake for a foreign key. If an operator-facing correlation column is wanted
  later it is a named later ticket, not a quiet addition here. Fence:
  `test_the_console_uuid_is_never_written_to_the_projection`.
- **When no local `organization` row matches the slug: SKIP the cache write,
  FORGET any organization this box previously resolved them into, log ONE
  structured warning, and sign in on the fresh Console answer unchanged.**
  Not an error, not a refusal, not an insert. The box then has **no fallback
  cache for that person until the row exists** — which degrades to §6(c)'s
  uncached case, i.e. fail-closed on the next Console outage, which is the safe
  direction.
  ⚠️ **The forget was missing until 2026-08-18 (review finding P1-3), and its
  absence made this bullet false.** The branch returned before `_forget_others`,
  so a person the Console had **moved** to an organization placed here but not
  yet bootstrapped kept a live `resolved_at` on the organization they *left* —
  and the next outage admitted them back into it for up to `MAX_STALENESS`, into
  an org the registry no longer places them in. "Nothing to cache" and "keep the
  last thing we cached" are different answers and only the first degrades in the
  direction argued here; §6(c)'s trigger (a) fires with an empty keep set. Fence:
  `test_a_move_to_an_unprovisioned_org_clears_the_OLD_admission`. Fence:
  `test_a_resolve_for_an_unprovisioned_org_signs_in_and_writes_nothing`, asserting
  the sign-in succeeds, the projection is untouched, and the warning fired once.
- ⚠️ **Changed 2026-12-15 (task 6336, Fault 2): the slug is a join key, not a
  grant.** The membership half is now an UPDATE of an `active` or `invited`
  row. The resolve itself never inserts one. When the org holds an `active` or
  `invited` `app_user` row for the email but no shadow row, it calls
  `access.repair_shadow_membership`. That function mirrors the row through the
  one seam, `mirror_identity_membership`. The column default of `org_membership.status` is
  `'active'`, and with `IDENTITY_CUTOVER` on an active row is tenant access. So
  the old INSERT made a Console answer into a tenant membership. For a person
  who is not a member of the org, the write is SKIPPED, earlier admissions are
  forgotten, and `console_resolve.not_a_member` is logged. Fence:
  `test_deployment_resolve_cache.py::TestAResolveNeverMakesAMembership`, with
  `test_a_real_app_user_with_no_shadow_row_is_repaired_and_binds`.
- ⚠️ **Creating the local `organization` row is out of scope, by name.**
  It belongs to **provisioning** — CP-2a's lifecycle/`provisioning_run` path and
  **WS-29 `saas_multitenancy.md` §11 MT-1j slice 3** *(the referent this bullet
  called "WS-29's tenant bootstrap"; it did not exist until it was minted
  2026-08-19, and MT-1j slice 4 also owns the Console-side `org_placement` write
  this ticket's inner join at `store.py:625` depends on)* — and inventing it here
  would put tenant creation in
  a sign-in callback, which is both the wrong layer and an unauthenticated-ish
  write driven by whoever can reach the resolve route. Naming it out also keeps
  the R8 fixture honest: **the fixture creates the local `organization` row the
  way provisioning would** (an explicit `INSERT … (slug, display_name)`), and
  then exercises the write. A fixture that let the code under test create the
  row would be testing a path this ticket refuses to build.

---

**Where the cache lives — migration 159's projection tables are the CACHE OF
RECORD *for this entry point's fallback decision*.** *(Named explicitly
2026-08-18; **scoped** the same day by (h) above — `159:107-109` keeps
`app_user` authoritative for identity at large, and this ticket does not move
that.)* Every bound above — `resolved_at`,
the TTL, the staleness ceiling, the last-seen lifecycle state — is evaluated
against **rows**, because a 24-hour ceiling is unenforceable in a per-process
dict: `acb_auth`'s `_cache` is an in-process dictionary with a **60-second** TTL
(`access.py:37`, `CACHE_TTL_SECONDS = 60.0`), per **worker**, wiped on every
restart. That dict stays exactly what it is — a **read-through** in front of the
projection, not a second store — and the resolve cache extends it rather than
duplicating it (`access.py:73-98`). *(What "extends" means concretely — the same
idiom and the same `invalidate()` escape hatch in `console_resolve.py`, **not**
a second value type inside `access._cache`, which would break `_cache_get` — is
argued in §6(e), 2026-08-18.)* Consequences to build to: two workers may
each hold a copy for up to 60s, so `invalidate()` is per-process and the
authoritative revocation is the row; and a restart clears the dict but **must
not** re-consult the Console for everyone at once, because the rows still carry
the answer.

The projection's real column names are not the ones this spec originally
assumed. Verified 2026-08-18 against `infra/postgres/159_control_plane.sql`:

| Resolve answer | Projection column | ⚠️ |
|---|---|---|
| `email`, `display_name` | `user_identity.email`, `.display_name` (`159:67-79`) | `TEXT` + `UNIQUE INDEX ON (lower(email))`, **not** the Customer Console's `CITEXT` (`001:110`) — match on `lower(email)` or mint a second human on a UPN case change (R10) |
| membership status | `org_membership.status` (`159:83-96`) | CHECK is `invited\|active\|suspended\|removed` — a **membership** status, not the org lifecycle. Do not overload it |
| which person | `org_membership.`**`user_id`** (`159:85`) | the Customer Console calls the same column `user_identity_id` (`001:123`). Two names, one thing — name it in the mapping code or it becomes a silent no-op |
| placement | `tenant_placement.tier`, `.target` (`159:40-53`) | the Customer Console answers `org_placement` (`001:96`); the tenant plane's row is the projection of it |
| org slug | `organization.slug` (`130_org_access_control.sql:39`) | already exists, and **it is the JOIN KEY** — `TEXT UNIQUE NOT NULL`, re-verified 2026-08-18. The Console's `organization_id` is a UUID in a **different database** and must never be written into `organization.id` or `org_membership.organization_id` (§6(k) — B-e) |
| **freshness** | *— none —* | **new nullable column** `org_membership.resolved_at TIMESTAMPTZ`, the per-person TTL clock |
| **org lifecycle** | *— none —* | **new nullable column** `organization.registry_status TEXT`, last-seen `trial\|active\|past_due\|suspended\|cancelled\|deleted`. ⚠️ **Refusal copy only** — never a branch input ((d)) |
| **the cached OUTCOME** | *— none —* | **new nullable column** `organization.registry_capabilities JSONB` — the capability object **exactly as the wire carried it**, `{"sign_in":…,"write_seats":…,"use_ai":…}`. *(Added 2026-08-18 by §6(j): B-d's cached outcome needs a durable carrier, and `registry_status` must not be one because it is a string.)* JSONB rather than three boolean columns so a fourth capability is a Console-side change and not a tenant migration; and it matches `organization.settings JSONB` (`130:42`), the shape already on this table. **A missing key means NOT OBSERVED, never false** — the 403 case writes `{"sign_in": false}` alone |

⚠️ **The lifecycle column moved, 2026-08-18.** It was specified as
`tenant_placement.cc_org_status`. Two things were wrong with that. **Placement is
placement** (D15: a deployment is *where the rows sit*, never *what the customer
bought*), so hanging a commercial lifecycle off `tenant_placement` (`159:40-53`)
puts a billing fact in the table whose whole job is the data-plane address — and
the next reader of that table has to know that. And `cc_` as a prefix now parses
two ways at once (D41: CommandCenter vs Customer Console), which is the exact
ambiguity this file spent a correction pass removing. Home instead:
**`organization` (`130_org_access_control.sql:37`)**, the tenant plane's row for
the company itself, as **`registry_status`** — named for what it is, *the
registry's last-seen answer*, and therefore obviously not the local truth.

**All three new columns sit on tables in `gen_tenant_migration.EXEMPT`, and that
is correct for them.** *(Two became three on 2026-08-18 with §6(j)'s
`registry_capabilities`; the argument is unchanged and covers it, because it is
an argument about the **tables**.)* `organization` ("*the tenant list itself*",
`scripts/gen_tenant_migration.py:72`) and `org_membership` ("*control plane — the
tenant-scoped half; org_id is its PK*", `:75`) are already exempt from the RLS
generator, alongside `tenant_placement` (`:73`) and `user_identity` (`:74`). A
column added to an exempt table needs **no** new exemption entry and must not add
one: it inherits the table's reason, and the reason still holds — a policy that
hid the tenant list from the connection resolving which tenant this is would make
the box unable to answer its own first question. This ticket therefore adds
**zero** rows to `EXEMPT` and leaves `test_tenant_coverage.py`'s map untouched —
the same finding that reworded CP-1 clause 3. R5's source gate is satisfied for
the same reason and by the same fence
(`tests/unit/test_tenant_coverage.py::test_every_table_is_scoped_or_exempt_with_a_reason`,
`:61`): **no new table is created by this ticket at all**.

All three new columns are **nullable with NO default and nothing renamed**. That is
R6's expand half, and the missing default is a **deliberate, argued deviation**
from R6's letter (*"new columns nullable with a default"*, `work_plan.md` §1):
here **NULL is load-bearing** — it means *"this box has never had an answer from
the registry for this row"*, which is a different state from every value the
column can hold, and it is the state a fail-closed sign-in path must be able to
see. A default would make every pre-existing row assert a registry answer nobody
ever received. R6's purpose — old code meets new schema safely — is met either
way, because the code running before this migration reads neither column. Fence:
`test_an_unresolved_row_reads_as_never_resolved_not_as_a_state`. The migration is
a **tenant** one whose number is taken at build time by listing `infra/postgres/`
and re-checked at merge (**R1** — the highest on disk on 2026-08-18 was
`176_people_skills.sql`; do not write a number into this ticket).

**Role is deliberately NOT projected.** The Customer Console's
`org_membership.role` (`001:124`, `owner|admin|member`) is a *registry/billing*
role; the tenant's permission vocabulary is `org_role` + the access ladder that
`acb_auth/access.py` resolves. Copying one into the other creates a second grant
vocabulary, which CLAUDE.md §5 forbids by name. The Customer Console stays
authoritative on what was **bought**; Metorite stays authoritative on what is
**enforced** (§2, unchanged).

**Where the caller goes — the gateway's identity path, not the Next BFF.** The
resolve writes the tenant database, and the workbench BFF neither holds nor
should hold a tenant DB connection; the seam that already owns "somebody is
knocking at the front door" is `acb_auth`, where exactly one caller passes
`record_request=True` into `resolve_access`
(`packages/acb_auth/acb_auth/access.py:249-271`, called from
`acb_auth.deps._with_resolved_access`). That module already carries a TTL cache
with an `invalidate()` escape hatch (`:73-98`), which is the shape the resolve
cache should extend rather than duplicate. The deployment key is therefore a
**server-side env value that never reaches a browser** — the same posture as
`CUSTOMER_CONSOLE_ORG_KEY`, which the workbench's own fence already
allow-lists by name (`workbench/control_plane/src/lib/gateway.test.ts:191`).

⚠️ **But NOT on the per-request path, and that distinction is the whole of
clause 11.** *(Added 2026-08-18 — the paragraph above named the right module and
the wrong function.)* `_with_resolved_access` runs on **every authenticated
request** (`deps.py:391` and `:435`), and the email it carries is the
`X-User-Email` header, trusted because the internal Bearer proves the caller is
the Next proxy — the code says so in its own words: *"still trust Next.js but flag
domain mismatch"* (`deps.py:393`) and *"whoever holds the internal token can
already assert any X-User-Email, so a narrower set would be theatre"*
(`deps.py:402-404`). Hang a **seat-allocating** call there and the seat cap
becomes farmable: internal token + deployment key ⇒ resolve any address you like
⇒ burn a paying customer's cap to `409` ⇒ their staff cannot sign in, and the
customer's remedy is to buy seats they did not need. So the resolve fires from
**one** site, the completion of a sign-in, with an email that came from the
session — never from a header a caller chose.

Concretely, and kept deliberately small: this ticket adds **one** gateway-side
entry point whose only job is *"a sign-in is completing for this address"*, and
it is the only thing in the tree that holds the `cc_depl_` key or calls the
resolve client. The BFF reaches it from the sign-in callback and nothing else
does; `_with_resolved_access` keeps doing exactly what it does today and gains
nothing. A **second** caller is what clause 11's fence exists to fail.

⚠️ **Both ends of that sentence now have a path** *(2026-08-18, B6/B4)*: the
entry point is `apps/services/gateway/gateway/routes/signin.py`
(`POST /signin/resolve`), the client it calls is
`packages/acb_auth/acb_auth/console_resolve.py`, and the BFF end is a **new
`signIn` callback** in `workbench/control_plane/src/auth.ts` reaching it through
`headersActingAs()`. See (e) and (g) — including why the client is **not** wired
behind `resolve_access` as first proposed, and why *"a sign-in just completed"*
became *"is completing"*: the resolve has to be able to **refuse**, so it runs
inside the decision rather than after it.

**Done when** — each clause is separately testable, and each names the test that
will fence it (R7); the tests are created by this ticket:

1. **The deployment key authenticates resolve and nothing else** — over an
   **exact** exempt set. A `cc_depl_…` key presented at any other route 401s,
   parametrised so a route added tomorrow is covered without anyone remembering.
   ⚠️ *Exempt set named 2026-08-18, because "parametrised over `app.routes`" as
   first written is **red on day one**.* Enumerated from the live app that date,
   `app.routes` holds **20** entries and **five** of them authenticate nothing:
   `/health` (`main.py:383`, an `APIRoute`, docstring *"Liveness. Deliberately
   unauthenticated and deliberately says nothing"*) and FastAPI's four
   auto-generated documentation routes — `/openapi.json`, `/docs`,
   `/docs/oauth2-redirect`, `/redoc` — which are plain
   `starlette.routing.Route`, not `APIRoute`, and carry no dependency to fail.
   So the parametrisation is: **every `fastapi.routing.APIRoute` in `app.routes`
   except `/health`**, and `/health` is excluded **by name** in a one-entry
   constant with its reason, so adding a second unauthenticated route is an
   edit somebody has to justify rather than a silent widening. Filtering on
   `APIRoute` is what excludes the doc routes, and it holds without a list.
   Fences: `test_a_deployment_key_reaches_resolve_and_nothing_else`,
   `test_the_unauthenticated_route_set_is_exactly_health`.
   *(Observed while deriving this and deliberately NOT fixed here: those four
   doc routes serve the full OpenAPI schema of a cross-tenant service to any
   caller who can reach the port. Pre-existing, unrelated to this ticket, and a
   finding for the board — not a line of this one.)*
2. **The org is the answer, never the assertion.** Under a deployment key the
   body is `{email}`; a body carrying `org_slug` is **400**, not ignored. Fences:
   `test_a_deployment_key_may_not_name_an_org`,
   `test_the_org_comes_from_membership_not_from_the_body`.
3. **The operator shape stays legal, and only for the operator.** The existing
   operator + `org_slug` calls still pass unchanged
   (`test_customer_console_api.py:121,134,144` and
   `test_customer_console_lifecycle.py:173,189` are the regression), and an
   operator token is *not* accepted as a deployment key nor vice versa. Fence:
   `test_the_two_schemes_do_not_substitute_for_each_other`.
4. **Two-deployment isolation, stated so the pooled case does not falsify it.**
   Fixture: deployments A and B; org X placed on A, org Y on B;
   `person@y.example` a member of Y only. Key A resolving that email returns the
   **empty** answer. Re-place Y onto A and the *same key* resolves it — not a
   leak, but the definition of pooled. The claim under test is therefore
   precisely: **a deployment key resolves an email if and only if that email
   holds a membership in an organization whose current
   `org_placement.deployment_id` equals the key's deployment.** *Placement is
   the boundary, not the organization.* Fences:
   `test_a_deployment_key_sees_only_the_orgs_placed_on_it`,
   `test_a_pooled_deployment_resolves_every_org_placed_on_it`.
5. **No cross-org existence oracle.** Three cases return the **same status and
   the same body shape** (`200 {"organizations": []}`): an email with no
   membership anywhere; an email whose every membership is in an organization
   placed on a *different* deployment; an email whose organization does not
   exist at all. Fence: `test_the_invisible_cases_are_indistinguishable` —
   CP-3's `recorded:false` lesson (a distinguishable negative *is* a cross-tenant
   read) applied here before a verifier has to find it.
   ⚠️ **Deliberately NOT in that set:** an organization placed **on this
   deployment** whose lifecycle is `suspended`, `cancelled` or `deleted`. The
   deployment already serves that customer, so telling it the state reveals
   nothing it does not have, and it needs the state to refuse correctly — the
   existing 403-on-`deleted` (**`main.py:702-711`**, the deployment arm's
   `if not admissible: if refused: raise` — **corrected 2026-08-18, was
   `:598-603`, and before that `:542-547`**; `:598-603` is the **operator**
   arm's gate, a hundred lines away and returning the same body shape, which is
   how the wrong citation survived two passes) is the right shape and stays.
   Fence: `test_a_dead_org_placed_here_is_named_not_hidden` — and it asserts the
   **403**, never a 200 body carrying a dead org, because the 200 body is built
   from `admissible` alone (`main.py:755-769`) and cannot carry one (§6(j)).
6. **Fail closed, degrade bounded — both TTLs pinned.** With the Customer
   Console unreachable: an uncached email is **refused** with the
   service-unavailable copy (never "access denied"); a cached email within
   `CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS` proceeds; one past
   `CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS` is **refused**. Fences:
   `test_an_uncached_person_is_refused_when_the_console_is_unreachable`,
   `test_a_cached_person_proceeds_inside_the_ttl`,
   `test_a_cached_person_is_refused_past_the_staleness_ceiling` — the last one
   reading the named config value, so changing the default changes the test's
   input and not its meaning.
   ⚠️ **And a cached dead state overrides all three** *(added 2026-08-18)*: a
   cached record already carrying `sign_in: false` refuses sign-in
   **immediately**, Console reachable or not, inside the TTL or outside it — a
   dead state in the cache is a fact, not a stale hint, and staleness may only
   make the cache more restrictive, never less.
   ⚠️ **The box caches and applies the BOOLEANS, never the status string**
   *(2026-08-18, §6(d) — B1)*. `capabilities_of` lives in the Console package
   (`lifecycle.py:101`) and the tenant deployable must not depend on it, so the
   decision is made Console-side and only its result crosses the wire.
   `status` is cached too, and its **only** use on the box is the word shown in
   refusal copy. A deployment that reads `status == "deleted"` and decides is a
   second copy of the state machine written as an `if`; a deployment that reads
   `sign_in` cannot drift.

   ⚠️ **REWRITTEN 2026-08-18 (B-d, §6(j)): the fence list below used to describe
   an input that cannot occur.** `capabilities.sign_in` is **always `true` in a
   200 body** — `_resolve_for_deployment` partitions on `can_sign_in`
   (`main.py:695-700`), 403s when nothing is admissible (`:702-711`) and builds
   the body from `admissible` alone (`:755-769`). A `deleted` organization
   reaches the box as an **HTTP 403**, never as a 200 entry, so a fence that fed
   a 200 body with `sign_in: false` was fencing a fiction. The rule survives; its
   input changes. **What the box caches on a 403 is
   `{"sign_in": false}` and nothing else** — the only fact that outcome proved —
   and *that* record is what refuses at any freshness. `suspended`/`cancelled`
   still arrive in a **200** with `sign_in: true` and
   `write_seats`/`use_ai` false, because `lifecycle.capabilities_of()` is the one
   state machine and this ticket does not mint a second copy of it.
   Fences, restated against outcomes:
   - `test_a_cached_dead_org_refuses_without_asking_the_console` — the fixture
     drives a **403** first (dead org placed here), then makes the Console
     unreachable and asserts the refusal inside *and* outside the TTL.
   - `test_a_cached_suspended_org_keeps_login_and_loses_write_seats` — a **200**
     with one org, `sign_in: true`, `write_seats`/`use_ai` false.
   - `test_staleness_never_relaxes_a_cached_state`.
   - `test_a_403_records_only_the_fact_it_proved` — `write_seats` and `use_ai`
     are **absent** from the stored capability object, not `false`.
   - `test_the_deployment_never_branches_on_a_lifecycle_string` (the structural
     half, in `tests/unit/test_console_dependency_boundary.py`: no tenant-side
     module compares against `"suspended"`/`"cancelled"`/`"deleted"`). Still
     satisfiable and still worth having — the branch inputs after §6(j) are the
     **HTTP status**, `len(organizations)` and three booleans, and
     `registry_status`'s only reader is refusal copy.
   - `test_the_four_resolve_outcomes_are_each_handled` — §6(j)'s table,
     parametrised: 200-with-one admits, 403 refuses, 200-with-many refuses
     `WorkspaceChooserRequired`, 200-with-none refuses `AccessDenied` and fires
     `invalidate()`. A fifth outcome added later has to be named here — and
     one was, during the build: the **409** at the seat cap (§6(j) row v),
     which refuses, caches nothing and carries `AccessDenied`. Its own fence is
     `test_a_seat_cap_refusal_fails_closed_and_caches_nothing`.
   *(Fence renamed 2026-08-18 from `…_locks_features_without_asking_the_console`
   — the box does not lock features, see clause 7 and B5.)*
7. **A lifecycle change is RECORDED on the deployment within the stated bound —
   and the bound is a pair.** *(Corrected twice on 2026-08-18. First: this clause
   read "lands within the TTL", which contradicted clause 6 and overstated what a
   partitioned box can promise. Second, **answering B5**: it read "**locks
   features** on the deployment", which contradicted the non-goals below —
   *"enforcing seats or lifecycle in product surfaces beyond sign-in"* — and
   there is no enforcement point on the box to make it true. The verb is now
   **records**, and the only behaviour that follows the record in this ticket is
   sign-in.)* **Console reachable** → an organization moved to `suspended` has
   `write_seats: false` / `use_ai: false` stored on the deployment no later than
   `CUSTOMER_CONSOLE_RESOLVE_TTL_SECONDS`, with `sign_in` still true and login
   still working (§4.1d, `lifecycle.py:72-75`). **Console
   unreachable** → the change lands no later than
   `CUSTOMER_CONSOLE_RESOLVE_MAX_STALENESS_SECONDS`, because a box that cannot
   ask cannot learn — *unless* it already holds `sign_in: false`, in which case
   clause 6's rule fires at once. `deleted` is the only state that refuses
   sign-in, and `capabilities_of` is the only place that decides that
   (`lifecycle.py:64-78`).
   ⚠️ **Where the record LANDS, named 2026-08-18 (B-e, §6(k)).** "Stored on the
   deployment" means `organization.registry_capabilities` (JSONB, the wire
   object verbatim) and `organization.registry_status` (the word, for copy) on
   the row found by **`organization.slug = <the slug in the resolve answer>`**,
   with `org_membership.resolved_at` moved for the person. The Console's
   `organization_id` is a UUID in a different database and is never the key. If
   no local `organization` row carries that slug, the record is **skipped** with
   one structured warning and sign-in follows the fresh answer unchanged —
   creating that row is provisioning's act, named out of scope in §6(k).
   ⚠️ **What this clause does NOT promise.** No product surface on the
   deployment consults `use_ai` or `write_seats` after this ticket. **Feature
   enforcement stays MT-2's `intersect()` seam** (§2) and remains a non-goal
   below. Anyone reading this clause as "suspension disables the AI on the box"
   is reading the thing B5 removed. Fences (and they assert the record and the
   sign-in decision, nothing more):
   `test_a_suspension_is_recorded_on_the_deployment_within_the_ttl`,
   `test_a_partitioned_deployment_refuses_a_cached_person_at_the_ceiling`,
   `test_a_recorded_suspension_changes_no_product_surface`,
   `test_the_record_is_keyed_on_the_slug_not_on_the_console_uuid`.
   *(First fence renamed 2026-08-18 from
   `test_a_suspension_reaches_the_deployment_within_the_ttl` for the same
   reason — "reaches" was ambiguous between arriving and being enforced.)*
8. **Idempotent projection upsert.** Resolving the same person five times leaves
   exactly **one** `user_identity` row (matched on `lower(email)`) and **one**
   `org_membership` row, with `resolved_at` moved and nothing else rewritten.
   ✅ **BOTH HALVES MET 2026-08-18.** The two halves live in two
   databases and both now exist: the Console's own `user_identity` is `CITEXT
   UNIQUE` (`001:110`) and `store.ensure_identity` is `ON CONFLICT … DO UPDATE`,
   so five resolves leave one row and one membership — fence
   `test_resolving_five_times_writes_one_console_identity_row` *(renamed from
   `…_one_projection_row`, which named the tenant plane's table and would have
   read as green for a thing nobody built)*. The `resolved_at` clock and the
   `lower(email)` match belong to migration 159's projection and land with the
   deployment half — in `tests/unit/test_deployment_resolve_cache.py`, against a
   real **tenant** Postgres (§6(i)), fence
   `test_resolving_five_times_writes_one_projection_row_and_moves_resolved_at`.
   ⚠️ `159:67-79`'s `user_identity.email` is `TEXT` with `UNIQUE INDEX ON
   (lower(email))`, **not** the Console's `CITEXT` (`001:110`): the projection
   upsert matches on `lower(email)` or a UPN case change mints a second human
   (R10). And the person column is `org_membership.user_id` (`159:85`) where the
   Console calls the same thing `user_identity_id` (`001:123`) — two names, one
   thing, named in the mapping code or it is a silent no-op.
   ⚠️ **The ORGANIZATION half of that upsert had no key at all, and now does**
   *(2026-08-18 — B-e, argued in full at §6(k))*. `org_membership.organization_id`
   REFERENCES the **tenant** `organization(id)` (`159:83-96`), a **local**
   `gen_random_uuid()` (`130:37-38`) seeded only with `slug='default'`
   (`130:49-51`) — a different value space from the Console's `organization_id`
   entirely. **The join key is the SLUG**: `organization.slug` is
   `TEXT UNIQUE NOT NULL` (`130:39`, verified 2026-08-18), the resolve answer
   carries it (`main.py:760`, from `store.py:537-548`), and the upsert resolves
   `SELECT id FROM organization WHERE slug = :slug` through that constraint's
   unique index. Writing the Console UUID into either column is the defect this
   ⚠️ exists to stop. **No matching local row → the write is SKIPPED** with one
   structured warning; sign-in proceeds on the fresh answer, and the box simply
   has no fallback cache for that person until provisioning creates the row.
   The R8 fixture creates it the way provisioning would — an explicit
   `INSERT INTO organization (slug, display_name)` — and then exercises the
   write, so nothing under test is also the thing that made the row.
   Fences: `test_the_projection_upsert_joins_on_slug_not_on_the_console_uuid`,
   `test_a_resolve_for_an_unprovisioned_org_signs_in_and_writes_nothing`.
9. **Seat semantics unchanged, and multi-org allocates nothing.** Exactly one
   visible organization → a Core seat is allocated on first resolve and **not
   re-burned** on the next, and the cap still returns **409** with the buy-more
   payload. The operator-auth equivalents of both are already pinned
   (`test_customer_console_api.py:131` — five resolves, one seat, the drift bug;
   `:142` — the cap and its payload); this ticket adds the **deployment-key**
   equivalents rather than assuming the scheme is transparent to them.
   **More than one visible organization → the Console allocates nothing and the
   deployment REFUSES the sign-in.** *(The admit/refuse half was undefined until
   2026-08-18: the clause said what the Console does and left what the box does
   with the answer unwritten, which is the half that decides whether somebody
   gets in.)* Two halves, stated separately because they are two systems:
   - **Console side —** `200` with the full `organizations` list and **no seat
     allocated in any of them**. Allocating a seat in every organization a
     person can see would bill an admin for a login they did not make.
   - **Deployment side —** sign in **nobody**. Fail closed rather than guess an
     org: `acb_auth.resolve_identity` returns *exactly one* `organization_id`
     (`access.py:358`, `-> tuple[str | None, str | None]`), so admitting this
     person requires **choosing** an organization, and no human made that
     choice. The copy is honest about the cause and does not blame the person —
     *"your account belongs to more than one organization on this deployment;
     please contact your operator"* — the same rule as clause 6's
     service-unavailable copy: never "access denied" for a state the person did
     not create.
     ⚠️ **The mechanism, named 2026-08-18 (B6(iii)).** The refusal is carried by
     the `signIn` callback returning `"/signin?error=WorkspaceChooserRequired"`,
     with the copy in `errorCopy.ts`; clause 6's unavailable case returns
     `"/signin?error=ConsoleUnavailable"`. Two distinguishable reasons need two
     codes, and **Auth.js v5's vocabulary is fixed** — returning `false` yields
     `AccessDenied` and nothing else, whose shipped copy (*"Your account isn't
     authorized for this workspace"*) is the phrasing D33.1 forbids for both of
     these. See §6(g) for the version check that says the string-return path
     exists.
   Choosing among them is the **chooser**, which is a non-goal below and stays
   one. Fences: `test_a_multi_org_resolve_allocates_no_seat`,
   `test_a_multi_org_person_is_refused_sign_in_and_told_why`,
   `"errorCopy speaks the two CP-2b codes"` (`signin.test.ts`).
10. **R8 — proven against a real Postgres.** ✅ **BOTH HALVES MET 2026-08-18**
    — split by B3 + status-drift item 1 (this clause had been listed among
    "clauses met", which was true of the Console ladder and of nothing else),
    and both ladders now have a replayer a pytest fixture can call and a CI
    database to run it against.
    - ✅ **Console half.** Every clause above that reads or writes the *Console*
      database runs against a real Postgres 16 via
      `tests/unit/_customer_console_ladder.py`;
      `tests/unit/test_customer_console_resolve.py` is in §7's command list
      **and** in `pr-check.yml`'s skip-guard (`:167-178`), because CP-3's finding
      was that CI skipped every DB-gated fence while reporting green.
    - ✅ **Deployment half — `tests/unit/_tenant_ladder.py`, and it is a second
      MECHANISM over one ladder rather than a second source of truth.** *(Rewritten 2026-08-18,
      answering **B-c**: this bullet said "it needs machinery that does not
      exist", which was **false** and is the kind of claim that gets a second
      mechanism built without an argument.)* `pr-check.yml:235-291` — the
      `migrations` job — replays the whole tenant ladder on
      `pgvector/pgvector:pg16` (`:240`) via `psql -f infra/postgres/01_schema.sql`
      (`:269-272`) and `scripts/apply_migrations.sh` ×3 (`:274-291`). What is
      genuinely missing was a replayer a **pytest fixture** can call: that job is
      bash driving the `psql` client, and `_customer_console_ladder.py` reads
      `infra/customer_console/` and can never build a tenant schema. §6(i)'s
      opening ⚠️ carries the divergence argument (CLAUDE.md §5) — two mechanisms,
      one ladder, neither transcribing a file list. Separately, `pr-check.yml`'s
      `test` job provisioned **one** Postgres and exported **one** DSN, so a
      tenant-side R8 suite written then would have skipped there and reported
      green. All four mandated items landed 2026-08-18:
      (i) `tests/unit/_tenant_ladder.py`, applying `01_schema.sql` first and then
      `infra/postgres/` sorted on the leading integer, with the same two R1
      refusals (empty ladder, duplicate number —
      `_customer_console_ladder.py:55-60`, `:62-71`) and the init-only 00/01
      split `apply_migrations.sh:222-226` already makes, ordered the way
      `:206-211`'s `sort -V` does; (ii) a **second Postgres service** in
      `pr-check.yml`'s `test` job on `pgvector/pgvector:pg16` exporting
      **`TENANT_LADDER_DATABASE_URL`** — ⚠️ **never `DATABASE_URL`**, which would
      arm two tenant-coverage tests that fail by construction in that job
      (§6(i)(2) names both) — with the reachability assertion (`:146-154`) given
      its twin; (iii) a **skip-guard entry** so the new suite failing to run
      fails the job; (iv) the suite **named**:
      `tests/unit/test_deployment_resolve_cache.py`, gated on the launch snapshot
      of `TENANT_LADDER_DATABASE_URL` taken beside `tests/conftest.py:16` — the
      same idiom `test_tenant_coverage.py:188-205` uses for its own variable,
      never a raw `os.environ` read.
      The structural fences of §6(d) and §6(g) take **no** database and live
      outside this suite on purpose — folded in, they would skip with it.
      ⚠️ **A fifth thing was needed and is now built: the skip-guard's `grep`
      was hard-coded to the CONSOLE suites' skip string** (`"CUSTOMER_CONSOLE_
      DATABASE_URL unset"`), so naming the tenant suite in the guard's file list
      would have left the guard green while that suite skipped every test — the
      CP-3 failure class reintroduced one layer up, inside the very step that
      exists to catch it. The step now greps for **each gate variable's own
      skip string**, plus a third line asserting the database-free fences never
      report a skip at all. *(Found by the dispatch audit as non-blocking nit 1;
      built 2026-08-18.)*
      ⚠️ **And one thing the ladder module had to solve that nobody had hit:**
      running a migration through SQLAlchemy's `exec_driver_sql` hands psycopg3
      an (empty) parameter set, so it scans the SQL for placeholders — and this
      ladder is full of `LIKE '%status%'`. The Console ladder never met it
      because that SQL contains no `%`. `_tenant_ladder.py` therefore executes
      each file on the raw DBAPI cursor with **no parameters at all**, which
      also selects the simple query protocol and is what lets one file carry
      many statements. Escaping every `%` across 176 files of production DDL was
      rejected: it is a text transformation on shipped migrations and it is
      wrong the day one of them legitimately contains `%%`.
11. **Resolve is called from the sign-in path and from nowhere else, with a
    provider-verified email.** *(Added 2026-08-18 — without it the seat cap is
    farmable, see the ⚠️ above. **Both ends named 2026-08-18, B4/B6:** the clause
    described a hop that had no route, no module and no fence.)* The chain, end
    to end, and nothing else may appear in it:

    | Hop | Where | What carries the email |
    |---|---|---|
    | 1 | `workbench/control_plane/src/auth.ts` — a **new `signIn` callback** | `profile.email`, provider-verified. Never request input (R11) |
    | 2 | `lib/gateway.ts` `headersActingAs(email)` (`:137-152`) | the existing "already-verified member" seam; `gatewayHeaders()` cannot be used, `auth()` returns nothing before a session exists |
    | 3 | `apps/services/gateway/gateway/routes/signin.py` — `POST /signin/resolve` | the one route; the only holder of `CUSTOMER_CONSOLE_DEPLOYMENT_KEY` |
    | 4 | `packages/acb_auth/acb_auth/console_resolve.py` | the client, the cache, the projection write |

    ⚠️ **The proposed default named the `jwt` callback's `account`-present branch
    (`auth.ts:85-93`) and this ticket overturns it** — that branch runs *after*
    the sign-in decision and cannot refuse, so it cannot satisfy clauses 6, 7 or
    9. §6(g) carries the argument and the version check.
    The email is **never** taken from `X-User-Email` on an
    ordinary request, and resolve is **never** hung off
    `_with_resolved_access`, which runs per request (`deps.py:391`, `:435`), nor
    behind `resolve_access` (`access.py:249`), which has six production callers
    including one that fans it over a list of emails (`rooms.py:215` — §6(e)).
    Fences — a **structural** fence is acceptable and preferred here (R7 prefers
    structural to example), and there are now two because the chain crosses a
    language boundary:
    - `test_resolve_is_reachable_only_from_the_signin_path`
      (`tests/unit/test_console_dependency_boundary.py`): assert over the tree
      that `console_resolve` has exactly **one** caller and name it, so a second
      call site added later fails rather than quietly doubling the seat surface.
    - `"resolve fires only from the signIn callback"` (`signin.test.ts`):
      source-level over `auth.ts` — the call appears inside `signIn` and in
      neither `jwt` nor `session`, and in no route file — plus `"the resolve
      email comes from the provider profile, never from request input"`. Without
      the second fence the Python one is satisfied by a BFF that calls the route
      from anywhere.
    🔓 **Named accepted risk, pre-existing and NOT inherited silently — and it
    is ONE credential, not two.** *(Restated 2026-08-18, answering **B-f**. The
    version that stood here said "a holder of **both** the internal token **and**
    the deployment key", which **understated the residual by one credential** and
    made it sound like a two-key compromise.)* The `cc_depl_` key never leaves
    the box: it lives in the gateway's env and `POST /signin/resolve` presents
    it. That route sits behind the app-wide `require_authenticated`, which
    accepts the internal Bearer plus an `X-User-Email` of the caller's choosing
    and trusts it by design — the code's own words, *"still trust Next.js but
    flag domain mismatch"* (`deps.py:391-396`, where an off-domain address is
    **logged and then used**, `:390` `email = None` followed by
    `email or x_user_email` at `:393`) and *"whoever holds the internal token can
    already assert any X-User-Email, so a narrower set would be theatre"*
    (`deps.py:402-404`, granting `SERVICE_ACCESS`, `access.py:42-45`). So the
    honest statement is: **a holder of the INTERNAL TOKEN ALONE can drive resolve
    for arbitrary addresses, using the box's own deployment key**, and burn a
    customer's cap to `409`. The attacker never needs the `cc_depl_` key; the box
    presents it for them.
    Clause 11 reduces the surface from *every authenticated request* to *one call
    site*; it does not remove it, and nothing in this ticket does. The residual is
    bounded by seat idempotence (`decide_assignment(already_assigned=True)` is a
    no-op that succeeds, `seats.py:141-142`; **re-derived 2026-08-18** —
    `:129-130` is the docstring prose *about* that branch, not the branch), so
    the cost is one seat per
    **distinct** address, which is cheap for an attacker who already holds the
    box's internal token. **This risk predates CP-2b and is a property of the
    internal-token design; the gate that NARROWS it is §4.3's
    `GATEWAY_INTERNAL_TOKEN` / `LITELLM_MASTER_KEY` split (work_plan §6, §8 gate
    1) — today one secret opens both doors.** It is **accepted, named and
    unchanged by this ticket**, not fixed by it.
    ⚠️ **What the frontend fence does and does not cover, said plainly:** the
    `signin.test.ts` fences of §6(g) constrain **`auth.ts`** — that resolve fires
    only from the `signIn` callback, with a provider-verified email — and
    `gateway.test.ts`'s extended sweep (§6(g), B-g) constrains where a bearer may
    be minted. **Neither can constrain a caller who already holds the internal
    token**, because that caller is not running our TypeScript. Only the token
    split does. Recorded here so the next reader does not discover it inside a
    billing incident, and does not mistake a green vitest run for a closed hole.
12. **The deployment-key response schema is exactly this, and it carries no
    `role`.** ✅ **MET 2026-08-18 — shipped shape AND the `capabilities`
    block**, the latter added to the deployment arm by `_capability_block`
    (`main.py:771`).
    *(Added 2026-08-18 — the shape was unspecified, and §5.2's code
    block still documented the forbidden one until the same change. **Amended
    the same day (B1)**: the entry gains `capabilities`, so the clause drops from
    ✅ to ◐ and the deployment-half slice carries a small additive Console-side
    commit. All four line anchors below were **re-derived 2026-08-18** — three
    had moved under the Console half's own edits.)*
    - **Success:** `200` with `identity_id` and an `organizations` array; each
      entry carries `organization_id`, `slug`, the **placement target** it
      resolves to, the **lifecycle status**, the **seat outcome**
      (`allocated` | `already_held` | `not_allocated`), and — **new, open** —
      **`capabilities`**:

      ```json
      {"organization_id": "…", "slug": "acme", "placement": "primary",
       "status": "suspended", "seat": "already_held",
       "capabilities": {"sign_in": true, "write_seats": false, "use_ai": false}}
      ```

      The three booleans are computed Console-side by the one
      `lifecycle.capabilities_of()` (`lifecycle.py:101`, table at `:64-78`) and
      are **what the deployment stores and applies**; `status` is present for
      refusal copy and is never a decision input on the box (§6(d) — B1).
      ⚠️ **In a 200 body `sign_in` is ALWAYS `true`** *(stated 2026-08-18, B-d /
      §6(j))*: the arm partitions on `can_sign_in` (`main.py:695-700`), 403s when
      nothing is admissible (`:702-711`) and builds this array from `admissible`
      alone (`:755-769`). `sign_in` rides the wire anyway — it is the box's
      record and MT-2's future input, and a field that is constant *today*
      because of a filter *upstream* is exactly the field to send explicitly. But
      **no fence may feed a 200 body with `sign_in: false`**: that input cannot
      occur, and a test that manufactures it is testing our fixture. The
      names are the box's vocabulary, deliberately not `OrgCapabilities`'
      four-field shape: `data_retained` is a Console-side retention fact with no
      deployment behaviour behind it, and shipping a field nothing reads invites
      somebody to read it. **No `role` field, ever
      —** `org_membership.role` (`001_customer_console.sql:124`,
      `owner|admin|member`) is *registry/billing* vocabulary; the tenant's
      permission vocabulary is `org_role` plus the ladder `acb_auth/access.py`
      resolves, and a second grant vocabulary is forbidden by name (D12,
      CLAUDE.md §5).
    - **Empty:** `200 {"organizations": []}` and **no other key** — in
      particular **no `identity_id`**, which would otherwise distinguish "this
      email is known to the Console" from "it is not" and hand back exactly the
      cross-org existence oracle clause 5 forbids.
    - **At cap:** `409` with the buy-more payload, byte-compatible with the
      shipped seats path — `{"reason": "seat_cap_exceeded", "buy_more":
      {plan_slug, purchased, assigned, additional_seats_required, price_inr}}`
      (`seats.py:147-158`, the `decide_assignment` cap return; pinned today at
      `test_customer_console_api.py:142`. **Re-derived** — `:135-146` is
      docstring).
      Reachable only in the single-visible-org case, since clause 9 allocates
      nothing when there are several.
    - **Dead org placed here:** `403` with the existing shape,
      `{"detail": "organization is <state>"}` — **`main.py:702-711`**, the
      DEPLOYMENT arm's `if not admissible: if refused: raise`.
      ⚠️ **Anchor corrected 2026-08-18** *(the re-audit's mis-anchor finding)*:
      this row cited **`:598-603`** (and before that `:542-547`), which is the
      **operator** arm's gate inside `_resolve_for_operator` — a hundred lines
      away, reached only by an operator token naming an `org_slug`, and returning
      an identical body shape, which is how the wrong citation survived. Named,
      not hidden, per clause 5's ⚠️.
    - **The operator scheme keeps its current shape unchanged**
      (`identity_id`, `organization_id`, `role`, `status`, `seats`,
      `main.py:645-651`. ⚠️ **Corrected 2026-08-18** — the note here read
      "`:594-600` is now the deployment arm's lifecycle capability gate"; it is
      **not**. `:594-603` is the **operator** arm's own status read,
      `capabilities_of(state)` and raise. The deployment arm's equivalent is
      `:695-711`.). One endpoint, two schemes, two response shapes
      chosen by the credential — and the regression for that is clause 3's.
      **`capabilities` is added to the DEPLOYMENT arm only**; adding it to the
      operator arm would change a shipped surface for no caller.
    Fences: `test_the_deployment_answer_never_carries_a_role`,
    `test_the_empty_answer_carries_nothing_but_an_empty_list`,
    `test_the_deployment_at_cap_returns_the_shipped_buy_more_payload`,
    `test_the_operator_response_shape_is_unchanged` (which now also proves the
    operator arm did **not** gain `capabilities`), and — new —
    `test_the_deployment_answer_carries_capability_booleans_from_the_one_state_machine`
    in `tests/unit/test_customer_console_resolve.py`, parametrised over
    `lifecycle.STATES` so a state added later is covered without anyone
    remembering.
    ⚠️ **That parametrisation asserts one of TWO things per state, not one**
    *(corrected 2026-08-18, B-d)*. For a state whose `capabilities_of(state).
    can_sign_in` is **true** it asserts the 200 entry's `capabilities` block
    matches `capabilities_of(state)` field for field. For a state whose
    `can_sign_in` is **false** — `deleted` is the only one today
    (`lifecycle.py:64-78`) — it asserts the **403**, because that state cannot
    appear in a 200 body at all. The version that expected a 200 carrying
    `sign_in: false` for every state would have been red on `deleted` from the
    first run, against code that is correct.

**Gate split.** 🟢 **AGENT-SAFE:** the fourth scheme, the migration, the
endpoint change, the projection columns, the gateway-side caller, every fence,
and the whole thing exercised dark against fixtures. *(Re-stated 2026-08-18 for
the deployment half: the `capabilities` addition to the Console response, the
new `signIn` callback, `console_resolve.py`, `routes/signin.py`, the four
settings fields, the tenant migration (**three** columns since §6(j)),
`_tenant_ladder.py`, the `conftest.py` snapshot line, the second Postgres
service in `pr-check.yml`, the `gateway.test.ts` sweep extension of §6(g) and
every fence named above are **all inside the
agent-safe half** — none of them mints a real credential, reaches a live box or
flips anything. Minting `cc_depl_` keys **against fixtures** is agent-safe and
§8 gate 7 says so.)* 🔴 **OWNER-GATE — refuse by
name:** **issuing a real `cc_depl_` key and setting it in a live deployment's
env** (registered as §8 gate 7). It is a credential issuance plus a deployment
env write, i.e. two existing gate classes at once, and a deployment key is the
credential that lets a box ask about people. **Setting
`CUSTOMER_CONSOLE_DEPLOYMENT_KEY` or `CUSTOMER_CONSOLE_URL` in a live
deployment's env is the same gate** — declaring the settings fields is not.
**And, added 2026-08-18 with the F1 repair: setting
`CUSTOMER_CONSOLE_RESOLVE_ENABLED=true` on a live deployment is the same gate
too** — it is the Next-side switch that arms the hop, and arming it makes every
Console or gateway outage a sign-in refusal by design. Declaring the flag,
defaulting it OFF and fencing both positions is agent-safe.

**Non-goals** (each is a later ticket, named so this one does not grow):
placement **heartbeat** on the deployment key — plausibly the second capability
it earns, and explicitly not now, because a capability set of one is the only
one that is obviously right · entitlement/module sync to the deployment ·
**enforcing** seats or lifecycle in product surfaces beyond sign-in (MT-2's
`intersect()` seam stays where it is, §2) · the multi-organization chooser for a
person visible in two orgs on one deployment · retiring the operator-auth shape
· any Router or metering change.

**CP-2c · The self-serve signup flow — the form over CP-2a's API.** ◐ **MINTED
2026-08-19 (D46, owner directive); SLICES 1–4 BUILT (2026-08-19/20).**
⚠️ **Updated 2026-08-24 by WS-29 MT-1f slice 1's branch — two additions to the
shipped surface, both recorded here because this ticket owns the signup door:**
(i) **done-when 4a**, the **`ReservedSlug`** refusal (owner ruling B7 — a
LIVE-DEFECT fix: `api`, `app` and `www` were registrable through the public form),
with the reserved vocabulary shared cross-language and a NAMED gap left open at
the Console's own provision door; and (ii) **done-when 8a**, `/signup` with no
session **redirects to `/signin`** — defence in depth behind `proxy.ts`, which
already refuses the page to a signed-out visitor (both clauses were re-worded in
repair round 1, 2026-08-24: the reserved set grew to **21** labels and 8a's check
is `currentIdentity()`, never `await auth()`). Slice 1 is the Console deployment-key provision arm (done-when 6 and
done-when 8's Console half) and it carries the D46.6-item-1 amendment; the
record is in the slice list at the end of this ticket. Nothing of the *form*
exists yet: no `/signup` route, no `SELF_SERVE_SIGNUP_ENABLED` flag, no gateway
`POST /signup/provision`. The owner's
words: a basic website on `metorite.com` where users can sign up (that page is
**WS-33**, `specs/marketing_site.md` — its CTA lands here); on signup *"they
are taken through a full signup flow. They have to set up an organisation, and
the first user becomes the admin and can then log into the application."*
Verified 2026-08-19: **no** `signup`/`register`/`onboarding` route exists in
`workbench/control_plane/src/app/` (the only unauthenticated surface is
`/signin`), no `SELF_SERVE*`/`SIGNUP*` flag exists repo-wide, and migration
179's `provision_organization` has **no production caller**. This ticket is the
first caller of both provisioning halves and closes the loop four specs left
open.

**The flow** *(agent-proposed defaults, the D16/D17 class — owner may
overrule any numbered item)*:

1. **Entry `app.metorite.com/signup`** — an unauthenticated Next route beside
   `/signin`, rendered from the same `configuredProviders` seam
   (`authPosture.ts:79`). **Identity is IdP-attested BEFORE any form**: the
   visitor authenticates with Google first, so the email is never typed
   (R11 posture) and arrives verified — which is exactly what makes CP-2d's
   email-OTP deferrable.
2. **Post-auth branch.** An email that already belongs to an organization is
   refused with honest copy naming *the caller's own* membership ("this
   account already belongs to <their org> — sign in instead"), never any other
   org's existence (CP-3's `recorded:false` oracle lesson). No chooser (CP-2b
   non-goal), no second org for one email: `app_user` is globally unique on
   `lower(email)` and `provision_org_owner` refuses cross-tenant moves
   (`179_org_provisioning.sql:222-229`).
3. **The form**: organization display name · slug (derived, editable,
   validated by the same rules 179 enforces) · **registered state (REQUIRED —
   GST place-of-supply, `saas_operations_doctrine.md` §3.1)** · GSTIN
   (optional, shape-validated when present). The GST fields land on the
   Console org row (`001_customer_console.sql:68-69`) — ✅ re-verified at the
   2026-08-19 audit: `ProvisionRequest.gstin`/`billing_state` already exist
   (`main.py:169-170` post-slice-1; were `:139-140` pre-build) and thread to
   `store.ensure_organization` (`store.py:73`), so no Console change is needed
   for the fields.
   **The shapes, ruled here because no document in the corpus had one
   (audit B5):** *GSTIN* = the 15-character structural form
   `^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$` (state code · PAN ·
   entity · literal Z · check character), validated **structurally only** at
   MVP — the checksum needs a lookup table and a checksum-bad GSTIN is a
   customer conversation, not a security boundary (argued; tighten later).
   *Registered state* = required NON-EMPTY at the **gateway route** (the
   requirement is the self-serve flow's — the Console's `billing_state` stays
   optional so the operator arm's semantics are untouched). *Slug* = required
   NON-EMPTY **and** a DNS-label-safe subdomain
   `^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$` (`re.fullmatch`: lowercase
   alphanumeric + internal hyphens, no leading/trailing hyphen, ≤63 chars),
   validated at the **gateway route** BEFORE step 0/1/2 — an **agent-proposed
   default (D16/D17)**, forward-compatible with MT-1f's per-tenant
   `<slug>.metorite.com`; the owner may overrule the exact charset. 179 only
   guarantees non-empty, so without this a blank slug reached
   `provision_local_organization("")` → 179's generic `P0001` → the broad step-1
   `except` → a FALSE **200 `ConsoleUnavailable`** ("retry") for a PERMANENT
   shape error (slice-2 P2, repaired at landing), and a spaced slug (`"a b"`)
   reached the cross-plane join key unvalidated. Refusals: **400**
   `InvalidGstin` / **400** `MissingState` / **400** `MissingSlug` / **400**
   `InvalidSlug` / **400** `ReservedSlug`, fenced red-first in
   `test_signup_provision_route.py`; the form mirrors all five client-side
   (advisory — the route is the fence).

   ⚠️ **RESERVED LABELS — added 2026-08-24, owner ruling B7 (`saas_multitenancy.md`
   §11 MT-1f). This is a LIVE-DEFECT FIX, not a forward-looking nicety, and it
   applies regardless of any flag.** `_SLUG_RE` is a *shape* rule and shape was
   never the whole rule: measured 2026-08-24, the gate admits **`api`**, **`app`**
   and **`www`**, so a self-serve customer can today register the slug that names
   the gateway's own hostname — and the moment MT-1f's wildcard exists, that slug
   is a hostname collision with a live service, minted by a stranger through a
   public form. The reserved set is B7's thirteen —
   `{app, api, www, admin, console, signin, signup, mail, static, cdn, status,
   help, docs}` — **plus eight added additively in repair round 1, 2026-08-24**:
   `{assets, auth, billing, dev, login, operator, staging, ws}`, all names the
   platform already uses or has ticketed (`operator` = the Operator Console D35,
   `billing` = the subscription surface, `auth`/`login` = sign-in hostnames,
   the rest infrastructure). **21 in total**, and safe to widen only because
   self-serve signup is dark and nobody can already hold one — refused at the
   **route**, in the same shape-violation class as
   `InvalidSlug`, with the new code **`ReservedSlug`** (400) so the copy can say
   *"reserved"* rather than *"malformed"*. Comparison is on the already-lowercased
   slug, after the `_SLUG_RE` check, so a reserved label and a malformed one are
   never confused. **It is not an existence oracle**: the set is static, public and
   identical for every caller, which is exactly what distinguishes it from
   `SlugTaken`.
   **ONE vocabulary, two languages.** The canonical list is
   `workbench/control_plane/src/lib/subdomain.ts`'s `RESERVED_LABELS` (it exists
   because of DNS, so the host parser owns it); the gateway holds the runtime
   literal it enforces, and `tests/unit/test_subdomain_host_vocabulary.py`
   **parses the TypeScript** and pins the two sets equal — the
   `test_seed_status_colours_match_the_shared_vocabulary` idiom, chosen for the
   same reason (*a mirror goes stale and then lies*).
   ⚠️ **NAMED GAP, not closed here: the Console-side provision door.**
   `POST /orgs/provision` (`apps/services/customer_console/`) accepts a slug on
   both arms and applies **no** reserved-label check of its own; migration 179's
   `provision_organization` accepts any slug too. Every *self-serve* path reaches
   the Console **through** this gateway route, so the public door is closed — but
   an operator-arm provision, or any future caller that does not transit
   `routes/signup.py`, is not. Closing the Console door belongs to the branch that
   owns `apps/services/customer_console/` and is recorded here so it has a
   referent rather than a disclaimer chain (the CP-2c/MT-1j failure mode).
4. **Submit → a NEW gateway route `POST /signup/provision`** (mirror of
   `/signin/resolve`'s posture: BFF-internal bearer, **session-derived email
   only, a body email/tenant is 400 never ignored** — CP-2b clause 11's rule).
   ⚠️ **The caller is an ORGLESS session, and the hazard is stated correctly
   here (audit B3 corrected the first draft):** `require_authenticated`
   (`deps.py:568-602`) checks only that the session carries an email — an
   orgless session already passes it today, so no new dependency class is
   minted. The real constraint is that an unresolved identity **binds no
   tenant** (`deps.py:299-300`): this route is **identity-only by
   construction** — it must never bind or assume a tenant, and any accidental
   call into a tenant-bound path fails closed with `TenantUnbound`, which is
   the boundary, not a bug. **Refusal shapes, two classes ruled apart (audit
   B4):** outcome refusals answer **200 `{"admit": false, "code": …}`** —
   `signin.py:85-88`'s idiom, "the refusal is the ANSWER" — with exactly three
   codes: `SignupDisabled` (flag off) · `ConsoleUnavailable` (unwired or
   Console unreachable, reusing CP-2b's copy) · `AlreadyMember` (step-0's
   branch) · **`SlugTaken`** (step-1's slug-unavailable branch, audit blocker
   1). SHAPE violations (a body email, org, or `deployment_label`) answer
   **400, never ignored**. `errorCopy.ts` gains `SignupDisabled`,
   `AlreadyMember` and `SlugTaken`; `ConsoleUnavailable` is reused. **Homes, named (audit B2
   — the same blocker CP-2b's first audit raised):** the Console-provision
   client is a NEW FUNCTION inside `packages/acb_auth/acb_auth/console_resolve.py`
   — the ONE Console httpx client and the only reader of
   `CUSTOMER_CONSOLE_URL`/`CUSTOMER_CONSOLE_DEPLOYMENT_KEY` (`is_wired()`,
   `:232-243`); a second client would be the CLAUDE.md §5 defect by name. The
   single-importer AST fence `test_console_dependency_boundary.py:224` grows
   its allow-list to EXACTLY two named importers — `routes/signin.py` and the
   new `routes/signup.py` — with the original reason restated (resolve behind
   `resolve_access` = farmable seat burn; both allowed importers are
   session-email-only routes).

   ⚠️ **ORCHESTRATION ORDER — the three-blocker cluster the slice-2 audit
   returned NO-GO on (2026-08-19), resolved here. Agent-proposed default
   (D16/D17 class — owner may overrule).** The audit's finding: *"what the two
   planes do when an email or slug already exists"* was undefined, and Console-
   first (the earlier draft's order) leaves a **dangling Console org** whenever
   the tenant plane then permanently refuses. The fix has one idea — **put the
   plane that holds the hard "one email, one org" guard FIRST, so a permanent
   refusal writes nothing anywhere** — and it collapses all three blockers:

   ⚠️ **This block's mechanism was CORRECTED 2026-08-20 (CP-2c slice 2's
   RE-AUDIT, which returned NO-GO on the first remediation's false premise):**
   the first remediation claimed 179 *"refuses slug taken by another org"* on
   the tenant plane — **it does not.** `provision_org_owner`
   (`179:222-229`) refuses only *email-belongs-elsewhere*; a FRESH email
   claiming an EXISTING slug is silently made a co-owner (the slice-1 P0, tenant
   side). So the tenant guard the reorder relies on **had to be built** — it is
   now **MT-1j slice 7** (`saas_multitenancy.md` §11; migration 180 +
   `provision_org_owner` create-only guard + `access.org_owner_of` +
   `provision_local_organization` raising two DISTINCT catchable types),
   **owned there because it fixes 179's own invariant** (D46.6 one-seam-one-owner)
   and **a HARD PREREQUISITE that lands before this slice**. With slice 7 in
   place the mechanism below is real; without it, do not build this route.

   **Step 0 · a READ-ONLY pre-flight on the tenant plane** — TWO classifying
   reads, both plain identity reads (not `resolve_identity`/`resolve_access`,
   which burn seats and sit behind the two-importer fence; not a Console call):
   **(0a)** `acb_auth.access.membership_of(email) -> (org_slug,
   org_display_name) | None` — does this session email already have an
   `app_user` account? (`app_user` is globally unique on `lower(email)` since
   162.) Present → **`200 {"admit": false, "code": "AlreadyMember",
   "org_name": …}`**, naming only the caller's OWN org (no third-party oracle —
   done-when 3), the name read from the tenant `organization` row the helper
   joins. **(0b)** `acb_auth.access.org_owner_of(slug) -> owner_email | None`
   (slice 7's read) — is the requested slug already owned by someone who is not
   this email? → **`200 {"admit": false, "code": "SlugTaken"}`** (audit blocker
   1 — "choose a different organization name"; the fourth outcome code, in
   `errorCopy.ts`). Both classify BEFORE any write, so the browser never depends
   on parsing a raised DB error.

   **Step 1 · the TENANT plane, FIRST (was step (c)) — the hard guard.** Call
   slice 7's now-guarded seam `provision_local_organization(slug, display_name,
   owner_email=<session email>, …)` (this route must not invoke 179's SQL
   directly — one seam, not two). Slice 7's guard makes the two permanent-refusal
   causes — *email belongs elsewhere* and *slug owned by another* — raise on the
   FIRST write with **nothing on the Console**, as two DISTINCT catchable types
   (`OwnerBelongsElsewhere` → `AlreadyMember`, `SlugOwnedByAnother` →
   `SlugTaken`). Step 0's pre-flight classifies the common case cleanly; step 1's
   typed raises are the **TOCTOU-safe backstop** for a signup that raced its own
   pre-flight — mapped to the SAME two codes (never a raw-prose parse), so a race
   is indistinguishable from the pre-flighted case at the wire, and a resubmit
   converges. A raise that is NEITHER typed cause is a genuine error →
   `ConsoleUnavailable`/500, not a false `SlugTaken`.

   **Step 2 · the CONSOLE plane, SECOND (was step (a)) — the registry mirror.**
   `POST /orgs/provision` against the Console **deployment-key arm** (✅ slice 1,
   2026-08-19: registry org + GST fields + trial + resumable `provisioning_run`
   + owner membership + `org_placement`), authenticated by the deployment
   credential whose capability set is `{resolve, provision}` (the D43-2 answer;
   issuing/expanding a real key stays §8 gate 7). **For a fresh tenant-born slug
   the Console arm cannot permanently refuse**: its create-only guard
   (`store.org_owned_by_other`, slice 1) rejects only an org already owned by a
   DIFFERENT identity, and this slug's owner is the same session email the
   tenant plane just made owner — so the guard passes. The only Console failures
   left are **transient** (unwired / unreachable / 5xx) → **`ConsoleUnavailable`**,
   and a **resubmit converges** because both planes are idempotent on the slug
   (179's header: *"the natural key is what a retrying signup form resends"*) and
   the Console's `provisioning_run` covers its own step-resumability. **The
   atomicity contract (audit blocker 3), true only WITH slice 7's tenant guard:**
   the ONLY divergent window is *tenant committed, Console pending* after a
   transient Console failure — the org works dark immediately (the tenant
   `app_user` admits sign-in while the resolve flag is OFF), and the Console
   catches up on the next resubmit; there is no window in which a **permanent**
   refusal leaves a half-built org on the OTHER plane, because slice 7 makes
   every permanent refusal (email-elsewhere, slug-owned-by-another) raise on
   step 1 before step 2 runs. Done-when 5 parametrizes both: a
   transient-Console-failure resubmit converges to one org/one owner on both
   planes; a permanent-refusal attempt (either cause) refuses with nothing
   written on EITHER plane.

   ⚠️ **Changed 2026-12-15 (task 6336, Fault 2).** A fresh tenant slug CAN
   meet a permanent Console refusal. A Console org of another tenant can hold
   the same slug, and the Console then answers 409. The client raises
   `ConsoleProvisionSlugTaken`, and the route answers `SlugTaken`. After
   EVERY step-2 refusal, the route removes the tenant org that step 1 made
   (`_undo_tenant_org`), and the founder resubmits. Fences:
   `test_signup_provision_route.py::TestTheTenantPlaneConverges` and
   `test_signup_reconciler.py::TestSignupConsoleFailureLeavesMarkerNull`.
   ⚠️ Since SGN-8 the same bare 409 also means that the customer left, or that
   no seat is free for the owner. So the reconciler tells a person to read the
   Console first. It orders no act on the tenant org.

   ⚠️ **Adjudicated 2026-08-19 (D46.6, after slice 4's NO-GO
   audit): the provision route has TWO arms, and each ticket owns exactly
   one.** MT-1j slice 4 ships the **operator arm** — the operator names the
   deployment via a required `deployment_label`; provisioning never MOVES a
   placement (same-label re-run no-ops, different-label is 409); the
   sole-deployment heuristic forbidden by name. CP-2c builds the
   **deployment-key arm**: the key IS the deployment identity, so this arm
   carries NO `deployment_label` — presenting one is **400, never ignored**
   (the same R11 rule as the resolve arm's `org_slug`) — and every placement
   write semantic is inherited from slice 4 unchanged.
   ⚠️ **D46.6 item 1 is AMENDED here, in writing (audit B1) — the model
   consequence nobody had stated:** a two-arm route cannot keep
   `deployment_label` required AT THE MODEL (`main.py:135`), so
   `ProvisionRequest.deployment_label` becomes `str | None = None` on the
   **`ResolveRequest.org_slug` precedent** (`main.py:154-171`): optionality
   lives on the model, BOTH arms' rules live in the handler, and the operator
   arm's missing-label answer moves **422 → 400**. This deletes the
   Pydantic-refuses-before-the-handler property that slice 4's
   mutation-proved fence
   (`test_customer_console_lifecycle.py:332-374`,
   `test_nothing_infers_the_deployment_from_there_being_exactly_one`) rests
   on — so THAT FENCE IS AMENDED IN THE SAME PR, red-first: it pins **400**
   and re-proves no-inference through the handler path (the `count(*)=1`
   mutation must still go red), and the model docstring (`main.py:130-134`)
   is rewritten. Ruled here, not by an implementer in silence — amending an
   adjudicated item is exactly the "one seam, two owners" failure D46.6
   exists to prevent.
   *(The Console arm's own `org_placement` write, and its 404/409 label refusals,
   are MT-1j slice 4's ✅ built behaviour — the deployment-key arm carries NO
   `deployment_label`, so those label refusals cannot arise on this route; the
   arm places the org on the KEY's own deployment. The step-0/1/2 ordering block
   above supersedes the earlier "(a) Console first → (c) tenant last" wording —
   the reorder IS the blocker-3 fix.)*
5. **Outcome**: the first user is owner on both planes (Console
   `org_membership.role='owner'`; tenant `owner` role, `app_user` active) and
   is redirected into the app. While `CUSTOMER_CONSOLE_RESOLVE_ENABLED` is
   OFF, the tenant-side `app_user` row is what admits them
   (`deps.py:261-294`) — **the flow works dark**; the resolve flip adds
   registry enforcement, it does not enable signup.
6. **The CP-2b interaction this ticket must amend — the row is AUTHORED in
   §6(j) by this remediation (audit B3: the first draft cited a row that did
   not exist and claimed an unenumerable "only usable surface"):** once the
   resolve flag is armed, an unknown email's resolve returns the EMPTY
   outcome, which the gateway maps to `admit=False, code=ACCESS_DENIED`
   (`console_resolve.py` row iv) — refusing the very session
   signup needs. **The limbo *decision* is the `signIn` CALLBACK's, Next-side,
   and `console_resolve.py` reads no signup flag** — but the callback keys on a
   purely-additive gateway signal, so the gateway DID change additively (slice-3
   repair, §6(j) row vii): under `SELF_SERVE_SIGNUP_ENABLED === "true"`, the
   callback returns `true` when the gateway's `signup_eligible` is True — the
   zero-org outcome ALONE, NOT every `AccessDenied` refusal — a session with no
   org, **nothing cached** (row iv's cache-nothing rule intact) — and the
   ordinary redirect lands the user where `/signup` is reachable. A
   suspended/seat-cap refusal carries `AccessDenied` too but `signup_eligible`
   False, so it stays refused. **No new gating
   claim is made**: `AccessGate.tsx:10-12` is presentation by its own header;
   the enforcement boundary stays the gateway's per-request access resolution
   plus fail-closed tenant binding (item 4's `TenantUnbound` note). See
   §6(j) row **vii**.
7. **Flag: `SELF_SERVE_SIGNUP_ENABLED`** — minted here (exists nowhere,
   verified); the exact-string-`"true"` idiom of `auth.ts:163`; default unset
   = OFF; **exactly three readers, two containers — named because CP-2b's F1
   defect was precisely an accidental fourth reader in the wrong container
   (audit B3):** (i) the `/signup` Next page (redirects to `/signin` when
   off), (ii) the `signIn` callback's limbo branch (item 6), both reading the
   Next env; (iii) the gateway route (answers `SignupDisabled` when off),
   reading its own settings field from the gateway env. Each fails closed
   independently; the deploy note must set BOTH env files
   (`/opt/acb/app/.env` and `workbench/control_plane/.env.local`) or the
   halves disagree — stated here so the flip is one documented act.
   `acb_auth/console_resolve.py` does NOT read this flag — the gateway's
   resolve path is byte-identical under both positions.

**Done when** *(each clause names its fence; R8 binds every SQL clause —
real Postgres on both ladders, 0 skips, both shells; red-first everywhere;
mutation testing on auth/tenancy clauses)*:

1. ✅ **MET — slice 4, 2026-08-20.** `/signup` **redirects to `/signin`** when
   the flag is not exactly `"true"` (one behaviour, everywhere — the first draft
   said "404s" in one place and "redirect" in another; redirect is the ruling,
   audit B4a) and renders under it. Fence: `src/app/signup/signup.test.ts` pins
   both positions (the `signin.test.ts:209` source-pin pattern — the page is
   `force-dynamic`, derives providers from `configuredProviders`, redirects when
   the flag `!== "true"` and renders `<SignUpForm>` under it), shown red-first
   against the redirect branch removed. `next-auth`/`next/navigation` cannot load
   in this tree's node-env vitest, so the flag-off REDIRECT and flag-on RENDER are
   pinned by SHAPE and the behaviour is the reviewer's manual gate.
2. ✅ **MET — slice 2, 2026-08-20.** `POST /signup/provision` answers
   **200 `{"admit": false, "code": …}`** for the FOUR outcome refusals —
   `SignupDisabled` · `ConsoleUnavailable` · `AlreadyMember` · **`SlugTaken`**
   (the Console/tenant "slug unavailable" mapping, audit blocker 1) — and
   **400** for shape violations (body email/org/label), per item 4's two-class
   ruling. Fence: `test_signup_provision_route.py::TestTheOutcomeCodes`,
   `::TestStepOnesTypedRaisesAreTheBackstop`, `::TestTheShapeClasses` — every
   code and both classes; red-first, and the flag/R11/exception-mapping
   mutations killed.
3. ✅ **MET — slice 2, 2026-08-20.** Already-a-member → `AlreadyMember` names
   only the caller's own org (from step-0a's `access.membership_of`, `org_name`
   on the wire); a slug already owned by another org → `SlugTaken` (from
   step-0b's `access.org_owner_of`, slice 7); **neither leaks any third-party
   existence beyond the bare "this name is unavailable"** (both classify on the
   tenant plane before any write — the Console never sees the slug in the
   refusal case, so no cross-deployment oracle). Fence: `test_signup_provision_
   route.py::TestTheTwoOrgClassification`, the two-org R8 case — one org owned
   by A, A's own session gets `AlreadyMember` naming A's org, a stranger's
   session attempting A's slug gets `SlugTaken` naming nothing, and the Console
   is asserted NEVER reached. **Prereq MT-1j slice 7 is merged** (`org_owner_of`
   + the create-only guard both present).
4. ✅ **MET — slice 2, 2026-08-20 (slug shape gate added at landing).**
   Registered state required (**400 `MissingState`** at the route), GSTIN
   optional but structurally valid when present (**400 `InvalidGstin`**, the
   item-3 regex), and both values land on the Console org row. Slug shape
   validated at the route BEFORE step 0/1/2 (**400 `MissingSlug`** for
   missing/blank/whitespace, **400 `InvalidSlug`** for a non-DNS-label-safe
   value, item-3's `fullmatch` regex) — the slice-2 P2 repair: a blank slug had
   reached `provision_local_organization("")` and surfaced as a false **200
   `ConsoleUnavailable`**, and `"a b"` reached the join key unvalidated. Fences:
   `::TestTheShapeClasses` red-first for all four 400s (the slug fences show the
   blank case returning `ConsoleUnavailable` and the spaced case 200-admitting
   before the gate); the client-threading test (`::TestTheConsoleProvisionClient`
   — no `deployment_label`, GST fields on the wire) plus `::TestGstLandsOnThe
   ConsoleOrgRow` (R8 against the Console ladder, the deployment-key arm) for
   the landing.
   ✅ **4a MET — 2026-08-24 (MT-1f slice 1's branch).** A **reserved** slug is
   **400 `ReservedSlug`**, refused at the route after the `_SLUG_RE` shape check
   and before step 0/1/2 (item 3's reserved-label block; owner ruling B7). Fences:
   `::TestTheReservedLabels` in `test_signup_provision_route.py` (hermetic,
   red-first — `api` provisioned an organization before the gate, and the Console
   is asserted never reached), plus the cross-language parity fence
   `tests/unit/test_subdomain_host_vocabulary.py`, which reads
   `RESERVED_LABELS` out of `src/lib/subdomain.ts` and pins the gateway's set
   equal to it.
5. ✅ **5b MET · 5a MET at plane level; the missing route-level convergence is
   deferred to CP-2e (an out-of-band sweep, not a route retry) —
   slice 2, 2026-08-20. The two-plane orchestration converges or
   refuses cleanly (audit blocker 3), parametrised over BOTH directions**
   (built — `pr-check.yml` provisions both Postgres services; MT-1j slice 7
   merged): **(a)** a TRANSIENT Console failure after the tenant commit leaves
   the tenant org created and a resubmit converges to one org / one owner on
   both planes (idempotent-on-slug — proved on the tenant ladder by
   `::TestTheTenantPlaneConverges` and on the Console ladder by
   `::TestTheConsolePlaneConverges`); **(b)** a PERMANENT refusal (email belongs
   elsewhere, OR slug owned by another org — both forced through slice 7's typed
   raise on step 1 by a pre-flight-miss stand-in for the TOCTOU race) leaves
   **nothing written on EITHER plane** — asserted directly on the tenant ladder
   (`::TestTheStepOneBackstopWritesNothing`: the pre-existing org's ownership
   unchanged, the racing new org rolled back, no new tenant owner for the
   signer) and the Console never reached. ⚠️ **Resolution of the "resubmit
   converges on both planes" wrinkle:** on a literal route resubmit step 0a's
   `membership_of` now returns the caller's own org (the tenant plane created
   it) and short-circuits to `AlreadyMember`, so convergence is asserted at the
   PLANE level — the idempotence of BOTH provision operations on the slug, which
   is exactly what "idempotent-on-slug" names — rather than by replaying the full
   route. The org works dark meanwhile (the tenant `app_user` admits sign-in
   while the resolve flag is OFF). ⚠️ **NAMED KNOWN GAP (verify finding,
   2026-08-20), because "works dark meanwhile" is not "converges":** a transient
   Console failure DURING signup leaves the org live on the **tenant** plane but
   **never mirrored to the Console** — a literal route resubmit short-circuits to
   `AlreadyMember` at step 0a, so nothing in slice 2 re-drives step 2. The org is
   un-metered / absent from the billing registry until reconciled, and **no
   reconciliation path exists in this slice.** It cannot bite until BOTH the
   Console is deployed (D47, owner-gated, not done) AND signup is flipped on AND a
   Console failure races the tenant commit — so it ships dark, but it is a real
   window, not a non-issue. **Its closer is `CP-2e` — the signup Console-mirror
   reconciler, ◐ BUILT 2026-08-20, see the CP-2e ticket above** (an out-of-band
   SWEEP over tenant orgs whose Console mirror is missing plus a new
   `organization.console_mirrored_at` marker, re-driving `provision_org_on_console`
   idempotent-on-slug; owner-decided mechanism, agent-safe to BUILD, owner-gated
   to RUN). NOT built here; named so the dark-ship is honest rather than silent.
   ⚠️ This is CP-2c's flow-level test;
   CP-2a's own per-step `provisioning_run` kill test stays OWED under CP-2a and is
   not absorbed silently.
6. ✅ **MET — slice 1, 2026-08-19.** A `{resolve}`-only deployment key calling
   provision is refused and the refusal is logged; a `{resolve, provision}` key
   provisions. Fence: Console
   R8 suite, red-first by issuing the narrow key. **No Console migration is
   needed and none may be minted for this** — `deployment_key.capabilities`
   is `TEXT[]` with no CHECK (`006_deployment_key.sql:56`), so the wide set
   is insertable today; the enforcement is `deployment_or_operator(capability)`
   (`auth.py`), already generic, registered via
   `AUTHENTICATING_DEPENDENCIES`. *(Built as specified: `PROVISION_CAPABILITY`
   beside `RESOLVE_CAPABILITY`, `_provision_dependency` from the same factory,
   registered — and the registration is mutation-proved: removing it makes the
   clause-1 fence report `{'/health', '/orgs/provision'} == {'/health'}`.
   Fences in `test_customer_console_lifecycle.py::
   TestTheDeploymentKeyProvisionArm`, seven R8 tests. Zero migrations.)*
7. ✅ **MET — slice 3, 2026-08-20, NARROWED to zero-org-only after a P1**
   (BUILD+TEST half only; the live `SELF_SERVE_SIGNUP_ENABLED` flip stays §8
   gate 8). §6(j) **row vii**: under the signup flag, the `signIn` callback
   admits an org-less session ONLY for the genuinely org-less person, caching
   nothing; flag unset/other value → row iv verbatim, byte-identical to today.
   *(Built as repaired: the branch `answer?.signup_eligible === true &&
   process.env.SELF_SERVE_SIGNUP_ENABLED === "true"` → `return true`, inserted
   after the admit check and before row iv's redirect; the callback caches
   nothing by construction. `SELF_SERVE_SIGNUP_ENABLED` is a SEPARATE Next-side
   env from CP-2b's `CUSTOMER_CONSOLE_RESOLVE_ENABLED`, read only here.*
   ⚠️ **The funnel keys on the gateway's load-bearing `signup_eligible` signal,
   NOT on the `AccessDenied` code.** The first slice keyed on
   `code === "AccessDenied"` alone, which review rejected as a P1: that code is
   also carried by a SUSPENDED/non-paying org (`console-refused`, `cache-dead`)
   and a seat-capped one (`console-error`), and because registry suspension is
   enforced ONLY at the resolve door, funnelling those into an org-less session
   would hand a non-paying customer back full access on re-sign-in. So
   `console_resolve.ResolveDecision.signup_eligible` was added — True on the
   zero-org `console-empty` return ALONE, set directly there (never inferred
   from `source`, which stays log-only) — and `gateway/routes/signin.py` passes
   it through. **The wider "admit every `AccessDenied` refusal" reading is
   REJECTED-for-security, not settled**: it was a surfaced agent-proposed
   default that the OWNER may overrule with an explicit directive, but the
   shipped behaviour keeps suspended/seat-cap orgs refused. **This done-when
   DOES touch the gateway additively** — `console_resolve.py`, `signin.py` and
   `test_deployment_resolve_cache.py` all changed; the earlier claim that
   "nothing gateway-side changes / `test_deployment_resolve_cache.py` untouched"
   is corrected here. `console_resolve.py` still reads NO signup flag; the admit
   decision stays the callback's. Fences: `signin.test.ts` (positive
   `signup_eligible === true` trigger + a NEGATIVE pin that
   `answer?.code === "AccessDenied"` is absent from the guard, so a
   suspended/seat-cap refusal cannot admit) AND — because the security half must
   RUN, not just be shape-pinned — `test_deployment_resolve_cache.py::
   TestSignupEligibleIsZeroOrgOnly`, an R8 suite that proves against the LIVE DB
   that `console-empty` is the only `signup_eligible=True` outcome while
   `console-refused`, `cache-dead` and `console-error` are all False; plus the
   three route-dict updates in `test_signin_resolve_route.py`.)*
8a. ✅ **MET — 2026-08-24 (MT-1f slice 1's branch; wording corrected the same day in
   repair round 1).** `/signup` reached with **no session redirects to `/signin`**,
   from the page itself. The check is a server-component **`await currentIdentity()`**
   — the same `lib/gateway.ts` seam the `/api/signup` hop's `requireIdentity()` sits
   on, so "may this render" and "will the submit work" cannot drift, and it carries
   the laptop bypass — placed beside the flag gate and ordered **flag first, session
   second** (an un-opted-in box must not disclose that the surface exists behind a
   sign-in). ⚠️ **Not `await auth()`**: this clause said so until 2026-08-24 and the
   shipped code never did; `signup.test.ts` asserts the page contains **no**
   `await auth()` and no `from "next-auth"` import, so the old wording described a
   shape its own fence forbids.
   ⚠️ **It is DEFENCE IN DEPTH, not the repair of a reachable dead end** — the
   second correction. The earlier motivation ("a signed-out visitor used to be shown
   a four-field form and told nothing until submit") is **false**: `/signup` is
   absent from `proxy.ts`'s `PUBLIC_PAGES`, so the proxy already 307'd a signed-out
   page navigation to `/signin` and the form was never reachable without a session.
   What the check buys is that the guarantee no longer depends on a set in another
   file — adding `/signup` to `PUBLIC_PAGES` is a one-line edit somebody will make
   the day the marketing CTA lands. The form's `needsSignIn` arm stays for the case
   neither gate can see: a session that expires *between render and submit*.
   Fence: `signup.test.ts` — a source pin on both gates, their order, and the
   negative `await auth()` pin; `signin.test.ts:209`'s idiom, because
   `next-auth`/`next/navigation` cannot load in this tree's node-env vitest; the
   behaviour is the reviewer's manual gate.
8. No new engine sites (R5(b)); all tenant writes through slice 4's seam
   function; **zero migrations on BOTH ladders** (tenant: nothing to add;
   Console: done-when 6's no-CHECK fact — if something genuinely needs one,
   next free numbers at build time per R1, and the PR must argue why).
   ◐ **Console half MET — slice 1, 2026-08-19**: no migration on either ladder
   and no new engine site (the arm reuses the route's existing
   `get_engine().begin()`; `test_db_engine_seam.py` 31/31 unchanged). The
   tenant half rides slice 2, which is the ticket that first calls the seam
   function.

**Gates** (registered in §8 as gate 8 and in `work_plan.md` §6(h)):
setting `SELF_SERVE_SIGNUP_ENABLED=true` on a live deployment — it opens org
creation to the public internet and is the productized version of §6(f)'s
availability trade · expanding a REAL deployment key's capability set (gate
7's class) · deploying the Customer Console anywhere (§8 gate 2 — **this
ticket cannot go LIVE before that owner decision**,
`customer_console_infrastructure.md`) · H3's RLS promotion before a real
org #2 exists (D43-3 — same execution gate as MT-1j). Building everything
against fixtures, both flag positions fenced, is AGENT-SAFE.

**Non-goals**: email/password auth, email OTP, TOTP 2FA (**CP-2d**, below) ·
the marketing page (WS-33) · payment at signup — a self-serve org starts on
CP-2a's trial; seats/credits purchases are in-app afterwards (WS-30 SC-4a,
owner's point 3) · the multi-org chooser · certified deletion (CP-2a's open
half) · ~~invite emails (`members.py:149` — its own small ticket)~~ **STRUCK
2026-08-24 — it was never a small ticket.** The audit that tried to dispatch it
found the load-bearing half is not an email at all: **the Console has no
member-add door**, so an invited colleague never reaches the registry and — with
resolve ARMED, as it now is — resolves `console-empty` and is funnelled into
creating **their own** organization instead of joining their employer's. The door
is **CP-2f** (below); the mail is `subscription_console.md` **SC-2c**; the
decision is **D50**. · per-tenant
subdomains (MT-1f).

**Dependencies, in dispatch order**: **MT-1j slice 4** (the Console↔tenant
seam INCLUDING the `org_placement` hole — step 4(b) above IS that seam, and
**slice 4 lands FIRST — adjudicated, D46.6**: neither ticket absorbs the
other's half. Slice 4 owns the operator arm, the placement write and the
tenant seam function; CP-2c owns the deployment-key arm and the form. The
earlier "or this ticket absorbs it explicitly" escape hatch is struck — it
was how one seam got two owners. ✅ **slice 4 MERGED 2026-08-19**) → CP-2c
build (agent-safe, dark) → the owner's live set (Console deployed · key
issued with `{resolve, provision}` · `SELF_SERVE_SIGNUP_ENABLED` ·
optionally the resolve flip).

**CP-2c dispatches as FOUR ordered slices, never as one** *(auditor-ruled
2026-08-19: four surfaces, two languages, two databases, a new credential
capability and an amendment to a shipped auth path — CP-2b was strictly
smaller and took two slices and 14 blockers)*:
1. ✅ **Slice 1 — the Console deployment-key provision arm — BUILT 2026-08-19**
   (done-whens 6 + 8's Console half; carries the D46.6-item-1 amendment: model
   → `str | None`, both arms' rules in the handler, operator missing-label
   422→400, slice 4's no-inference fence amended red-first in the same PR).
   **What shipped:** `auth.PROVISION_CAPABILITY` + `_provision_dependency`
   (the same `deployment_or_operator` factory — unchanged, it was already
   generic) + the `ProvisionCaller` alias, **registered in
   `AUTHENTICATING_DEPENDENCIES`**; `ProvisionRequest.deployment_label` →
   `str | None = None` with both arms' rules in the handler (operator: label
   required, **400** when absent, 404 unknown; deployment key: the box is
   `caller.deployment_id` and a presented label is **400, never ignored**,
   refused on SHAPE before the value is read so naming its own box and naming
   a nonexistent one are one refusal). Every placement-write semantic is
   inherited from MT-1j slice 4 unchanged. **Zero migrations on either
   ladder, zero new engine sites.** Evidence: **409 passed / 0 skipped** across
   §7's ten Console suites on a real Postgres 16 (baseline 402, +7 new), 31/31
   on `test_console_dependency_boundary.py` + `test_db_engine_seam.py`, 89/89
   on the two tenant-ladder suites; every fence red first (7 new ERROR on the
   capability not existing, the amended clause (a) `assert 422 == 400`, the
   clause-1 fence `assert 401 == 403`); **six mutations, all killed** —
   capability check disabled (3 red), registration removed (the clause-1 fence
   reports `{'/health', '/orgs/provision'}`), the `count(*) = 1` fallback in
   `deployment_by_label`, a WORKING sole-deployment guess in the handler
   (the amendment's own risk — clause (a) still bites), the refusal log
   removed, and a presented label ignored rather than refused. Ruff parity
   with the branch point: identical findings by file and rule.

   **Two agent-proposed defaults, the D16/D17 class — owner may overrule
   either.** (i) *"the refusal is logged"* had no event name in the spec:
   `deployment_or_operator` raised a bare 403 and logged nothing, so a key
   reaching for a capability it was not issued for was unobservable. The name
   chosen is **`deployment_key.capability_refused`**, at **warning** (a refusal
   is the door working — the level `payments.webhook_refused` takes), carrying
   `capability` and `key_prefix` and **never the secret**, which the fence
   asserts over the whole captured log text rather than trusting. It fires for
   *both* capabilities: the resolve arm's behaviour is unchanged (same status,
   same body) and only gains the line it never had. (ii) The audit row's
   **`actor` distinguishes the two arms** — `"deployment"` under the key,
   `"operator"` unchanged — with the deployment recorded by id in both arms and
   the acting key's prefix beside it. `_audit`'s own contract is the argument:
   a trail calling every act "operator" *"would misattribute the one class of
   write we most need to tell apart later"*, and a box provisioning a
   self-serve customer is exactly that class — the one provisioning act with
   no human in it.

   **Inherited unchanged, by name:** `resolve_deployment_key` and
   `deployment_by_label` still ignore `deployment.status`, so provisioning
   onto a `retired`/`draining` box 200s. That is the WS-29 slice-4 reviewer's
   P2-1, recorded as its own ticket, and slice 1 deliberately does not fix it —
   it is now reachable by one more door, which raises its priority without
   changing its owner.

   **Independent verify (2026-08-19): FAIL-then-repaired, doc sweep only —
   zero functional defects.** The verifier re-derived every clause on FRESH
   scratch databases with its own 45-check probe and its own minted keys
   (45/45), replayed seven mutations (all killed, including its own novel
   "key arm HONOURS a presented label" plant), matched every count exactly
   (409/0 · 31/31 · 89/89 · ruff identical by file and rule), and confirmed
   the mutation pair covers disjoint paths (the lookup-side sole-deployment
   fallback is unreachable once the handler 400s — which is why the
   handler-side mutation exists). The FAIL: **eight sentences across the two
   owning specs still described the pre-slice-1 world** (five in
   `saas_multitenancy.md` §11 including the "Until that PR" conditional this
   very PR was named to close; three "exactly `{resolve}`" claims in this
   file) — all swept in the repair commit, dated in place. **Two verifier
   observations, recorded not fixed:** (i) an explicit JSON `null`
   `deployment_label` under a deployment key answers 200 — judged correct
   (a `null` asserts no identity, so R11's hazard does not arise and nothing
   is ignored) but unfenced and the prose does not distinguish it; (ii) a
   `{provision}`-only key is unspecified — it could create an org it can
   never resolve; harmless while issuance is gate 7's owner act, and the
   issuance surface ticket should refuse or warn on that set.

   **Adversarial review (2026-08-19): one P0, one P1, one P2 — all repaired
   before merge; the P0 was a live privilege-escalation the 409/0 suite and
   the independent verify both missed.** **P0 — the deployment-key arm could
   HIJACK an existing org.** It inherited slice 4's idempotent-on-slug
   re-provision wholesale, so a `provision` key POSTing an *existing* slug with
   a different `owner_email` was granted an `owner`/`active` membership and a
   Core seat in a stranger's org — a 200 (reviewer measured it live). Repaired
   at the CONSOLE door (R11 — the slug is user-supplied from an unauthenticated
   signup form in slice 2, so the gateway cannot be trusted to guard it): the
   deployment-key arm now **creates only, never joins** via new
   `store.org_owned_by_other` (keys on ownership, `CITEXT`-safe) — an org owned
   by a DIFFERENT identity is refused writing nothing; the same-owner retry and
   the crash-before-membership resume (org with no owner yet) both still
   complete. **P1 — the 409/200 split was an existence oracle** over the global
   slug namespace (`§5`'s forbidden "existence of an organization this
   deployment does not serve"). Repaired: the key arm's placed-elsewhere AND
   owned-by-other cases collapse to ONE bare **`409 "slug unavailable"`** naming
   no placement/owner/deployment. *(Agent-proposed default, D16/D17 — owner may
   overrule. Residual flagged honestly: slug **availability** stays observable
   at any signup-provision door because global-unique-slug is a hard constraint
   a form must report; this narrows the oracle to "taken: yes/no" and removes
   the placement/ownership discrimination.)* The operator arm's 404/409
   (cross-org staff, by design) is **unchanged**. **P2** — the ninth stale
   sentence (`saas_multitenancy.md` §11 slice-4 item 4 still called the arm
   "CP-2c's and unbuilt") — swept. Noted repairs: two test docstrings that said
   `deployment_label` is "REQUIRED" (true only under the operator arm now); and
   `owner_email` added to the `org.provision` audit detail so a create is
   legible in the trail (a hijack now cannot exist to be confused with one — it
   is refused before any audit row — but the field names WHO owns what, by
   which credential). **Repair verified:** 444 passed across the ten Console
   suites + the two boundary fences (0 skipped, real PG 16, up from 409 — four
   new red-first fences: hijack-refused-writes-nothing, same-owner-idempotent,
   ownerless-resume-completes, uniform-refusal-reveals-nothing); the ownership
   guard mutation-proved (supervisor re-ran it: disabling
   `org_owned_by_other` re-opens the 200 hijack and reddens both the P0 and P1
   fences); ruff parity with the branch base.
2. **Slice 2 — gateway `POST /signup/provision` + the Console-provision
   client in `console_resolve.py`** (done-whens 2, 3, 4, 5; the
   two-importer fence amendment). ⚠️ **Dispatch-audited NO-GO 2026-08-19 →
   REMEDIATED same day** (three blockers, one cluster — "what the two planes do
   when an email or slug already exists"): the orchestration is now **tenant-
   plane FIRST** (step 0 read-only pre-flight `access.membership_of` →
   `AlreadyMember`; step 1 tenant seam = the hard one-email-one-org guard, its
   refusals leave nothing on the Console; step 2 Console mirror, which cannot
   permanently refuse a fresh tenant-born slug), `SlugTaken` is the fourth
   outcome code, and done-when 5 parametrizes both convergence and clean-refusal
   directions. ⚠️ **RE-AUDIT 2026-08-20 returned NO-GO on the first
   remediation's false premise** (179 does NOT refuse slug-owned-by-another —
   the tenant plane would HIJACK, the slice-1 P0's tenant twin). Corrected: the
   tenant create-only guard is **MT-1j slice 7** (`saas_multitenancy.md` §11;
   migration 180 + typed raises + `access.org_owner_of`), a HARD PREREQUISITE
   that lands BEFORE this slice; step 0 now does TWO pre-flight reads
   (`membership_of` → `AlreadyMember`, `org_owner_of` → `SlugTaken`). **Dispatch
   order: MT-1j slice 7 → CP-2c slice 2.** Re-audit slice 2 after slice 7 merges.
3. **Slice 3 — the `signIn` callback limbo branch** (done-when 7; §6(j) row
   vii is already authored — the build is the callback branch + its
   `signin.test.ts` pins).
4. ✅ **Slice 4 — the `/signup` form UI — BUILT 2026-08-20** (done-when 1 +
   done-when 4's client half; BUILD+TEST only, dark). A server `page.tsx`
   (`force-dynamic`, providers from `configuredProviders`) redirecting to
   `/signin` off-flag and rendering the dark client `SignUpForm` on it (org name ·
   slug · registered state · optional GSTIN); a `/api/signup` Next hop forwarding
   ONLY the four fields with the session identity (R11 — never
   email/org/deployment_label), because the gateway's provision route is
   BFF-internal and session-email-only; outcome codes through the ONE `errorCopy`
   seam; DESIGN_SYSTEM primitives only (`Input`/`Select`/`Button`/`Icon`,
   conformance-clean). Fence `signup.test.ts` (both flag positions + the three
   signup codes + the hop's forbidden-key drop, red-first);
   `test_signup_provision_route.py` unchanged and green. The live
   `SELF_SERVE_SIGNUP_ENABLED` flip stays §8 gate 8.

**CP-2e · The signup Console-mirror reconciler — the closer for CP-2c
done-when 5's NAMED KNOWN GAP.** ◐ **BUILT 2026-08-20 (this section — build +
R8 fence; RUN/deploy/key/flag stay owner-gated).** CP-2c done-when 5 ships a real
dark window (verify finding,
2026-08-20): a **transient** Console failure DURING signup leaves an org live
on the **tenant** plane but **never mirrored to the Console**, and step 0a's
`access.membership_of` → `AlreadyMember` short-circuits any literal route
resubmit (`signup.py:231-234`), so nothing in slice 2 re-drives step 2. The org
is **un-metered / absent from the billing registry until reconciled, and no
reconciliation path exists**. This ticket is that path. The gap cannot bite
until the Console is deployed (D47, §8 gate 2, not done) AND signup is flipped
(§8 gate 8) AND a Console failure races the tenant commit — so it is built dark,
like the flow it repairs.

**Mechanism — owner-decided 2026-08-20, DO NOT RE-OPEN: an out-of-band SWEEP
plus a marker column.** Deliberately NOT a retry-that-does-not-short-circuit
inside the signup route: re-entering the two-plane orchestration would re-touch
the tenant create-only guard for an org that already exists on the tenant plane,
and it would couple the fix to the request path. Instead: a **callable
`reconcile` function** that finds tenant orgs not yet mirrored and re-drives the
Console mirror through the ONE existing seam
`acb_auth.console_resolve.provision_org_on_console(slug, name, owner_email, *,
gstin, billing_state)` (`console_resolve.py:515`, idempotent-on-slug, create-only
on the Console arm via slice 1's `store.org_owned_by_other`), and a **new
nullable marker column** `organization.console_mirrored_at` that both the signup
route and the reconciler set to `now()` on a Console-mirror SUCCESS and that the
sweep selects on being NULL.

**Where it lives (Place Before Building).** The reconcile function EXTENDS the
existing Console seam, `acb_auth.console_resolve` — the module that already owns
the ONE Console httpx client and `provision_org_on_console`, and already reads
the tenant plane cross-tenant through the unbound `get_session_factory` idiom
("the tenant is the ANSWER", `console_resolve.py:146-156`). Reusing that module
is mandatory, not incidental: a second Console client anywhere is root
`CLAUDE.md` §5's defect by name, and the reconciler must re-drive the SAME
create-only-guarded arm the signup route does. It recovers `owner_email` with
the SAME owner join `access._ORG_OWNER_SQL` uses (`access.py:387-395` —
`organization ⋈ org_role 'owner' ⋈ user_role ⋈ app_user`), so no second owner
grammar is minted. **No new engine site (R5(b))** — every read and the marker
write go through `get_session_factory`, the seam idiom, exactly as
`console_resolve` and `acb_common.provisioning` already do; **no tenant/identity
from request input (R11)** — the sweep takes nothing from a caller, it reads the
tenant plane and re-drives what is already persisted there.

**The trigger is a management CLI, not a gateway endpoint** — an operator-run
script under `scripts/` (e.g. `uv run python -m scripts.reconcile_console_mirror`),
a DIFFERENT job from the existing CRM `scripts/reconciler.py` (source-of-truth
diff / escalation) and never merged into it. **Justification (the choice was
between an operator/admin gateway endpoint and a CLI):** (i) the gap is itself
out-of-band, so the fix belongs off the request path — a CLI needs no new
authenticated route, no `PUBLIC_ROUTES` entry, and no operator-auth wiring, and
adds zero public attack surface for a job that never needs HTTP reachability;
(ii) RUNNING the sweep is the owner-gated act, and an on-box operator one-off is
exactly the shape of the existing `scripts/` operational convention
(`scripts/reconciler.py`, `scripts/apply_migrations.sh`); (iii) it cannot even
FUNCTION until §8 gate 2 (Console deployed) and gate 8 (a `{provision}` key
wired — the capability growth beyond `{resolve}`, §6(h), NOT gate 7's bare
issuance) are satisfied — `is_wired()` is False otherwise, so
`provision_org_on_console` raises `ConsoleProvisionUnavailable("unwired")` and
the pass is a logged no-op — so running it against a live Console is
transitively owner-gated by the same acts that gate the whole signup-live path.

**The data-availability finding, and the migration shape it forces (the critical
design question, resolved against the code on this branch).** The reconciler must
reconstruct the FULL `provision_org_on_console(slug, name, owner_email, gstin,
billing_state)` call FROM TENANT-PLANE DATA ALONE, because the Console row is
exactly what is missing. What the tenant `organization` row + its owner
role/`app_user` persist today:

* **name — RECOVERABLE.** `organization.display_name` (migration 130:40, `TEXT
  NOT NULL`, written by 179's `provision_organization` defaulting to the slug,
  `179:303-306`). The signup route passes `display_name or slug` as the Console
  `name` (`signup.py:278-284`, the arg on `:280`); `organization.display_name` is
  never blank, so it
  reconstructs that argument faithfully.
* **owner_email — RECOVERABLE.** `organization ⋈ org_role 'owner' ⋈ user_role ⋈
  app_user.email`, the `access._ORG_OWNER_SQL` join (`access.py:387-395`). A
  signup-born org always has an owner (step 1 passes the session email;
  `provision_org_owner` writes the `app_user` and the `owner` role,
  `180:129-155`).
* **gstin / billing_state — NOT RECOVERABLE. This is the blocker the migration
  must clear.** Verified: `gstin` and `billing_state` occur **nowhere** under
  `infra/postgres/` — the tenant `organization` INSERT writes only
  `slug, display_name, domain` (`179:303`), and the signup route threads
  `gstin`/`billing_state` ONLY to the Console in step 2
  (`signup.py:278-284`). So they are **lost the instant step 2 fails** — the
  exact rows the sweep needs. → **The marker migration therefore also persists
  them tenant-side**, and the signup route writes them at signup so the sweep can
  re-drive faithfully.

Resulting migration (tenant ladder, `infra/postgres/`; **number taken by listing
the directory at build time — highest on disk at spec time was
`180_org_provisioning_create_only_guard.sql` — and re-checked at merge, R1; do
NOT hardcode a number**):

```
ALTER TABLE organization
    ADD COLUMN IF NOT EXISTS console_mirrored_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS gstin               TEXT,
    ADD COLUMN IF NOT EXISTS billing_state       TEXT;
```

**R6 EXPAND, forward-only, no backfill, NO DEFAULT — on migration 177's
precedent, argued not copied.** All three are nullable and default-free. On
`console_mirrored_at` NULL is **load-bearing** — it means *"this org has never
been mirrored to the Console"*, which is the sweep's whole selection predicate; a
`DEFAULT now()` would stamp every pre-existing row "already mirrored" and hide
the very gap this ticket closes (177's identical argument for `registry_status`).
On `gstin`/`billing_state` NULL means *"not supplied / pre-dates this column"*,
which is the honest state for the seeded `default` org and any pre-CP-2e row. Old
code meets new schema safely (R6's purpose): nothing running before this
migration reads any of the three columns.

**R5 source gate — satisfied by inheritance, no new EXEMPT row, no new table.**
This adds COLUMNS to `organization`, already in `scripts/gen_tenant_migration.py`'s
EXEMPT map ("the tenant list itself" — a policy that hid it from the connection
resolving *which tenant this is* would break the box's first question). A column
on an exempt table inherits the table's reason and must add no exemption entry
(177's ruling); `tests/unit/test_tenant_coverage.py`'s map is left untouched.
Zero new tables, zero new engine sites.

**The sweep predicate EXCLUDES first-party orgs** — `WHERE console_mirrored_at IS
NULL AND first_party = false`. Migration 157 backfilled the operator's own
`default` org (Fracktal Works) to `first_party = true`; it is the bootstrap org,
not a metered self-serve customer, and mirroring it into the customer billing
registry would route the first-party path through the customer Console — the
bypass shape D36.2/D36.3 forbids. Every signup-born org is `first_party = false`
by construction (the 157 default), so the predicate catches exactly them. *(An
agent-proposed refinement, D16/D17 class — the owner may overrule if Fracktal is
to be mirrored as customer-zero, but that is a deliberate separate act, never a
sweep side-effect.)*

**Where signup writes the two new values.** Additive, no signature churn on
179/180. In the signup route, **immediately after step 1** (the tenant org now
exists) and **before** step 2, a seam helper persists the GST profile on the
tenant org (`UPDATE organization SET gstin = :gstin, billing_state =
:billing_state WHERE slug = :slug`), so a step-2 failure still leaves them
recorded for the sweep. On step-2 SUCCESS the route sets the marker
(`UPDATE organization SET console_mirrored_at = now() WHERE slug = :slug AND
console_mirrored_at IS NULL`) — the **SAME marker writer the reconciler calls**,
one function, no second idiom (place it beside the tenant write in
`acb_common.provisioning`). *(Residual, stated: a crash between the org insert
and the profile write leaves `gstin`/`billing_state` NULL; the sweep still
re-drives faithfully on what persisted. ⚠️ **Known rare gap (CP-2e review,
2026-08-20):** if the step-1.5 profile write AND step 2 BOTH fail for one signup,
the tenant GST stays NULL and a later sweep FIRST-provisions the Console org with
NULL `gstin`/`billing_state` — and because the Console mirror `ensure_organization`
is create-only on those columns (`ON CONFLICT (slug) DO UPDATE SET updated_at =
now()`, never re-writing GST), the NULL is then FROZEN: there is no tenant→Console
GST-update path in this slice, so it is unrecoverable here — NOT "suppliable
later". `billing_state` drives IGST-vs-CGST/SGST, so this is a tax-correctness
gap, not cosmetic. It needs a rare DOUBLE fault, is dark (Console deployed
nowhere, signup flag OFF), and `reconcile` does not yet surface a NULL-profile
mirror count. Its closer is a follow-up ticket: a Console-side profile-update path
(so a re-drive refreshes GST on an existing row) PLUS a NULL-profile counter in
`ReconcileSummary` for observability. Folding the profile write into
`provision_organization` as two NULL-defaulting R6-expand params — one
transaction — would shrink the pre-profile window to the org insert itself, an
allowed tightening, not MVP, and only if 179's fences are re-proved in the same
PR.)*

**Done when** *(each clause names its fence; R8 binds every SQL clause — real
Postgres on BOTH ladders, 0 skips; red-first; the create-only and marker clauses
mutation-proved)*:

1. **One pass mirrors and marks.** Given a tenant org with `console_mirrored_at
   IS NULL`, `first_party = false`, and NO Console row on its slug, ONE
   `reconcile` pass calls `provision_org_on_console` with the reconstructed
   `(slug, display_name, owner_email, gstin, billing_state)`, the Console
   `organization` row EXISTS on the slug afterward, and `console_mirrored_at` is
   set non-NULL. Fence: `test_signup_reconciler.py::TestOnePassMirrorsAndMarks`,
   red-first by asserting the Console row absent + marker NULL before, present +
   set after; the reconstructed `gstin`/`billing_state` are asserted to equal
   what signup persisted (proving the tenant-side persistence carried them).
2. **A second pass is a no-op.** After clause 1 the marker excludes the org from
   the sweep SELECT, so a second pass selects zero rows and makes NO Console call
   (idempotent-on-slug is the backstop; the marker is the primary excluder).
   Fence: `::TestSecondPassIsANoOp`, asserting the Console client is invoked zero
   times on pass 2 (a `httpx.MockTransport` request count, the
   `console_resolve._new_http_client` seam).
3. **A mirrored org is never re-driven.** A row whose `console_mirrored_at` is
   already non-NULL is not selected and `provision_org_on_console` is never
   called for it. Fence: `::TestMarkedOrgIsNeverReDriven`.
4. **The reconciler never mints a second org/owner and never moves ownership.**
   By construction it performs NO tenant org/owner write — only the marker — so
   it cannot fork the tenant plane. On the Console plane it re-drives the SAME
   create-only-guarded arm: `store.org_owned_by_other` (slice 1's P0 fix,
   `main.py:794` — the Console twin of tenant migration 180's guard) refuses a
   slug already owned by a DIFFERENT identity, so a forced attempt (the Console
   seeded with the slug owned by a stranger) is refused, writes no second
   org/owner, and LEAVES THE MARKER NULL. Fence: `::TestReconcilerCannotHijack`,
   mutation-proved — disabling `store.org_owned_by_other` re-opens the hijack and
   reddens it. Because the reconciler passes the owner_email the tenant plane
   already recorded, the guard passes for the legitimate case.
5. **Signup step-2 SUCCESS sets the marker; a step-2 FAILURE leaves it NULL.** A
   clean signup leaves NOTHING for the sweep (marker set, so the SELECT skips it);
   a signup whose step-2 raises `ConsoleProvisionUnavailable` leaves the marker
   NULL AND the `gstin`/`billing_state` persisted, so the sweep picks it up and
   re-drives faithfully. Fences: `::TestSignupSuccessSetsMarker` and
   `::TestSignupConsoleFailureLeavesMarkerNull` (the latter forces a transient
   Console failure and then runs one reconcile pass to green — the end-to-end
   proof that the gap is closed). Red-first by removing the step-2 marker write
   (a clean signup then reads NULL and the sweep re-drives an already-mirrored
   org).

**The R7 fence: `tests/unit/test_signup_reconciler.py`** (R8, real Postgres, both
ladders — `pr-check.yml` already provisions the tenant and Console services for
the CP-2c suites). What makes it fail red, by clause: the Console row / marker
assertions (1), the pass-2 request-count spy (2), the marked-row exclusion (3),
the `org_owned_by_other` mutation (4), and the removed step-2 marker write (5). A
new **structural** clause is added to
`tests/unit/test_console_dependency_boundary.py` only if the reconcile function
is placed in a NEW `packages/`-side module rather than inside `console_resolve`
itself — the seat-cap allow-list (`signin.py` + `signup.py`) is scoped to
`packages/` and `apps/services/gateway`, and the `scripts/` CLI is OUTSIDE those
roots, so a CLI trigger does NOT grow it; keeping the function IN `console_resolve`
keeps the fence green with exactly two tenant-source callers. **Honor the pytest
hazards (root `CLAUDE.md` §6): run the fence by naming the file
(`uv run pytest tests/unit/test_signup_reconciler.py`), never the `tests/unit/`
directory.**

**Gates.** 🟢 **AGENT-SAFE — BUILD:** the `reconcile` function, the tenant marker
+ GST-profile migration, the signup step-1 profile write and step-2 marker write,
the CLI trigger, and the R8 fence — all against fixtures / scratch Postgres, dark.
🔴 **OWNER-GATE — refuse by name:** RUNNING the reconciler against a live Console
(transitively gated — it is inert until the two acts below land) · deploying the
Customer Console anywhere (§8 gate 2, D47) · widening a real deployment key to
`{resolve, provision}` (the capability growth beyond `{resolve}` — §8 gate 8 /
§6(h); its bare issuance is gate 7) · flipping
`SELF_SERVE_SIGNUP_ENABLED` on a live deployment (§8 gate 8). No NEW gate number
is minted: running the sweep is covered by gates 2 + 8, and registering any
operational note on the board is the supervisor's act (`work_plan.md` §2/§6), not
this file's.

**Non-goals.** Does NOT flip any flag · does NOT deploy the Console or reach a VPS
· does NOT run against a live Console · does NOT change the create-only guard on
either plane (it REUSES `store.org_owned_by_other` / migration 180 unchanged) ·
does NOT re-enter the signup route's two-plane orchestration or re-touch the
tenant guard · does NOT allocate a seat (it calls `provision_org_on_console`,
never `resolve_for_signin`) · not a scheduler — cadence is the operator's, the
function is a single idempotent pass · not the CRM `scripts/reconciler.py`.

**CP-2i · The INBOUND Console bootstrap — the box builds the workspaces the
registry places on it.** ◐ **MINTED + BUILT 2026-09-15** *(branch
`signup-flow-repair`. A review of the whole signup flow found it, not a board
row)*. **Number:** CP-2e to CP-2h were taken. This is the **mirror image of
CP-2e**, and the two are read together.

**The live defect it closes. An operator-created customer could not use the
product.** The OPERATOR arm of `POST /orgs/provision` writes the **Console**
plane only. It writes the organization, the placement, the seats, the owner
membership and the trial subscription.

Nothing ever wrote the **tenant** plane for it.
`acb_common.provisioning.provision_local_organization` had exactly one
production caller, and it is the self-serve signup route.

So the owner signed in, and `resolve_for_signin` admitted them on a good
registry answer. Then `console_resolve._record_answer` found no local
`organization` row and logged `unprovisioned_org`. `GET /me/access` reads the
tenant plane, so it returned no organization. The owner landed on `AccessGate`'s
*"No organization is linked to this email"*.

The Operator Console meanwhile told the operator that this owner could sign in
with Google, and needed no invite. The gap was **written down and shipped
anyway**. `deploy/hostinger/CUSTOMER_CONSOLE.md` said *"pure operator onboarding
… is NOT wired"*, and the Operator Console shipped the button that does it.

**Mechanism — a PULL. The direction is the decision.** Three hops were possible.
Two are closed by rules already written down. The third is closed by a docstring.

* **The Operator Console must not call a deployment.**
  `operator_console/src/lib/console.ts` says it talks to `CUSTOMER_CONSOLE_URL`
  only, *"never to a tenant deployment"*. CP-8's done-when carries that rule.
* **The Console has never called a deployment.** `deployment.base_url` exists in
  the schema. Nothing reads it for an outbound call. This service reaches only
  the vendor feed, Supabase and Razorpay.
* **The sign-in callback must not create the row.** `_record_answer` notices it
  is missing, and its own docstring refuses to write it. Tenant creation there
  is driven by whoever can reach the resolve route.

So the **box asks**. The gateway holds a deployment key and already calls the
Console. The sweep then provisions the difference itself.

**The Console door.** `POST /registry/orgs`. Deployment-key only, on the
**`provision` capability** and not a fifth one. The read exists only to drive
provisioning, and it answers exactly the set that `/orgs/provision` already lets
that key create.

An operator token gets a **400**. The door answers *for the calling deployment*,
and an operator credential names none, so the question has no subject. It writes
nothing. It is not audited, because a box reading its own roster on a timer is
not an event.

**The lifecycle gate is its own question (`can_be_provisioned`).** The door
returns a **boolean**, never a lifecycle word. §6(d) forbids the word, and
`test_console_dependency_boundary.py`'s `_LIFECYCLE_WORDS` fence catches it. An
absent field reads as FALSE, so an older Console provisions nothing.

`OrgCapabilities` gains a **sixth field**, appended last under `can_pay`'s rule.
No existing field answers this question, and both near-misses are real bugs.

* `can_write_seats` is FALSE for `suspended`. Gating on it strands the customer
  who most needs to get back in. `can_pay` is true for them, but the checkout
  lives *inside* the tenant app. A suspended customer with no workspace cannot
  reach the page that would un-suspend them.
* `can_sign_in` and `can_pay` are both TRUE for `cancelled`. Gating on either
  hands a departed customer a new EMPTY workspace with an active owner. There is
  nothing to export from an organization that never existed, and export is the
  only reason `cancelled` keeps its door open.

So it is TRUE for `trial`, `active`, `past_due` and `suspended`. It is FALSE for
`cancelled` and `deleted`.

**The sweep.** `acb_auth.console_resolve.bootstrap_placed_orgs()` runs one
idempotent pass. It lives beside `reconcile()` and uses the SAME single Console
client, because a second Console client anywhere is root `CLAUDE.md` §5's defect
by name.

It reads the door, reads the local slugs, and calls
`provision_local_organization` for each difference. That is the same seam
self-serve signup uses, so migration 179 stays the ONE tenant-creation act. It
then stamps `console_mirrored_at`, which stops `reconcile()` pushing the
organization back to the Console it came from.

**It refuses rather than forces.** An organization whose owner membership has not
landed is **skipped**. Provisioning it ownerless would leave a tenant nobody can
sign in to. No later pass would repair that, because the slug would then look
local. A real tenant-plane conflict (`OwnerBelongsElsewhere`,
`SlugOwnedByAnother`) is logged at ERROR for a human. It is never overwritten.

**Ships dark, twice.** `CONSOLE_BOOTSTRAP_ENABLED` gates the gateway loop, and
the default unset is OFF on the `=== "true"` idiom. `start_console_bootstrap`
reads the flag, and the lifespan never reads it as an `if` — the rule
`gateway/main.py`'s kill-switch note gives. An unwired box is a second no-op one
layer down.

`CONSOLE_BOOTSTRAP_INTERVAL_SECONDS` defaults to 60. That interval **is the worst
case** between an operator creating a customer and that customer being able to
sign in. The Operator Console therefore names the symptom and the remedy, and
promises no duration, because it cannot read a gateway flag.
`scripts/bootstrap_placed_orgs.py` runs one pass by hand.

**SGN-8 (task 6621, 2026-12-27) adds a direct road, and the sweep stays as the
repair.** The rules are in `signin_and_joining.md` §4.6.

- The gateway door `POST /internal/operator/organizations/{slug}/provision` makes
  one company at once. It reads the same roster, and it shares
  `create_placed_org` with the sweep.
- The operator create calls that door through `tenantDoor.ts`, the one exception
  to the first rule above. It does so only behind `OPERATOR_PROVISION_BOTH_PLANES`,
  which is OFF by default. With the flag OFF, this section stays the full story.
- `POST /orgs/provision` now refuses an organization that `can_be_provisioned`
  denies, on both arms. A repeat by a box on a complete organization writes
  nothing. A repeat by an operator writes one `org.provision` record with
  `changed: false` (OPC-ID-4b).
- The body of that door gains `created`. The owner seat passes `decide_assignment`.
- The sweep logs the type of a refusal and never its text, because the text of
  the database names the other organization.

**The self-serve seat bound is TEN. Owner-ruled 2026-09-15.** An agent proposed
fifty and the owner set it, so it is a decision rather than a default now. Every
Core seat a signup grants is a free TRIAL seat on an unpaid organization, so the
number is an abuse bound on a public form.

The OPERATOR arm has no bound at all, and that is the release valve. A company of
forty signs up for ten, and an operator raises the count at activation. D19.3's
hard cap is a different rule, and governs assignment beyond what the customer
bought.

**Task 6341 (2026-12-16): Aroh sets two gateway settings.** They are `SIGNUP_MAX_TEAM_SIZE=250` and `SIGNUP_STATE_OPTIONAL=true`, with the one-field form `NEXT_PUBLIC_SIGNUP_ONE_FIELD=1`. Metorite keeps the defaults: ten, and a required state (D123.3, D33.4a). Until SGN-6, Aroh also set 25 start seats, and Metorite gave one.

**SGN-6 (task 6619, 2026-12-27) makes the start seats one number: 5.** The
gateway default, the Console default and the sign-up forms each say 5, on both
products. Aroh sets no default of its own now. The two maximums do not change.
Vijay approved it on task 6610, as Q3 of `signin_and_joining.md` §6.2. An
organization that exists keeps its count.

**Migration 198 — `organization.signup_core_seats`.** This is not cosmetic. CP-2c
now asks the founder for a team size, and step 0a's `AlreadyMember` blocks every
resubmit once step 1 has committed. So **the CP-2e reconciler is the only repair
for a failed step 2**, and it rebuilds the Console call from tenant columns alone.

Without the count it re-drove with none. The Console then applied its default of
ONE, and `grant_seats` runs once only, so the organization was stuck at a single
seat for ever. That is the exact dead end CP-2c's team-size question removes,
reached through its own recovery path.

The column is nullable and forward-only, with no default (181's ruling). NULL
means *"pre-dates the question"*, and `reconcile()` then sends 1 by name (SGN-6),
so the Console default of 5 never reaches such a company. It is a
**record of what was asked**, and never the authority on seats held, because the
Console owns that.

**The R7 fences.** `tests/unit/test_console_bootstrap.py` is R8 on BOTH ladders
with 0 skips. It runs against a real tenant ladder and the real Console app over
an in-process ASGI transport. `tests/unit/test_console_provision_slug_shape.py`
is deliberately DB-free, because pydantic validation opens no session.

Both are named in `pr-check.yml`'s skip-guard in the same PR, per §7's standing
rule. Verify with `uv run pytest tests/unit/test_console_bootstrap.py` and
`tests/unit/test_console_provision_slug_shape.py`. Never run the `tests/unit/`
directory, per root `CLAUDE.md` §6's two recorded pytest hazards.

**Owner-gated.** Flipping `CONSOLE_BOOTSTRAP_ENABLED` on a live deployment is
the `enforcement-flip` class, tracked as **H-106**.

✅ **H-104 blocked this until 2026-09-15, and no longer does.** The sweep calls
`provision_organization`, and that function raised
`null value in column "organization_id"` on production, so every pass would have
logged a failure per customer per minute. Migration 200 fixed it.

Verify by EVIDENCE, never by the flag being set. Create a customer in the
Operator Console, then watch `bootstrap_provisioned` appear for that slug within
`CONSOLE_BOOTSTRAP_INTERVAL_SECONDS`.

**Non-goals.** It flips no flag. It opens no Console-to-deployment call, and no
Operator-Console-to-deployment call. It writes nothing to the Console, so it can
never mint a customer — it reads the registry and writes only the tenant plane.
It allocates no seat, and never calls `resolve_for_signin`.

It creates no second tenant-creation path, because migration 179 through
`provision_local_organization` stays the one act. It is not a scheduler in the
CP-2e sense. The loop is supervision, and the single pass is still the unit.

**CP-2j · The customer learns their own commercial state.** ◐ **MINTED + BUILT
2026-09-15** *(branch `trial-visibility`, stacked on `signup-flow-repair`.
Owner directive, 2026-09-15: name the state and the days left)*.

**Why it exists.** A self-serve signup lands on a 14-day trial and works at
once. Until an operator confirms payment and activates the plan, nothing in the
product said so. So the customer's first news of their commercial state was the
day it stopped working.

The operator half was already built. The customer table shows lifecycle status,
subscription status, trial expiry and a countdown. A self-serve signup appears
there by itself. What was missing was the other direction. The app never learned
its own organization's state, so it could say nothing.

**The model, decided 2026-09-15: value first, approval later.** The alternative
was a `pending` state that gates access until an operator approves. The owner
chose the trial. A trial that works is a better first impression than a wait.

The approval step also exists already, as ACTIVATION. `ManualActivationRequest`
composes the subscription, the seat grant and the credits for a payment that
arrived out of band. So the operator's act is unchanged, and only the visibility
is new.

⚠️ **A `pending` lifecycle state stays UNBUILT and is not a non-goal by
accident.** It is the right shape when self-serve opens to strangers rather than
to customers we already know. It needs a new state on the machine, a change at
the seat-cap sign-in door, and an owner decision. Do not build it as an
extension of this.

**The chain.** `GET /registry/resolve` gains `trial_ends_at` per organization.
`_record_answer` caches it beside `registry_status` (migration 177) in the new
`organization.registry_trial_ends_at` (migration 199). `GET /auth/me` surfaces
both, and `AccountStateBanner` renders them.

⚠️ **Why the projection and not a billing call.** The Console owns the
subscription and `GET /me/billing` is the customer's door to it. That door is
gated on `can_pay` and reached with the organization key, so it answers the
BILLING page. This banner is not a billing page, and an admin sees it on every
screen. Making the shell wait on a cross-plane call to render one sentence is
the coupling the projection exists to avoid. Sign-in already carries the answer.

**What the answer may carry, and the line it does not cross.** The resolve
answer's bound is *what sign-in needs*, and `test_customer_console_resolve.py`
pins its key set exactly. `trial_ends_at` earns a place because it is a deadline
the person is already living under. Money does not: no balance, no price, no
invoice, and that is fenced separately.

**It gates NOTHING, and that is the rule most likely to be broken later.**
`registry_status` is a cached word and `registry_trial_ends_at` a cached date,
both refreshed at sign-in. Access stays `features` / `capabilities` /
`is_admin`, resolved per call at the gateway. A surface that hid a pane on this
cache would lock out a paying customer the gateway would have admitted. A stale
row does it, and so does a clock skew.

**ADMINS only.** Trial deadlines and payment state are the owner's business. A
banner telling every engineer *"we haven't received your payment"* hands them a
worry they cannot act on. It is also a company matter that is not theirs to see.

**Absent renders NOTHING.** A box whose resolve flag has never been on holds no
registry word, and the honest answer is silence rather than an invented state.
`active` is silent too — a banner on every screen for a customer with nothing to
do is how people learn to ignore banners.

**The copy, per state.** `trial` names the state and the days left, and turns
`warn` at three days. `past_due` says everything still works, because it does.
Copy that reads like a shutdown makes people stop using a product nothing has
locked.

`suspended` says the data is safe and paying restores access. `cancelled` says
the export window is open, which is the only reason sign-in stays open in that
state at all.

**Two defects this build hit, both worth recording.**

`asyncpg` binds by PYTHON type before the SQL cast runs, so an ISO STRING for a
`TIMESTAMPTZ` is refused. The projection write swallows its exceptions. So the column silently stayed NULL
for ever and the banner rendered nothing, which looks exactly like an
organization with no trial. A test caught it. The logs never would have.

The new columns first shared a select with `slug` and `display_name`. On a box
whose ladder had not reached 199 that raised, the route's broad handler set
`organization = {}`, and every member lost their organization's identity. A
banner's optional data took out the name beside it. The projection is its own
guarded read now, and the row ACCESS is inside the guard, not only the query.

**The R7 fences.** `accountStateBanner.test.ts` pins the copy per state and that
the component never reads an access set. `test_deployment_resolve_cache.py`'s
`TestTheTrialDeadlineIsCached` is R8 on the tenant ladder. The deadline lands,
an absent one stays NULL, a later resolve refreshes it, and an EXPIRED one
still admits. `test_admin_tenancy.py` pins the old-schema degradation.
`test_customer_console_resolve.py` pins the answer's exact key set and the
money line.

**Owner-gated.** Nothing here. The banner is dark by construction on a box whose
resolve flag is off, because there is no registry word to render.

**Non-goals.** No `pending` state. No gate on a cached value. No money on the
resolve answer. No second lifecycle vocabulary on the tenant — the box stores
and applies the capability booleans, and the one word it now holds is for
DISPLAY.

**CP-2f · The Console member-write door — the ONLY way a colleague who was
INVITED (rather than a founder who signed up) reaches the registry.** ◐
**MINTED + BUILT 2026-08-24** *(branch `ws-30-invites`; decision **D50**; the
customer-facing surface + the notification mail are `subscription_console.md`
**SC-2c**)*. **Number:** the auditor proposed "CP-2e" and CP-2e was already
taken by the signup Console-mirror reconciler; **CP-2f is the next free number**,
checked by listing every `CP-*` in this file at build time (R1's habit applied to
ticket ids).

**The gap, measured rather than assumed.** `POST /orgs/provision` writes the
**founder's** `org_membership` row (`main.py`, the `INSERT … 'owner','active'`
inside `provision`) and it is the **only** membership writer in this service.
Nothing else in the tree adds a member to a Console organization. So today, when
an admin invites a colleague through the tenant plane's `POST /admin/members`:

1. the colleague is **invisible to `GET /me/members`** (item (i)'s roster reads
   `store.org_members`, which reads `org_membership`), so the SC-2b manage-seats
   grid cannot show them;
2. **a seat cannot be assigned to them** — `_seat_admin_target` deliberately
   *never mints* and 404s `"no such member in this organization"` for any address
   without a membership row (item (h) clause 4);
3. and — the load-bearing one — **with resolve ARMED their sign-in resolves
   `console-empty`**: `store.deployment_visible_orgs` joins `org_membership`, so
   zero rows come back, `_resolve_for_deployment` returns `{"organizations": []}`,
   `resolve_for_signin` returns outcome iv with `signup_eligible=True`, and CP-2c
   slice 3's limbo branch funnels the person into **creating their own
   organization** rather than joining their employer's. An invite, correctly
   performed, produces a second tenant.

**What lands (the door).** `POST /registry/members`, the **exact sibling of item
(h)'s `POST /registry/seats`** — the same `deployment_or_operator` factory, the
same two-arm shape, the same "the credential chooses the scheme" rule. Not a
second dispatcher, not a new auth scheme.

- **Capability: a FOURTH one, `member_admin`**, beside `resolve`, `provision` and
  `seat_admin`. **Not** a reuse of `seat_admin`: which capability a door demands
  is written at the door, and folding "may create memberships" into "may move
  seats" would silently widen a credential that has already been argued for on a
  narrower basis. Like its two predecessors: **no migration carries the string**
  (`deployment_key.capabilities` is `TEXT[]` with no `CHECK`,
  `006_deployment_key.sql:56`), **no HTTP route issues or edits a key's set**, and
  the enforcement is entirely `deployment_or_operator`. **The door therefore ships
  DARK BY CONSTRUCTION** — no live key carries it until the owner adds it by hand
  (§8 gate 8's capability-growth class).
- **The org is DERIVED, never named (R11).** The deployment arm refuses an
  `org_slug` with a **400, never ignored**, and resolves `(org, actor)` from
  `store.deployment_visible_orgs(deployment_id, actor_email)` — placement ∩
  membership — exactly as `_seat_admin_for_deployment` does. Zero admissible orgs
  ⇒ one **403**, byte-identical whether the actor is unknown, a member only on
  another deployment, or a member of a `deleted` org (CP-2b clause 5's
  no-cross-org-oracle rule). More than one ⇒ **409**, because the chooser is a
  named non-goal. The operator arm NAMES the org, as `POST /billing/seats` does.
- **The derivation is EXTRACTED, not copied.** `_seat_admin_for_deployment` is
  split into `_admin_scheme_context` (the R11 derivation: the `org_slug`
  400, the `actor_email` 400, the 403 and the 409) and a **per-door registry
  gate** applied by each caller. One derivation seam, two door policies stated at
  their doors — the idiom this file already applies to capabilities.
- **The invite door's registry gate is `status = 'active'`, ANY role**, and this
  is a *narrower* claim than item (h)'s `owner|admin`, taken deliberately and for
  a measured reason: **a Console-side `owner|admin` gate would silently re-open
  the exact funnel this ticket closes.** The tenant plane's second admin is a
  Console `member` (the registry role is billing vocabulary, D12, and nothing
  maps tenant roles onto it), so an `owner|admin` gate would 403 their invites —
  best-effort, so nothing surfaces — and every colleague *they* invite would
  resolve `console-empty` into their own new org. The authorising gate for "may
  this person add members" is the tenant plane's `admin:members:invite`; the
  Console's contribution is placement ∩ membership plus *"the actor is really an
  active member of the org they are adding to"*. A `suspended`, `removed` or
  merely `invited` actor is refused.
- **The write:** `store.ensure_identity` (the same global-identity upsert
  provision and resolve use — `email` is `CITEXT`, so case is not a second human)
  then a **create-only** `INSERT INTO org_membership … ON CONFLICT DO NOTHING`
  with `status='invited'`. **`role` is left at the column default `member`** and
  the endpoint takes no `role` field at all: mapping the tenant's `org_role`
  slugs onto the registry's `{owner,admin,member}` would be the second grant
  vocabulary D12 forbids by name, and accepting a role here would let a customer
  admin mint registry admins through an invite. **A conflict changes NOTHING** —
  an `active` member is not demoted to `invited` and a `removed` one is not
  silently resurrected; the response reports `created` and the CURRENT `status`
  so the caller can tell the two apart. *(Residual, named: re-inviting a
  `removed` colleague leaves the Console row `removed`. They still resolve —
  `deployment_visible_orgs` hides an unaccepted invitation only — and they are still
  seat-assignable, so the word is stale rather than load-bearing. A status-write
  door is a separate ticket.)*
- **No seat is burned here.** The membership row is not a seat: **Core-seat burn
  stays at first resolve** (D19.3 / D32.5, `_allocate_member_seat`), unchanged. What
  the row buys is that the seats grid can SEE the person and a *paid* seat can be
  assigned to them before they have ever signed in (D50.2).

**What lands (the promotion, D50.3).** In `_resolve_for_deployment`'s
**single-admissible-org** branch, beside `_allocate_member_seat`, a Console
membership whose status is exactly `invited` is promoted to `active` with
`joined_at = COALESCE(joined_at, now())`. **The guard is structural**: it is the
`AND status = 'invited'` in the UPDATE's own `WHERE`, so `suspended`, `removed`
and `active` are untouched by construction rather than by an `if` a later edit
can widen. **Only the deployment arm** — the operator arm is a staff query about
a named customer, and a staff read must not activate anybody. **Only the
single-org branch** — the multi-org branch deliberately allocates nothing (clause
9) and its resolve REFUSES upstream (`WorkspaceChooserRequired`), so promoting
there would activate a membership for a sign-in that never completed.

**The TENANT half of D50.3 (review-round-1 repair, 2026-08-24).** The registry
promotion alone left the colleague dead-ended at the tenant AccessGate ("Your
account is not active"): flag-OFF access reads `app_user.status == "active"` and
flag-ON's identity leg filters `m.status = 'active'` — both fail closed on
`invited`. `acb_auth.access.promote_invited_member` closes it: called from
exactly ONE site (the gateway's `POST /signin/resolve`, only after
`decision.admit` — the same farmable-surface rule that keeps the resolve itself
off the per-request path), it reads the RLS-EXEMPT identity shadow for this
address's `invited` memberships and, per org, promotes `app_user.status` inside
`tenant_session(org)` (the ONE GUC seam — `app_user` is RLS-forced in
production) and forwards the shadow via the existing `mirror_membership_status`.
Both UPDATEs carry `AND status = 'invited'` in their own `WHERE`; best-effort —
a failed promotion never changes the resolve answer and fails CLOSED. Fence:
`tests/unit/test_invited_member_promotion.py` (R8; guard shown red with
parametrised `suspended`/`removed`/`active` rows, idempotence, both-tables
promotion, never-raises) plus structural pins (the write inside the GUC seam;
the call under `decision.admit`).

**Seat cost, stated honestly (review finding 4).** An invited colleague's first
admitted sign-in burns a Core seat — and with the tenant half above, that seat
now funds a WORKING member (pre-repair it funded a dead end, unnamed). At the
cap the resolve 409s and the shared transaction ROLLS THE PROMOTION BACK — the
colleague stays `invited` and no seat burns; fenced by
`::TestTheCapRollsThePromotionBack` (which also pins the corrected comment
beside the promotion).

**The BACKLOG, named (folded from the parallel PR #74 mint, which measured it in
production).** This door fixes invites from NOW ON. Memberships created BEFORE
it existed are still Console-invisible — measured live 2026-08-23 on the
`hathilabs` org: **2 tenant members, 1 Console seat, zero `/seats/assign` calls
in 24h of gateway logs** — i.e. the seat cap binds only people the Console
knows, and an org that bought N seats can exceed them with pre-CP-2f members.
**CP-2f slice 2 (unbuilt): the backlog sweep** — a reconcile in the CP-2e
reconciler's shape that walks tenant memberships absent from the Console and
mirrors them `invited`/`active` as their `app_user.status` says, idempotent,
operator-triggered. Until it runs, pre-existing members resolve (the gateway
admits from the tenant plane) but hold no registry membership and no seat.

**NO MIGRATION.** `001_customer_console.sql:121-131` already declares
`org_membership.status TEXT NOT NULL DEFAULT 'active' CHECK (status IN
('invited','active','suspended','removed'))` and `role … DEFAULT 'member'`. R1 is
satisfied by not taking a number at all. (The Console ladder did advance to
008 the same day — D49's flat-plan repricing, a value change owned by
`launch_surface.md` — but that number belongs to that decision, not this door.)

**The gateway side.** `gateway/routes/admin/members.py::invite_member` calls the
ONE Console client (`acb_auth.console_resolve.invite_member_on_console`)
**POST-COMMIT**, best-effort, in its own session, exactly as the H6 shadow mirror
two lines above it does — the authoritative `app_user` write stays
byte-identical, and a Console outage can never fail an invite that already
committed. It is the **FOURTH** importer of `console_resolve`, and
`test_console_dependency_boundary.py`'s allow-list grows **three → four**; that
fence firing is the design working. The argument for the fourth entry, written
down as the fence demands: `invite_member_on_console` **allocates no seat** (it
never touches `resolve_for_signin`), the route is **session-email-only** (the
acting admin is `require_admin_user`'s authenticated identity, never the body),
and the org is derived Console-side. What stays forbidden is wiring any of these
functions behind `resolve_access` — six callers, one of them a fan-out over a
room's participants — which is farmable seat burn.

**Done-when (each names its R7 fence; all in
`tests/unit/test_customer_console_member_write.py`, R8 against a real Postgres,
plus the two structural fences named inline).**

1. **The door exists, on the deployment-key scheme, behind `member_admin`.** A
   key holding only `{resolve}` — the column default — gets **403** and a logged
   `deployment_key.capability_refused`; a key holding `{member_admin}` gets in.
   Fence: `::TestTheCapabilityGate`. Red-first by widening the mint's capability
   set / by pointing the door at `SEAT_ADMIN_CAPABILITY`.
2. **The org is never named and never inferred (R11).** A deployment key that
   sends `org_slug` is **400 on shape**, before the value is read. Zero admissible
   orgs is one 403 whose body is byte-identical for *unknown actor* / *member
   elsewhere* / *deleted org*; two admissible orgs is 409. Fence:
   `::TestTheOrgIsDerived`, including the byte-identical assertion across the
   three negatives.
3. **A member is written `invited`, is visible to `GET /me/members`, and is
   seat-assignable.** After one call, `store.org_members` returns the address with
   `status='invited'` and `role='member'`, and `POST /registry/seats` for that
   address **succeeds** where it previously 404'd. Fence:
   `::TestTheInvitedMemberIsVisibleAndSeatable` — the end-to-end proof that the
   three consequences above are closed. Red-first by deleting the INSERT.
4. **No seat is burned by the invite.** `seat_counts.assigned` is unchanged
   across the call; the Core seat still appears only after a resolve. Fence:
   `::TestTheInviteBurnsNoSeat`.
5. **A conflict changes nothing.** Re-inviting an `active` member leaves them
   `active` (`created: false`); re-inviting a `removed` one leaves them `removed`.
   Fence: `::TestTheWriteIsCreateOnly`. Red-first by turning the `DO NOTHING` into
   a `DO UPDATE SET status = 'invited'`, which then demotes an active member.
6. **The actor gate.** An actor whose membership is `suspended` / `removed` /
   `invited` is refused 403; an `active` `member` (not just an admin) succeeds,
   and the reason is written down. Fence: `::TestTheActorMustBeAnActiveMember`.
7. **D50.3 — first resolve promotes `invited` and NOTHING else.** A resolve for
   an `invited` member returns their org (never `{"organizations": []}`) and
   leaves them `active` with `joined_at` stamped; a `suspended` member's status is
   untouched by a resolve and every shipped suspended-refusal test stays green; a
   `removed` member stays `removed`; an `active` member's `joined_at` is not
   re-stamped. Fence: `::TestFirstResolveActivatesTheInvited` +
   `::TestThePromotionIsGuardedToInvited`. Red-first by dropping the
   `AND status = 'invited'` from the UPDATE, which then reactivates a removed
   member on their next sign-in — the whole reason the guard is in the `WHERE`.
8. **Structural: the gateway calls it POST-COMMIT and stays the fourth
   importer.** `tests/unit/test_console_dependency_boundary.py` — the allow-list
   at four, red on a fifth — and `tests/unit/test_invite_console_mirror.py`'s AST
   fence that the call sits **outside** `invite_member`'s `_tenant_session` block,
   plus behavioural tests that an unwired box is a silent no-op and that a Console
   failure never changes the invite's answer.
9. **The suite is named in CI.** `pr-check.yml`'s R8 skip-guard hand-list gains
   this file **in the PR that creates it** (the hand-list went 8 → 9), and
   `::test_this_suite_is_named_in_the_ci_skip_guard` reads the workflow and §7 of
   this file and fails if either entry is ever dropped — the closest a hand-list
   gets to defending itself (CP-9 clause 11's precedent).

**Gates.** 🟢 **AGENT-SAFE — BUILD:** the endpoint, the capability constant, the
derivation split, the store helpers, the promotion, the gateway post-commit call
and every fence, against scratch Postgres, dark. 🔴 **OWNER-GATE — refuse by
name:** granting `member_admin` to a REAL deployment key (§8 gate 8's
capability-growth class; its bare issuance is gate 7) · deploying the Customer
Console anywhere (§8 gate 2, D47) · **inviting a real member into a live
organization** — it writes that org's membership on two planes, §8 gate 4's class
(registered in `work_plan.md` §6). **No new gate number is minted.**

**Non-goals.** Does NOT send mail (that is `subscription_console.md` SC-2c, and
it is a *notification*, D50.1 — no token, ever) · does NOT change the tenant
plane's `app_user` write, which stays byte-identical · does NOT activate the
tenant plane's `app_user.status` — `colleague_onboarding.md` §2 Step 1b is
unchanged and remains N6b's open half, named rather than quietly claimed · does
NOT accept or map a `role` · does NOT alter seat accounting, `_allocate_member_seat`
or D19.3 · does NOT filter `deployment_visible_orgs` on `status` (the recorded
finding at `store.py:720-726` is untouched) · does NOT add a chooser · does NOT
mint a migration.

**CP-2g · Organization offboarding, end to end — MINTED + BUILT 2026-08-24,
REPAIRED the same day, twice (round 1: verify FAIL + adversarial review, 1 P0
· 5 P1 · 2 P2; round 2: the re-verify found `control_audit.actor` still
carrying the acting admin's address — now overwritten with `[purged]`, fenced;
owner directive: "delete organizations … before I do the end-to-end
onboarding").** ◐ **Ships dark** — the tenant half answers 503
until `GATEWAY_OPERATOR_TOKEN` is set on the box and the console env gains
`GATEWAY_INTERNAL_URL` + `GATEWAY_INTERNAL_TOKEN` + the operator token.

**The mailboxes of a purge.** `email_app_master_plan.md` §12.3.13.9.2 (WS-17 EM-G11f1b and
EM-G11f1c) owns the teardown of each mailbox that the member door and the org purge delete.

**What this is.** The lifecycle already ends at `deleted`, reachable only
through `cancelled` (the export window) — `customer_console.lifecycle`'s graph
enforces the doctrine by construction, and `POST /orgs/lifecycle` already walks
it. What did NOT exist was the destruction: `deleted` retained every row on
both planes and pinned the slug forever. CP-2g adds the **purge**, one act,
three layers:

1. **Console `POST /orgs/purge`** (Operator scheme; `{org_slug, confirm}`,
   `confirm` must echo the slug): refuses **409** unless `status='deleted'`
   (the refusal names the cancel→delete→purge path) and **409 for a
   tombstone** (repair: tombstones stay listed at `status='deleted'`, so each
   press used to re-purge them, appending suffixes and audit rows). Deletes
   the personal-data/live-secret/per-org-ops tables (`_ORG_PURGE_DELETES`:
   `seat_assignment`, `member_ai_cap`, `org_membership`, `llm_api_key`,
   `provider_credential`, `org_placement`, `provisioning_run` — the last
   because its `provision:{slug}` idempotency key would re-attribute the old
   org's history to a new org taking the freed slug), **SCRUBS the books it
   keeps** (repair, P1: `usage_event.user_email → NULL`; the email keys
   stripped from `control_audit.detail` — row stays, address goes),
   **tombstone-renames the slug** (`<slug>-purged-<hex6>`), KEEPS the
   registry row and the money (`_ORG_PURGE_KEEPS_TABLES`, incl.
   `discount_code`/`discount_redemption`; `user_identity` kept and NAMED in
   the receipt — global, cross-org), audits `org.purge`, answers the
   N8-style deleted/scrubbed/kept receipt.
2. **Gateway `DELETE /internal/operator/organizations/{slug}?confirm=<slug>`**
   (`gateway/routes/operator.py`; unset operator token ⇒ 503 ship-dark):
   **TWO tokens, always** (repair, the P0): the route is deliberately NOT in
   `PUBLIC_ROUTES`, so the app-level `require_authenticated` consumes
   `Authorization: Bearer <GATEWAY_INTERNAL_TOKEN>` first, and the door then
   demands `X-Operator-Token: <GATEWAY_OPERATOR_TOKEN>`. Neither alone
   reaches the purge — the internal token's unprovisioned-box fallback is
   `LITELLM_MASTER_KEY` (a credential agents hold), and the operator token
   must not bypass ordinary machine auth. The first draft read the operator
   token from `Authorization`, which the app-level gate consumed: the door
   was a shipped no-op, green only against a bare test app — the suite now
   runs against the REAL `gateway.main.app`. The purge itself:
   `acb_auth.offboard.purge_tenant_organization` — **one
   `DELETE FROM organization`** whose `ON DELETE CASCADE` FKs (33 tables
   measured; all 140 in the generated promotion DDL) ARE the purge; slug
   matched **byte-exactly** (repair, P1: `.lower()` made a mixed-case slug a
   silent no-op); rowcount-0 answers `already_absent`, never "deleted: 0".
   `user_identity` survives (global; the org-less D51 chooser is exactly the
   after-state), `auth_email_otp_token` expires on its own. ⚠️ The `crm_*`
   `organization_id` references `crm_organizations` (a CRM company), NOT the
   tenant — named (`_NOT_TENANT_SCOPED`) and fenced.
3. **Operator console**: the lifecycle panel gains the cancel/delete edges
   (graph-mirrored in `lifecycleActions`, each with its own confirm copy),
   and `deleted` renders the **DangerPanel** (never for a tombstone) —
   type-the-slug to arm, then `POST /api/operator/purge`, which runs
   **authority check (Console list, must be `deleted`) → tenant purge →
   registry purge** in that order, because the registry purge renames the
   slug the gateway door is addressed by. **`already_absent` is NOT success**
   (repair, P1): it is either the legitimate retry or "this console points at
   the wrong box", and finishing the registry half in the second case
   destroys the `org_placement` record of where the data lives — the BFF
   answers 409 `needs_accept_absent` and the UI makes a human choose before
   re-posting with `accept_absent`. The **receipt is rendered**, not
   collapsed to "✓ Done" (repair, P2 — the counts are the only visible
   difference between a purge and a no-op). **Tombstones leave the roster**
   (follow-up, owner question 2026-08-24): a purged org is bookkeeping, not
   a customer, so `partitionRoster` moves tombstone slugs out of the
   customer table and the headline counts into a collapsed "purged
   organizations" section — while an un-purged `deleted` org STAYS listed,
   because its detail page carries the DangerPanel. Fenced in
   `format.test.ts`.

⚠️ **The honest boundary** (repair, P1 — the first confirm dialog promised
"everything"): ~119 of ~155 tenant tables carry no `organization_id` and no
FK path to `organization` — the un-threaded MT-1j remainder (chat, email,
WhatsApp, meetings, GTD, apps, workflows, CRM). Their rows are not
attributable to a tenant, so no per-tenant delete can exist for them until
threading lands (deleting by member email would be wrong: an address can
belong to a future org). The operator-facing copy now states this;
`offboard.py`'s docstring carries the measurement; WS-29's H2 row is the
standing owner of the gap. **Known limitation, recorded:** when the tenant
half succeeds and the registry half then fails, the only durable record of
the destruction is the gateway's `tenant_org_purged` log line — the tenant
audit trail is itself cascade-deleted, and `org.purge` is only written when
the registry half runs.

**Done-when (all built + repaired; each names its fence).** (1) Purge refused
outside `deleted` (the refusal teaches the path) and refused on a tombstone —
`test_org_purge_console.py::TestTheGuards` / `::test_a_tombstone_is_refused…`
(R8, real Console Postgres). (2) Personal data gone, the kept books lose
their addresses (usage emails NULL, audit detail keys stripped — rows stay),
slug freed — provisioning the same slug again mints a NEW org —
`::TestThePurge`. (2a) Every org-scoped Console table is deleted or kept BY
NAME — `::TestTheClassificationCannotGoStale` (DELETES ∪ KEEPS_TABLES
re-derived from information_schema; a new table in neither list is red).
(3) The tenant plane dies whole and the NEIGHBOUR org survives whole;
identity survives; `already_absent` retry arm — `test_org_purge_tenant.py`
(R8, real tenant Postgres). (4) Every `organization_id` column either
cascades to `organization` or is the named CRM exclusion —
`::TestTheExclusionCannotGoStale` (goes red the day CRM threading lands, on
purpose). (5) The two-token ladder ON THE REAL `gateway.main.app` — door
mounted and reachable; no app-level bearer ⇒ the gateway refuses first;
internal token alone ⇒ 401 at the door; operator token unset ⇒ 503; confirm
mismatch ⇒ 400; failure ⇒ 502 carrying the cause; every refusal before the
purge runs — `test_operator_door.py`. (6) The BFF order, the confirmation
protocol, and the `needs_accept_absent` stop — `purge/route.test.ts` (vitest;
now IN CI via the new `frontend-operator` job). (7) All three gateway-side
credentials stay server-side, one file — `console.test.ts`'s widened
credential scan. (8) The unbound tenant-discovery read is DECLARED —
`test_db_engine_seam.py::_FACTORY_OPEN_ALLOW` gains `offboard.py` (and
repairs the stale `access.py` entry the D50 promotion left behind).

**Gates.** 🟢 **AGENT-SAFE — BUILD:** everything above, dark, against scratch.
🔴 **OWNER-GATE — refuse by name:** setting `GATEWAY_OPERATOR_TOKEN` /
`GATEWAY_INTERNAL_URL` / `GATEWAY_INTERNAL_TOKEN` on a live box (§8 env
class) · **running the purge against a real organization** — it is the §6
"production one-off" class made into a button; the operator console's typed
confirmation exists precisely so the OWNER is the one pressing it. Deploy
note (review P1): `api.metorite.com` proxies every path to the gateway, so
arming the door on a box must be paired with a Caddy `/internal/*` block —
the door then exists only on loopback, and the two tokens are defence in
depth rather than the only wall.

**Non-goals.** No customer-side self-delete (an org admin cannot destroy the
org from inside the product) · no export bundle (the window keeps sign-in
alive. A one-click export is future work) · ~~no per-member operator delete —
member offboarding/purge stays the customer admin's door
(`colleague_onboarding.md` N8), deliberately~~ · no backup/restore integration:
a purge is forward-only, like every act on this platform (R6).

**Amended 2026-10-15 (owner request in chat).** The owner asked: "give
ability for operator (backend) and admins to remove/delete a person who's
invited/logged in". That request overrides the per-member non-goal above.
**BUILT on branch `member-remove` (2026-10-15): the backend, the operator
console surface and the control-plane roster change.**

**The operator BFF, `POST /api/operator/members/remove`.** The body is
`{org_slug, email, mode, confirm}`, and `confirm` must equal the email.

- The route checks the tenant door first. If the door is not configured, it
  answers 503 and changes nothing.
- The rank comes from the Console session. Remove needs EDITOR. Purge needs
  ADMIN and an open elevation window.
- The tenant act runs before the Console act, because the tenant act takes
  the access away. An `already_absent` answer counts as success.
- The route relays a tenant refusal with its own status and
  `refused_by: "tenant"`.
- The Console half runs last. If the Console gives no answer, or a 5xx, the
  route answers 502 and the caller can retry. The route relays a Console
  4xx with its own status.

**The control plane.** The organisation roster gains "Revoke invite" for an
invited member, and a "Removed" filter that shows removed members.

**Frontend fences.** `operator_console/.../members/remove/route.test.ts`,
`lib/memberRemove.test.ts` and `lib/tenantDoor.test.ts`. In the control plane,
`settings/organization/lib/rosterView.test.ts`.

- The gateway door is `DELETE /internal/operator/organizations/{slug}/members/{email}`.
  It takes `?mode=remove|purge&confirm=<email>`, and `remove` is the default.
  It uses the two tokens of the org purge. `confirm` must equal the email
  verbatim, or the door answers 400. An unknown mode is 400, and an unknown
  slug is 404.
- An absent member gets 200 `{"already_absent": true, "email": ...}`. The
  last owner gets 409. Remove answers
  `{"status": "removed", "email", "tree_projects"}`, and purge answers the
  admin purge shape.
- The door runs the same in-transaction body as the admin routes:
  `members.remove_member_rows` and `members.purge_member_rows`. It does not
  call the Console. The operator BFF calls the Console itself.
- The Console door is `POST /registry/members/remove`. It uses the
  `member_admin` capability and both arms of `_admin_scheme_context`. It sets
  the membership to `removed` and releases every live seat. It never mints an
  identity: an unknown person gets 200 `{"found": false}`.
- The Console door refuses a self-removal on the deployment arm (409). It
  hands ownership on when the target is the last active registry owner (see
  P1-b below). A `deleted` org gets 403. The operator matrix row is EDITOR.
- Every answer of the Console door carries `owner_transferred_to`: the new
  owner's email, or null. The `member.remove` audit payload carries it too.
- The admin Remove and Purge routes now mirror onto the Console door after the
  commit, as best-effort. The deployment resolve writes no seat for a
  `removed` or `suspended` membership.
- Fences: `test_operator_door.py`, `test_admin_member_offboarding.py` and
  `test_admin_member_purge.py`. Also `test_customer_console_member_write.py`
  (R8) and `test_operator_role_matrix_source.py`.

**Review round 1, P1-a — FIXED.** A re-invite after a removal left the
registry row `removed` for good. The tenant upsert (`_PROVISION_MEMBER_SQL`)
moves `removed` to `invited`, but `store.add_invited_member` did nothing on a
conflict. The person then signed in, the resolve wrote no seat, and they
worked with no bill.

The fix: the Console invite door now applies the tenant rule. Its
conflict arm moves `removed` to `invited` and keeps the role. With
`CUSTOMER_CONSOLE_RETURN_AS_MEMBER` on (task 7134, off by default), it sets the
role to `member`, so a removed person comes back as a plain member. The audit row
`member.add` then holds the old role, and an operator can make the person an owner
again with `POST /registry/members/make-owner`. The invitation does not
change `active` or `suspended`. The first sign-in activates the row and
allocates the seat. The invite mirror in the gateway logs
`member_invite_console_status_mismatch` when the Console keeps a status other
than `invited` or `active`. Fence:
`TestRemoveThenReInviteIsBilledAgain` (R8).

**Review round 1, P1-b — FIXED (owner decision 2026-10-15, in chat: "Acting
admin inherits").** On that date, only `provision` wrote `org_membership.role`, so the
founder is the only registry owner. The door used to refuse to remove the
founder for good. A registry with no owner is not an option either, because
the seat-admin doors (`/registry/seats`, `/registry/seats/release` and
`/registry/seats/overview`) admit only an active `owner` or `admin`.

The rule as built:

- A transfer happens ONLY when the target is the last active registry owner.
  In the same transaction, the door makes one active member the `owner`
  (`store.make_owner`), and then it removes the target.
- Deployment arm, the admin path through the gateway mirror: the heir is
  `new_owner_email` if the body names one, else the ACTOR. The actor is
  already an active member, and the self-removal 409 keeps them off the
  target.
- Operator arm: `new_owner_email` is required for this case. Without it the
  door answers 409, and the detail says to name a new owner.
- On both arms, a named heir must be an ACTIVE member of the org and not the
  target. Otherwise the door answers 400 and writes nothing.
- When the target is NOT the last active owner, the door IGNORES
  `new_owner_email` and answers `owner_transferred_to: null`. The door does
  not refuse it, because the operator BFF acts on the tenant plane first. A
  400 after that act would leave the planes in disagreement.
- The row keeps its `role` while it is `removed`. `store.deployment_placed_orgs` now
  returns one row for each org and puts the active owner first, because an
  org can hold two `owner` rows after a transfer.
- The gateway needs no new call: its mirror is the deployment arm, so the
  acting admin inherits. It logs `member_remove_console_owner_transferred`.
- Fence: `TestTheLastOwnerIsHandedOn` (R8). Its tests also prove that the
  heir can open `/registry/seats/overview`.

**BUILT on branch `aroh-seat-6348` (2026-12-16, task 6348): "Assign seat" makes the person a member on
Aroh, and the operator door has an act list.** Ishaan seated a person on an
Aroh company on 2026-12-15. The Console wrote the seat, and the person still
saw the no-company screen. A seat is not a membership.

- The gateway door `POST /internal/operator/organizations/{slug}/members` is
  the fifth act. It takes the two tokens of the purge. The org comes from
  the path slug. The body holds only `email` and `display_name`, and other
  fields get 422.
- The door writes through `provision_member`, with the `member` role and the
  `active` status. An `active` member gets `already_member` and no write. A
  `removed` or `suspended` member gets 409 and no write.
- The operator BFF `POST /api/operator/seats` does three steps on the Aroh
  brand for the Core plan. First the Console seat, then the gateway door,
  then `POST /registry/members`. On Metorite, and for another plan, it writes
  the seat only.
- The BFF gives a seat back only after a clear 4xx from the door, and only
  when the Console said `allocated`. After a 5xx or no answer, it tries one
  more time, and then the seat stays.
- `GATEWAY_OPERATOR_ACTS` names the acts that one box allows. Unset allows
  every act, so Metorite does not change. The Aroh template leaves out
  `purge`, and the door then answers 403 for it.
- `POST /billing/seats` now takes `lock_seat_capacity` before the count. It
  answers `seat: "allocated"` or `seat: "already_held"`, and a repeat writes
  no audit row.
- Fences: `test_operator_member_add.py` (R8),
  `test_customer_console_operator_seat_6348.py` (R8),
  `seats/route.test.ts` and `lib/seatAssign.test.ts`.

**BUILT on branch `aroh-make-owner` (2026-12-22, task 6438, AROH-OPS): "Make
owner" on People & seats.** An operator makes one member of an Aroh company an
owner, on the Console and in the app. The act adds an owner. It never demotes
or removes anybody.

- The Console door `POST /registry/members/make-owner` takes `{org_slug,
  member_email}`, and other fields get 422. It is operator only, at EDITOR
  with no window. It takes `lock_org_owners` first, then calls
  `store.make_owner`. A person who is not an active or invited member gets
  409. A repeat answers `changed: false` and writes no audit row. A change
  writes one `member.make_owner` row that names the operator.
- The gateway door `POST /internal/operator/organizations/{slug}/members/
  {email}/make-owner` is the sixth act, `member_make_owner`. It adds `owner`
  to the roles the member holds, through `resolve_assignable_roles` and
  `set_roles`. An unknown address is 404, and a removed or suspended member
  is 409.
- The act is OPT-IN. An unset `GATEWAY_OPERATOR_ACTS` keeps it off, so
  Metorite does not change. A box must name `member_make_owner` in the list.
- The gateway door has a check mode, `?check=true`. It has the same gate and
  the same member rules, and it writes no role and no audit entry.
- The operator BFF `POST /api/operator/members/make-owner` runs on the Aroh
  brand only. It checks EDITOR, then asks the gateway check. A refusal of
  the check stops the act, and neither plane changes. Then it writes the
  Console, then the app, and the roster names both results.
- When the app write fails after the Console write, the answer carries
  `split: true`. The roster keeps the button on that row until a press
  succeeds.
- Fences: `test_customer_console_member_write.py` `TestTheMakeOwnerDoor` (R8),
  `test_operator_make_owner.py` (R8), `members/make-owner/route.test.ts` and
  `lib/makeOwner.test.ts`.

**BUILT, dark, on branch `sgn-4b-console-join` (2026-12-27, task 6945, SGN-4b):
the join by domain.** A person whose address has the domain of a company
presses Join. Nobody invited that person, so no acting admin exists, and the
add door cannot derive the org. `signin_and_joining.md` §4.4 owns the join.
This block owns the Console door.

*The exception to R11.* The owner approved it on 2026-12-27, on task 6610.
Under this one door, a deployment key names the org. Three bounds hold it:

- The org must be placed NOW on the box of the key.
- The key must hold the capability `domain_join`, the tenth. The owner adds it
  by hand on each box (§8 gate 8). No script and no env template names it.
- The gateway takes the org from its own list of companies, and the address
  from the session. The browser asserts neither one.

*The door.* `POST /registry/members/domain-join` takes `{org_slug,
member_email}`. Another field gets 422. An operator credential gets 403.

| Answer | When | What it writes |
|---|---|---|
| 200 `added`, status `invited` | The org has no row for the person | The row, with the role `member` and no seat, and one audit row |
| 200 `already`, status `invited` or `active` | The org has the person already | Nothing |
| 409, reason `member_removed` or `member_suspended` | An admin took the person out, with or without a plus tag | Nothing. The join never moves the row back |
| 403, reason `org_locked` | The lifecycle state locks seat writes | Nothing |
| 404, reason `unknown_org` | The org is unknown, or it is on another box | Nothing. The two cases have one answer |

- The write is `store.add_invited_member(reinstate=False)`. The invite door
  keeps `reinstate=True`, because there an admin takes the person back.
- 🔴 **`already` with `active` is not a yes for a person who has no tenant
  row.** An admin can purge a person while the Console does not answer. The
  Console then still says `active`. The caller refuses that person, or it sends
  them to an admin.
- A plus tag does not get round a removal. `ada+1@` and `ada@` are one mailbox.
  An exact row of the joiner wins. An address that starts with `+` matches only
  itself.
- Nothing on the Console writes `suspended` to a member today. A suspend of a
  person stays on the tenant plane. So `member_suspended` is a guard for later.
- The audit row is `member.domain_join`. Its actor is the joiner, and never
  `operator`. It commits in the transaction of the write.
- The client is `console_resolve.join_by_domain_on_console`. It returns
  `added`, `already`, `refused` or `unavailable`, and it never raises. Its one
  caller is `acb_auth/domain_join.tell_console` (SGN-4c).
- The client reports `unknown_org` as `unavailable`. A sign-up during a Console
  outage reaches the Console later, so a later press can pass.
- The Console slug and the tenant slug can differ. Only
  `org_aliases.console_slug_for_org` translates them. When no slug is safe, the
  client sends nothing. It trusts equal slugs, so the caller first requires
  `console_mirrored_at` or an alias.
- Fences: `test_console_domain_join_r8.py` (R8) and
  `test_console_domain_join.py`.

**CP-2d · Passwordless email OTP via Resend — MINTED + SLICE 1 BUILT 2026-08-22,
SLICE 2 BUILT 2026-08-23, SLICE 2 REPAIRED (review rounds 1 and 2) 2026-08-23
(owner directive, D46.3).** ◐ **Both slices ship DARK —
the flag and the key are unset everywhere — but the flag now ARMS the feature
rather than being inert.** *(Owner's words
2026-08-19: "Eventually, we should also have a two-factor authentication and
email OTP system set up. Not made it by MVP, but documented for eventual build
up." Dispatched 2026-08-22 as the email-OTP half; TOTP/passkey step-up stays
deferred — see anti-scope.)*

**What this slice IS.** A **passwordless email one-time-code** sign-in provider:
the person enters an address, Resend emails a 6-digit numeric code, and the code
round-trip verifies email ownership (the anti-spam gate). Identity stays
IdP-attested for OAuth; this adds a **non-OAuth** identity path — and it does so
by riding the **ONE** Auth.js v5 NextAuth session (`workbench/control_plane/src/
auth.ts`), never a parallel auth/session store. **OTP, not magic-link** (owner's
ask): Auth.js's built-in `Resend` provider is magic-link by default, and the two
overrides `generateVerificationToken` (→ `generateOtp`, a crypto-strong 6-digit
code) and `sendVerificationRequest` (→ emails THAT code) turn it into numeric OTP
without leaving the one provider mechanism.

**Where it lands.** The framework-free pure half — code generator, message, the
Resend transport (injectable so tests never touch the network), and the config
gate — is `workbench/control_plane/src/lib/emailOtp.ts`. The Auth.js wiring is a
conditional block in `auth.ts` mirroring the Google `if (process.env.
AUTH_GOOGLE_ID)` idiom. The surface reuses the ONE provider-rendering seam:
`authPosture.ts::configuredProviders` gains a `resend` entry (`kind:"email"`)
when configured, and `signin/SignInForm.tsx` renders an email field for the
email-kind provider through the shared `Input` primitive. Slice 1 took **zero
migrations**; **slice 2 takes exactly one** (tenant-plane **186**,
`auth_email_otp_token`, RLS-EXEMPT — clauses 7 and 8) and still adds **no new
engine, no DB driver in the Next tier and no Redis site** (R5, clause 6): the
Next-side adapter is a thin object over new gateway routes, and the gateway
reaches the row through the existing unbound `get_session_factory()` idiom.

**Flag: `EMAIL_OTP_ENABLED`** — minted here (existed nowhere, verified);
default unset = OFF; the exact-string-`"true"` idiom of `auth.ts:163`, never
truthiness. `EMAIL_OTP_FROM` optionally overrides the verified sender.

🛑 **The flag alone does NOT register the provider — and that is a safety
requirement, not a nicety** *(hardening from the CP-2d review, 2026-08-22)*. An
Auth.js email provider registered **without a database adapter** makes
`@auth/core`'s `assertConfig` return **`MissingAdapter`** on **every**
`/api/auth/*` request — so it **500s ALL sign-in, Google and Microsoft
included**, not merely OTP. Gating registration on `EMAIL_OTP_ENABLED` alone
would make one documented owner flag a **site-wide auth outage**. So the real
gate is `isEmailOtpProviderReady` = env configured (`EMAIL_OTP_ENABLED ===
"true"` **AND** `RESEND_API_KEY`) **AND** `EMAIL_OTP_ADAPTER_READY` — a single
module constant, `false` until slice-2 wires the adapter. It is read by both
`auth.ts` (the provider) and `configuredProviders` (the button), so a half-armed
flag (key set, adapter absent) registers **nothing**: no provider, no button, no
`MissingAdapter`, no outage, `/api/auth/providers` unchanged, byte-identical to
today. `isEmailOtpConfigured` (the env half) stays separate and fully tested.

**Done when** *(each clause names its fence; the fences that CAN run do, in this
tree's node-env vitest — the framework-bound ones are source-regex + a review
note, the `signin.test.ts:38-45` reason)*:

1. ✅ **MET 2026-08-22.** Flag off OR key absent ⇒ the provider is NOT
   registered and the sign-in surface offers no email option — byte-identical to
   pre-CP-2d. Fence: `src/lib/emailOtp.test.ts` — the EXECUTED gate matrix
   (`isEmailOtpConfigured` off unless flag `=== "true"` **and** key present; every
   truthy-string reading of the flag stays OFF) and the seam proof
   (`configuredProviders` yields no `resend` entry until configured), shown
   red-first by mutating the gate to truthiness. The RUNTIME "`/api/auth/
   providers` unchanged" is the source guard in `signin.test.ts`
   (*"registers the Resend provider ONLY under the isEmailOtpProviderReady gate"*)
   plus the reviewer's manual gate (next-auth cannot load here).
1a. ✅ **MET 2026-08-22 (hardening — the flag cannot cause a site-wide auth
   DoS).** Even with `EMAIL_OTP_ENABLED=true` **and** `RESEND_API_KEY` set, the
   provider is NOT registered and the button does NOT appear while the adapter is
   unwired (`EMAIL_OTP_ADAPTER_READY === false`, today) — so flipping the flag
   before slice-2 is inert, never `MissingAdapter`. Fence:
   `src/lib/emailOtp.test.ts` — *"the adapter guard makes the flag
   un-footgun-able"* (env configured ⇒ `isEmailOtpConfigured` true but
   `isEmailOtpProviderReady` false and `configuredProviders` has no `resend`
   entry; the combined gate is exactly env-AND-adapter). Removing the
   `&& adapterReady` term from either gate turns it RED.
2. ✅ **MET 2026-08-22.** The provider only admits a **verified** email: the
   recipient is Auth.js's resolved `identifier` and the session email is the
   verified `user.email` (jwt callback), never a request body field (R11).
   Fence: `signin.test.ts` — *"takes the verified email from Auth.js, never from
   request input (R11)"*.
3. ✅ **MET 2026-08-22.** No parallel session/auth path: the provider rides the
   single `NextAuth({…})` config with the JWT strategy unchanged, and is the
   Auth.js email provider, not a hand-rolled `Credentials` door. Fence:
   `signin.test.ts` — *"rides the ONE NextAuth session"* + *"uses the Auth.js
   email provider, never a hand-rolled credentials path"*.
4. ✅ **MET 2026-08-22.** The sender is **Resend** and is never invoked over the
   network in tests (injected + mocked); a non-2xx from Resend fails **CLOSED**
   (throws, so a sign-in cannot silently appear to succeed). Fence:
   `emailOtp.test.ts` — the fake-`fetch` transport assertions and the 422
   fail-closed case.
5. ✅ **MET 2026-08-22.** The Resend key never reaches the browser tier: the
   surface derives from the seam props, and neither `signin/page.tsx` nor
   `SignInForm.tsx` reads `RESEND_API_KEY`/`EMAIL_OTP_ENABLED`. Fence:
   `signin.test.ts` — *"keeps the Resend key out of the browser tier"*.

---

**SLICE 2 — arming OTP.** *(Clauses 6–16, authored 2026-08-23 from the owner's
three answers B1/B2/B3 and the dispatch audit's rulings H-A…H-F; the slice was
NO-GO before them purely because it had no testable acceptance.)* Slice 2 is
what makes `EMAIL_OTP_ENABLED` mean something: the Auth.js **database adapter**,
the **rate limiter** that is the only defence a 6-digit code has, the
**code-entry page**, and the flip of `EMAIL_OTP_ADAPTER_READY` to `true` — all in
one change, because any subset of them is either inert or unsafe.

6. ✅ **MET 2026-08-23 — no database in the Next tier (R5, ruling H-A).** The
   adapter is a **thin custom object** whose persisting methods call new gateway
   BFF-internal routes; the control plane gains **no** `pg` / `postgres` /
   `@auth/*-adapter` dependency and opens no connection. It reaches the gateway
   through the ONE existing seam (`lib/gateway.ts::headersActingAs`,
   `gateway.ts:137`) and mints no second copy of the internal bearer.
   ⚠️ **The object lives in TWO files, and the split is load-bearing** *(repair
   round 1, finding P0)*: its **behaviour** — the method set and what each method
   answers — is `src/lib/emailOtp.ts::emailOtpAdapterOver(call)`, parameterised
   by the one outbound call, because that module is framework-free and therefore
   **executable** in this tree's node-env vitest; `src/lib/emailOtpAdapter.ts` is
   reduced to building that call out of `headersActingAs` and is the file the
   bearer sweeps scan. The reason is finding P0 itself: the adapter's shape had
   been argued in a docstring, the docstring was wrong, and no source-regex could
   have seen it. This is the same seam, moved so it can be tested — never a
   second one. Fences (**R7, the fence this rule did not have**):
   `src/lib/emailOtpAdapter.test.ts` — an EXECUTED scan of `package.json` for a
   pg/postgres/adapter dependency in either dependency block, an EXECUTED scan of
   every file under `src/` for a `pg`/`postgres` import, a pin that the pure half
   stays framework-free (a value import of `lib/gateway.ts` there would silently
   stop every executed fence from running), and a source pin that the adapter's
   only outbound call goes through `headersActingAs` and names no token env var
   of its own. ⚠️ **The second half of that double-fence did not exist until the
   repair** *(finding F1)*: both docstrings claimed `gateway.test.ts`'s bearer
   sweep covered this module, and it did not — `NON_ROUTE_GATEWAY_CALLERS` was
   pinned to `auth.ts` and `proxy.ts` with an exact-length assertion. The sweep
   now names `src/lib/emailOtpAdapter.ts` and pins the length at
   `ROUTES.length + 3`.
7. ✅ **MET 2026-08-23 — the token lives on the TENANT plane and is RLS-EXEMPT
   (owner answer B1, ruling H-B).** ⚠️ **This corrects a recorded defect in this
   ticket**: the slice-1 text said the table would be *"tenant-scoped by R5"*,
   and that is **wrong and would have bricked OTP on the day it shipped**. The
   row is minted **before any session exists**, for an address that may belong to
   no organization at all (the `console-empty` signup funnel is the whole reason
   the address is being verified), so there is no `organization_id` to stamp and
   an org-scoped policy would make every verification read return zero rows under
   H3's now-LIVE phase-4 RLS. R5(a)'s exempt-identity-table permission is the
   applicable clause — the same one `user_identity` and `org_membership` sit
   under. Migration **186** (`infra/postgres/186_auth_email_otp_token.sql`, the
   next free number taken at build time and re-checked at merge, **R1**) creates
   `auth_email_otp_token`, and the table joins `gen_tenant_migration.EXEMPT` with
   the reason *"belongs to an email, minted pre-session; no organization_id exists
   to stamp"*. *(Repair round 1 added a nullable `reserved_at` to the same
   migration — the send-slot claim of clause 11 — with an
   `ALTER TABLE … ADD COLUMN IF NOT EXISTS` beside the idempotent create, so a
   box that already applied the first cut of 186 gets the column on the next
   ladder replay. 186 was and remains the next free number; **max is still 185**
   elsewhere, re-checked 2026-08-23.)* Fences:
   `tests/unit/test_tenant_coverage.py` (source gate + the
   exemption-reason and exemption-count tripwires) and
   `tests/unit/test_tenancy_boundary.py` (the partition assertions, which read the
   same map).
8. ✅ **MET 2026-08-23 — the name is PREFIXED and the migration fails LOUDLY on a
   clash (ruling H-C).** The table is `auth_email_otp_token`, **never** a bare
   Auth.js-conventional `verification_token`: the staging box's database also
   carries Langfuse's schema, the collision is real, and
   `CREATE TABLE IF NOT EXISTS` on a colliding name is a **silent no-op** that
   leaves the adapter writing into somebody else's table. 186 therefore opens with
   a `DO` block that raises when a relation of that name exists without this
   migration's own column set, and only then runs the idempotent create. Fence:
   `tests/unit/test_email_otp_token.py::TestTheMigrationRefusesAForeignTable`
   (R8 — it plants a foreign `auth_email_otp_token` on a scratch database and
   asserts the migration RAISES, shown red by removing the guard).
9. ✅ **MET 2026-08-23 — the session strategy is PINNED in the same change that
   passes an adapter (ruling H-D).** `NextAuth({ … })` now carries an explicit
   `session: { strategy: "jwt" }`. Without it `@auth/core@0.41.2` (`lib/init.js:74`)
   derives `strategy: config.adapter ? "database" : "jwt"`, so merely *passing* an
   adapter silently converts the whole product — Google and Microsoft included —
   to **database sessions**, and `assertConfig` does **not** catch it (with an
   email provider present it demands only the three `emailMethods`, never the ten
   `sessionMethods`). The failure would therefore be a runtime `createSession is
   not a function` on every sign-in, not a config error. Fence: `signin.test.ts` —
   *"pins the jwt session strategy in the same config that takes an adapter"*,
   which reds **both** ways (adapter present without the pin, and the pin
   removed).
10. ✅ **MET 2026-08-23 (REWRITTEN in repair round 1) — the adapter is
   STATELESS-TRANSPARENT and implements every method the pinned
   `@auth/core@0.41.2` can invoke under this configuration (ruling H-E).**

   🛑 **What this clause said before, and why it was a site-wide outage waiting
   on a flag flip (finding P0).** It claimed a MINIMAL five-method set —
   `createVerificationToken`, `useVerificationToken`, `getUserByEmail`,
   `getUser`, `updateUser` — on the premise that *"`createUser`, `linkAccount`
   and `getUserByAccount` are reachable only from the `!useJwtSession` branches
   or from the webauthn/oauth arms, none of which this configuration can enter."*
   **That premise is false**, and it was fenced INTO place by an assertion that
   the adapter must *not* declare `getUserByAccount`:

   - `lib/actions/callback/index.js:56-62` destructures and calls
     `getUserByAccount` on **every** OAuth callback the moment an adapter is
     present. Missing method ⇒ `TypeError` ⇒ `CallbackRouteError` on every Google
     and Microsoft sign-in — not merely OTP — from the instant the owner sets
     `EMAIL_OTP_ENABLED=true`. `handle-login.js:175-178` calls it a second time.
   - Worse, adding that one method would not have fixed it. With
     `getUserByAccount` answering null, `handle-login.js:231-250` consults
     `getUserByEmail(profile.email)` — and the old adapter's `getUserByEmail` was
     deliberately **total** (it never returned null). A truthy answer there with
     no `allowDangerousEmailAccountLinking` is **`OAuthAccountNotLinked`**, so
     Google would still have been refused, and the "totality" the clause called
     load-bearing was the thing doing the refusing.

   **What it is now.** With the adapter present, behaviour must equal behaviour
   with **no adapter at all**, plus a verification-token store for the email arm
   — because the adapter is passed to the ONE `NextAuth` config that also serves
   Google and Microsoft. So the user-side methods are stateless and honest:
   `getUserByEmail` · `getUserByAccount` · `getUser` answer **null** (there is no
   user store to look in), and `createUser` · `updateUser` · `linkAccount`
   **echo** what they are handed and persist nothing. Walked against the pinned
   source under `jwt` that reproduces the adapter-less path exactly: on the OAuth
   arm `createUser` echoes `userFromProvider` (name and image intact, so
   `session.user.name` and CP-2b's `display_name` are unchanged); on the email
   arm `getUserByEmail`'s null is what makes `index.js:156-160` derive
   `{ id: randomUUID(), email: identifier }`, which `createUser` then echoes, so
   the verified address still reaches the `jwt` callback. The one measurable
   difference is `isNewUser`, `true` where the adapter-less path left it
   `undefined` — read by nothing here (no `events`, no `pages.newUser`, and the
   `jwt` callback ignores `trigger`).

   Session methods (`createSession`, `getSessionAndUser`, `deleteSession`) and
   `createAuthenticator` stay absent, but on a checked basis rather than an
   asserted one: the pinned source shows every call site of the first three
   behind a `useJwtSession` guard and the fourth inside the webauthn arm, and no
   webauthn provider is registered.

   ⚠️ **The adapter persists NO user rows and that is the design**: identity in
   this product is the tenant plane's (`app_user`/`user_identity`, reached
   through CP-2b's resolve), and an Auth.js `users`/`accounts`/`sessions` table
   set would be the second identity store root `CLAUDE.md` §5 forbids by name.
   ⚠️ **The database never holds the raw code**:
   `lib/actions/signin/send-token.js` stores `createHash(`${token}${secret}`)` —
   a SHA-256 of the code salted with `AUTH_SECRET` — so a database reader cannot
   sign in, and **the rate limiter of clause 11 is the whole defence against
   guessing**.

   Fences, and the shape of them is the lesson: **(a)** `emailOtpAdapter.test.ts`
   derives the reachable set FROM `node_modules/@auth/core` — it enumerates every
   adapter method the three reachable arm files name (by call or by
   destructuring), subtracts only those whose guard it also asserts by regex,
   and requires the object's own `Object.keys` to equal the remainder; it
   additionally pins the FILE LIST in `@auth/core` that mentions the adapter at
   all, so a version bump that adds a call site in a new file reds before any of
   the reasoning is trusted, and it re-asserts the premises (`jwt` pinned, no
   webauthn provider, no `allowDangerousEmailAccountLinking`).
   **(b)** `emailOtp.test.ts` **replays both arms** — transcribed line-by-line
   from `callback/index.js` and `handle-login.js` with citations, raising a
   `TypeError` for a missing method exactly as the destructure-then-call does —
   against the real object, and asserts a Google callback completes with the
   provider's user, that `getUserByEmail` never answers on the OAuth arm, that
   the email arm still yields the derived user through `createUser`, and that a
   full replay of both arms touches only the consume route. The old
   `not.toContain("getUserByAccount")` assertion is **deleted**: it forbade the
   fix.

   ⚠️ **The `updateUser` trap is fenced STRUCTURALLY since repair round 2**
   *(2026-08-23)*. `updateUser` is a deliberate echo and is only safe because
   `handle-login.js:68` reaches it *exclusively* when `getUserByEmail` answers —
   `@auth/core` calls it with `{ id, emailVerified }` alone, so a reachable one
   returns a user with **no address** and the session comes out **anonymous**.
   The fence for that coupling was a value check: `getUserByEmail` returns null
   for three literal addresses. A store-backed lookup that simply *missed* on
   those three would have stayed green while the trap was armed. The
   implementation is now the exported constant `NO_STORED_USER` and the adapter
   assembles it **by reference**, so `emailOtp.test.ts` identity-compares the two
   (`expect(adapter.getUserByEmail).toBe(NO_STORED_USER)`) and **any** change
   away from constant-null reds — including a behaviourally identical inline
   rewrite (measured red 2026-08-23), which is the point: the property is the
   shape, not the answer. The value assertions and the echo's address-less
   consequence are asserted beside it.
11. ✅ **MET 2026-08-23 — the rate limit is SERVER-SIDE in the gateway, with the
   owner's numbers (owner answer B3, ruling H-F).** Enforcement is in the gateway
   routes, **never** page-level: the Auth.js callback URL
   (`/api/auth/callback/resend?token=…&email=…`) is directly reachable by anyone,
   so a limiter on the entry page limits nothing. The numbers, all per
   **identifier**: **5 verification attempts per 10-minute window**; on exhaustion
   the outstanding token is **invalidated** *and* further attempts answer **429**
   for the remainder of the window; **3 code-sends per hour**. The counter lives
   **on the token row** (`attempts`, `last_attempt_at`) and is read and written
   inside one transaction under `pg_advisory_xact_lock` keyed on the identifier —
   **no new Redis surface**, because the tenant Redis seam deliberately has no
   unbound fallback and this row exists before any tenant does.

   ⚠️ **The send budget is enforced by an atomic SLOT CLAIM, not by the
   in-flight exclusion — and believing otherwise was a real bypass** *(repair
   round 1, finding P1b)*. Both legs of one send name it by the same `expires`
   instant, and the count excludes it so the two legs agree. But `expires` is
   `Date.now() + maxAge`: **two different sends started in the same millisecond
   carry the same instant**, so they excluded each other, both passed a budget of
   three, both upserted the one row, and **two emails went out for one slot** —
   repeatable per millisecond, i.e. unbounded mail to a chosen address. The send
   leg now claims the row in one statement (`INSERT … ON CONFLICT … DO UPDATE SET
   reserved_at = now() WHERE reserved_at IS NULL`, migration 186's new nullable
   `reserved_at`) and is refused with a new code `SendDuplicate` when the claim
   finds the slot taken; the adapter turns that 429 into a throw, and the throw
   is what keeps `sendVerificationRequest` from reaching Resend. The two legs
   still converge on one row: the token leg creates the row **unclaimed** when it
   wins the race, so the send leg claims rather than being refused. The two gates
   now count different things on purpose — the send leg counts CLAIMED rows
   (mails), the token leg counts ROWS (so a caller driving `/signin/otp/token`
   alone, the clause-12 residual, is still bounded).

   ⚠️ **The burst's ONE email must carry a code that verifies, and it did not**
   *(repair round 2, finding P2)*. Refusing the duplicate send's **mail** was
   only half of P1b. `send-token.js` starts `sendVerificationRequest` and
   `createVerificationToken` in ONE `Promise.all`, so a rejected send leg cancels
   nothing: the slot **loser's** `createVerificationToken` still landed on the
   shared `(identifier, expires)` row, and `_UPSERT_SQL`'s
   `COALESCE(EXCLUDED.token, …)` overwrote the winner's hash with it —
   `EXCLUDED.token` is never NULL (`record_token` rejects an empty one), so the
   docstring's claim that "`COALESCE` keeps an already-written hash" described
   the **opposite** of the delivered SQL. The one email that went out therefore
   carried a code that could never verify, with nothing anywhere reporting an
   error.

   The property is now whole-system: **under every interleaving of two
   same-`expires` sends the row's hash at mail time is the SLOT WINNER's.** Two
   statements make it true. `reserve_send(identifier, token, expires)` takes the
   winner's hash and `_CLAIM_SEND_SQL` writes it **inside the statement that
   decides who won**; `_UPSERT_SQL` is **first-writer-wins**
   (`COALESCE(auth_email_otp_token.token, EXCLUDED.token)`) so no token leg can
   replace it. The browser tier can supply that hash because `@auth/core` hands
   the send leg the **raw** code: `emailOtp.ts::otpWireHash` recomputes
   `createHash(`${token}${secret}`)` (`send-token.js:46,61`) and `auth.ts`
   resolves the salt the same way (`provider.secret ?? AUTH_SECRET`, now a single
   named const so the two reads cannot drift). A "`record_token` must not
   overwrite a CLAIMED row" fix alone would **not** have sufficed — in the
   record→reserve interleaving the loser's write lands while there is no claim
   yet. Nothing new crosses the wire (it is the same value `/signin/otp/token`
   already carries), no migration changed, and a token-less send is refused on
   shape by the route and by `ValueError` in the store.

   ⚠️ **A duplicate 6-digit code no longer 500s sign-in** *(finding P2)*.
   `(identifier, token)` is deliberately not unique — two live codes for one
   address can collide (≈1e-6 per pair) — but the consume `UPDATE … RETURNING`
   then matched two rows and was read with `.one_or_none()`, which raises
   `MultipleResultsFound`. It now updates `WHERE id = (SELECT … ORDER BY
   created_at DESC, id DESC LIMIT 1)`, consuming the newest match.

   Fence: `tests/unit/test_email_otp_token.py` (**R8, real Postgres** —
   create/consume round-trip, single-use, expiry, the **6th attempt refused even
   with the correct code**, the 429 window, the 4th send refused, **two sends
   sharing an `expires` millisecond mailing once** and the burst spending exactly
   one of the three, the token leg claiming no slot, and **two live codes with
   the same hash consuming one row**), plus — since repair round 2 —
   `TestTheBurstsOneMailCarriesAWorkingCode`, which drives **three orderings**
   (reserve→record→reserve→record, record→reserve→reserve→record and
   record→record→reserve→reserve) and asserts in each that the winner's code
   **consumes successfully**, the loser's does not, the burst is still ONE row
   and ONE of the three slots, and that a hash-less send raises. Measured red
   2026-08-23 by restoring `COALESCE(EXCLUDED.token, …)` on the token leg (one
   case) and by dropping the `token` write from the claim's conflict arm (the
   other two). The browser half — that the recomputed hash equals `@auth/core`'s
   own — is `emailOtp.test.ts`, which **imports `createHash` out of the pinned
   `node_modules`** and compares outputs, and pins the expression `send-token.js`
   hashes and where it resolves the secret.
12. ✅ **MET 2026-08-23 — the pre-auth route residual is ACCEPTED and NAMED
   (owner answer B2).** The three new gateway routes sit behind the app-wide
   `require_authenticated` and are deliberately **not** in `PUBLIC_ROUTES`, the
   posture `routes/signin.py:23-40` and `routes/signup.py:31-36` already state.
   They inherit those routes' accepted risk in as many words: **a holder of the
   internal token ALONE can drive them for arbitrary addresses**, because
   `deps.py` trusts an `X-User-Email` presented with that bearer by design. What
   that buys an attacker is narrower than either predecessor — no seat is
   allocated and no organization is created — and it is bounded on purpose:
   **tokens are single-use**; the **expiry is short** (Auth.js `maxAge`, which
   this deployment sets to the module default of **10 minutes**,
   `DEFAULT_OTP_MAX_AGE_S`); and **the rate limit applies to every caller,
   internal bearer included** — there is no bypass path, which is why the limiter
   is in the route rather than in the browser tier. The residual is therefore
   *up to three emails an hour to a chosen address, and a ten-minute denial of
   email-OTP sign-in for an address whose attempts are burned*. **The structural
   narrowing remains §4.3's `GATEWAY_INTERNAL_TOKEN` / `LITELLM_MASTER_KEY` split**
   (`work_plan.md` §6, §8 gate 1) — referenced, not built here.

   ⚠️ **The DENIAL half needs no token at all, and attributing it to the
   internal bearer understated it** *(repair round 1, finding F5)*. `proxy.ts`
   passes `/api/auth/**` through **unauthenticated** — it must, or nobody could
   sign in — so **anyone on the internet** can drive
   `GET /api/auth/callback/resend?token=<junk>&email=<victim>`. Each request
   reaches `POST /signin/otp/consume` through the BFF's own bearer, spends one of
   the victim's five attempts, and the fifth **invalidates their outstanding
   code**. Five anonymous requests therefore deny email-OTP sign-in to a chosen
   address for ten minutes. That is **accepted and unchanged**: not charging
   attempts for unauthenticated callers would be a limiter with a documented
   bypass, and OAuth sign-in for the same person is unaffected. Per-IP throttling
   is the answer and belongs at the reverse proxy (already in this ticket's
   deferred list). P1b's slot claim narrows the *mail* half of the residual; the
   attempt-burn denial is untouched by it and stays accepted.

   ⚠️ Two smaller residuals, recorded so they are not rediscovered as findings.
   **(i)** The send slot is reserved BEFORE the mail is handed to Resend, so a
   **Resend transport failure spends the slot** — three failed sends lock an
   address out for an hour. That is the fail-CLOSED direction and is deliberate:
   releasing the slot on a transport error would make "make the transport fail"
   the bypass. **(ii)** Every call here drives `deps._with_resolved_access` with
   a **caller-chosen address** (that is what `require_authenticated` does with an
   `X-User-Email`); for an address belonging to no member the resolver degrades
   to no-access and logs a swallowed warning, so a novel address per request
   writes a warning line per request on a phase-4-promoted catalog. Log volume,
   not an access decision.
13. ✅ **MET 2026-08-23 — the resolve interaction is IDENTICAL to Google, and the
   one place it cannot be is stated.** An OTP sign-in for an org-less address
   flows into the same `signIn` callback → `console-empty` → `signup_eligible` →
   signup-limbo funnel as Google, with no branch of its own; a suspended or
   seat-capped org is refused with the same codes. Two facts make that true rather
   than merely intended. **(a)** On the email path there is no OAuth `profile`;
   the callback already falls back to `user?.email` (`auth.ts:233-236`), which is
   Auth.js's own resolved identifier, so the resolve gets the same verified
   address it gets from Google. **(b)** ⚠️ **The email provider calls the `signIn`
   callback TWICE** — once from `send-token.js` with `email.verificationRequest`
   set, before the person has proved anything, and once from the callback leg
   after the code round-trip. **Only the second leg resolves.** A resolve on the
   first would allocate a seat for an address supplied by an anonymous visitor to
   the sign-in form, which is precisely the farmable seat cap
   `routes/signin.py`'s docstring exists to prevent — reduced there from *every
   authenticated request* to *the completion of a sign-in*, and the send leg is
   not a completion. The verification email is still sent (the refusal is the
   answer, delivered after the code is entered), and the volume is bounded by
   clause 11's three-per-hour. Fence: `signin.test.ts` — *"the send leg never
   resolves"* (the guard is present and precedes the flag gate) plus the existing
   CP-2b/CP-2c shape pins, which stay green unchanged.
14. ✅ **MET 2026-08-23 — the code-entry page reuses slice 1, and never forks it.**
   `pages: { verifyRequest: "/signin/code" }` (previously absent, so a person was
   left on Auth.js's built-in "check your email" page with nowhere to type a
   code). The route carries the identifier and submits the typed code to the
   Auth.js callback as a plain `GET` form, which is byte-for-byte the URL shape
   `send-token.js` builds for a magic link. The 6-digit code and the email body
   remain `src/lib/emailOtp.ts`'s `generateOtp`/`otpEmail` — reused, never
   reimplemented — and the page adds `/signin/code` to `proxy.ts`'s
   `PUBLIC_PAGES`, without which the entry page redirects a not-yet-signed-in
   person back to `/signin` and the flow cannot complete.

   ⚠️ **The submitted address is CANONICAL, and it was not** *(repair round 1,
   finding P1a)*. `@auth/core`'s send leg normalises through
   `send-token.js`'s `defaultNormalizer`, so the token is minted for
   `ada@customer.example`; the hand-built `GET` form submitted what was typed.
   `callback/index.js:151-152` compares `invite.identifier !== paramIdentifier`
   **verbatim** and throws `Verification` — but only **after**
   `useVerificationToken` has consumed the row and charged an attempt. So
   `Ada@Customer.Example` spent the person's code, told them it was wrong, and
   burned one of their five attempts per retry until the address was locked out
   for ten minutes. Two fixes, both required: **(a)** a
   `canonicalOtpIdentifier` mirroring `defaultNormalizer` (lowercase, trim,
   domain truncated at the first comma; never throws, unlike the original) is
   applied at **both** browser write sites — the `sessionStorage` hand-off in
   `SignInForm.tsx` and the code form's submitted field, which is now a single
   hidden input carrying the canonical value with the visible box deliberately
   unnamed; **(b)** `useVerificationToken` echoes the **requested** identifier
   rather than the wire's canonical one, so the comparison is structurally
   incapable of stranding a person on a code they have already spent. That is
   safe because the comparison is not what enforces ownership here: the gateway
   scopes the consume to the caller's `X-User-Email`, which *is* that identifier.

   ⚠️ **The no-stashed-address arm was UNUSABLE, and the cause was a decision
   taken over the LIVE input value** *(repair round 2, finding P1)*. The
   component computed `known = canonicalOtpIdentifier(email) !== ""`, and `"a"`
   canonicalises to `"a"` — so the **first keystroke** flipped `known` true and
   unmounted the very field being typed into. A person arriving without a stash
   (a different tab, a cleared store, private mode — the case the arm exists for)
   could never finish entering their address; the only escape was *Start again*.
   The property is now explicit: **`known` derives ONCE from the mount-time read
   succeeding — `?email=`, else the `sessionStorage` hand-off — and never from
   what is being typed**, while the typed value may only influence what is
   SUBMITTED, still canonically. Both variables come from one pure helper,
   `emailOtp.ts::codeEntryState(stash, typed) → { known, submitEmail }`, placed in
   the lib layer for a measured reason: **this package has no DOM renderer** (no
   jsdom, no testing-library, and adding one is out of scope), so a decision
   written inside the component has no fence at all. The component holds `stash`
   with exactly ONE writer (the storage effect) and feeds the visible box into a
   separate `typed`.

   Fence: `src/app/signin/code/code.test.ts` (source-regex: the callback path is
   `/api/auth/callback/${EMAIL_OTP_PROVIDER_ID}`, the form is a `GET`, the page
   reads no secret, it is in `PUBLIC_PAGES`, there is exactly ONE control named
   `email` and it carries the helper's `submitEmail`, the `sessionStorage` write
   is canonical too, and — since round 2 — that the component **destructures**
   `known` out of `codeEntryState(stash, typed)`, binds it nowhere else, never
   calls the canonicaliser itself, and has exactly one `setStash(` call site;
   comments are stripped before the negative pins so the docstring may quote the
   defect it forbids) — vitest here is node-env and cannot render the page, the
   `signin.test.ts:38-45` reason. The executed half is in `emailOtp.test.ts`,
   which drives the wire shape with `Ada@Customer.Example`, proves the identifier
   the adapter returns is the one the callback will compare, carries the
   canonicaliser's own matrix, and — since round 2 — drives `codeEntryState`
   across the **whole typing sequence** (`""`, `"a"`, `"ad"`, `"ada@"`, the full
   address, mixed case, whitespace) for both stash-present and stash-absent,
   including the one-assertion form of the property: hold the stash, vary the
   input, and `known` must not move. Measured red 2026-08-23 by deriving `known`
   from the live value in the helper (3 cases) and by recomputing it in the
   component (1 case).
15. ✅ **MET 2026-08-23 — `EMAIL_OTP_ADAPTER_READY` is `true`, in this same
   change.** That constant is what clause 1a's guard reads, so flipping it here
   is what converts `EMAIL_OTP_ENABLED` from an inert documented flag into a real
   owner switch. Fence: `emailOtp.test.ts`'s existing matrix, with **exactly one
   assertion inverted and two re-parameterized** *(corrected in repair round 1,
   finding F3 — the sentence here had said "two inverted and one strengthened",
   which does not describe the diff)* — the **inverted** one is
   `EMAIL_OTP_ADAPTER_READY` itself, now asserted `true`; the **re-parameterized**
   two are `isEmailOtpProviderReady(configured, false)` and
   `configuredProviders(configured, false)`, which drive the adapter half through
   the **parameter** rather than through the constant, so the "adapter not ready
   ⇒ no provider, no button" guard stays EXECUTED instead of becoming a tautology
   on the day it was armed. Everything else in the file's pre-existing matrix is
   untouched; repair round 1 then APPENDED the executed adapter fences clause 10
   names, which are new tests rather than changes to old ones.
16. ✅ **MET 2026-08-23 — both flag positions stay fenced; a dark box is
   unchanged.** With `EMAIL_OTP_ENABLED` unset or `RESEND_API_KEY` absent — the
   state of every environment — no provider is registered, `adapter` is passed as
   `undefined` (which `@auth/core` treats exactly as absent, `assert.js:157`), the
   sign-in surface offers no email option, and `/signin/code` is an orphan route
   nothing links to. The one unconditional change is the `session: { strategy:
   "jwt" }` pin, which is the value `@auth/core` already derives for an
   adapter-less config. Fence: the pre-existing `emailOtp.test.ts` matrix stays
   green with only clause 15's three adapter-state assertions changed, plus
   `signin.test.ts`'s dark-ship pins (the provider push is still inside the
   `isEmailOtpProviderReady` gate, and the `adapter:` option is ternaried off the
   same predicate). *(Repair round 1, finding F2: that last pin used to carry a
   dead `if (authSrc.includes("adapter:")) { …the same unconditional assertion
   again… }`, which could never add a failure. It now asserts what the pin is
   actually about — exactly ONE `adapter:` option in the file, matched at the
   start of a line so prose cannot satisfy it, and both it and the strategy pin
   inside the ONE `NextAuth({…})` config.)*

**Gates unchanged, and the flag now bites.** 🔴 Providing `RESEND_API_KEY` on a
real deployment and flipping `EMAIL_OTP_ENABLED=true` on a live box remain the
owner's acts (§8). ⚠️ **What CHANGED with slice 2 is the consequence of those
flips**: before it, either was a documented no-op; now the pair genuinely turns
on a non-OAuth sign-in path. That is the point of the ticket, and it is why the
rate limiter, not the code length, is what the review should be aimed at.

**Deferred out of slice 2, deliberately** *(recorded so the next agent does not
read them as omissions)*: a **reaper** for consumed/expired `auth_email_otp_token`
rows (the table grows at three rows per address per hour at most, and a `DELETE`
job is its own ticket with its own tenant-plane cadence question) · **resend-code
UX** on `/signin/code` (the person returns to `/signin`; a "send another code"
button would need its own view of the 3/hour budget) · **per-IP** limiting (the
gateway sees the BFF's address, not the caller's, so an IP limiter here would
throttle the deployment, not the attacker — it belongs at the reverse proxy) ·
**TOTP/passkey step-up** and **SMS OTP**, unchanged anti-scope.

**Gates** (🔴 OWNER-GATE): providing `RESEND_API_KEY` on a real deployment (a
**secret**, §6(f)'s class) and flipping `EMAIL_OTP_ENABLED=true` on a live box
(an **enforcement flip**) are the owner's acts; building the provider dark is
agent-safe. ⚠️ *(Corrected 2026-08-23 — the sentence that stood here said either
flip "before slice-2 is a no-op". **Slice 2 has landed**, so both flips now arm a
live non-OAuth sign-in path. The adapter guard has done its job and is no longer
what makes a flip safe; clause 11's rate limiter is.)*

**Anti-scope.** **TOTP/passkey step-up** stays DEFERRED (its shape is unchanged:
it rides the Auth.js session and is enforced at the gateway identity seam
`deps.py`, never per-app, behind its own default-OFF flag with both positions
fenced). **SMS OTP** is out (cost + SIM-swap surface) unless the owner asks by
name. Neither slice flips a flag or deploys. *(Slice 1's anti-scope — "does NOT
add a database adapter, does NOT build the code-entry page" — is retired: those
are exactly what slice 2 built, clauses 6–16.)*

**Sequencing.** **CP-0** → CP-1 → CP-2 → **CP-2a** → **CP-2b** → **CP-2c** → **CP-2e** → **CP-2f** → CP-3 → CP-4 →
CP-5 → CP-6 → **CP-9** → CP-7 → CP-8, with **CP-4b** owed out of order: CP-6
shipped before it, and it must land before the first Router caller, because
every agent runtime streams. CP-4 is
where revenue-relevant data starts existing (real per-org burn, unpriced), and it is
worth reaching before CP-6 sets a rate card, because a rate card set on estimates is
a rate card you change on customers.

**CP-9 sits after CP-6 on purpose**, and the reason is D35.5's *"revenue order
is enforcement, then checkout"*: CP-6 is what makes a purchased credit
limitable, and shipping checkout first means taking money for something we
cannot yet limit. Note the distinction that governs dispatch — **CP-6's
mechanism is BUILT** (its refusals ship OFF behind
`CUSTOMER_CONSOLE_SPEND_GATE`), and D35.5 binds the **flip** to live checkout,
not the dark build. CP-9 is therefore dispatchable now; going live is the flip
set in WS-30 SC-4a.

*(Sequence line updated 2026-08-18 — CP-2b inserted after CP-2a, CP-4b noted;
**CP-9 inserted after CP-6** the same day when the payment seam was minted;
**CP-2c inserted after CP-2b 2026-08-19 (D46)** — it is the form over CP-2a's
API and consumes CP-2b's resolve semantics, and it dispatches only after
MT-1j slice 4. The board row in `work_plan.md` §2 carries the same line —
updating it is the supervisor's act, not this file's. **CP-2e inserted after
CP-2c 2026-08-20** — the out-of-band Console-mirror reconciler that closes
CP-2c done-when 5's named un-metered-org gap; it dispatches only after CP-2c is
built, and going live is transitively the owner's, §8 gates 2 + 7.)*

**What is dispatchable in CP-9's FIRST slice, and what is held back** *(the
re-audit returned **GO-NARROWED** on 2026-08-18; this is that narrowing, written
down so the next agent does not have to infer it).*

**🟢 The substrate half — dispatch this.** ✅ **BUILT 2026-08-18** (see the CP-9
ticket's build box for what landed, and for the three decisions no clause
named). Everything server-side, all of it
reachable with a fake provider and a real Postgres 16: 9.2's three tables and
the state machine · the paise conversion · 9.3's two writes, `can_pay`, the
transitive fence and its one named carve-out, the ownership predicate · 9.3a's
two reads · 9.4's `PaymentProvider` seam, `RazorpayProvider` over `httpx`, the
`FakeProvider` and the real HMAC signer · 9.5's webhook with both guards ·
9.6's single `payments.fulfil` with the reference carrier · **WS-30 SC-4g
(i)–(v) server-side**: `discount_code` + `discount_redemption`, the split-key
storage, percent-against-the-pre-GST-base, the redeem route and the ₹0 path ·
every fence named in this ticket. Its acceptance is CP-9 done-when 1–17 and
SC-4g done-when 1–8. *(Item **(f)** below was then built on 2026-08-19 as its
own small slice and carries **done-when 18**; item **(g)** — the customer seats
read, ✅ built 2026-08-20 — carries **done-when 19**; item **(i)** — the customer
member-list read, ✅ built 2026-08-21 — carries **done-when 20**, so the list is
1–20, and the substrate half's own acceptance is unchanged at 1–17.)*

**🔴 The surface half — held back, and named rather than left to drift.**
**(a)** WS-30 **SC-4a's checkout UI** and its two write proxies, **because
B7's gate is an open decision that reaches the tenant plane's capability
vocabulary** (`acb_auth/permissions.py`) — a different seam, a different review,
and one that must not ride in on a payments PR. **(b)** The **operator
code-issue surface** (issuing is `Operator`-scheme API in this slice; rendering
it is CP-8). **(c)** The **invoice document** — SC-5b/5c, hard prerequisite for
the DOCUMENT and explicitly not for the checkout (SC-4g (vi)). **(d)** The
**flip set** — all four items are owner acts (SC-4a's flip-set box).

**(e) The browser→provider HAND-OFF — `SC-4h`, jointly owned by WS-30 and
WS-31/CP-9** *(added 2026-08-19 by SC-4a's NO-GO dispatch audit; the full
argument is in `subscription_console.md` SC-4a's remediation box, F-A, and is
not restated here)*. Measured against this tree: `create_order` posts to the
**Orders** API and returns `ProviderOrder` with no payment link
(`payments.py:449-473`, `:333-338`); the `PaymentProvider` protocol is
`create_order` + `verify_webhook` and nothing else (`:414-425`); Razorpay's
browser Checkout needs `key_id` **and** `order_id` in the page, and this service
exposes neither — `key_id` reaches no response, and `OrderView` is pinned to an
**exact 14-name** field set by
`test_the_order_read_carries_no_provider_identifiers`. So the hand-off is three
decisions on **this service's** response surface — whether a customer-key
response may carry `key_id`, which provider identifier goes on the wire and
under what auth, and the **`OrderView` fence amendment** that makes either
possible — plus CP-9 §9.5's capture leg against a real account. **They are
CP-9's to decide, which is why the WS-30 ticket names them and does not take
them**, and why SC-4a's launch slice was narrowed to the ₹0 path instead of
inventing a hand-off inside a UI PR. Gated behind `work_plan.md` §6(b) (the
Razorpay account, owner-side even in test mode).

**(f) One SMALL prerequisite the same audit found, and it belongs to this
service** — ✅ **BUILT 2026-08-19 (WS-31, branch `ws-31-catalog-read`)**, one
route, one store function, two fences, no migration: `GET /billing/catalog`
(`main.py::billing_catalog`) under `PayingCaller`, over
`store.active_plans`, shaped by `CatalogPlanView`'s exact five fields with
`payments.paise` doing the one conversion. The suite is **117** tests, 0
skipped, against a real Postgres 16; the Console block is **395** (the
live-route parametrisation in `test_customer_console_resolve.py` picked the
new route up on its own — 21 → 22 parametrised cases, measured by collection on
both commits after the first write-up said "52 → 53", a hand-transcribed count
the verifier caught — and refuses a deployment key there).
Both fences shown red first — dropping `WHERE active` fails
`test_the_catalog_read_never_boards_an_inactive_row`; emitting
`int(price_inr)` instead of `payments.paise(...)` fails
`…_carries_no_per_org_state_and_paise_only` on `600 == 60000`, and adding an
`organization_id` field to `CatalogPlanView` fails its field-set equality.
*The finding as recorded:* *no route exposes the priced `plan_catalog` to a
customer credential.* `GET /billing/summary` (`main.py:1283`) is `Operator`, cross-org,
and returns only slugs the org already holds seats on; `GET /me/billing`
(`:1621`) and `GET /me` (`:1447`) carry no catalog. *(All three re-measured
2026-08-20 on `ws-31-seats-mvp` from `:1048`/`:1386`/`:1212` — the 2026-08-19
build's numbers drifted ~235 lines as CP-2c/CP-2e landed above them; matched by
handler name.)* SC-4a launch done-when 1
forbids a hard-coded ladder in TypeScript, so **without a customer-key catalog
read the launch slice cannot meet it honestly.** Recorded here as WS-31's, not
built by WS-30. *(Made buildable 2026-08-19 after the dispatch confirmation
found the first draft too loose to build from — agent-proposed defaults, D16/D17:)*

- **Route:** `GET /billing/catalog`.
- **Auth:** the **`can_pay` dependency** (`organization_for_payment`), NOT the
  `can_use_ai`-gated `KeyCaller` — the nearest read to copy (`/me/billing`)
  403s a `suspended` org at `auth.py:217`, which is exactly the "the customer
  who most needs to pay is the one the door is shut on" defect §9.3(5) exists
  to fix. A suspended org may read the catalog; a deleted one may not.
- **Payload:** the `active` rows of `plan_catalog` as
  `slug · name · kind · price_paise · sort_order` — **one money field, integer
  paise on the wire**, converted from the rupee `NUMERIC` by the ONE
  `payments.paise()` (§9.2's rule; exposing `price_inr` rupees next to a
  paise-denominated order API is the rupee/paise ambiguity §9.2 exists to
  prevent). `active = TRUE` in the `WHERE` clause per `store.py:596-603`'s own
  argument (`rnd`/`support` are seeded INACTIVE and must never board a
  customer response). No per-org pricing, no entitlement state (MT-2/SC-1a's).
- **Fences (R7), in `tests/unit/test_customer_console_payments.py`** (already
  on §7's list and pr-check's skip-guard):
  `test_the_catalog_read_never_boards_an_inactive_row` (seed an inactive row,
  assert absent) and
  `test_the_catalog_read_carries_no_per_org_state_and_paise_only` (field-set
  equality incl. `price_paise`; a suspended org reads it; a deleted org 403s).

**(g) One more SMALL customer-key read the same MVP needs, and it belongs to this
service** — ✅ **BUILT 2026-08-20 (WS-31, `ws-31-seats-mvp`)**: one route
(`GET /me/seats`, `main.py` `my_seats`, on the `can_pay` door), one response-model
pair (`SeatsView`/`SeatPlanView`), no new store function, no migration; two
red-first R8 fences (below), suite 119/119 against a real Postgres 16, 0 skipped.
The post-signup in-app MVP needs the customer to SEE its seats —
purchased, assigned, available, oversubscribed **per plan** — but the only read
that computes them today is `GET /billing/summary` (`main.py:1283`,
`billing_summary`), which is the **Operator**, cross-org door: the wrong door for
a customer, and it takes an `org_slug` a customer must never name. The customer
read `GET /me/billing` (`main.py:1621`, `my_billing`) returns credits + invoices
and **no seats at all**, so a customer's own page cannot render its seat grid.
*(Both anchors re-measured 2026-08-20 on `ws-31-seats-mvp`.)* Decided here with
the same agent-proposed defaults item (f) used (D16/D17):

- **Route:** a dedicated `GET /me/seats`, the sibling of `GET /billing/catalog`
  (item (f)) — **not** a `seats` block bolted onto `GET /me/billing`. That
  billing read sits on `KeyCaller`/`can_use_ai`, which **403s a `suspended`
  organization** (`organization_from_key`, `auth.py:265-289`); the seats read
  must be reachable by exactly that organization (next bullet), so hanging seats
  on `/me/billing` would either shut the door on the customer who most needs it
  or force a re-door of a shipped route — a separate behavioural change this
  ticket does not take. A new `PayingCaller` read is the same move item (f) made
  and the SAME seam, not a parallel one. *(The alternative — extend `/me/billing`
  and re-door it to `can_pay` so the page makes one call — is left as an owner
  decision, §9's residuals: it widens who may read credits/burn on a shipped
  route and wants its own fence, so it does not ride a seats-read PR.)*
- **Auth:** the **`can_pay` door** (`organization_for_payment` / `PayingCaller`,
  `auth.py:292-309`) — NOT the Operator door and NOT `KeyCaller`. A **suspended**
  organization may read its seats, because it is the organization deciding
  whether to buy more — the §9.3(5) reasoning item (f) used one route along — and
  a **deleted** one 403s. The organization is a property of the credential
  (`caller.organization_id`), so no `org_slug` reaches the wire and org A can
  never name org B.
- **Payload:** for each plan the org holds a grant or a live assignment on,
  `plan_slug · purchased · assigned · available · oversubscribed` — the **exact
  five** `billing_summary` already emits (`main.py:1298-1304`), computed by the
  ONE seat vocabulary and **nothing else**: `store.seat_rows(conn,
  org_id=caller.organization_id, plan_slug=…)` folded through `seats.seat_counts`
  (§3.3, D32.5). **No recompute on any surface** — the handler calls the ONE
  shared `_seat_grid(conn, org_id)` helper (extracted from `billing_summary`'s
  loop; `billing_summary` calls it too) with the org id taken from the credential
  instead of `_org_id(conn, org_slug)`, and a plan the org never touched is
  skipped exactly as `billing_summary` skips it (`main.py:1295-1296`), not
  emitted as a zero row. Shape it with a `SeatsView` / `SeatPlanView` pair
  mirroring `CatalogView` / `CatalogPlanView` (`main.py:349-376`), so the field
  set is pinned on the model as well as on the wire.
- **Tenant isolation:** the read is scoped to `caller.organization_id` from the
  org-key door — by construction, not a `WHERE` a reader has to remember, the
  same property `my_billing` relies on (`main.py:1635`). Org A's read never
  returns org B's rows.
- **Fences (R7), in `tests/unit/test_customer_console_payments.py`** — already on
  §7's list and pr-check's skip-guard, so the seats read rides item (f)'s suite
  and there is **nothing new to register** — both shown red first and both **R8**
  against a real Postgres 16 on the Console ladder, sitting beside
  `TestTheCatalogRead`:
  - `test_the_seats_read_is_scoped_to_the_key` — provision two orgs, grant and
    assign seats on each, and assert org A's `GET /me/seats` never carries a plan
    row or count belonging to org B (the two-org isolation precedent is
    `test_an_order_read_is_scoped_to_the_key`). Mutation evidence to run and
    revert: driving the read from an `org_slug` query param instead of
    `caller.organization_id` returns org B's seats — red.
  - `test_the_seats_read_carries_the_seat_vocabulary_and_nothing_else` — the
    field set is **exactly** `{plan_slug, purchased, assigned, available,
    oversubscribed}` on the `SeatPlanView` model AND on the wire; the four counts
    equal `seats.seat_counts` fed the same `store.seat_rows` for a known fixture
    (e.g. purchased 3 / assigned 1 / available 2, plus an oversubscribed
    assigned > purchased case), never a second SQL; a **suspended** org reads it,
    a **deleted** org 403s. Mutation evidence: recomputing `available` inline
    without the zero-clamp fails the oversubscribed case; adding an `org` or
    price field to `SeatPlanView` fails the field-set equality.
- **Gate label:** the READ is 🟢 **AGENT-SAFE** (fixtures / real Postgres). The
  live seat **writes** — `POST /billing/seats` (`main.py:1315`, `assign_seat`)
  and its release — stay 🔴 **OWNER-GATE** (§8 gate 4), as do deploying the
  Console and flipping any flag. Reading seats moves no value and mints nothing.
- **No migration:** a read over the seat tables in `001` already ships.

The split is not cosmetic: the substrate half is verifiable end-to-end by an
agent against a real database and a fake provider, and the surface half is not
(it needs a capability decision, an account, or an owner's flip). Shipping them
together is how a reviewable PR becomes an unreviewable one.

**(h) The customer-authenticated seat WRITE — the write-side twin of item (g)'s
read.** ◐ **BUILT 2026-08-21 (WS-31, `ws-31-seat-assign`)** — endpoint + door +
seven red-first R8 fences (`TestTheSeatAdminWrite`), green against a real
Postgres 16, 0 skipped. **No migration.** Ships dark: no live key carries
`seat_admin`. The **live seat write against a real customer org** and **adding
`seat_admin` to a real deployment key** stay owner-gated (§8 gate 4 / gate 8),
as does deploying the Console; the customer-facing "manage seats" SURFACE is
WS-30's (§9 residual 7). *(All code anchors below re-measured 2026-08-21 on
`ws-31-seat-assign`; the §0 note's "~680 lines of drift" caveat applies — match by
handler/symbol name, not by the line number a stale citation carries.)* Item (g)
gave a customer credential a way to **see** its seats; the owner's "invite users
to fill seats" needs the matching **write** — an org's own admin assigning a
purchased seat to a member of THEIR org, and releasing it. Today the only seat
writes are `POST /billing/seats` (`main.py:1370`, `assign_seat`) and
`POST /billing/seats/release` (`main.py:1410`, `release_seat`), both `Operator`
(cross-org staff) and both taking an `org_slug` a customer must never name. There
is **no** customer-self-serve path: every seat write goes through the cross-org
Operator door. This item designs the missing door and endpoint. Decided with the
same agent-proposed defaults items (f)/(g) used (D16/D17 — the owner may overrule;
the rejected alternative and the residual are recorded).

**⚠️ The crux — investigated before designing, because the answer decides the
door.** Two facts about the code as it stands:

- **A customer credential today is *the org*, with no in-org role.** The
  organization key (`cc_live_…`) resolves to an `organization_id` and nothing
  else — `store.resolve_key` (`store.py:1337`) returns `(organization_id,
  key_hash, org_status)`, the key table is org-scoped (`llm_api_key`,
  `001_customer_console.sql:212-224`), and `Caller.member` is **attribution only,
  "never used to select rows, never used to authorise"** (`auth.py:143-144`). So
  the console cannot tell, from a `cc_live_` credential, *which member* is calling
  or whether they are an admin. R11 forbids fixing this with a body field: an
  `actor_email` the caller asserts "makes the caller the authority on who they
  are" (`auth.py:59-62`), and is trivially spoofable by anyone holding the org
  key. **The org-key door therefore cannot enforce "admin, not any member" —
  structurally, not by omission.**
- **But an admin CONCEPT already exists console-side, as its own vocabulary.**
  `org_membership(organization_id, user_identity_id, role ∈ {owner,admin,member},
  status ∈ {invited,active,suspended,removed})` ships in `001` (`:121-131`), is
  **populated** — provisioning writes the founder as `role='owner', status=
  'active'` (`main.py:889-899`) — and is labelled in the code as exactly this:
  *"`org_membership.role` is registry/billing vocabulary"* (`main.py:1146`),
  deliberately distinct from the tenant's permission vocabulary (`org_role` +
  `acb_auth`, D12). Using it to gate a **billing** write is using it for its
  stated purpose, not inventing a second grant vocabulary. What is missing is not
  the role — it is a **customer credential that binds to a member** so the role is
  reachable. The one credential that resolves a *member* is the deployment key,
  via `store.deployment_visible_orgs` (`store.py:697`), the placement-bounded join
  the sign-in resolve path already trusts.

- **The DOOR (the core decision) — a deployment-key `seat_admin` capability,
  console-authoritative.** Add a **third capability** to the existing
  deployment-key scheme — `seat_admin`, beside `resolve`/`provision`
  (`auth.py:106,125`) — and mint the write door from the **same
  `deployment_or_operator` factory** (`auth.py:333`) that already serves
  `POST /registry/resolve` and the provision arm. No new auth seam (root
  `CLAUDE.md` §5); a third `deployment_or_operator("seat_admin")` closure,
  registered in `AUTHENTICATING_DEPENDENCIES` (`auth.py:513`) so CP-2b clause 1's
  unauthenticated-set fence covers it the day it lands. The console then enforces,
  in its own code, everything the org-key door cannot:
  1. a valid deployment key carrying `seat_admin` (create-only authorization,
     exactly `provision`'s shape — holding it lets a box do seat admin for the
     orgs placed on it, and makes it no operator; `auth.py:112-124`);
  2. the **acting admin** and the **org** are derived together from
     `deployment_visible_orgs(deployment_id, actor_email)` — the org is the
     placement∩membership **join result, never a body field** (R11-clean the same
     way `_resolve_for_deployment` is, `main.py:1151-1160`), and it must resolve to
     **exactly one admissible org** or the write refuses, the chooser being a
     named non-goal exactly as at resolve (`main.py:1210-1214`);
  3. the acting member's `org_membership.role ∈ {owner,admin}` **and**
     `status='active'` in that org — the console reads its OWN registry vocabulary
     (`main.py:1146`), so a plain `member` is refused **by the console**, not only
     by an upstream tier. This is an **ADDED read** on the resolved
     `(org_id, identity_id)` (the precedent is the resolve path's own
     `SELECT role, status FROM org_membership`, `main.py:1103-1109`), because
     `deployment_visible_orgs` returns no `role`, and its `status` only hides an
     unaccepted invitation (task 7052) — so the join answers *which org*
     but never *what standing*, and the standing is the whole point of this clause;
  4. the **target** member holds a membership in the SAME org (reject unknown /
     cross-org emails — do NOT `ensure_identity`-create a global identity for an
     arbitrary typed-in email, which the operator path does and self-serve must
     not);
  5. the seat invariants below.
  The trust boundary, stated honestly (the doctrine `store.py:203-206`/
  `seats.py:70-77` set for seat writers): the deployment key is the trusted party,
  vouching that the box authenticated the human whose email it presents — the
  **same** trust the sign-in resolve path already extends, now for a write.
  Minting a real key with `seat_admin` is OWNER-GATE (§8 gate 8's class — the
  capability-growth gate), and there is deliberately no route that issues or edits
  a key's set, so the door **ships dark by construction**: no live deployment key
  carries the capability until the owner adds it by hand.

- **The ALTERNATIVE, recorded and NOT chosen — an org-key `can_pay` write door
  (`POST /me/seats`) with the admin gate pushed into the control-plane (Next) and
  a carve-out to the CP-3 org-key fence.** It fits the *current* billing wiring
  (Next holds `CUSTOMER_CONSOLE_ORG_KEY`, not a deployment key), and it is the
  same door item (g)'s read uses. It is rejected as the default for two reasons,
  both structural: (a) the console **cannot** enforce the admin axis on the org
  key (crux above), so "admin, not any member" would live **entirely** in Next —
  acceptable for a read (`GET /me/seats` is already "any signed-in member",
  `seats/route.ts:26-28`), but a money-adjacent write should be authorised where
  it lands; and (b) a seat write reaches `store.try_assign_seat` /
  `store.release_seat`, both writers of `seat_assignment` ∈ `ENTITLEMENT_TABLES`,
  so an org-key seat route turns
  `test_no_org_key_route_writes_an_entitlement_or_ledger_row` **red** — the
  mutation this fence records by name (`test_customer_console_payments.py:830-833`:
  *"pointing `POST /billing/seats` at the organization-key dependency turns this
  red"*). Making it pass would mean **relaxing the CP-3 read-only-org-key lesson**
  with a third named carve-out beside `FULFIL_ALLOW_LIST`/`METERING_EXEMPTION`
  (`:86,118`), which is an owner-ratified deviation (§9 residual, the shape
  `METERING_EXEMPTION` took), not an agent's to add. The chosen deployment-key
  door needs **neither** relaxation: it is not an org-key route, so the fence
  stays green — and that green is the proof the org key stayed read-only.

- **Assign / release semantics** — the write-side of item (g)'s vocabulary, no
  second seat computation:
  - **Assign** takes `{member_email, plan_slug}` (plus the actor resolved from the
    credential+`actor_email`), refuses `plan_slug='core'` (membership IS the Core
    seat, D19.3 — "Core seats are not managed here", `subscription_console.md`
    SC-2; a self-serve `source` is one of `center|plan|alacarte`, never `core`),
    then runs the **existing** cap path: `store.lock_seat_capacity` **before** the
    count (this new writer takes the advisory lock the operator `assign_seat`
    still does not — closing the race `seats.py:70-77` / §6 CP-2b names, rather
    than inheriting it), `store.seat_rows` → `seats.seat_counts` →
    `seats.decide_assignment`. **Refuse at the cap (no self-serve
    oversubscription):** `available == 0` and not already-assigned → **409 with the
    `buy_more` payload** `decide_assignment` already builds (`seats.py:147-158`);
    the customer buys more seats first, and oversubscription stays the
    Operator-only escape hatch. **Idempotent:** an already-assigned member is
    `decide_assignment(already_assigned=True)` → allowed no-op, and
    `store.try_assign_seat`'s `ON CONFLICT … DO NOTHING` (`store.py:243-258`) makes
    it a 200 that consumes nothing.
  - **Release** takes `{member_email, plan_slug}`, calls `store.release_seat`
    (`store.py:261-280`, sets `released_at`, frees capacity immediately, D19.3),
    and a release of an unassigned member is a **200 no-op `{released:false}`**,
    mirroring the operator twin (`main.py:1410-1422`). Release does not gate on
    `can_write_seats` (freeing a seat is safe when suspended), matching the
    operator twin; assign DOES (403 for `suspended`/`cancelled`, exactly
    `assign_seat`'s `capabilities_of(state).can_write_seats` check,
    `main.py:1378-1381`).
  - **Reconciles with the read:** after an assign, `GET /me/seats` shows
    `assigned+1 / available−1`; after a release, `assigned−1 / available+1` — the
    SAME `_seat_grid` (`main.py:524`) folded through the SAME `seat_counts`, no
    parallel arithmetic. `_audit` records the act with `actor` set to the
    customer/actor rather than `"operator"` (`main.py:561-577`, the kwarg CP-9
    added for exactly this "first customer-credentialled write" reason).
- **What stops org A writing org B:** the org is the placement∩membership join,
  bounded to the deployment's own placements — a key placed for A resolves only
  A's members (`deployment_visible_orgs`, `store.py:697-755`, clauses 4-5), and a
  body naming an org is 400, never honoured (R11). **What stops a non-admin
  member writing:** the console's own `org_membership.role`/`status` check on the
  resolved actor (default (h)-3) — refused *by the console*.
- **No migration.** `org_membership.role` already ships (`001:124-125`);
  `seat_assignment` and its partial-unique/isolation indexes already ship
  (`001:186-207`) with `source ∈ {core,center,plan,alacarte}`; and `seat_admin`
  needs **no** column — `deployment_key.capabilities` is `TEXT[]` with no `CHECK`
  (`006_deployment_key.sql:56`), so the string is insertable and the enforcement
  is entirely the door, **exactly** the precedent `provision` set and recorded as
  a rule (`auth.py:119-124`: *"No migration carries this string and none may be
  minted for it"*). *(R1 note for completeness: were a migration ever needed, the
  next free Customer-Console number is taken at build time by listing
  `infra/customer_console/` — `007` is the highest on disk today — never written
  ahead; this item needs none.)*
- **Fences (R7), all shown red first, all R8 against a real Postgres 16 on the
  Console ladder.** Behavioural fences beside `TestTheCatalogRead`/the seats-read
  fences in `tests/unit/test_customer_console_payments.py` (already on §7's list
  and `pr-check.yml`'s skip-guard — **nothing new to register**); the structural
  ones join the no-DB suites already in §7:
  - `test_a_seat_admin_key_assigns_a_member_and_the_read_reflects_it` — a
    `seat_admin` deployment key placed for org A assigns an org-A member to an
    available seat; the `seat_assignment` row exists and `GET /me/seats` for A
    shows `assigned+1 / available−1`. Mutation: skipping the write leaves the read
    unchanged — red.
  - `test_a_seat_admin_assign_refuses_at_the_cap` — `available == 0`, unassigned
    member → **409 `buy_more`**, no row written, `assigned` unchanged (no
    oversubscription via self-serve). Mutation: dropping the `decide_assignment`
    guard writes an over-cap row — red.
  - `test_a_seat_admin_key_cannot_write_another_deployments_org` — a key placed
    for A, naming a member of B → refused, and B's seats never move (the
    placement bound; the two-org precedent is
    `test_the_seats_read_is_scoped_to_the_key`). Mutation: dropping the
    placement join lets A write B — red.
  - `test_a_non_admin_actor_is_refused` — the resolved actor's
    `org_membership.role='member'` (or `status!='active'`) → **403**, nothing
    written. Mutation: removing the role check lets a plain member assign — red.
    **This is the fence that proves the console, not only Next, enforces "admin,
    not any member".**
  - `test_an_unknown_or_cross_org_target_member_is_refused` — a `member_email`
    with no membership in the resolved org → refused, and no `user_identity` is
    created for it (self-serve must not `ensure_identity`-mint arbitrary emails).
  - `test_a_seat_admin_release_frees_the_seat` — release drops `assigned` by one
    and the read reflects it; releasing an unassigned member is a 200 no-op.
  - `test_the_seat_admin_door_needs_the_capability` — a deployment key holding
    only `{resolve}` is **403** at the write, logged, exactly the shape
    `deployment_or_operator` already enforces for `provision`
    (`auth.py:387-410`); an org key (`cc_live_…`) is refused at the door (401),
    proving the org key gained no write.
  - **Structural, no DB (already in §7's list):** the two write routes read as
    **authenticating** (the new `_seat_admin_dependency` closure is in
    `AUTHENTICATING_DEPENDENCIES`, so `test_the_unauthenticated_route_set_is_exactly_health`
    — which lives in **`tests/unit/test_customer_console_resolve.py`**, NOT
    `test_console_dependency_boundary.py` — stays green, and that suite's
    parametrised clause-1 fence now maps both routes to `seat_admin` in
    `_CAPABILITY_GATED_ROUTES`), and
    `test_no_org_key_route_writes_an_entitlement_or_ledger_row` (in
    **`test_customer_console_payments.py`**) **stays green** — the write is not an
    org-key route, which is the whole reason the deployment-key door was chosen.
    Both suites are already named in `pr-check.yml`'s skip-guard, so **nothing new
    to register** — the behavioural fences ride `test_customer_console_payments.py`
    and the structural ones the two suites above.
- **Route naming (agent default, refinable at build):** site the two writes in
  the deployment-key namespace beside `POST /registry/resolve` —
  `POST /registry/seats` (assign) and `POST /registry/seats/release` — because the
  DOOR is the registry (deployment) credential, not the org key; `/me/seats` is
  reserved for the org-key read whose `/me` means "the credential's own org", which
  a pooled deployment key is not. The builder may choose a `/billing/seats/*`
  variant instead; the door, the vocabulary and the fences do not depend on the
  path.
- **Gate label.** The endpoint + the `seat_admin` capability door + the fences,
  built against fixtures and a real Postgres with a **test** `seat_admin` key, are
  🟢 **AGENT-SAFE** (ship dark; no live key carries the capability). The **live
  seat write against a real customer org** stays 🔴 **OWNER-GATE (§8 gate 4)**, as
  does **adding `seat_admin` to a real deployment key** (🔴 **§8 gate 8**'s
  capability-growth class — the same door that gates `provision`), deploying the
  Console, and any flag flip. Assigning a seat moves an entitlement; doing it on a
  live org is the owner's act.
- **Surface follow-up (WS-30), and the residual it carries.** The customer-facing
  "manage seats" UI (assign/release from the SC-1a seats panel,
  `subscription_console.md` SC-2) is **WS-30's**, not this item's — this ticket is
  the backend write + door. Two things WS-30 must own, flagged so it does not
  rediscover them: (1) the write is **admin-gated at the surface** on the tenant
  billing-admin capability — a *hard* done-when, NOT inherited as the read's
  "known-open any signed-in member" posture (`seats/route.ts:26-28`), because a
  write is not a read; and (2) the transport, **RESOLVED 2026-08-21 to the gateway
  tier** (§9 residual 7) — the deployment key is fenced OUT of the Next/browser
  tier (`gateway.test.ts:232`, §6(f): *"read on the GATEWAY and never in Next"*),
  so a browser "manage seats" action reaches this deployment-key door through the
  **gateway tier** (where the key already lives and already speaks to the Console
  at sign-in resolve, mirroring the CP-2c signup hop), not through the Next
  billing BFF: a Next hop forwards the SESSION identity only (R11), and a gateway
  seat-admin proxy attaches the deployment key + `actor_email = session email` and
  calls `POST /registry/seats`, so the admin gate stays console-side. The rejected
  alternative — a dedicated member-authenticated Console credential — is recorded
  in §9 residual 7. The two-slice split and the transport done-whens are
  `subscription_console.md` SC-2.

**(i) One more SMALL customer-key read the manage-seats surface needs, and it
belongs to this service — the member-list read.** ✅ **BUILT 2026-08-21
(WS-31, `ws-31-members-read`)** — a separate agent built it and an independent
audit validated this clause first; the READ is agent-safe, Console deploy /
flags / a live key carrying it stay owner-gated and the owner ratifies the door
(the PII/gating consideration below) at flip-time. It is the **exact sibling of
item (g)'s seats read**: item (g) gave a customer credential a way to see its
seats *(how many)*; the "manage seats" surface (SC-2b — the assign-a-seat panel,
`subscription_console.md` SC-2) also needs to see **WHO** to assign them to. Item
(h) shipped the seat WRITE, whose assign step takes a `member_email`; a surface
cannot offer that email without a roster to pick from. Today **no
customer-reachable read returns an organization's member list.** The membership
reads that exist are all single-member or by-email-across-orgs, never a per-org
roster: `_seat_admin_for_deployment`'s `SELECT role, status FROM org_membership …
WHERE organization_id = :org AND user_identity_id = :i` (`main.py`, one member by
identity) and `_resolve_for_operator`'s identical single-member read; `store.
deployment_visible_orgs` (`store.py:697-755`) joins membership but keys on an
EMAIL and returns *orgs*, not a roster; `store.org_owned_by_other`
(`store.py:626-665`) is an `EXISTS` owner check. So the customer's own member
grid (SC-1a/SC-2) had no data source until this. *(All anchors re-measured
2026-08-21 on `ws-31-members-read`; the §0 drift caveat applies — match by
handler/symbol name, not by the line a stale citation carries.)* Decided with the
same agent-proposed defaults items (f)/(g) used (D16/D17 — the owner may overrule;
the rejected alternative and the residual are recorded):

- **Route:** a dedicated `GET /me/members`, the **exact sibling of `GET /me/seats`
  (item (g)) and `GET /billing/catalog` (item (f))** — a single `PayingCaller`
  org-key read, not a `members` block bolted onto `GET /me/billing` or `GET /me`.
  A new `PayingCaller` read is the same move items (f)/(g) made and the SAME seam,
  not a parallel one.
- **Auth:** the **`can_pay` door** (`organization_for_payment` / `PayingCaller`,
  `auth.py`) — NOT the Operator door, NOT `KeyCaller`, and NOT the
  deployment-key/`seat_admin` door (that is item (h)'s WRITE door). A
  **suspended** organization may read its members (it is the org deciding whom to
  seat as it decides whether to pay — the §9.3(5) reasoning item (g) records one
  route along), and a **deleted** one 403s. The organization is a property of the
  credential (`caller.organization_id`), so no `org_slug` reaches the wire and org
  A can never name org B — the same construction `my_seats`/`my_billing` rely on
  (R11), not a `WHERE` a reader has to remember.
- **Payload:** for each membership row in the calling org, the triple
  `email · role · status` — `user_identity.email` (`CITEXT`) joined on
  `user_identity_id`, `org_membership.role ∈ {owner,admin,member}` and
  `status ∈ {invited,active,suspended,removed}` (`001_customer_console.sql:121-131`)
  — and **nothing else**. Shape it with a `MembersView` / `MemberView` pair
  mirroring `SeatsView` / `SeatPlanView` (`main.py`), so the field set is pinned on
  the model as well as on the wire. **No status filter and no per-member policy**
  (the store's "fetches rows, decides nothing" doctrine, `store.py:1-6`): every
  membership row is returned with its `status` on the wire, and the surface
  chooses which statuses to render — the same decision `deployment_visible_orgs`
  records for *not* consulting `status` (`store.py:720-724`). *(The alternative —
  the read itself filters to `{invited,active}` so a `removed` member's email
  never boards — is left as an owner-overrulable refinement, §9's residuals: it
  bakes surface policy into a read and narrows a roster the write path
  (`_seat_admin_target`) does not narrow, so it does not ride this read's PR.)*
- **Reuse, not fork — the ONE membership-list read.** The read composes the
  established `org_membership ⋈ user_identity` join idiom — the **same join**
  `store.org_owned_by_other` (`store.py:654-660`) and `store.deployment_visible_
  orgs` (`store.py:743-749`) already use — into a single new store helper
  (`store.org_members(conn, *, org_id) -> [{email, role, status}]`,
  `SELECT ui.email, m.role, m.status FROM org_membership m JOIN user_identity ui
  ON ui.id = m.user_identity_id WHERE m.organization_id = :org ORDER BY ui.email`).
  It is a **new helper because none of the existing reads returns a per-org
  roster** (they are single-member-by-identity, by-email-across-orgs, or an
  owner-`EXISTS`), not a fork of one — and it becomes the ONE member-list read
  future consumers extend rather than re-query. `ORDER BY ui.email` for a stable
  answer, exactly as `deployment_visible_orgs` orders by `o.slug`. The route folds
  it into `MembersView`; there is no second membership SQL and no recompute.
- **Tenant isolation:** the read is scoped to `caller.organization_id` from the
  org-key door (`WHERE m.organization_id = :org`) — by construction, the same
  property `my_seats` relies on. Org A's read never returns org B's members.
- **Per-member seat summary — DEFERRED, investigated.** A per-member "which seats
  does this member hold" summary is **not** a pure read off `org_membership`: it
  needs a second query over `seat_assignment` grouped by `user_identity_id`
  (`WHERE released_at IS NULL`), i.e. a recompute this read is defined not to
  carry. So the launch payload is the membership triple only; the surface joins
  `GET /me/members` with `GET /me/seats` (item (g)) client-side, or a **later
  slice** adds a per-member seat column when a done-when needs it. Recorded here so
  the builder does not fold a second seat computation into a membership read.
- **⚠️ PII/gating consideration (surfaced, with a recommendation).**
  `GET /me/members` exposes member **EMAILS** (PII) to any signed-in org member —
  materially more sensitive than the seats read's bare counts. It rides the **same
  session-gated-org-reads "any signed-in member" hardening posture item (g)
  already flags** (`workbench/control_plane/src/app/api/billing/seats/route.ts:26-28`,
  *"known-open 'any signed-in member' posture … its own ticket to fix"*, the B7
  block's foot): the Next BFF gates the read on *signed-in*, not on a
  billing-admin capability. This read does **not make that posture worse in kind**
  (it is one more org-scoped read on the same door) but it does **widen what a
  non-admin member can see** from counts to a roster of emails, so it is called
  out explicitly and carried on that existing hardening ticket rather than left
  implicit. **The ALTERNATIVE, recorded and NOT chosen (owner-overrulable):**
  admin-gate the member read — either at the surface on the tenant billing-admin
  capability (as item (h)'s WRITE surface is), or console-side behind the
  deployment-key door like the write — so only an admin sees the roster. It is
  rejected as the default for two reasons, both matching item (g): (a) the read
  **moves no value and mints nothing**, and item (g)'s precedent puts mint-nothing
  customer reads on the org-key `can_pay` door, not the write's `seat_admin` door;
  and (b) admin-gating a READ would fork it off the seats-read sibling shape onto
  the write's transport for no write. **Recommendation:** ship on `can_pay` as the
  exact sibling of the seats read, carry the email-PII flag on the existing
  "any signed-in member" hardening ticket, and leave admin-gating the roster as an
  owner decision. *(If the owner judges the email exposure unacceptable on a
  session-only gate, the admin-gate alternative is the pre-recorded overrule — but
  that is an owner call, not an agent default.)*
- **Fences (R7), in `tests/unit/test_customer_console_payments.py`** — beside
  `TestTheSeatsRead`, and **already on §7's command list and `pr-check.yml`'s
  skip-guard, so there is nothing new to register** (the read rides item (f)/(g)'s
  suite). Both shown red first, both **R8** against a real Postgres 16 on the
  Console ladder:
  - `test_the_members_read_is_scoped_to_the_key` — provision two orgs, give each a
    distinct extra member, and assert org A's `GET /me/members` never carries a
    member (email/role/status) belonging to org B; A presents its own key AND
    (deliberately) B's slug on the query string, and the slug is inert. The
    two-org isolation precedent is `test_the_seats_read_is_scoped_to_the_key`.
    Mutation evidence to run and revert: driving the read from an `org_slug` query
    param instead of `caller.organization_id` returns org B's members — red.
  - `test_the_members_read_carries_the_membership_triple_and_nothing_else` — the
    field set is **exactly** `{email, role, status}` on the `MemberView` model AND
    on the wire (no `organization_id`, no `identity_id`, no seat count), pinned for
    `SeatPlanView`'s reason (a field nothing reads is a field somebody eventually
    reads); the roster equals `store.org_members` for the org fed the same fixture
    (e.g. the provisioned founder as `owner/active` plus an added `member/invited`),
    never a second SQL; a **suspended** org reads it, a **deleted** org 403s.
    Mutation evidence: adding an `organization_id`, an `identity_id` or a `seats`
    field to `MemberView` fails the field-set equality; a second query that
    recomputes the roster diverges from `store.org_members`.
- **Gate label:** the READ is 🟢 **AGENT-SAFE** (fixtures / real Postgres). It
  moves no value and mints nothing. Deploying the Console and flipping any flag
  stay 🔴 **OWNER-GATE**, as does admin-gating the roster if the owner overrules
  the door above.
- **No migration:** a read over `org_membership` + `user_identity` in `001`
  already ships — no new table, no new column. *(R1 note for completeness: were a
  migration ever needed, the next free Customer-Console number is taken at build
  time by listing `infra/customer_console/` — never written ahead; this item needs
  none.)*
- **The SC-2b consumer.** The manage-seats UI (SC-2b, `subscription_console.md`
  SC-2, WS-30's) renders this member list **beside** the seats (item (g)) and the
  assign/release controls (item (h)) — the admin picks a member from the roster
  and assigns them an available seat. The read's **surface transport mirrors the
  seats read's** (`seats/route.ts` / `catalog/route.ts`): a Next BFF hop
  presenting this deployment's own `cc_live_…` org key, NOT the gateway
  `seat_admin` proxy (that proxy is the WRITE's transport, §9 residual 7). The
  surface slice is WS-30's; this item is the backend read + its data source.

**(j) The MANUAL / bank-transfer activation — the OFFLINE twin of
`payments.fulfil`** — ✅ **BUILT 2026-08-21 (WS-31, `cc-manual-activate`)**: one
route, one request model, one new ledger reason, no migration. Platform staff
activate a PAID plan for a customer that paid OUT OF BAND (bank transfer, cash,
cheque) — there is no Razorpay order, and `payments.fulfil` (the checkout writer)
is fenced to exactly its two capture/redemption call sites (done-when 9), so the
offline path is a **sibling** that reuses the same store seams, never a third
`fulfil` call site. `org_subscription.provider` is `CHECK (razorpay | manual)`
(`001_customer_console.sql:163`) and `'manual'` had no writer until this — the
schema pre-provisioned exactly this door.

- **Route:** `POST /billing/subscriptions/activate`
  (`main.py::activate_subscription_manual`).
- **Auth:** the **`Operator`** door — a cross-org staff act that NAMES the org by
  `org_slug`, exactly as `POST /billing/seats` does. **R11 does not bind a
  named-org staff route** (the operator credential carries no tenant), but the org
  is still resolved from the validated slug (`_org_id`, 404 if unknown), never
  taken as a body identity. A customer `cc_live_` org key, a `cc_depl_`
  deployment key and no-auth are each **401** — the same refusal every other
  Operator route gives, and it is NOT reachable by any customer or deployment
  credential.
- **Behaviour (one transaction, the same seams `fulfil` uses, minus the order):**
  `store.activate_subscription(provider='manual', …NULL provider ids…)` writes
  `status='active'` with a real period (term from the request, default
  `payments.SUBSCRIPTION_TERM_MONTHS`); `store.grant_seats(reason='manual')`
  grants the plan's PAID seats; `store.add_credit(reason=LEDGER_REASON_MANUAL,
  ref=<reference>)` runs only when the request carries `credits`. It does **not**
  touch `organization.status` — same as `fulfil` (done-when 16). The response
  surfaces the activated subscription plus the `_seat_grid` and credit balance the
  reads already emit — never a recompute.
- **Idempotency (the double-grant guard):** activating grants paid capacity and
  `grant_seats`/`add_credit` are append-only INSERTs, so an org already holding an
  **active** subscription is refused **409** (`already_active`) — the simpler safe
  rule the ticket named. An operator adjusts a live term through the seat/credit
  routes, never by re-activating; a `trial` (or any non-active) subscription, and
  an org with no subscription row, activate. Because the 409 is a check-then-grant,
  it is **serialised by an org-keyed advisory lock** —
  `store.lock_org_activation(conn, org_id=…)`, the `lock_seat_capacity` /
  `lock_discount_capacity` idiom (`pg_advisory_xact_lock(hashtext('activation:<org_id>'))`),
  taken as the first statement of the transaction, before the status read, and
  auto-released at txn end. Per-org key, so activations of different orgs never
  serialise. `FOR UPDATE` alone would not do (a fresh org has no `org_subscription`
  row to lock). So the guarantee — **exactly one seat grant, one ledger row, one
  subscription row** — holds under **concurrency** (two simultaneous activations of
  one fresh org), not merely a sequential repeat.
- **Audit:** `_audit(action="subscription.activate_manual", actor="operator")`
  with `reason='manual'`, the operator's free-text `reference`, the plan, seats
  and term in the JSONB `detail` (`control_audit` has no `reason` column, so the
  structured facts ride there, as every other audit does).
- **The ledger reason:** `credits.LEDGER_REASONS` grew one member,
  `LEDGER_REASON_MANUAL = "manual"` — the offline twin of `purchase`, its own word
  so a term settled by bank transfer stays distinguishable from a processor
  capture, and the same word `seat_grant.reason`, the audit row and
  `org_subscription.provider` all carry for this activation. `credit_ledger.reason`
  is bare TEXT with no CHECK (R6, `credits.py`), so the addition needs no
  migration; the value-level fence is the vocabulary set and the `add_credit`
  call-site scan, both green with `'manual'` in them.
- **Fences (R7/R8), in
  `tests/unit/test_customer_console_payments.py::TestTheManualActivation`**
  (already on §7's list and pr-check's skip-guard), all against a real Postgres:
  the happy path; credits-optional; `provider='manual'` not `'none'`; a custom
  term; idempotency (409, no double-grant); **the concurrency proof** (two threads
  activating one fresh org, released on a `threading.Barrier`, land exactly one
  grant / credit / subscription and results `[200, 409]` — red-first without
  `lock_org_activation`, ten iterations, the `test_a_concurrent_double_redeem`
  idiom); unknown/inactive plan → 400 writing
  nothing; unknown org → 404; **authz mutation-proved** (org key / deployment key
  / no-auth → 401 and write nothing, the operator admitted; the 401 shown red
  first by neutralising the guard via FastAPI `dependency_overrides` and
  restoring it — no source edit); the provider CHECK and the ledger vocabulary
  unweakened.
- **Owner-gated, unchanged:** the Console deploys nowhere (ships DARK, no flag,
  following the reads), the operator token is owner-held, and issuing a
  `cc_depl_`/operator credential is §8's. This item is the route existing, not
  running. *(R1: no migration is needed here; were one ever required, the next
  free Customer-Console number is taken at build time by listing
  `infra/customer_console/`, never written ahead.)*

**CP-2h · Seat assignments — the whole experience, both personas — MINTED
2026-08-24** (owner instruction, same day as proposed: “can you also get it done
on the app itself so the customer itself can give access to seats, see the
number of active seats and the number of seats available, as well as be able to
release seats”). **D-SEAT-1…7 are thereby RECORDED as proposed below, plus
D-SEAT-7 (new, the release-consequences ruling the owner asked for):** Written after the owner's live E2E hit the Settings →
Organization → Seat assignments tab reading “not configured for this
deployment”, and asked for the full flow — use cases and edge cases, customer
and operator — to be ironed out. Decisions D-SEAT-1…6 below are the owner's;
an agent builds none of this until a board row exists.

**What is TRUE today (measured 2026-08-24 — re-verify anchors at dispatch):**

1. The model is right and already fenced: membership ≠ seat; `seat_counts`
   (purchased / assigned / available, clamped, plus the server-computed
   `oversubscribed` flag) is computed once, Console-side (D32.5); the partial
   unique index makes double-assignment impossible; “Unassigned is a state,
   not an absence” (LS-7).
2. `resolve_for_signin` AUTO-ALLOCATES a Core seat on a member's first admitted
   sign-in — the seat cap is real because a person cannot become a user
   without the Console allocating a seat (`console_resolve.py`).
3. The gateway already carries the multi-tenant-correct seat-admin door:
   `POST /seats/assign` + `/seats/release` proxy to the Console's deployment-key
   `seat_admin` capability, org derived from the session, never from input
   (`routes/seats.py`, fenced by `test_seat_admin_proxy_route.py`).
4. The Settings tab's UI is BUILT (counts, Seated/Unassigned roster,
   assign/release, the Console's own buy-more sentence on a cap 409, the
   oversubscribed badge) — but its BFF (`api/billing/_console.ts`) calls the
   Console DIRECTLY with `CUSTOMER_CONSOLE_URL` + a per-org
   `CUSTOMER_CONSOLE_ORG_KEY` env var. On a shared multi-tenant box no single
   org key is correct, the env is unset, and the tab fails closed to
   “unconfigured” — which is the state the owner photographed. The surface is
   dark for a STRUCTURAL reason, not a missing flag flip.

**The one structural decision (D-SEAT-4, recommended first):** the customer
seat surface must reach the Console THROUGH THE GATEWAY's deployment-key door
— the seam that already exists for writes — with a matching gateway READ proxy
for `seat_counts` + per-member seat state; the BFF→Console org-key path for
seats is then retired (CLAUDE.md §5: no second way). A per-org env key on a
shared deployment is the single-tenant assumption wearing a new hat.

**The flow proposed, customer side:**

- **Invite (D-SEAT-1).** Inviting NEVER blocks on seats — membership is free;
  the seat is the paid thing. The invite surface shows availability inline
  (“2 of 3 seats free”) and, at zero, says out loud: “No free seat — they'll
  join as Unassigned and can't enter the workspace until one is free.”
  Rationale: seat purchase is operator-mediated bank transfer today (H-14), so
  coupling invite to purchase would block team setup on a payment round-trip.
- **First sign-in (D-SEAT-2).** Keep auto-allocation when a seat is free
  (today's behaviour — zero-friction for the ordinary case). When none is
  free, no session starts, and the person waits on the sign-in page with one
  card (`signin_and_joining.md` §3.2, SGN-7, dark behind `SEAT_WAITING_ORGS`).
  Vijay approved this on task 6610,
  question 3, 2026-12-27. It replaces “admit the member”. Never a raw 409.
  The Members list marks the row “waits for a seat”.
- **The Seats tab.** Counts always on top, verbatim from the Console; roster
  states: Seated · Unassigned · Awaiting seat (invited, not yet signed in);
  Assign / Release per row; cap 409 renders the Console's buy-more sentence
  (all built). Add: the count of people BLOCKED waiting is surfaced beside the
  counts, because that number is the admin's to-do.
- **Buy more.** Until Razorpay (H-14), “buy more seats” files a request the
  operator sees (the Requests tab exists) rather than dead-ending.
- **Release (D-SEAT-3).** Releasing frees the seat immediately; the released
  member keeps membership and their roster row, and loses ENTRY at their next
  resolve (the session-TTL window is stated in the UI copy, not hidden).
- **Remove vs suspend (D-SEAT-5).** Removing a member auto-releases their
  seat (a seat held by a non-member is a leak). Suspending KEEPS the seat —
  suspend/unsuspend cycles must not churn seat history; releasing a suspended
  member's seat is a separate, explicit act.
- **The owner (D-SEAT-6).** The owner occupies a seat like anyone else — one
  rule, no special case; the plan minimum of one seat is why an org of one
  always works.

**Operator side:** set seats-purchased at activation and adjust on payment
(built); see per-org assigned/purchased and the oversubscribed flag in the
customer detail; reducing purchased below assigned WARNS and sets the flag but
NEVER auto-releases — divergence is reported, never auto-corrected, same
doctrine as reconciliation (§6.2 of the delivery framework). Offboarding
already releases seats via CP-2g's purge.

**Edge cases the build must fence (R7):** concurrent assigns (the DB index
wins, the loser gets the cap sentence); re-inviting a previously released
member (roster row persists, assign re-mints); oversubscribed clamp
(`available` never negative); the unseated member's experience on EVERY
surface (API calls refuse cleanly, not just the shell); seat writes when the
Console is down (fail closed, nothing changes, the tab says so — built).

**D-SEAT-7 — what releasing a seat DOES and DOES NOT do (recorded
2026-08-24, owner's direct question):**

- **Console:** the `seat_assignment` row is stamped `released_at` and KEPT —
  seat history is billing evidence, never deleted. Capacity frees instantly;
  `seat_counts` reflects it on the next read.
- **Data: NOTHING happens to it.** Seats gate ENTRY, not data. Every object the
  person created or touched — tasks, chats, projects, documents, CRM records,
  messages, their Personal-Center content — is ORGANIZATION data on the tenant
  plane and stays exactly where it is, under the org's normal visibility rules
  (private → Center → org, D12). Releasing a seat deletes nothing, hides
  nothing, reassigns nothing.
- **The person:** keeps their membership and their roster row (**Unassigned**).
  An already-open session lives until its next resolve (the TTL window, stated
  in UI copy). At that next resolve: a FREE seat re-seats them automatically —
  **seats are capacity, not access control** — and no free seat holds them at
  the gate (D-SEAT-2's waiting card).
- **Therefore, loudly, in the UI:** *release is not removal.* To bar a person,
  suspend or remove them on the Members tab (remove auto-releases their seat,
  D-SEAT-5; their data STILL remains org property under the existing
  member-removal doctrine). Releasing while a seat stays free is a no-op from
  the person's point of view by design — the admin who wants both the seat back
  AND the person out performs two acts, and the UI says so.

**Done-when (sketch, to be narrowed at mint):** (1) the Seats tab works on the
shared box with NO per-org env, through the gateway door; (2) an invite at
zero seats lands a member who is visibly Awaiting seat and is held at the
waiting card, and assigning a seat admits them on their next resolve; (3) the
blocked-count is visible to the admin; (4) buy-more files a visible request;
(5) remove releases the seat, suspend does not — each fenced.

**Slice 1 — the D-SEAT-4 reroute — BUILT 2026-08-24, repaired (round 1) the same
day.** Done-when **1** is met **for a SINGLE-membership admin who is `owner` or
`admin` in the Console registry**, and that qualification is the whole of the
slice's honesty:

- **A multi-org actor gets a permanent 409.** `_admin_scheme_for_deployment`
  refuses to guess between two admissible orgs (the chooser is a named non-goal),
  so an email holding memberships in two organizations placed on this box has NO
  seat surface at all. Repair round 1 made that state say so instead of reading
  as an outage; it did not remove it.
- **And it is reachable CROSS-TENANT by an unrelated org.**
  `store.deployment_visible_orgs` (`store.py` ~:722) joins `org_membership`
  **without consulting `status`** — deliberately, as CP-2b clause 4 words the
  predicate, and already recorded there as a finding. Consequence, unrecorded
  until now: an admin of org B who *invites* org A's owner's email creates an
  `invited` row in B, which makes that email multi-org, which turns off **org A's
  entire seat surface** — a switch org A neither owns nor can see, with no UI
  anywhere explaining why. No data crosses; the damage is availability, and the
  actor is outside the affected tenant.
  **Dated 2026-12-29:** the note of task 7052 in CP-2b holds the rule.
- **The tenant/registry org mismatch is the same root.** The org this read and
  these writes resolve is the REGISTRY's (placement ∩ membership), never the
  tenant org the caller is signed into. Where those differ, an actor reads and
  writes the *wrong* org's seats from the right org's page (P2 — no unauthorized
  disclosure of another tenant's data beyond its seat roster, but a wrong-tenant
  WRITE). Nothing compares them today.

**Slice 2 gains an item, and it goes FIRST — thread the caller's SESSION
organization through, and VALIDATE it** *(added by repair round 1; it owns all
three defects above, and it precedes the waiting card because until it lands the
surface is simply wrong for a multi-org actor).* The gateway knows the tenant org
of the
authenticated session; it must carry that org to the Console, and the Console
must check it against the caller's admissible set rather than deriving one by
uniqueness. That turns "exactly one admissible org" from a precondition into a
comparison — which is precisely the §4 idiom `api/billing/_console.ts`
`requirePurchaser` already applies (*"the caller's organization must BE the
key's"*, added 2026-08-19, after the same class of bug: capability answered *may
they buy* while the credential decided *whose account*). R11 is preserved because
the org still comes from the authenticated session and never from request input.
Fixes, together: the multi-org 409, the cross-tenant switch-off above, and the
registry-vs-tenant mismatch. *(Anchor, re-verify at dispatch:
`acb_auth.roles.UserContext.organization_id` is where the gateway already holds
it. The one thing slice 2 must SETTLE rather than assume is whether that id and
the Console's `organization.id` are the same id space — if they are not, the
comparison is on the slug, and asserting sameness without checking is how this
class of bug got here in the first place.)*

The rest of slices 2-5 remain, deliberately untouched here (no waiting card, no
invite banner, no Awaiting-seat state, no blocked count, no buy-more request).
What shipped, one layer per line:

- **Console** — `POST /registry/seats/overview` beside the two `seat_admin`
  writes, on the SAME capability and the SAME `_admin_scheme_context` role gate
  (`owner|admin`): "may read the roster and the counts" is the same question as
  "may move a seat", so a second, looser gate would be a policy nobody asked
  for. It returns `SeatOverviewView` = `SeatsView`'s `_seat_grid` plus
  `MembersView`'s `store.org_members` ⋈ `store.live_seats_by_email`, in ONE
  transaction — **two existing models composed, no new SQL, no second seat
  vocabulary (D32.5), no migration**. *(PLN-5a, 2026-12-25, adds two lists beside
  them: `tiers` and `tier_changes`. PLN-5b gives the same two lists to the operator
  in `GET /billing/summary`. `seat_plans.md` §11.2 owns them.)* POST rather than GET so the actor travels
  in the body exactly as the sibling writes send it; a GET would need a header or
  a query string, i.e. a second way to say who is asking on the one axis where a
  second way turns a derivation into an assertion. A `suspended` org can still
  read (the §9.3(5) reasoning — it is the one deciding whether to buy); a
  `deleted` one cannot.
- **`acb_auth.console_resolve`** — `seat_overview_on_console`, the third arm on
  the ONE Console client, sharing the extracted `_post_seat_call` transport with
  the two writes so there is one bearer, one timeout and one verdict-vs-outage
  policy. Non-allocating: it never touches `resolve_for_signin`, so the cap
  cannot be farmed through it. `routes/seats.py` was already an allowed importer,
  so the four-caller boundary did not widen.
- **Gateway** — `GET /seats/overview`, session-derived actor, relaying the
  Console's 403/409 as themselves. 503 on an unwired box via
  `_unwired_read_refusal()` — the same status as the write arm, logged
  `seats.read_unwired` at WARNING rather than the write's `seats.write_unwired`
  ERROR, so an operator grepping for genuinely dark writes keeps finding writes.
- **Workbench** — ONE new hop, `src/app/api/org/seats/route.ts`, on the
  session-hop idiom (`proxyToGateway`), holding no Console URL and no key. *(The
  first draft added `assign/route.ts` + `release/route.ts` beside it; they were
  byte-identical to the ALREADY gateway-backed `api/billing/seats/{assign,
  release}` and were deleted in repair round 1 — the seam is the gateway route,
  and a second BFF file in front of it is a second way to say one thing,
  CLAUDE.md §5. The `/api/billing/` NAME on those two is now only a name; both
  hold no credential and reach the deployment-key door. Renaming them is a later
  slice's cosmetic move, not a reason to keep two implementations.)* The org-KEY
  path (`api/billing/_console.ts` and the billing pages) is **untouched** —
  those are per-org surfaces by construction.
- **UI** — `SeatsTab.tsx` reads `/api/org/seats` once for both halves and posts
  to `/api/billing/seats/{assign,release}`. Every UX semantic is unchanged
  except the read's outcome handling: the counts block, the buy-more sentence,
  the oversubscribed badge and the roster join are as they were, and no restyle.
  **Repair round 1 replaced the inline status branch with
  `interpretOverviewRead(status, payload)` in `lib/seatRoster.ts`** — five
  states, testable: 503 `unconfigured`, **403 `restricted`** (a calm
  founder-only sentence, no red banner — the Console ANSWERED, and since no
  Console door ever writes `role='admin'` (§6 CP-2f) this is every admin but the
  founder), **409 `ambiguous`** (its own multi-org sentence; a 409 carrying the
  write doors' `buy_more` degrades to `error` rather than telling a confident
  lie), and only the remainder `error`. Before it, every non-2xx that was not
  503 read "Could not read seats — the seat plane did not answer", so a refusal
  drew as an outage and an operator got a fabricated incident.
- **Fences (R7/R8)** — `tests/unit/test_customer_console_seat_overview.py` (R8,
  real Postgres, 21 tests, 0 skipped: the read is byte-identical to
  `GET /me/seats` + `GET /me/members`, org A never reads org B, a key placed on
  another box resolves nobody, capability/role/R11/lifecycle gates, and the read
  allocates nothing); `test_seat_admin_proxy_route.py` grew four classes for the
  overview route and its client (36 tests); `seatRoster.test.ts` grew the payload
  reader, `interpretOverviewRead`'s five outcomes (403 and the multi-org 409 are
  NOT errors; a `buy_more` 409 is), and a source scan pinning the tab off the
  org-KEY reads `GET /api/billing/seats` + `/api/billing/members` — deliberately
  narrower than "no `/api/billing/` string", because forbidding the prefix
  wholesale is what pushed the duplicate write pair into `/api/org/`.
  `test_customer_console_resolve.py`'s route-table parametrisation picked the new
  door up automatically and required its capability entry.

**Still DARK.** No live deployment key holds `seat_admin` and no environment sets
`CUSTOMER_CONSOLE_URL`/`_DEPLOYMENT_KEY`, so every layer refuses honestly today.
Granting the capability and landing the key are OWNER-GATE (§8 gates 7/8).

---

## 6A. CP-10 in detail — the AI-management refactor, artefact by artefact

**Written 2026-08-26 on owner directive:** *"move the entire model and AI management
system that we had earlier created within the command center, move it out and put it into
the operator console… manage the AI subscriptions that Metorite itself has and how it gets
served to all of the tenants… try as much as possible not to create new code, but to reuse
and refactor the existing code."*

**Every path and count below was measured against the tree on 2026-08-26.** Re-verify at
dispatch (§1.4 / R4) — this is an inventory, and inventories go stale.

### 6A.1 The governing constraint: this is a MOVE, and the budget is refactor

The capability is **already built**. It is built in the wrong place, and it is built once
per tenant instead of once for the platform. So the measure of a good slice here is **how
little new code it adds**, and the disposition tables below exist to make "reuse" a
checkable claim rather than an intention.

**Reuse arithmetic, stated up front so it can be held against the result:**

| | Lines | Disposition |
|---|---:|---|
| `settings/models/page.tsx` | 931 | **MOVE** — re-point `fetch()` targets, drop the tenant-only tabs |
| `lib/model-types.ts` | 235 | **MOVE** — the wire types survive the move; the *source* changes |
| 12 BFF route files under `api/settings/llm/*` + `api/models/*` | ~12 files | **REWRITE-AS-PROXY** — each collapses to the 8-line `proxyToConsole` idiom that already exists |
| `lib/console.ts` callers | — | **EXTEND** — one `export const` per route, beside `catalog`/`assignSeat`; ~6 lines each |
| `lib/route.ts::proxyToConsole` · `lib/staff.ts` gate | — | **REUSE UNCHANGED** — the operator door and its fail-closed staff gate already exist |
| `customer_console/router.py` reads | — | **REUSE UNCHANGED** — `resolve_tier`, `resolve_rate_card`, `provider_credential`, `decrypt_secret` |
| `customer_console/keys.py` | — | **REUSE** — `hash_secret`/`verify_secret`/Fernet idiom; SC-4g already borrowed it for discount codes |
| `acb_llm/model_limits.py` | 334 | **REUSE, RELOCATE LATER** — context-window and limit knowledge is what CP-5's tier-capabilities document is made of |
| gateway `settings.py` LLM routes | 15 routes, ~950 lines | **DELETE** (slice 4) — their function moves; ⚠️ `/llm/context-windows` and `/llm/health` are read-only and are the two to look at before deleting |
| `acb_llm/model_config.py` | 107 | **RETIRE** with `model_config` |
| `acb_llm/key_store.py` | 494 | **KEEP** — it still serves integrations and BYOK; it stops being the *platform* key path |

**Net new code is three things and nothing else:** the Console's write routes (slice 1–2),
the provider-subscription object (slice 5), and the fences. Everything else is a move, a
re-point, or a deletion.

### 6A.2 Inventory — what exists, and where each piece lands

#### (a) The Command Center surface — `workbench/control_plane/`

| Artefact | Today | Disposition |
|---|---|---|
| `src/app/settings/models/page.tsx` | 931-line three-tab console: **Providers** (tiles → slide-in panel with API-key entry), **Models** (all models from configured providers, all start hidden, eye-icon to enable), **Tiers** (expand to edit model assignment) | **MOVE** to `workbench/operator_console/src/app/models/page.tsx` |
| `src/lib/model-types.ts` | `LLMConfig`, `ProviderInfo`, `ModelInfo`, `TierInfo`, `PROVIDER_GUIDES`, `PROVIDER_COLOURS`, `PROVIDER_ICONS` | **MOVE** — ⚠️ this is the piece that makes the move cheap; do not re-derive these types from the Console's SQL |
| `src/app/api/settings/llm/route.ts` · `/tier` | GET config · POST tier assignment | **REWRITE-AS-PROXY** → Console |
| `…/llm/key/route.ts` | POST/DELETE provider API key | **REWRITE-AS-PROXY** → Console `provider_credential` |
| `…/llm/enabled-models/` + `[id]` | enable / disable a model | **REWRITE-AS-PROXY** |
| `…/llm/hidden-models/` + `[id]` | hide / unhide | **REWRITE-AS-PROXY** (or fold into enabled-models — see §6A.6) |
| `…/llm/provider-models/` + `/refresh` | list / refresh a provider's catalogue | **REWRITE-AS-PROXY** |
| `…/llm/test/route.ts` | test a tier end to end | **REWRITE-AS-PROXY** — ⚠️ valuable, and it becomes *more* useful on the operator side because it tests the platform account |
| `…/llm/health/route.ts` | LiteLLM health | **DECIDE at slice 3** — arguably an operator read; see §6A.6 |
| `src/app/api/models/route.ts` · `/all` | the model list the chat UI reads | ⚠️ **NOT the same thing — see §6A.6.** These serve *the product*, not the operator |
| the `Models` nav pane | `preview` since D49 | **DELETE** (slice 4) — `launch_surface.md` §2 already records this and requires the count fence to move in the same PR |

#### (b) The gateway — `apps/services/gateway/gateway/routes/settings.py`

15 LLM routes between `:586` and `:1544`, nine of them gated `require_permission("feature:models")`.

📌 **Measured, and it explains why this was safe to leave sitting there:**
**`feature:models` is granted by no migration.** A repo-wide search of `infra/postgres/`
returns nothing. Only a role holding `*` (the owner) can reach these routes today. So the
customer-facing model picker has been unreachable-in-practice for every ordinary member —
which is the right *outcome* arrived at by an accident of seeding rather than by design,
and D56 is what turns it into design.

| Routes | Disposition |
|---|---|
| `/llm/tier` · `/llm/key` · `/llm/enabled-models` (+ `custom-models`, DELETE) · `/llm/hidden-models` (+ DELETE) · `/llm/copilot-model` | **DELETE** at slice 4. These are the write path D32.7 removes |
| `/llm` (GET config) · `/llm/provider-models` | **DELETE** at slice 4; the operator equivalent is the Console's |
| `/llm/test` | **DELETE here, RE-CREATE on the Console side** — testing the *platform* account is an operator act |
| `/llm/health` · `/llm/context-windows` | ⚠️ **KEEP, pending §6A.6's decision** — both are read-only, and `context-windows` is the tenant's legitimate need to know its own limits |
| `/appearance` · `/branding` | **UNTOUCHED** — they share the file, not the concern |

#### (c) The `acb_llm` package — `packages/acb_llm/acb_llm/`

| Module | Lines | Disposition |
|---|---:|---|
| `key_store.py` | 494 | **KEEP.** It still serves **integrations** (`credential_type='integration'`) and **BYOK**. It stops being the path by which the *platform's* provider keys reach a call. ⚠️ `configure_litellm` (`:441`) is the process-global injection that §6 (f) gates — this refactor **shrinks its blast radius** (fewer orgs have platform keys to inject) and **does not close it**; do not claim otherwise |
| `model_config.py` | 107 | **RETIRE** with the table, slice 6 |
| `model_limits.py` | 334 | **REUSE** — context windows and clamps. This is the substance of CP-5's tier-capabilities document; relocating it to the Console is a later, separate move, not slice work |
| `client.py` `_TIER_ALIAS_MAP` (`:86`) | — | **REFACTOR to a cache**, exactly as D32.7 and CP-5 already specify: the Router publishes tier capabilities, this becomes a cache of that, not truth |
| `context.py` · `guardrails.py` · `prompt_cache.py` · `message_compress.py` · `tool_output.py` | — | **UNTOUCHED** — request-shaping, not model administration |

🆕 **2026-11-22 (task 625):** task 625 removed `configure_litellm` from `key_store.py`. Each direct call takes its key per call (D58.2), so no stored key is a process global now. With BYOK off, each call sends the platform key. With BYOK on, the bound organization's stored key wins. The env file never holds an organization's key. §6 (f) stays open for the `/v1` door (task 569).

#### (d) The tenant database

| Object | Today | Disposition |
|---|---|---|
| `model_config` (mig 35, re-keyed by mig **158**) | `(organization_id, key)` → `enabled_models`, `tier_overrides` | **STOP WRITING** (slice 4) → **DROP** (slice 6). ⚠️ Reason per D56.5: not a singleton — **per-tenant copies of one platform decision** |
| `provider_keys` (mig 08, re-keyed by **158**, typed by mig 11) | `(organization_id, provider)`, `credential_type ∈ {llm, integration}` | **KEEP.** The `integration` rows are untouched. The `llm` rows become **BYOK-only**; platform keys live in the Console's `provider_credential` |
| `infra/litellm/config.yaml` (181 lines) | tier aliases → provider models, `api_key: os.environ/…` | **RETIRE as runtime truth.** ⚠️ It is already only a *seed* — mig 35's header records that the git-tracked files were imported once and *"the DB becomes the sole source of truth"*. Its tier rows are the same four the Console's `002_seed_catalog.sql` already seeds into `tier_binding`. **Do not migrate it twice** |

#### (e) The Console — `apps/services/customer_console/`

| Artefact | Today | Disposition |
|---|---|---|
| `router.py::resolve_tier` (`:69`) | newest `tier_binding` row whose `effective_from` has passed | **REUSE UNCHANGED** |
| `router.py::resolve_rate_card` (`:96`) | same shape over `model_rate_card` | **REUSE UNCHANGED** |
| `router.py::provider_credential` (`:165`) | BYOK-preferring read, falls back to the platform row | **REUSE UNCHANGED** — 🔴 and note it reads a table with **zero writers**, which is slice 1 |
| `router.py::decrypt_secret` / `_fernet()` | Fernet over `CUSTOMER_CONSOLE_ENCRYPTION_KEY` | **REUSE** for the write side |
| `keys.py` | `mint_key` / `hash_secret` / `verify_secret` / `split_key` | **REUSE** the pattern — SC-4g already did this for discount codes, which is the precedent to follow rather than a new one to invent |
| `main.py` operator routes | the `Operator` credential and its door | **REUSE** — CP-10's routes go behind the same door |

#### (f) The Operator Console — `workbench/operator_console/`

| Artefact | Disposition |
|---|---|
| `lib/route.ts::proxyToConsole` (`:51`) | **REUSE UNCHANGED.** Already does staff-gate → call → relay → 503-on-unconfigured. Every CP-10 BFF route is this function plus a one-line caller |
| `lib/staff.ts` | **REUSE UNCHANGED** — the fail-closed staff gate |
| `lib/console.ts` | **EXTEND** — add `providerKeys`, `putProviderKey`, `revokeProviderKey`, `tierBindings`, `bindTier`, `rateCards`, `priceModel` beside the existing eleven `export const` callers. Follow `catalog` (`:98`) exactly |
| `app/models/page.tsx` | **NEW LOCATION** for the moved 931-line surface |
| `app/Header.tsx` | **EXTEND** — one nav entry |
| ⚠️ design system | **D35.4: the operator console is deliberately NOT on the customer design system.** The moved page imports `@/components/ui/Button`, `@/components/Icon` and `@/components/Tabs` from `control_plane`. Those do not exist in `operator_console` and **must not be imported across the workbench boundary** — §2.4 measures the cross-import count as *zero* and that is load-bearing. Either port the three primitives as plain-CSS equivalents, or restyle. **This is the single largest piece of real work in the move, and it must be budgeted at slice 3 rather than discovered there** |

### 6A.3 The AI subscriptions Metorite holds — the genuinely new object

The owner asked to manage *"the AI subscriptions that Metorite itself has and how it gets
served to all of the tenants."* Half of that exists: `provider_credential` is the account,
`tier_binding` is how it is served. **The subscription itself is modelled nowhere.**

One new Console table, `provider_subscription`, additive and idempotent like the rest of
that ladder:

| Column | Why |
|---|---|
| `provider` | joins to `provider_credential.provider` |
| `plan_label` | what we bought — free text; vendors' plan names are not a vocabulary we control |
| `quota_kind` · `quota_amount` · `quota_period` | tokens/requests/spend per day/month — the shape vendors actually sell |
| `rate_limit_rpm` · `rate_limit_tpm` | the operational number that causes incidents |
| `spend_to_date` · `spend_currency` · `period_start` | ⚠️ **operator-entered or vendor-API-fed, never inferred from `usage_event`** — our metering counts what we served, not what the vendor billed, and conflating them makes a reconciliation impossible |
| `renews_at` · `notes` | the renewal is a calendar fact somebody has to act on |

⚠️ **What this table must NOT become.** It is a *record of what we bought*, not a second
metering system. `usage_event` and `credit_ledger` remain the only sources of what a
customer consumed. A "spend" column that silently disagrees with the ledger is the defect
this warning exists to prevent — which is why `spend_to_date` is explicitly a
**vendor-side** figure, and the interesting number is the **difference** between it and
our metered cost. That difference is the margin, and reporting it is the point.

### 6A.4 "How it gets served to all of the tenants" — the serving chain, end to end

Written out because this is the half that has no single home today, and an implementer who
cannot see the whole chain will re-point one link and think they are done:

```
operator sets a tier binding        →  tier_binding (Console DB)
operator installs a provider key    →  provider_credential (Console DB)   ← slice 1
                                          │
  tenant agent asks for "tier-balanced"   │
        │                                 ▼
        ├─► gateway /v1  ─────────►  Console Router  ─► resolve_tier ─► model
        │                                              ─► provider_credential ─► secret
        │                                              ─► resolve_rate_card ─► credits
        │                                              ─► litellm.acompletion(…)
        └─► (BYOK org) same path, provider_credential(organization_id=…) wins
```

**Three properties this chain must keep, and each is already decided:**

1. **The tenant never names a model.** A bare model id is **400, not coerced** (D32.7) —
   silent coercion hides a misconfigured agent behind a bill.
2. **A tier re-point reaches every tenant with no tenant deploy.** That is the whole value
   of the indirection, and it is CP-5's acceptance clause.
3. **A rate-card change never re-rates history.** Both resolvers take *newest row whose
   `effective_from` has passed*, so the write contract is INSERT-only (§6A.5).

### 6A.5 The write contract — INSERT with `effective_from`, never UPDATE

Restated here because it is the one rule an implementer of a CRUD surface will break by
habit: **an admin UI naturally writes UPDATEs, and this one must not.**

- **`tier_binding`, `model_rate_card`** — INSERT only. Re-pointing and re-pricing are
  appends. A past `usage_event` must always be re-rateable against the card that was in
  force when it happened.
- **`provider_credential`** — INSERT to add, `revoked_at` to remove. The partial unique
  index (`004_provider_keys.sql:45`) is built for exactly this: one live row per
  `(provider, org)`, replaceable without blocking.
- **`provider_subscription`** — the one table where UPDATE is correct, because it records
  a mutable external fact rather than a priced decision.

🔴 **Fence it structurally:** grep the tree for `UPDATE tier_binding` / `UPDATE
model_rate_card`. R7 prefers a structural assertion over an example test precisely because
the next agent has not read this paragraph.

### 6A.6 Four decisions this ticket must take deliberately, not by accident

Named so they are answered in a PR body rather than settled by whoever types first:

1. **`/api/models` and `/api/models/all` are NOT part of this move.** They serve the
   product — the model list a chat surface reads. Under D32.7 the product should be
   reading **tiers**, not models, so these are a *separate* question about whether the
   chat UI still offers a picker. ⚠️ **Do not fold them into slice 4 and delete them**;
   confirm what reads them first.
2. **`hidden-models` vs `enabled-models` is one concept with two tables' worth of API.**
   `model_config`'s `enabled_models` key stores `{"enabled": [...], "hidden": [...]}` —
   one blob. The move is the moment to collapse the two route families into one, or to
   decide deliberately that they stay two.
3. **`/llm/health` and `/llm/context-windows` — tenant read or operator read?**
   `context-windows` is the tenant's legitimate need to know its own limits and should
   probably survive as a tenant read backed by the Router's tier document.
   `health` is an operator concern. Deleting both at slice 4 without deciding is how a
   working diagnostic disappears.
4. **`feature:models` becomes dead.** Nine routes depend on it and no migration grants it.
   When those routes go, the permission has no consumers. **Leave the row; remove the
   dependency.** Revoking a permission to hide a capability is the D49.3 defect, and a
   grant that nobody holds costs nothing.

### 6A.7 Data migration — what moves, and what is re-entered by hand

⚠️ **There is deliberately no automated tenant→Console data move**, and the reason is that
the rows are not worth moving:

| Data | Volume today | Treatment |
|---|---|---|
| Platform provider keys (`provider_keys` where `credential_type='llm'`, org = `default`) | a handful, one per provider | **Re-entered by the owner through slice 1's route.** They are secrets; an automated cross-plane copy of secrets is a worse artefact than typing them once. 🔴 Owner act, §6 (e)/(f) |
| Tier bindings | four rows, already seeded identically into `tier_binding` by `002_seed_catalog.sql` | **Nothing to move** — verify they agree, then delete the tenant side |
| Enabled/hidden model lists | one JSON blob per org | **Re-entered if wanted.** Under D32.7 the customer-facing list stops existing; what survives is the operator's, and it is small |
| BYOK keys | none today | **N/A now**, and the path is `provider_credential(organization_id=…)` when it exists |

**So slice 6's drop of `model_config` strands nothing** — which is the fact that makes
this refactor cheap, and it should be re-verified (`SELECT count(*) FROM model_config`)
before the drop rather than trusted from this table.

### 6A.8 Verification

```bash
# Console side — R8, against a real Postgres
uv run pytest tests/unit/test_customer_console_sql.py \
              tests/unit/test_customer_console_router.py -q

# The fence that must still pass, unchanged: CP-10 builds the mechanism to
# price, and prices nothing
uv run pytest tests/unit/test_customer_console_sql.py \
              -k test_the_rate_card_ships_unpriced -q

# Both workbenches
cd workbench/operator_console && npx tsc --noEmit && npx vitest run
cd workbench/control_plane   && npx tsc --noEmit && npx vitest run

# The cross-workbench boundary §2.4 measures as zero — it must stay zero
rg -n "control_plane" workbench/operator_console/src/   # expect: no hits

# The launch surface count fence moves with slice 4
cd workbench/control_plane && npx vitest run src/lib/nav.test.ts
```

⚠️ Never run `tests/unit/` as a bare directory (CLAUDE.md §6) — name the files.

---

### 6A.9 The AI access model — `(task, tier)`, and why it survives multimodal (D60)

**Rewritten 2026-08-26.** An earlier draft of this section (D59.2/D59.3) put a `modality`
column on the **tier**. ⚠️ **That does not survive a model that does several jobs**, and it
is corrected here rather than quietly edited, because the wrong version was briefly the
recorded design.

#### The problem with modality-on-the-tier, in one line

If `tier-balanced` binds to a model that does text *and* vision *and* image generation,
**one `modality` value on that tier cannot express it** — and the design needs a special
case for exactly the future we are designing for. **A model that needs a special case for
"one model, many jobs" is the wrong model.**

#### Three concepts, separated

| Concept | The question it answers | Belongs to | Example |
|---|---|---|---|
| **Task** | *what is being asked* | the **call** | `chat` · `vision` · `transcribe` · `speak` · `image` · `embed` · `decide` (D75, §6A.14) |
| **Tier** | *which performance / cost rung* | the **choice** | `fast` · `balanced` · `powerful` |
| **Capability** | *what a model can do, and how it is invoked for that* | the **model** | `gpt-4o` does `chat` via `acompletion`, `image` via `aimage_generation` |

Today all three are tangled in one flat string: `tier-fast` is a *tier*, `tier-stt` is a
*task*, and the invocation verb is a Python `frozenset` (`acb_llm/client.py:95`).

#### The shape

```
model_capability                    -- what a model CAN do, and HOW it is called
  model         TEXT                -- 'openai/gpt-4o'
  task          TEXT                -- chat | vision | transcribe | speak | image | embed
  invocation    TEXT                -- the HANDLER, not merely a litellm verb.
                                    -- litellm family: acompletion | atranscription |
                                    --   aspeech | aimage_generation | aembedding
                                    -- native family: e.g. assemblyai (submit-then-poll)
                                    -- ⚠️ see §6A.10 G-2 — `acb_stt` already proves not
                                    -- every provider fits a litellm verb, and its
                                    -- SttProvider pattern is what to WIDEN here
  streams       BOOLEAN             -- only chat and speak; CP-4b consumes this
  PRIMARY KEY (model, task)

tier_binding                        -- which model serves (task, tier)   [+ task column]
  task           TEXT
  tier           TEXT               -- fast | balanced | powerful
  model          TEXT
  effective_from TIMESTAMPTZ
  PRIMARY KEY (task, tier, effective_from)

model_rate_card                     -- what it costs   [+ task, + unit]
  model          TEXT
  task           TEXT               -- the SAME model costs differently per task
  unit           TEXT               -- token_1k | second | character | image
  …rates…
  effective_from TIMESTAMPTZ
  PRIMARY KEY (model, task, effective_from)
```

**Resolution is two steps, and the second is the future-proofing:**

1. `(task, tier) → model` — from `tier_binding`
2. `(model, task) → invocation` — from `model_capability`

⚠️ **Why step 2 keys on `(model, task)` and not on task alone.** A multimodal model may
expose image generation through its **chat** endpoint while another provider exposes the
same task through a dedicated images endpoint. **Same task, different verb, depending on
the model.** Deriving the verb from the task alone breaks the first time two providers
disagree — and they already do.

#### Multimodal needs no special case, and that is the test

```
model_capability                          tier_binding
  ('openai/gpt-4o','chat',  'acompletion')      ('chat', 'balanced','openai/gpt-4o')
  ('openai/gpt-4o','vision','acompletion')      ('vision','balanced','openai/gpt-4o')
  ('openai/gpt-4o','image', 'aimage_generation')('image', 'balanced','openai/gpt-4o')
  ('openai/gpt-4o','speak', 'aspeech')          ('speak', 'balanced','openai/gpt-4o')
```

**Nothing in the schema knows or cares that it is the same model.** Swapping images to a
specialist tomorrow is one INSERT and touches nothing else.

📌 **There is deliberately no `multimodal` flag.** If a future change needs one, this
design has already failed.

#### The flat slugs survive as aliases — which is what makes it affordable

`tier-fast` → `(chat, fast)` · `tier-balanced` → `(chat, balanced)` ·
`tier-powerful` → `(chat, powerful)` · `tier-stt` → `(transcribe, ·)`

**The 80+ hardcoded call sites do not change** (D59.4). ✅ And the alias table already
exists: `_TIER_ALIAS_MAP` (`client.py:86`) is exactly this mapping, in Python. It **moves
to data** and stops being a mirror that the file itself warns *"must stay in sync with
`v1_compat.py._TIER_NAME_TO_ID`"*.

#### 🔴 Pricing — the gap that is live today

**`credits.rate_call` is tokens-only.** Measured: it divides `fresh_prompt_tokens` /
`cached_tokens` / `completion_tokens` by 1000 against per-1k rates and **knows no other
unit**. `model_rate_card` carries only those three columns; `usage_event` records only
those three counters.

| Task | Priced how, in reality | Expressible today |
|---|---|---|
| `chat` · `embed` | per 1k tokens | ✅ |
| `decide` | input tokens only. Output is free (D75) | ✅ the `tokens` unit, with a zero output price |
| `transcribe` | **per minute of audio** (D19.2 says so in terms) | 🔴 **no** |
| `speak` | per character, or per second | 🔴 **no** |
| `image` | per image, by size and quality | 🔴 **no** |

⚠️ **So `tier-stt` — which ships in production seed today — cannot be priced**, and that
is true *before* any multimodal work. This hole predates the question that found it and
would have surfaced the day anyone tried to price the card.

**The fix:** `model_rate_card` keys on `(model, task, effective_from)` and carries a
`unit`. `usage_event` gains `task`, `quantity`, `unit` — **nullable, R6-safe**; the token
columns stay, because chat is the common case and they are indexed and load-bearing.
`rate_call` grows a unit branch.

#### Four rules that keep it robust

1. **Degradation stays WITHIN a task.** D32.8's *"degrade to `tier-fast`"* must mean
   `(image, powerful) → (image, fast)` — **never** `(image, powerful) → (chat, fast)`,
   which answers an image request with a paragraph. No cheaper rung for that task → the
   call is **refused**.
2. **An unbound task is a 400, never a coercion.** D32.7 already refuses a bare model id
   *"400, not coerced — silent coercion hides a misconfigured agent behind a bill."*
   Serving an image request from a text model is that defect in different clothes.
3. **Capability is not availability.** `model_capability` = what it *can* do;
   `tier_binding` = what we *use it for*. The operator's most valuable view is the **gap**
   between them: *"gpt-4o can generate images and we have not bound it to anything."*
4. **Streaming is per `(model, task)`.** Only `chat` and `speak` stream. **CP-4b**
   (minted, unbuilt) consumes this; §6B.5 warns that silently de-streaming a chat UI is a
   change nobody will attribute to the flag.

#### What does not change

The wire vocabulary (callers still name a tier slug) · **D32.7** (customers never see a
model) · **D58** (litellm SDK, credentials per call, no Proxy — the verb table sits behind
`set_provider_call()`, so this stays one seam) · the INSERT-only write contract (§6A.5) ·
`test_the_rate_card_ships_unpriced` — **this design builds the mechanism to price
correctly and prices nothing.**

#### Order

| # | Step | Size | Home |
|---|---|---|---|
| 1 | `model_capability` + `task` on `tier_binding` + Router two-step resolution | small | ✅ **BUILT — CP-10 slice 2, 2026-08-27** (migration 010) |
| 2 | `unit` on the rate card, `task`/`quantity`/`unit` on `usage_event`, the `rate_call` branch | small | ✅ **BUILT — CP-10 slice 2, 2026-08-27.** Closes **H-45** |
| 3 | Operator catalog PLANE over capabilities, bindings and rates | small | ✅ **BUILT — CP-10 slice 3 (routes, 2026-08-27) + slice 3b (the `/models` surface, 2026-08-27).** The tenant-side copy is deleted by CP-5 (#145) |
| 3c | Operator surface for OUR provider accounts | small | ✅ **BUILT — CP-10 slice 4, 2026-08-28.** `/providers`, over the `GET/POST /providers/credentials` + revoke routes slice 1 shipped. See below |
| 4 | Feature→tier registry, generalising the Apps manifest precedent | **large — 80+ sites** | its own ticket (**H-44**) |
| 5 | Customer-visible tier choice in chat | medium | after 1–4 |

⚠️ **Do not let step 5 lead.** A picker over tiers whose invocation is a frozenset and
whose bindings are string literals would look finished and change nothing.

**CP-10 slice 4 — the provider-credential surface — BUILT 2026-08-28**
(`ws31-cp10s4-provider-credentials`).

This closed the last hand-run step in the AI chain. Slice 1 shipped
`GET /providers/credentials`, the install POST and the revoke POST in
2026-08-26. No page called them for two days. So installing the key that lets
the Router call a vendor meant an operator running curl against the Console.

Measured on the live Console on 2026-08-28: `provider_credential` held **0**
live rows. That single fact is why no AI call can be served, and no surface
said so.

The page reads the list SERVER-side with the caller's own token. The secret
crosses no read path, and the fence is structural rather than an example: the
Console's list query does not select `secret_enc`, and the client component
runs no `GET`.

⚠️ **Two wrong conclusions this page could cause, and both cost money.** An
operator reads a list and concludes "we are covered" when the only live row is
**revoked**, or when it is **scoped to one organization**. Each looks exactly
like coverage. `armedProviders` counts live AND platform rows only, and
`providers.test.ts` tests both mistakes.

⚠️ **Installing over a live credential ROTATES it** — the same POST revokes the
old row and inserts the new one in one transaction. The page says so before the
click, because a silent replacement reads as a duplicate insert.

⚠️ **Four things this design leaves open, and two of them are defects in it — see
§6A.10.** The register is deliberately a sibling section rather than a footnote here:
a design that lists its own open questions where nobody scrolls is a design that
reads as finished.

### 6A.10 The register — ALL EIGHT CLOSED by D61 (2026-08-26)

> ✅ **CLOSED THE SAME DAY.** This section was written as an open register at the
> owner's request (*"is anything still undecided?"*), and every item was then answered
> by **`work_plan.md` D61** on the directive *"make all the obvious decisions for me."*
> **Seven were agent calls** under the `agent-proposed, owner may overrule` convention;
> **one (G-1) had been mis-classified by me as an owner call** and is corrected in
> D61.1. The register is kept in full rather than deleted — the *reasoning* is what a
> future agent needs, and a closed question with no recorded answer gets re-opened.
>
> | Gap | Answer (D61) |
> |---|---|
> | **G-1** Router endpoint shape | **Per-task, OpenAI-shaped, one task at a time, `transcribe` first.** Not an owner call — the Router is an internal seam, and OpenAI's shapes are what litellm implements on both sides |
> | **G-2** `invocation` too narrow | **Widen `acb_stt`'s `SttProvider` pattern**; litellm verbs become one handler family, native providers another |
> | **G-3** who declares `vision` | **The caller. The Router never sniffs the payload** — D32.7 refuses inference in this exact area |
> | **G-4** `embed` vs D19.2 | **`pricing_mode` ∈ {`unpriced`, `absorbed`, `priced`}** — a zero cannot carry three meanings |
> | **G-5** tasks free text? | **Tasks are an allowlist; tiers stay free text.** Asymmetric on purpose |
> | **G-6** BYOK × multimodal | **BYOK is per provider, so per task-as-served. Partially-BYOK is a NORMAL state**, and no new table is needed |
> | **G-7** model deprecation | **`deprecated_at` on `model_capability`, surfaced in the catalog. Warns, never refuses** |
> | **G-8** per-org rate limits | **Deferred with a named trigger** — the first org burn that threatens a `provider_subscription` quota, or the first vendor 429 served onward |
>
> 🔴 **What remains owner-owed is NOT in this register** — it is money, credentials and
> external accounts, collected in `work_plan.md` **§6.0**. **None of it blocks building.**

#### The original register, kept for its reasoning


**Written 2026-08-26 on an adversarial re-read of §6A.9, at the owner's request** (*"is
anything still undecided about AI functionality and access?"*). Two of these are defects
in D60 itself, found by auditing it against the tree rather than against itself.

**Ranked by whether they block work that is about to start.**

---

#### 🔴 G-1 · The Router serves ONE task. D60 describes six.

**Measured:** `POST /v1/chat/completions` (`main.py:4538`) is **all of** the
`/v1` surface the Customer Console has. *(This line cited `main.py:2711` until
2026-08-30. The route had moved, and §6A.10a now holds the build contract.)*
There is no transcription endpoint, no images endpoint, no
speech endpoint, no embeddings endpoint.

So D60's catalog can *describe* `transcribe`, `image` and `speak`, and the Router has
**nowhere to serve them**. The tenant's own `atranscription` calls (×11) run locally and
would keep running locally after CP-11.

**The fork, and it is a real one:**

| Option | For | Against |
|---|---|---|
| **(a) Per-task endpoints**, OpenAI-shaped — `/v1/audio/transcriptions`, `/v1/images/generations`, `/v1/audio/speech` | Every SDK already speaks them; the request/response shapes are somebody else's problem | N endpoints to build, and each needs its own streaming/upload story |
| **(b) One generic `/v1/invoke`** taking `(task, tier, payload)` | One endpoint; new tasks need no new route | We invent a wire protocol; no SDK speaks it; file upload for audio is awkward |

**Recommendation (agent, owner may overrule): (a), added one task at a time as a task is
actually needed** — starting with `transcribe`, because it is the only non-chat task that
already ships. An endpoint nobody calls is CP-4's mistake repeated.

⚠️ **What this does NOT block:** CP-10 slice 1 (provider keys), CP-11 (chat serving), and
the whole credit path. **Chat is 96 of the 110 measured call sites.** This gap bounds how
much of the multimodal promise is reachable, not whether the next two tickets can start.

---

#### 🔴 G-2 · `invocation` is too narrow — not every provider is a litellm verb.

**D60.2 says the capability row carries "the litellm verb". That is wrong, and `acb_stt`
already proves it.**

`packages/acb_stt/` exists precisely because **AssemblyAI's batch API is submit-then-poll
and, in its own words, *"can't be expressed as a LiteLLM `atranscription` call"***. It is
reached by a **native provider**, selected by model prefix.

So `invocation` must name a **handler**, of which litellm verbs are one family and native
providers another.

✅ **And this is a reuse finding, not new work.** `acb_stt` is already the right shape,
built for one task:

- `SttProvider` — one interface callers talk to
- `resolve_stt_provider(alias)` — resolve alias → concrete model → **pick the provider that
  speaks it**
- `LiteLLMSTT` and `AssemblyAISTT` behind it

**That is D60's `(model, task) → invocation` step, already implemented for `transcribe`.**
The right move is to **widen this package's pattern to all tasks**, not to invent a second
dispatch abstraction beside it — which would be the CLAUDE.md §5 defect in the one place
this session has been most careful to avoid it.

⚠️ It also means `invocation` values are an **allowlist the Router knows**, never free
text — see G-5.

---

#### 🟡 G-3 · `vision` is not obviously a task, and nobody has decided who declares it.

`vision` uses the **same verb as chat** (`acompletion`); it differs only in which model is
bound. So the open question is **who decides a call is a vision call**:

- **the caller declares it** — explicit, and changes call sites, or
- **the Router sniffs the payload** for image parts — no caller change, but it is
  inference, and D32.7 is hostile to inference (*"a bare model id is rejected 400, not
  coerced"*).

⚠️ **Consequence if left open:** a chat call carrying an image silently goes to whatever
model `(chat, tier)` binds — which may not accept images — and fails at the provider with
an error the customer cannot act on. **Decide it inside CP-10 slice 2**; it is a
five-minute decision that gets expensive as a retrofit.

---

#### 🟡 G-4 · `embed` in D60 contradicts D19.2, which absorbs embeddings into the package price.

**D19.2 is explicit:** *"embeddings and WhatsApp per-number fees are absorbed into package
prices."* D60 lists `embed` as a task with a rate card, which reads as billable.

**Both are right about different things**, and the resolution must be written down or
somebody will "fix" the zero rows and start billing for something the price already
covers:

> **`embed` is a task for CAPABILITY and BINDING purposes** — an operator must be able to
> swap the embedding model — **and is rated ZERO BY DECISION (D19.2), not by omission.**

⚠️ The rate card must be able to say *"free on purpose"* distinctly from *"not priced
yet"*, because `rate_call` currently raises `UnpricedModel` on a zero card **by design**
(*"refusing to bill it as free"*). An absorbed task hitting that path would refuse the
call. 📌 Also worth knowing: the three embedding call sites are in **ingestion**
(`wa_embeddings.py`, `email_embeddings.py`, `capability.py`) and none goes through
`acb_llm/client.py`, so they are not on the Router path today at all.

---

#### 🟡 G-5 · Is the task list an allowlist, or free text?

`tier_binding.tier` is free `TEXT` today, and that flexibility is what makes a new tier an
INSERT (D59.1). But a **task** is different: it binds to a handler the Router must already
know (G-2). A free-text task lets an operator create a binding the Router cannot serve —
a row that looks configured and 500s.

**Recommendation:** tasks are an **allowlist the Router publishes** (the tier-capabilities
document CP-5 already owes), so the operator UI offers what can actually be served.
Tiers stay free text; tasks do not.

---

#### 🟡 G-6 · BYOK × multimodal is unanswered.

`provider_credential` prefers an org's own row **per provider** (`router.py:165`). So a
BYOK organization that brings an OpenAI key but is served images from a different provider
is **half-BYOK** — theirs for one task, ours for another.

That is probably the right behaviour, but the **billing** consequence is undecided: §3.4
says a BYOK org is *"metered but not charged for tokens"*, which does not say what happens
when only some of its tasks are BYOK. **Not blocking** — no BYOK org exists — but it
should be settled before the first one does.

---

#### 🟢 G-7 · Model deprecation has no surface.

Vendors retire models. `effective_from` re-points forward cleanly, but nothing tells an
operator *"the model behind `(chat, balanced)` was deprecated by its vendor"*. A
`deprecated_at` on `model_capability`, surfaced in the catalog UI, is the cheap version.
**Not blocking; worth a line in the operator UI when it is built.**

---

#### 🟢 G-8 · Per-organization rate limits and concurrency are not modelled anywhere.

The credit balance bounds *spend*, not *rate*. One org can still saturate our vendor
quota. `provider_subscription` (§6A.3) records the quota; nothing enforces a share of it.
**Not blocking, and deliberately not designed here** — it needs a real incident or a real
customer to shape it, and guessing produces the wrong ceiling.

---

### 6A.10a The transcribe endpoint (H-46) — BUILT, 2026-08-31

**Caller and Sarvam (2026-11-08).** The chat's voice input (`projects_ai_chat.md`
§31 VOX-1, task 2261) is the first tenant caller of this door. VOX-2 (task 2262)
adds a native Sarvam call beside the litellm path, because litellm 1.103.0 has
no Sarvam transcription. §31 owns both slices.

**Vendor body cap (task 2452).** The two native STT handlers read a vendor reply through `vendor_body.post_capped`. It stops at 1 MB. It asks for `Accept-Encoding: identity` and refuses a compressed reply unread, because a compressed body has no safe size. Each refusal is a retryable upstream error, so the chain moves on. The native decide handlers do not use this cap yet.

✅ **BUILT on 2026-08-31, on branch `ws-31-h46-transcribe`.** The route is
`main.py::audio_transcriptions`, and all ten clauses below hold.
`tests/unit/test_customer_console_tasks.py` carries the seven fences.
The clause text stays as the audit wrote it, because it is the contract the
build answers. Match a `main.py` anchor by handler name, because the route
moved every line number below it.

⚠️ **The build measured three things about the BODY. The owner may overrule
the first, and the third is a deliberate non-wall.**

1. **The route refuses an upload above 25 MB with a 413.** 25 MB is the
   ceiling the OpenAI Whisper API states. A larger file buys a round trip and
   a vendor refusal.

   🔴 **That 413 bounds what we SEND, and NOT what we accept.** Measured on
   Starlette 1.1.0. Starlette parses the whole multipart body into the
   `UploadFile` dependency before the handler runs. It spools above 1 MB to
   disk. So a 60 MB chunked body is read in full, written to disk, and only
   then refused.

   ⚠️ **Per-request memory, recorded as a KNOWN BOUND.** The route holds up
   to 25 MB, and it copies those bytes again for each failover step it tries.
   So one request in flight can hold about 50 MB. FastAPI's threadpool
   defaults to 40 workers, and no global ceiling stands above that.

   📌 **The acceptance-side cap is FOLLOW-UP WORK.** A body limit belongs in
   the proxy in front of the service. That is deployment configuration, and
   the owner owns it. Nothing added to `main.py` can refuse a body that
   Starlette has already read.

2. **The ORDER is body, then stream, then tier.** A handler cannot read a
   form field until the body it rides on is parsed. So an over-large
   `stream=true` request answers 413, and never the clause 2 400.

3. **An empty file SERVES, and it is not a wall.** The provider answers for
   empty audio, and the meter bills the zero duration it reports. The Router
   never decodes audio. A refusal here would guess at what is inside a file
   we did not read. `test_customer_console_tasks.py` pins the behaviour, so a
   change to it stays visible.

📌 **The audit measured every `main.py` anchor below on branch
`ws-31-slice5-refusals`**, because this build stacks on the slice-5 base. That
branch adds nine lines above the metering block. So the same line on `main` is
nine lower, and a dispatch that reads `main` must add the nine back.
⚠️ **`_record_refusal` and `_task_unit` exist on that branch alone.** `main`
holds neither one today.

**Gate: AGENT-SAFE.** D61.1 decided the shape, so no owner act stands in front
of the build. `ROUTER_SERVING_ENABLED` stays the owner's flip (H-69).

**The problem, in one line.** G-1 above measured it. The Router serves one of
D60's six tasks, and `tier-stt` has had a binding since `010` that nothing can
call.

#### Ten clauses

1. **Scope: ONE route.** `POST /v1/audio/transcriptions`, on the existing
   `KeyCaller` auth. The body is multipart. It carries the audio file and a
   `model` field. **That `model` field is a TIER ALIAS**, never a model id.
   `016_tier_task.sql:34` maps `tier-stt` to the `transcribe` task, so the
   alias declares the task. D61.3 and D60.4 bind this. The Router never
   sniffs the payload to learn what the caller wants.
2. **Four named non-goals.** No image route. No speak route. No streaming.
   No tenant caller in this slice, per clause 7.

   📌 **§6A.10c now scopes the image route and the speak route IN.** It
   arrived on 2026-08-31, and it holds the build contract for
   `POST /v1/images/generations` and `POST /v1/audio/speech`. This clause
   stays as the audit wrote it, because it records what the transcribe slice
   built. Read it as history from that date on.

   🔴 **The 400 on a stream request is NEW behaviour THIS SLICE builds.**
   *(Rewritten 2026-08-30. This clause read the refusal off
   `STREAMABLE_TASKS`, and that constant cannot serve it.)*
   `STREAMABLE_TASKS` (`catalog.py:36`) has exactly ONE reader.
   `check_streams` (`catalog.py:114`) guards the OPERATOR capability write at
   `main.py:1906`. It never sees a serving request, so it refuses nothing a
   customer sends.

   ⚠️ **The transcribe body carries no `stream` field at all**, because the
   body is multipart audio. So the refusal keys on this endpoint's own
   contract instead. *Agent default:* any `stream` form field with a truthy
   value returns 400. The route reads that form field. It reads no JSON body,
   and it reads `STREAMABLE_TASKS` for nothing.
3. **Quantity: the duration the provider reports, divided by 60** *(agent
   default)*. The result is `Decimal` minutes, which is what
   `task_catalog.natural_unit` names for `transcribe`.

   🔴 **The Router SENDS `response_format="verbose_json"` upstream on the
   litellm transcription call, and that is a RULE.** *(Rewritten 2026-08-31.
   The clause read a duration off a response that carries no such field.)*
   Measured on litellm 1.86.0: `TranscriptionResponse` declares two fields,
   `text` and `usage`. litellm copies a `duration` attribute on only when the
   provider sent one. An OpenAI-family provider sends it only under
   `response_format="verbose_json"`. Our own `acb_stt` sets exactly that field
   (`packages/acb_stt/acb_stt/litellm_provider.py:252`) before it reads the
   duration (`:162`).

   ⚠️ **Without this rule the zero-bill arm is the only arm that ever runs**,
   so the meter records zero for every transcribe call.

   The Router reads the duration in this order:
   - **First** `response.usage.seconds`, when `response.usage.type` is
     `"duration"`.
   - **Then** `response.duration`.
   - **Last** the zero-bill fallback. It bills **zero** and logs
     `router.unmeasured_quantity`.

   **The meter owns `response_format`.** The route ignores a caller-supplied
   value in this slice. *Agent default:* the route answers the caller with
   `{"text": <text>}` whatever format the upstream call used. So the meter's
   choice of format never changes the customer-visible contract, and the
   response the caller reads is not the upstream verbose body.

   ⚠️ **A completion never fails on metering.** `main.py:4446` wraps the whole
   metering block in one `try`, and that rule holds here without change.
4. **THIS SLICE builds the plumbing that carries the quantity.** *(Rewritten
   2026-08-30. The clause stated the plumbing as a fact, and none of it
   exists.)* TODAY `_rate_completion` (`main.py:1029`) and
   `_record_completion` (`main.py:4419`) take no quantity argument at all.
   `main.py:4490` hard-codes `quantity=None`, and the comment above it
   (`main.py:4486-4489`) defends that choice for a token-priced call.

   The slice adds a quantity parameter to BOTH functions, and it deletes that
   hard-coded `None`. A token call keeps NULL, so the defending comment stays
   true for it. A `transcribe` call carries the minutes instead. The usage row
   then holds that quantity and a `unit` of `minutes`.
   `tests/unit/test_customer_console_tasks.py` is the fence.

   ⚠️ **`unit` lands NULL while NO `tier_rate_card` row exists for the
   pair.** `_rate_completion` reads the unit off the CARD, and it returns
   `(0, None)` when it finds none. That behaviour predates this slice, and
   the slice did not change it. Migration 015 seeds no tier rates, so a NULL
   unit is the SHIPPED state until the owner prices `tier-stt` (H-42, a
   commercial act). The fence proves the plumbing against a priced fixture
   card. Do not read it as a production guarantee.
   📌 **An absent card does not touch `quantity`.** The route measures the
   minutes, and the row records them whether or not a card exists.
5. **Vendor cost reads `model_profile.vendor_per_minute_usd`.** H-78 builds
   that column. **The order is a PREFERENCE, not a condition.** *(Resolved
   2026-08-31. The clause held two arms that disagreed — one made H-78 a
   precondition, the other let the cost stay NULL.)* We prefer H-78 first.
   H-46 can land before it and write NULL, because the endpoint reads the
   column only when the column exists. Until a profile holds the price,
   `provider_cost_usd` stays NULL. That is D-AI-7 rule 3 in
   `ai_metering_and_analytics.md` §3.7 — NULL means nobody told us, and it
   never means zero.
6. **Dispatch reads `model_capability`.** `resolve_invocation`
   (`router.py:269`) answers which verb serves the pair. This endpoint gives
   that function its first caller on the serving path. The verb is
   litellm's `atranscription`. `010:213` binds `groq/whisper-large-v3-turbo`
   to `tier-stt`, and `010:220` declares `atranscription` for it. **So the
   first endpoint needs NO native handler.** §6A.10b owns the native family,
   and clause 7 of that section binds the two together.
7. **The endpoint lands with no tenant caller.** Nothing in the tenant plane
   posts to it in this slice. The hop is a separate CP-11 slice behind
   `ROUTER_SERVING_ENABLED`, which is the owner's flip (H-69). ⚠️ D57.3's
   lesson is the reason this is a clause and not a footnote. An endpoint
   nobody calls is CP-4's mistake repeated, so the caller slice follows
   immediately.
8. **Verification.** Add `tests/unit/test_customer_console_tasks.py` and
   `tests/unit/test_customer_console_catalog.py` to §7's command block.
   `pr-check.yml:345-346` already runs both, so the two lists stop
   disagreeing.
9. **No migration.** `usage_event` has carried `task`, `quantity` and `unit`
   since `010_tasks_units_capabilities.sql`. `task_catalog` has carried
   `transcribe` and its `minutes` unit since the same migration. This slice
   adds no column.
10. **The three walls write refusal rows.** Slice 5 shipped `_record_refusal`
    (`main.py:4575`), and this route calls it on each of its three customer
    walls: the 400 `tier_unknown`, the 402 `insufficient_credits` and the 403
    `run_ceiling_exceeded`. The route passes `task='transcribe'`, so
    `_task_unit` (`main.py:2211`) writes a `unit` of `minutes`.

    ⚠️ **The route carries the refusal OUT of the serving transaction before
    it calls the writer.** `_record_refusal`'s own docstring names that
    hazard. A row written on the serving connection rolls back with the raise,
    and then the meter records nothing.

    🔴 **The 401 CANNOT write a row, and the reason is structural.** The key
    check refuses before the code knows the organization, and
    `usage_event.organization_id` is NOT NULL.
    `ai_metering_and_analytics.md` §8.1 holds that reason. Do not invent a
    system organization to make it fit.

#### Fences (R7)

| Rule | Fence |
|---|---|
| The `model` field is a tier alias, never a model id | `test_customer_console_tasks.py` — a bare model id returns 400 |
| A transcribe call never streams | `test_customer_console_tasks.py` — the test POSTs the multipart body with a `stream` form field of `true`, and the route returns 400 |
| A transcribe usage row records the quantity AND the unit | `test_customer_console_tasks.py` — the test DRIVES `POST /v1/audio/transcriptions`, then SELECTs the `usage_event` row that call wrote. It reads `quantity` of the audio minutes and `unit` of `minutes` off that ROW. A hand-inserted row does not satisfy this fence |
| A missing duration bills zero and does not fail the call | `test_customer_console_tasks.py` — the completion returns 200 and the row bills 0 |
| An unpriced vendor cost stays NULL | `test_customer_console_tasks.py` — no profile price writes NULL, never 0 |
| The Router sends `verbose_json` upstream on a served transcribe call | `test_customer_console_tasks.py` — the test stubs the provider call through `set_provider_call` and reads the `response_format` the Router sent. The seam is `router.py`, and the assertion is on the kwargs the Router hands it |
| A refused transcribe POST writes one refusal row | `test_customer_console_tasks.py` — the test DRIVES a refused `POST /v1/audio/transcriptions`, then SELECTs the ONE `usage_event` row it wrote. `refusal_reason` holds the wall's slug and `unit` holds `minutes` |

**Verification.** The suites are database-gated (R8), so start the database
first.

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_tasks.py \
  tests/unit/test_customer_console_catalog.py -q
```

#### VOX-2 · Sarvam, and the minutes of a WAV clip — BUILT 2026-11-08

✅ **Built on branch `mt-4d2d1c72-vox2`** (task 2262). `projects_ai_chat.md`
§31 VOX-2 owns the slice. This block records how the build changes the ten
clauses above. Each other clause holds as written.

1. **Clause 3, the quantity.** The door measures a WAV clip before any
   provider call. It bills that length for every provider, a litellm step too.
   - `customer_console/wav.py` walks the RIFF chunks with `struct`. It ignores
     the declared `data` size, because that field can lie.
   - It counts `(bytes after the data header) // block_align` frames. A size
     of 0, `0xFFFFFFFF`, or a small or large number all bill the bytes present.
   - A chunk after `data`, such as a trailing `LIST`, counts as audio by a few
     bytes. The door bills the bytes it sends.
   - A `fmt ` chunk with a zero block align, or a sample rate outside
     1 000 to 384 000 Hz, is not a measurable WAV.
   - The vendor figure never sets the quantity of a measurable WAV clip. A
     litellm step bills the measured length too, whatever `verbose_json`
     reports.
   - A clip that is not a measurable WAV keeps the old rule: the
     `verbose_json` duration, else zero with the log line
     `router.unmeasured_quantity`.
2. **Clause 6, the dispatch.** `native_sarvam` is in `KNOWN_INVOCATIONS` and
   `SERVING_INVOCATIONS`, and it serves `transcribe` only.
   - `customer_console/stt_sarvam.py` holds the handler.
   - A native step gets a `TranscribePayload`: the clip, its name and the
     key. A litellm step gets the same kwargs as before.
3. **The prefix ties the verb.** A `sarvam/` model on `transcribe` takes
   `native_sarvam` only, because litellm has no Sarvam transcription.
   - The declare route refuses another verb with a 400.
   - The mode is the last part of the id, as in `sarvam/saaras:v3/translit`.
     The route refuses a mode that is not `translit`, `codemix`,
     `transcribe` or `translate`. An id with no mode gets `translit`.
4. **A new refusal, 415.** The Sarvam handler takes PCM WAV only.
   - For any other clip, the door drops each Sarvam step from the chain.
   - When no step is left, the door answers 415 before any provider call.
   - The 415 writes no usage row, as the 413 writes none. Clause 10's three
     walls do not change.
5. **The 30-second limit.** Sarvam's REST call takes 30 seconds of audio at
   most, and it answers 422 above that. A 422 does not fail over. So the
   handler cuts a longer clip into parts of 29 seconds and joins the text.
6. **The 600-second wall.** A measured WAV clip above 600 seconds answers 413
   "audio above 600 seconds is refused", for every provider. The 413 comes
   before any provider call and writes no usage row. One request makes at
   most 21 Sarvam calls.
7. **Failover.** A Sarvam 5xx, 429 or 403 falls to the next step, as a
   litellm step does. A 200 with no transcript is terminal, because the
   vendor has charged for it.
8. **The accepted leak.** A failure on part N of M fails over the whole step.
   Sarvam has charged for parts 1 to N-1, and the door never bills them. The
   next step transcribes the whole clip and bills it once. The loss is bounded
   at 20 parts for each request, by the 600-second wall. The handler logs
   `stt_sarvam.partial_failure` with `parts_served` and `parts_total`.

#### VOX-6 · AssemblyAI, beside Sarvam — BUILT 2026-11-08

`native_assemblyai` is the second native verb for `transcribe`. It copies the
`native_sarvam` pattern, and the clauses above apply to it with these changes.

1. **The dispatch.** `native_assemblyai` is in `KNOWN_INVOCATIONS` and
   `SERVING_INVOCATIONS`, and it serves `transcribe` only.
   - `customer_console/stt_assemblyai.py` holds the handler.
   - The credential provider is `assemblyai`.
2. **The prefix ties the verb.** An `assemblyai/` model on `transcribe` takes
   `native_assemblyai` only, because litellm cannot call the Sync API.
3. **The id carries the languages.** The id is `assemblyai/universal-3-5-pro`
   or `assemblyai/universal-3-5-pro/hi,en`.
   - The declare route refuses an unknown model, an unknown code, a repeated
     code and an empty part with a 400.
   - The vendor takes 32 codes, listed in `stt_assemblyai.LANGUAGES`.
   - An id with no codes sends no `config` part.
4. **One request for each clip.** The Sync API takes 20 minutes, and the door
   caps a WAV clip at 600 seconds. So the handler never cuts a clip.
5. **The bill.** The door bills the seconds it measures from the WAV bytes.
   The vendor field `audio_duration_ms` never sets a quantity.
6. **The 415.** The handler takes PCM WAV only, so the door answers 415 for
   any other clip when no step is left. The vendor takes more formats, but the
   bill needs the measure.
7. **Failover.** The handler passes the vendor status to the chain.
   - A 5xx, a 504, a 429 and a network error fall to the next step.
   - A 400 and a 413 stop the walk.
   - A 401 says the key is bad. The walk strikes the vendor and takes the
     next step (`router.CREDENTIAL_STATUSES`), as it does for a Sarvam 403.
   - A 200 with no `text` is terminal.
8. **The key stays private.** The handler sends the key in `Authorization`.
   It logs the status only, and never the key, the audio or an error body.

**The vendor facts for VOX-6.** We read them on 2026-11-08 at
`https://www.assemblyai.com/docs/api-reference/sync-api/transcribe.md`.
The endpoint is `POST https://sync.assemblyai.com/v1/transcribe`. The
headers are `Authorization` and `X-AAI-Model: universal-3-5-pro`. The
multipart parts are `audio` and `config`. The 200 body holds `text`, `words`, `confidence`,
`audio_duration_ms`, `session_id` and `request_time_ms`. The handler uses the
global host only.

| Rule | Fence |
|---|---|
| The request carries the URL, both headers, the `audio` part, and a `config` part only when the id names languages | `test_customer_console_stt_assemblyai.py::TestTheRequestShape` |
| The declare route refuses an unknown language | `test_customer_console_stt_assemblyai.py::TestTheIdSplit` |
| A WAV clip bills the measured minutes, and the door writes one `transcribe` row | `test_customer_console_stt_assemblyai.py::TestAssemblyAIOnTheTranscribeDoor` (R8) |
| A 5xx or 504 fails over, and a 400 does not | `test_customer_console_stt_assemblyai.py::TestTheFailures` |
| The key never reaches a log line or an error | `test_customer_console_stt_assemblyai.py::TestTheKeyStaysOutOfEveryRecord` |

**The vendor facts**, read on 2026-11-08 at
`https://docs.sarvam.ai/api-reference-docs/speech-to-text/transcribe`:
`POST https://api.sarvam.ai/speech-to-text`, the header
`api-subscription-key`, and the multipart fields `file`, `model` and `mode`.
The 200 body holds `transcript` and no duration.

| Rule | Fence |
|---|---|
| A WAV clip bills the measured minutes, on a Sarvam step and on a litellm step | `test_customer_console_tasks.py::TestSarvamOnTheTranscribeDoor`, `::TestALitellmStepBillsTheMeasuredWav` (R8) |
| The Sarvam request carries the header, the vendor model and the mode | `test_customer_console_stt_sarvam.py::TestTheRequestShape`, and the R8 class above |
| A clip that is not WAV on a Sarvam-only chain answers 415 and writes no row | `test_customer_console_tasks.py::TestSarvamOnTheTranscribeDoor` (R8) |
| A Sarvam 5xx fails over to the next step | `test_customer_console_tasks.py::TestSarvamOnTheTranscribeDoor` (R8), `test_customer_console_stt_sarvam.py::TestTheFailures` |
| A `sarvam/` transcribe model takes `native_sarvam` only | `test_customer_console_stt_sarvam.py::TestTheNativeVerbForSpeech` |

### 6A.10b The handler seam (H-47) — BUILT 2026-09-23 by CP-13a

✅ **CP-13a built this seam on 2026-09-23**, with `native_typesafe` as its
first value. `customer_console/handlers.py` holds the table. The dispatch
sits inside `router._default_provider_call`, the production value of
`_PROVIDER_CALL[0]`. Rows 1 to 4 of the table below now name
`test_customer_console_decide.py`. Every default here is an
**agent-proposed answer the owner may overrule**.

📌 **2026-09-23: the first caller is named, and it is not AssemblyAI.** D75
chose TypeSafe's Jev for the new `decide` task, and litellm cannot call Jev
from the SDK. So **CP-13a builds this seam**, and `native_typesafe` is the
first native value (§6A.14 clause 5). Clause 3 below named
`native_assemblyai`. That value follows when a native STT model is bound. Two
anchors below moved. `resolve_invocation` is at `router.py:488`, not `:269`.
`_litellm_call` is at `router.py:629-650`.

**Gate: AGENT-SAFE.**

**The problem, in one line.** G-2 above measured it. `invocation` must name a
**handler**, of which litellm verbs are one family and native providers are
another, and today only the litellm family can exist.

#### Seven clauses

1. **Home: the Console owns its handler table** *(agent default)*. The new
   file is `apps/services/customer_console/customer_console/handlers.py`.
   `packages/acb_stt` stays the TENANT package, and the Console does not
   import it.
   ⚠️ **The plane boundary is the argument, and the tree already states it.**
   `apps/services/customer_console/pyproject.toml:10-13` takes litellm as a
   direct dependency for exactly this reason. Its own comment names the cause.
   `acb_llm`'s key store *"reads the TENANT database, which is the wrong side
   of the boundary"*. `acb_stt/registry.py:21-31` does the same thing — it
   reaches `acb_llm.context` to resolve a tier alias from tenant config.
   CLAUDE.md §5 reads "one shape, stated in both places", and it does not read
   "one import across a plane boundary".
   📌 **The rejected alternative, recorded on purpose.** A shared
   `acb_provider` package could hold one implementation for both planes. We
   reject it. That is a THIRD plane-crossing package for TWO call sites. The
   coupling it creates is the thing the boundary exists to prevent.
   Revisit it at the third caller.
2. **Interface: one `call` per handler.** The signature is
   `call(task, payload) -> ProviderResult`. It mirrors `SttProvider`'s
   `capabilities()` plus `transcribe()` shape (`acb_stt/base.py:9`).
   `payload` is a typed request object per task, and it is never a raw dict
   from the wire. `ProviderResult` carries the provider response, the
   measured quantity and the unit — the three things `_record_completion`
   needs.
3. **G-5: `KNOWN_INVOCATIONS` grows a NATIVE family.** The first value is
   `native_assemblyai` *(agent default)*. `catalog.py:26` holds five litellm
   verbs today. `model_capability.invocation` stays an ALLOWLIST, and it never
   becomes free text. An operator must not be able to bind a handler that does
   not exist.
4. **Done-when, one clause per artefact, each naming its fence (R7).** The
   table below is that list.
5. **H-47's Check in `HANDOFF.md` reads two things as one, and this clause
   separates them.** `resolve_invocation` (`router.py:269`) is a DATA READ of
   `model_capability`, and it is **ALLOWED**. §6A.10a clause 6 gives it its
   first serving-path caller. A second handler-OBJECT seam beside `acb_stt`
   is the defect the entry guards. The Check must name the object seam, and
   it must not fire on the data read.
6. **`work_plan.md` §4 gains ONE row for the provider-handler seam.** The
   owner is `customer_console.md` §6A.10b. The mirror is
   `note_taker_app.md` D3, which owns AssemblyAI as the STT default and the
   native-provider argument behind it.
7. **Consumer: nothing calls a widened handler until a native model is
   bound.** So H-47 folds into H-46's build order as its dispatch clause. The
   seam lands WITH its first caller, and never before it. That is D57.3's
   lesson, and it is the same rule §6A.10a clause 7 applies to the endpoint.

#### Done when — one clause per artefact

| # | Artefact | Fence (R7) |
|---|---|---|
| 1 | ✅ `handlers.py` holds the handler table, and it imports no tenant package | `test_customer_console_decide.py` — the module imports nothing under `packages/acb_*` |
| 2 | ✅ One `call(task, payload)` per handler, returning `ProviderResult` | `test_customer_console_decide.py` — every registered handler answers the same call |
| 3 | ✅ `KNOWN_INVOCATIONS` holds `native_typesafe` | `test_customer_console_decide.py` — the set holds it, and a typo is refused |
| 4 | ✅ A capability write refuses an unknown invocation | `test_customer_console_decide.py` — free text returns a 400 from `POST /catalog/capabilities` |
| 5 | ✅ The litellm family behaves as it does today | `test_customer_console_tasks.py` — `atranscription` still serves `tier-stt` |

**Verification.** The suites are database-gated (R8), so start the database
first.

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_decide.py \
  tests/unit/test_customer_console_catalog.py \
  tests/unit/test_customer_console_tasks.py -q
```

### 6A.10c The image endpoint and the speak endpoint (H-46, second half) — BUILT 2026-08-31 · REPAIRED 2026-08-31 · CORRECTED 2026-08-31

✅ **BUILT on 2026-08-31, on branch `ws-31-h46-media`.** The routes are
`main.py::images_generations` and `main.py::audio_speech`. All twelve clauses
below hold.

🔴 **REPAIRED on 2026-08-31, review round 2, on the same branch.** An
adversarial review returned REQUEST-CHANGES on one P1 and four P2s. This
section carries the answer to each one.

- **P1, a revenue defect.** The image body forwarded a caller-chosen `size`,
  and the vendor prices a picture by size. Clause 1 holds the removal and the
  measurement behind it.
- **P2 (a).** The speak door billed what went OUT and never read what came
  BACK. Clause 6 holds the repair.
- **P2 (b).** `router.image_count`'s `None` arm cannot fire against a real
  litellm answer. Clause 5 holds the ruling, and the fence name carries it.
- **P2 (c).** `SpeechRequest.input` held no `min_length`, while
  `ImageRequest.prompt` held one. Clause 6 holds the floor.
- **P2 (d).** Fence row 10 cited a line number that had drifted onto a blank
  line. **NO row of the table below cites a line number now.** *(Corrected
  2026-08-31. This bullet said every row carries a test NAME, and nine of
  them do not.)* Nine of the eighteen rows cite `file::test_name`, and the
  other nine cite the file alone. A bare file name does not drift either, so
  this defect closes and the table needs no further edit.

🔴 **CORRECTED on 2026-08-31, a truth-repair round on the same branch. It
changes NO behaviour.** Review round 2 returned APPROVE and recorded three
statements that measurement refutes. This round replaces each with the
measured one, and it touches no code path.

- **Clause 1 said `input_cost_per_character` was the one per-unit key on all
  27 speech models.** SIX of the 27 carry no such key. The ruling stands on
  the half the review did measure: no speech model prices by voice or by
  format. Clause 1 now says that, and it names the six.
- **Clause 5 said a deleted `None` arm would cost a picture call against three
  token rates.** It would not — `vendor_cost_usd` answers NULL for a call with
  no tokens. The KEEP ruling stands on H-47 alone, and clause 5 now rests
  there.
- **P2 (d) above said every fence row carries a test name.** Nine of the
  eighteen carry the file alone. The bullet now says so.

📌 **Three follow-ups left the round as HANDOFF entries, and this section
builds none of them.** **H-87** asks for a size dimension on the vendor price,
which is what offering `size` needs first. **H-85** asks for an unmeasured-call
log a person can reconcile. `router.unmeasured_quantity` names no organization
and no request id, and the transcribe route wrote that shape before these two
doors copied it. **H-86** asks for one `_serving_prelude` across all four
Router doors, because the transcribe route still keeps its own copy of the same
body.

`tests/unit/test_customer_console_tasks.py` carries seventeen of the eighteen
fences, and `tests/unit/test_customer_console_payments.py` carries the
eighteenth. The clause text stays as the audit wrote it, because it is the
contract the build answers. The repair round ADDS to a clause and rewrites
none of it. Match a `main.py` anchor by handler name, because the two new
routes moved every line number below them.

⚠️ **Every default here is an agent-proposed answer the owner may
overrule.** Clause 3 records the one the build had to take.

🔴 **Neither tier is BOUND, so both routes answer 400 today.** Clause 4 holds
that argument, and it stays true after the build. Arming each route is ONE
`tier_binding` INSERT, and it is the owner's act.

**Gate: AGENT-SAFE.** D61.1 decided the endpoint shape, so no owner act stands
in front of the build. Two owner acts stand in front of the SERVING, and
clause 4 names both. `ROUTER_SERVING_ENABLED` stays the owner's flip (H-69).

**The problem, in one line.** G-1 measured it, and §6A.10a closed one third of
it. The Router serves two of D60's six tasks today.
`015_tier_pricing.sql:52,54` registers `tier-image` and `tier-tts`, and
`016_tier_task.sql:33,35` maps them to `image` and `speak`. Neither tier has a
door.

**Scope.** This section holds the build contract for two routes, and for
nothing else. Both routes copy §6A.10a line for line:

- The DOOR declares the task. The `model` field names a TIER.
- The three customer walls stand before the provider call.
- `_record_completion` writes the one usage row.

📌 **§6A.10a clause 2 named these two routes as non-goals of the transcribe
slice.** This section scopes them in, and that clause now cites this one.

#### Twelve clauses

1. **Scope: the image route.** `POST /v1/images/generations`, on the existing
   `KeyCaller` auth. The body is JSON, and it carries `model` and `prompt`.
   **That `model` field is a TIER ALIAS**, never a model id.
   `016_tier_task.sql:33` maps `tier-image` to the `image` task, so the alias
   declares the task.

   D61.1 fixed the OpenAI shape, and D61.3 and D60.4 bind the alias rule. A
   bare model id answers **400**, and the Router never sniffs the payload
   (D61 G-3). The route names its own task in a module constant, as
   `TRANSCRIBE_TASK` does (`main.py:5410`).

   🔴 **THE BODY CARRIES NO `size` FIELD, and that is a REVENUE rule**
   *(repaired 2026-08-31, review round 2)*. The vendor prices a picture by
   size. Our own profile column carries no size axis at all. `feed.py` reads
   `output_cost_per_image` off the bare model key, and
   `019_per_unit_vendor_costs.sql:97` states `vendor_per_image_usd` as *"USD
   per generated image"*. So exactly one number lands in that column.

   The build shipped `size` as a forwarded field for one round. A caller
   sending `{"model": "tier-image", "n": 4, "size": "1024x1792"}` against
   `openai/dall-e-3` costs us 4 x $0.080. The row would have recorded
   4 x $0.04, and half of the recorded cost is fiction.

   **Measured in litellm 1.86.0.** `standard/1024-x-1024/dall-e-3` is
   3.81469e-08 per pixel, which is $0.040. `standard/1024-x-1792/dall-e-3` is
   4.359e-08 per pixel, which is $0.080.

   📌 **This clause names `model` and `prompt` alone, so the removal returns
   the code to its own contract.** The body clamps `n` at four because `n`
   multiplies our cost. `size` multiplied the same cost with no ceiling. The
   chat route states the house rule at `main.py::chat_completions`, in
   `_kwargs_for`: *"the ones that multiply our cost are clamped."* Nothing
   can clamp a size, because each size the vendor sells holds its own price.
   With `extra="forbid"` in place, a caller who sends `size` reads a 422
   instead of buying an under-charge.

   ⚠️ **Offering sizes is a real feature, and it needs a price shape first.**
   `HANDOFF.md` **H-87** holds it: a size dimension on the vendor price, in
   the feed and in `model_profile`. It must land before the owner offers
   image sizes to a customer.

   📌 **The sibling question, asked and answered.** No other forwarded field
   picks a price axis our profile cannot see. On the speak door, `voice` and
   `response_format` are not price axes. 🔴 **No speech model prices by voice
   or by format.** Measured 2026-08-31 in litellm 1.86.0. 27 entries carry
   `mode: audio_speech`, and a regex over all 27 keys for
   `alloy|nova|shimmer|mp3|opus|wav|pcm|flac|aac` returns zero hits.

   The litellm map prices each speech model by a whole model id (`tts-1`
   against `tts-1-hd`, `aws_polly/standard` against `aws_polly/neural`).

   ⚠️ **SIX of the 27 carry no `input_cost_per_character`** *(corrected
   2026-08-31 — this clause said one per-unit key served all of them, and it
   does not)*. They are `gpt-4o-mini-tts`, `azure/gpt-4o-mini-tts`, the two
   dated `gpt-4o-mini-tts` builds, and both `gemini-2.5-flash-preview-tts`
   keys. They price on tokens and on seconds. Binding one is an OPERATOR
   choice through `tier_binding`, and never a caller's. `feed.py:242` finds
   no character key for them, so `vendor_per_character_usd` lands NULL. That
   is D-AI-7 rule 3 working as designed.

   📌 **The feed keys on a model id, so it holds 26 speak rows and 5 NULLs.**
   It folds `gemini-2.5-flash-preview-tts` and
   `gemini/gemini-2.5-flash-preview-tts` onto one row. The count of 27 is a
   count of ENTRIES in the litellm map.

   📌 **Two image axes exist, and neither body accepts one.** `quality` and
   `style` do move the vendor price (`hd/1024-x-1024/dall-e-3` is 7.629e-08
   per pixel, twice `standard`). A later diff that adds either field takes
   this clause's argument with it.

2. **Scope: the speak route.** `POST /v1/audio/speech`, on the same
   `KeyCaller` auth. The body is JSON, and it carries `model`, `input` and
   `voice`. `016_tier_task.sql:35` maps `tier-tts` to the `speak` task.
   **The `model` field is a TIER ALIAS here too**, and a bare model id answers
   **400**.

   The response is **audio bytes**, and not JSON. So the route answers the
   caller with the bytes the provider returned, under the provider's own
   content type. Clause 3 holds the streaming question that this shape opens.

3. **Four named non-goals.**
   - **No streaming speech.** The route serves the buffered bytes alone.

     🔴 **A caller-sent `stream: true` on the speak route is a 400.** This
     clause named the non-goal and did not say what such a request gets.
     The build takes §6A.10a clause 2's answer, which the transcribe door
     already gives. **It is a D16 agent default, and the owner may overrule
     it.** The refusal stands before anything resolves, so it costs the
     customer nothing. It writes no usage row, because migration `020`'s
     CHECK holds three slugs and this wall is not one of them.
     `test_customer_console_tasks.py::TestASpeakCallNeverStreams` fences
     both halves. *(Recorded 2026-08-31, in the same change that built it.)*
   - **No tenant caller.** Nothing in the tenant plane posts to either route
     in this slice.

     📌 **Amended 2026-12-09 (STU-LOGO, task 5588).** The Studio logo is the one
     tenant caller of the image route (`console_resolve.py` and
     `acb_llm/routed.py`). It runs behind `STUDIO_ORGS` and `STUDIO_LOGO_ORGS`,
     and the default is off. The console meters each image through its image
     price, as for each other caller. The flip of `STUDIO_LOGO_ORGS` belongs to
     the owner, because it spends credits. The speak route still has no tenant
     caller. `TestTheEndpointHasNoTenantCaller` names the two files.
   - **No `tier_binding` seed.** Clause 4 holds the reason.
   - **No native handler.** Clause 9 holds the reason.

   🔴 **`speak` IS in `STREAMABLE_TASKS` (`catalog.py:36`), and this slice
   still does not stream it.** The OpenAI speech endpoint answers with audio
   bytes, and never with SSE frames. Slice 11's failover walk is built for
   SSE. Its first-frame boundary has no meaning for an audio body, so a
   streamed speak call would run that walk against a shape it cannot read.

   ⚠️ **Name the ONE path that membership makes reachable.**
   `STREAMABLE_TASKS` has one reader, `check_streams` (`catalog.py:108`). It
   guards the OPERATOR capability write at `main.py:2002`, so an operator MAY
   set `streams = TRUE` on a `speak` capability row. **Nothing on the serving
   path reads that column.** The chat route branches on the request body
   instead (`main.py:5301`). The fence must prove that such a row changes
   nothing about what this route answers.

4. **THE BINDING GAP: this slice seeds NO `tier_binding` row.** Which vendor
   model we resell for pictures, and which one we resell for speech, is a
   COMMERCIAL decision. It belongs to the owner, and an agent must not take
   it. `010:212` seeded `groq/whisper-large-v3-turbo` for `tier-stt`, and no
   such row exists for `tier-image` or for `tier-tts`.

   The slice MAY seed `model_capability` rows. *"This model answers
   `aimage_generation`"* is a vendor fact, and not a choice about what we
   sell. `010:219` seeds the `transcribe` capability the same way.

   ⚠️ **The consequence, stated plainly.** Until the owner binds `tier-image`
   and `tier-tts`, each route answers **400** with the `tier_unknown` refusal
   and writes one refusal row. That is the SAME wall §6A.10a clause 10
   already specifies, on a second door and a third. A fence seeds its own
   binding in its test fixture, so the fences pass against an unbound
   database.

   📌 **Arming each route is therefore ONE owner act — one `tier_binding`
   INSERT.** It sits beside the three prerequisites H-69 already lists, and it
   is not a fourth kind of act.

5. **Quantity, the image route: the COUNT OF IMAGES the provider RETURNED.**
   The unit is `images`, which `task_catalog` gives the `image` task
   (`010:49`). The route counts the pictures in the response, and it never
   reads the request's `n`. A provider that returns fewer pictures than the
   caller asked for must bill fewer. The count is a `Decimal`, and it bills
   through the one `rate_call` seam, exactly as transcribe's minutes do.

   ⚠️ **The unmeasured case bills ZERO, and loudly.** A response that carries
   no readable list of images logs `router.unmeasured_quantity` and bills
   zero. It guesses at no count. §6A.10a clause 3 took that same answer for a
   missing duration, and the reason holds here: the customer already holds
   the pictures.

   🔴 **THAT ALARM IS STUB-ONLY, and nobody may read it as a live one**
   *(measured 2026-08-31, review round 2)*. `ImageResponse.__init__`
   (`litellm/types/utils.py:2336`, litellm 1.86.0) turns a falsy `data` into
   `[]`. So a real litellm answer always reaches `router.image_count` with a
   list, and it takes the `Decimal(0)` arm and not the `None` arm. The
   fence drives a dict stub that litellm does not produce, and its name now
   ends in `_STUB_ONLY`.

   📌 **The ruling: KEEP the arm, and record what it can and cannot do.**
   The arm is the only reader H-47's native handler seam can rely on, because
   that seam will answer a shape litellm never built. That reason carries the
   ruling on its own. An alarm that cannot ring is a defect only while nobody
   has written down that it cannot ring.

   🔴 **THE SECOND REASON WAS FALSE, and this clause no longer states it**
   *(measured 2026-08-31, review round 2)*. It said a deleted arm would cost
   the picture call against three TOKEN rates it never consumed.
   `router.vendor_cost_usd` returns `None` when prompt and completion are
   both zero, which is every image call. So the token branch would record
   `provider_cost_usd` NULL. That is the same value the per-unit branch
   records for a quantity of zero, so the claimed harm is nil. The route
   coerces a `None` count to zero before the meter runs, so nothing hands
   `_record_completion` a `None` quantity either.

6. **Quantity, the speak route: the COUNT OF CHARACTERS in the input text.**
   The unit is `characters`, which `task_catalog` gives the `speak` task
   (`010:48`). The route measures the text it SENDS upstream, and never a
   figure the caller reports. The count is a `Decimal`, and it bills through
   the same `rate_call` seam.

   ⚠️ **The unmeasured case bills ZERO, and loudly.** A request that carries
   no readable input text logs `router.unmeasured_quantity` and bills zero.

   📌 **The two routes measure at opposite ends, on purpose.** A picture count
   is a fact only the RESPONSE holds. A character count is a fact the REQUEST
   holds, and an audio body reports nothing we can count.

   🔴 **THE COUNTING RULE: we count CODEPOINTS** *(recorded 2026-08-31, review
   round 2)*. `len()` on a Python `str` counts codepoints, and pydantic's
   `max_length` counts them too. So the guard and the meter agree by
   construction, and a caller cannot pass the ceiling and then bill under it.
   ⚠️ **The vendor's own rule may differ, and somebody must check it before
   the owner binds `tier-tts`.** A vendor that bills UTF-8 bytes charges us
   more for one Devanagari character than this row records.

   🔴 **AN EMPTY INPUT IS A 422 NOW, and never a served call**
   *(repaired 2026-08-31, review round 2)*. `SpeechRequest.input` carries
   `min_length=1`, the same floor `ImageRequest.prompt` already held. An
   empty string used to resolve the chain, open the provider call and buy a
   vendor refusal for text the vendor will not read. It then tripped
   `router.unmeasured_quantity` for a quantity that is genuinely zero, which
   hid a real alarm behind a shape pydantic refuses for free.

   🔴 **A CALL THAT ANSWERED NO AUDIO BILLS ZERO, whatever we sent**
   *(repaired 2026-08-31, review round 2)*. This clause measures the request,
   and the response still decides whether the count bought anything.
   `router.speech_audio` never raises — a body it cannot read answers
   `(b"", "audio/mpeg")` by design. So the route used to hand the customer an
   empty 200 and charge them for every character. The route now reads the
   audio BEFORE the meter runs. Zero bytes log `router.unmeasured_quantity`
   and bill zero, which is what the image door has always done.

7. **`unit` and `quantity` reuse H-46's plumbing. Build no second path.**
   `_record_completion` (`main.py:4635`) already takes a `quantity`, and
   `_rate_completion` (`main.py:1038`) already hands it to `rate_call`.
   `rate_call` prices a per-unit card from the quantity alone, so neither
   function changes for these two routes. The usage row then holds that
   quantity and the unit the tier card names.

   `_task_unit` (`main.py:2307`) reads `task_catalog.natural_unit`. So it
   answers `images` for `image` and `characters` for `speak` with no change at
   all, because both rows already exist (`010:48`, `010:49`).

   ⚠️ **`unit` lands NULL while no `tier_rate_card` row exists for the pair.**
   `_rate_completion` reads the unit off the CARD, and it returns `(0, None)`
   when it finds none. Migration `015` seeds no tier rates, so a NULL unit is
   the SHIPPED state until the owner prices the two tiers (H-42, a commercial
   act). An absent card does not touch `quantity`. The route measures the
   count, and the row records it whether or not a card exists.

8. **Vendor cost: `vendor_per_image_usd` and `vendor_per_character_usd`.**
   `019_per_unit_vendor_costs.sql:81-83` built both columns, so this slice
   adds no column. Guard each read the way `_vendor_per_minute`
   (`main.py:4613`) guards `vendor_per_minute_usd`. Ask
   `information_schema` first, and answer NULL when the column is absent.
   NULL means nobody told us, and it never means zero (D-AI-7 rule 3,
   `ai_metering_and_analytics.md` §3.7).

   🔴 **A MEASURED defect the implementer must repair.**
   `_record_completion`'s per-unit cost branch (`main.py:4704`) is hard-wired
   to the MINUTE column. It calls `_vendor_per_minute` for every call that
   carries a quantity. An image call would then take its cost from a
   per-minute price. The branch must pick its column by the task's UNIT, and
   never by the presence of a quantity.

9. **Dispatch through the ONE seam. Add no second dispatch table.**
   `resolve_invocation` (`router.py:397`) answers which verb serves the
   `(model, task)` pair, and `010:219` shows the shape of a capability seed.
   The verbs are `aimage_generation` and `aspeech`, and `KNOWN_INVOCATIONS`
   (`catalog.py:26-32`) already holds both. So this slice adds no verb to that
   set.

   🔴 **`SERVING_INVOCATIONS` (`router.py:509`) holds two verbs today**,
   `acompletion` and `atranscription`. It is the set the Router may CALL, and
   `_litellm_call` raises `UnservableInvocation` for anything outside it. This
   slice adds `aimage_generation` and `aspeech` to that set, and nothing else.

   📌 **H-47 gets NO first caller here.** Both verbs are litellm verbs, so
   neither route needs a native handler. H-47 stays open and unbundled per
   D57.3 — the handler seam lands with its first NATIVE caller, and never
   before it. Do not fold H-47 into this slice.

10. **The three walls write refusal rows, through slice 5's writer.**
    `_record_refusal` (`main.py:4851`) is that writer. Each route calls it on
    each of its three customer walls: the 400 `tier_unknown`, the 402
    `insufficient_credits` and the 403 `run_ceiling_exceeded`.
    `020_usage_refusal.sql:47-49` closes the vocabulary at those three slugs,
    so this slice mints no fourth one. Each route passes its own task, so
    `_task_unit` writes a `unit` of `images` or of `characters`.

    ⚠️ **Carry the refusal OUT of the serving transaction before you call the
    writer.** A row written on the serving connection rolls back with the
    raise, and then the meter records nothing. `_record_refusal`'s own
    docstring names that hazard.

    🔴 **The 401 CANNOT write a row, and the reason is structural.** The key
    check refuses before the code knows the organization, and
    `usage_event.organization_id` is NOT NULL.
    `ai_metering_and_analytics.md` §8.1 holds that reason.

11. **`METERING_EXEMPTION` grows by EXACTLY two doors, in this same diff.**
    `tests/unit/test_customer_console_payments.py:133` holds the constant, and
    it names `chat_completions` and `audio_transcriptions` today. The two new
    routes join it, so the set holds four pairs. Update the
    count-and-contents fence in the SAME change, or the suite goes red.

    📌 **§9's owner-ratification item already predicts this growth.** Item 6
    reads *"The image endpoint and the speak endpoint will each add one
    more."* So this is the same argument on the third door and the fourth, and
    it is not a new argument. Both routes take a customer key, and our own
    infrastructure decides both amounts.

12. **No migration, and no new suite.** `usage_event` has carried `task`,
    `quantity` and `unit` since `010_tasks_units_capabilities.sql`.
    `task_catalog` has carried `image` and `speak` since the same migration.
    `019` built both vendor columns, and `020` built the refusal vocabulary.
    §7's command block already names `test_customer_console_tasks.py` and
    `test_customer_console_catalog.py`, which §6A.10a clause 8 added. The new
    fences land in those files and in `test_customer_console_payments.py`, so
    §7 needs no edit.

#### Fences (R7)

| Rule | Fence |
|---|---|
| The `model` field is a tier alias on both routes, never a model id | `test_customer_console_tasks.py` — a bare model id returns 400 on `POST /v1/images/generations` and on `POST /v1/audio/speech` |
| A speak call never streams | `test_customer_console_tasks.py` — the test writes a `speak` capability row with `streams = TRUE`, DRIVES the route, and reads one buffered body |
| An image usage row records the count of images AND the unit | `test_customer_console_tasks.py` — the test DRIVES the route against a stub that returns TWO pictures for a request that asked for THREE. It then SELECTs the `usage_event` row that call wrote, and reads `quantity` of 2 and `unit` of `images`. A hand-inserted row does not satisfy this fence |
| A speak usage row records the count of characters AND the unit | `test_customer_console_tasks.py` — the test DRIVES the route with a known input string, SELECTs the row it wrote, and reads that length off `quantity` with a `unit` of `characters` |
| An unreadable count bills zero and does not fail the call — **stub-only** | `test_customer_console_tasks.py::test_a_response_with_no_image_list_bills_zero_STUB_ONLY` — a response with no image list returns 200 and the row bills 0. The name carries the ruling: litellm never produces that shape |
| An unpriced vendor cost stays NULL | `test_customer_console_tasks.py` — no `vendor_per_image_usd` writes NULL, never 0 |
| An image call costs off `vendor_per_image_usd`, never off `vendor_per_minute_usd` | `test_customer_console_tasks.py` — a profile priced on the MINUTE column alone leaves `provider_cost_usd` NULL for an image call |
| Neither route serves without a `tier_binding` row | `test_customer_console_tasks.py` — with no binding, both routes return 400 and each writes one `tier_unknown` refusal row |
| A refused POST writes ONE refusal row, with the task's own unit | `test_customer_console_tasks.py` — the test SELECTs the one row and reads `refusal_reason` plus a `unit` of `images` or of `characters` |
| `SERVING_INVOCATIONS` gains the two verbs and stays inside `KNOWN_INVOCATIONS` | `test_customer_console_tasks.py::test_the_operator_vocabulary_is_wider_than_the_serving_one` — the subset assertion stands, and the test names both new verbs |
| `METERING_EXEMPTION` holds exactly four pairs | `test_customer_console_payments.py` — the count-and-contents assertion names all four |
| A caller may NOT pick the picture size | `test_customer_console_tasks.py::test_a_caller_may_NOT_pick_the_picture_SIZE` — a body carrying `size` returns 422 and writes no usage row |
| No `size` reaches the vendor kwargs | `test_customer_console_tasks.py::test_no_SIZE_reaches_the_vendor_kwargs` — the test pins the served call's kwarg keys, and a sized request reaches the provider seam not at all |
| `ImageRequest` declares no `size` field | `test_customer_console_tasks.py::test_the_image_body_declares_no_size_field_at_all` — the test pins the field set at `model`, `prompt`, `n`, `client_ref` |
| No speak field multiplies the vendor price | `test_customer_console_tasks.py::test_no_speak_field_multiplies_the_vendor_price` — the test pins the `SpeechRequest` field set, and the clause holds the litellm measurement behind it |
| An empty speech input never resolves a chain | `test_customer_console_tasks.py::test_an_empty_input_is_refused_before_anything_resolves` — a body with `input: ""` returns 422 and writes no usage row |
| A speech call that answered no audio bills zero | `test_customer_console_tasks.py::test_a_call_that_answers_NO_AUDIO_bills_zero` and `::test_an_UNREADABLE_body_bills_zero_too` — a 200 with an empty body writes a row of 0 credits |
| A speech call that DID answer audio still bills its characters | `test_customer_console_tasks.py::test_audio_that_DID_come_back_still_bills_the_characters` — the mutation guard, so a "bill zero" fence cannot pass on a route that bills nothing |

**Verification.** The suites are database-gated (R8), so start the database
first.

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_tasks.py \
  tests/unit/test_customer_console_catalog.py \
  tests/unit/test_customer_console_payments.py -q
```

---

### 6A.10d May this organization use AI now? (task 6836) — ALL SLICES BUILT (2026-12-29)

**Scope.** Some calls of a box go to a vendor directly, and speech-to-text is the
largest one (`packages/acb_stt`). The Console never saw them. So a suspended,
cancelled or deleted organization still spent the money of the platform. A box now
asks one yes-or-no question before it downloads or sends any audio.

1. **The door is `POST /v1/ai/allowed`.** Its dependency is `ServingCaller`, and
   that is the whole check. It answers 200 with `{"use_ai": true}`, or the 403 of
   each door that serves AI. It writes no row, reads no balance and names no
   organization.
2. **The one gate is `acb_stt.stt_access()`.** It answers `open`, `closed` or
   `unknown`. It never raises, has no cache and has no retry.
3. **Only the fixed lifecycle 403 means `closed`.** A timeout, any other status and
   a 403 with another text mean `unknown`. So an outage never tells a member that
   their organization is closed.
4. **A caller that is not live audio does not spend on `unknown`** (D57.7).
5. **A box with no Console wiring is `open` only in dev**, as for a direct model
   call (task 3554).
6. **The caller binds the payer first** with `job_member_scope`. That member comes
   from our own tables.

**Which callers ask:**

| Slice | Caller | State |
|---|---|---|
| 1a | The WhatsApp voice-note button, and the chat tool that uses it | Built. No flag, because it only refuses |
| 1b | The voice notes of the WhatsApp enrichment loop | Built (PR 5421), then deleted with the loop (task 6787, 2026-12-30) |
| 2a | Meeting recordings and the browser captions | Built, dark behind `STT_LIFECYCLE_ORGS` |
| 2b | A Re-transcribe button on a failed or stopped meeting that has a recording | Built. No flag |
| 3 | The captions of the meeting bot, through `GET /notes/meetings/{id}/live/wanted` | Built, dark behind `STT_LIFECYCLE_ORGS`. Gateway only |

**The flag of Notes.** `STT_LIFECYCLE_ORGS`, default empty. The flip is OWNER-GATE
(`enforcement-flip`), after slice 2b and the owner preview. The owner also needs the
count of the meeting owners that the Console does not resolve to one organization.
Transcription works for them today, and it would stop.

**The payer in Notes.** `meeting.owner_email`. An old row with no owner takes the
member who started the job. For the bot captions, it takes
the member who sent the newest bot of the meeting. On the recording and bot paths, a payer who left the
organization (`my_day_loop.departed`) gives `unknown`.

**Done when (2a).** With the flag off, nothing asks the Console and nothing changes.
With it on:

- For a closed organization, a recording makes no vendor call. The run is `failed`
  with the closed words, and the file and its row stay. A later re-transcribe works.
- For a closed organization, `POST /notes/stt/live-token` answers 403 and mints
  nothing.
- For `unknown`, the live token is minted. The recording is not sent after three
  asks, and its words do not say that the organization is closed.

**Done when (2b).** A failed meeting that has a recording shows Re-transcribe, and a
click starts a run. A meeting whose run stopped with a gateway restart shows it too,
because no code repairs such a run. The recorder shows the words of the 403, because
today it drops them and only hides the captions.

**A stopped run (2b).** `core.run_is_stalled` names an active run that is older than two
hours. A vendor call ends in about 40 minutes on the usual paths. The local speaker pass
has no hard limit, so a shorter time could pay the vendor twice. Before that time,
`POST /notes/meetings/{id}/retranscribe` answers 409. After it, the route closes the
dead run and starts one new run.

**Done when (3).** `live/wanted` answers 200 with `wanted: false` when all of these are
true: the flag holds the org of the meeting, the setting wants captions, the payer is an active
member of that org, and the Console answers `closed`. The route asks once for each
request, for the payer, with no open database session.

- In each other case the answer does not change: flag off, no payer, a payer who left, a
  failed membership read, `open` and `unknown`. A failure answers true, never a 500.
- With the flag off, or when the setting already answers false, the route asks nothing.
- The worker does not change. It opens no stream, and it closes an open one at its next
  question.

**The limit of slice 3.** `POST /notes/stt/bot-live-token` names no meeting, so it cannot
ask. The worker streams when its question fails or gets no answer in 10 seconds. So a
closed organization can still spend for one recheck, and for the whole call when each
question fails. An old worker image that asks no question spends as before.

**Non-goals.** This section adds no metering, no credits and no hold. The move of
these calls to the metered door is a billing change, and the owner decides it
(`projects_ai_chat.md` §31.8).

**Done when.** For a closed organization, and for `unknown`, the button makes no
download and no vendor call, and the note stays `pending`. A later click works.

**Two limits.** Each Router call has them too.

- A box with an ORG key gets an answer about the organization of the key. It is not
  about the organization of the member. A box with two organizations needs the
  deployment key and `CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY`, and no ORG key.
- A member of two organizations on one box gets the Console's 409, and so `unknown`.
  A new try does not help that member. A deleted organization does not count.

**Fences.** `tests/unit/test_stt_lifecycle_gate.py` holds the answers. It also names
each function that starts a paid speech call and does not ask yet. `tests/unit/test_stt_lifecycle_gate_r8.py` holds the
button (R8).
`tests/unit/test_customer_console_ai_allowed.py` holds the door (R8).

In Notes, `tests/unit/test_notes_stt_gate_r8.py` holds the meetings and the bot captions (R8).
`tests/unit/test_notes_stalled_run_r8.py` holds the stopped run (R8).

### 6A.11 The vendor feed — upstream facts, fetched instead of typed (2026-08-30)

**Owner directive, 2026-08-30.** Model facts and vendor prices must come from
upstream, or from one reliable source when the vendor publishes none. No
vendor publishes a machine-readable price list. The reliable source is
litellm's price map, `model_prices_and_context_window.json`. The community
updates it near-daily. Its keys use the same provider ids the Router routes
on. The litellm package also holds an offline copy of the same file.

The feed is a cache of upstream claims. It is never a billing input. Billing
cost reads `model_profile`, and only an operator save changes that table.
The feed makes the save a one-click copy. It also makes a vendor price move
visible as drift, instead of silent.

| Piece | Where | What it does |
|---|---|---|
| `vendor_price_feed` + `feed_sync_log` | migration `014` | The cache, and one evidence row per sync |
| `feed.py` | `customer_console` | Parse, map `mode` to `(task, invocation)`, fetch with offline fallback |
| `POST /catalog/feed/sync` | Console | The button. Staff-gated, returns source and counts |
| `GET /catalog/models` `feed` block | Console | `rows` (declared, the drift surface) and `available` (connected vendors only) |
| `CUSTOMER_CONSOLE_FEED_SYNC_HOURS` | env | The clock. Unset means off. The flip is the owner's act (H-77) |
| `/models` page | operator console | Freshness strip, drift chips, copy button, "Available from your vendors" |

Three rules bind the feed. A vendor we hold no live platform key for offers
nothing, so `available` excludes it. A mode the Router has no verb for lands
without a task, so the page shows it and cannot declare it. Money maths is
Decimal from the first parse, so trailing zeros never read as drift.

**Verification:** `uv run pytest tests/unit/test_customer_console_vendor_feed.py`
against a real Postgres (R8). Frontend: `feed.test.ts` inside
`npx vitest run` in `workbench/operator_console`.

⚠️ **The feed also stores PER-UNIT prices since migration `019`, and
§6A.11a owns them.** `014` held three per-million-token columns alone, so
an `image`, `transcribe` or `speak` job had no cost source. H-78 is that
gap. Both halves are built since 2026-08-31, and §6A.11a below carries the
rules and the done-when.

### 6A.11a The per-unit vendor costs (H-78) — BUILT, 2026-08-31

**Status: all eight done-when clauses are BUILT.** Clauses 1, 2, 3, 4 and 8
landed on 2026-08-30. Migration `019_per_unit_vendor_costs.sql` adds the six
columns and widens the two CHECK constraints. `feed.py` parses the three
per-unit prices, and the upsert writes them.

**Clauses 5, 6 and 7 landed on 2026-08-31 — the per-unit cost seam.**
`_feed_wire` in `main.py` multiplies the stored per-second price by
`Decimal(60)` and serves `vendor_per_minute_usd`. The other two per-unit
prices cross the wire verbatim. `ProfileRequest` and the `set_model_profile`
INSERT carry the three fields as optional `Decimal` values, and that route
does no arithmetic. `GET /catalog/models` sends the profile's three fields as
strings.

`CatalogModel` gains `perMinuteUsd`, `perCharacterUsd` and `perImageUsd`,
each read from the profile. `PriceFromCost.tsx` fills the vendor-cost box for
an `image`, `transcribe` or `speak` job, through `recordedVendorUsd` in
`priceboard.ts`.

⚠️ **`CatalogModel`'s three new fields are `number | null`, not
`string | null`.** They follow the `num()` rule every other price on that
shape follows, because the board only DISPLAYS them and derives a suggestion
from them. `FeedModel`'s three stay `string | null`. Those values get POSTed
back into `model_profile`, and a float round trip would write its own noise
into the database.

⚠️ **The Console holds TWO multiplications by 60, and they convert different
things.** `_feed_wire` converts a PRICE, which this section owns.
`_SECONDS_PER_MINUTE` on the transcribe route converts a QUANTITY, which
§6A.10a owns. Both are correct. A third is a defect, and
`test_only_the_feed_read_multiplies_a_PRICE_by_sixty` names both sites.

Each default below was an **agent-proposed answer the owner may overrule**,
which is the D16/D17 convention CP-2b and CP-2c used. Where a name or a
number below disagrees with the tree, the tree wins. Re-verify every anchor
at dispatch.

**The problem.** The "Price from cost" panel (§6A.13) reads a job's cost
from the first model of its chain. That model carries token prices and
nothing else. So an `image`, `transcribe` or `speak` job shows no cost, and
the operator types the vendor's dollar price by hand.

**The answer, in one line.** The feed stores the vendor's per-unit price in
the vendor's own unit. The profile stores the same price in the task's
natural unit. The board reads the profile.

⚠️ **"The seam" below is now a BUILD RECORD, and it reads as a plan.** A
re-audit on 2026-08-30 found that clause 5 named a copy seam the tree did not
hold, and that nothing wrote the three profile columns. The addendum named
the real seam, and clauses 5 to 7 built it on 2026-08-31. Read that section
for the reasoning, not for work that is left.
*(This read "Read 'The seam' below before you build clauses 5 to 7" until
2026-08-31, when the three clauses landed.)*

#### The feed columns — migration `019`

⚠️ **An agent took the number at build time, and the merge re-checks it (R1).**
The file is `019_per_unit_vendor_costs.sql`. A renumber at merge changes
the name and nothing else, because every suite reads the ladder off the
directory.

R6 binds the migration. Add nullable columns. Rename nothing. Drop nothing.

`vendor_price_feed` (`014`) gains three columns:

| Column | Type | What it holds |
|---|---|---|
| `vendor_per_second_usd` | `NUMERIC(18, 10)` | USD per second of audio, verbatim from upstream |
| `vendor_per_character_usd` | `NUMERIC(18, 10)` | USD per character of input text, verbatim |
| `vendor_per_image_usd` | `NUMERIC(18, 10)` | USD per generated image, verbatim |

Three rules bind the three columns. NULL means litellm does not know, and
NULL never means zero. The `vendor_price_feed_sane` CHECK gains one
`>= 0` clause per column. The feed stores the vendor's own number in the
vendor's own unit, unconverted, because the feed is a cache of upstream
claims.

⚠️ **The width is wider than `014`'s on purpose.** `014` sizes its money
columns for a per-MILLION token price, which is a dollar-scale number. A
raw per-unit price is much smaller. `input_cost_per_character` measures
`0.000015` on OpenAI text-to-speech today. Ten decimal places keep a
cheaper future model from rounding to zero.

#### The parse rules — one litellm field per task

`feed.py` reads exactly one field per task. The counts come from the
packaged litellm snapshot, measured on 2026-08-30.

| Task | litellm `mode` | Field the parser reads | Why this field |
|---|---|---|---|
| `transcribe` | `audio_transcription` | `input_cost_per_second` | 45 of 57 entries carry it |
| `speak` | `audio_speech` | `input_cost_per_character` | 21 of 27 entries carry it |
| `image` | `image_generation` | `output_cost_per_image`, then `input_cost_per_image` | 90 entries carry the first, 60 the second |

⚠️ **`transcribe` reads the input field alone and ignores the output
field.** `whisper-1` sets `input_cost_per_second` and
`output_cost_per_second` to the same `0.0001`, so a sum charges twice.
`assemblyai/best` sets the output field to `0.0`, so a sum is right for one
vendor and wrong for the other. One field is the only rule that holds for
both.

**The image order is a fallback, not a sum.** The parser takes
`output_cost_per_image` when the entry carries it. It falls back to
`input_cost_per_image`. It stops there.

⚠️ **Named non-goal: a pixel-priced or token-priced image model stays
NULL.** 45 entries price by `input_cost_per_pixel` and 38 by
`output_cost_per_pixel`. 60 entries carry no per-image field at all, and
that set holds every `azure/*/gpt-image-1`. A pixel price needs an image
size before it becomes a price per image, and the feed holds no size. Those
rows keep NULL, and the console draws a dash.

#### The profile columns — the task's natural unit

`model_profile` (`012`) gains three columns. Each one carries the unit
`task_catalog` (`010`) names for that task.

| Column | Type | Task | `task_catalog.natural_unit` |
|---|---|---|---|
| `vendor_per_minute_usd` | `NUMERIC(18, 10)` | `transcribe` | `minutes` |
| `vendor_per_character_usd` | `NUMERIC(18, 10)` | `speak` | `characters` |
| `vendor_per_image_usd` | `NUMERIC(18, 10)` | `image` | `images` |

⚠️ **Seconds against minutes is the trap, and it is why the two tables
disagree on purpose.** The litellm map prices transcription per SECOND.
`task_catalog` prices `transcribe` per MINUTE. The ×60 conversion happens
ONCE, server-side, inside the FEED READ projection (`_FEED_COLS`,
`main.py:1821-1826`). It happens nowhere else, and no other caller multiplies
by 60.

*(This paragraph placed the ×60 "at the declare-and-prefill seam ... nowhere
else" until 2026-08-30. No such seam exists. "The seam" addendum below owns
the conversion, and it runs in the feed-read projection.)*

Three rules bind the conversion. The maths stays `Decimal` from the parse
to the write, with no float on the path. The conversion multiplies by
`Decimal(60)` and quantizes to the column. A test pins one per-second feed
price to its exact per-minute profile value.

`model_profile_positive` gains one `>= 0` clause per new column. NULL keeps
the meaning `012` gave it: nobody has told us.

#### What reads what

The console board and the `/models` cards read the PROFILE for cost. They
never read the feed for cost. The feed surface stays what §6A.11 made it:
`rows` for drift, and `available` for the connected vendors.

The principle does not change. Billing cost reads `model_profile`, and only
a staff write changes that table. The feed makes that write a one-click
copy. `read.ts` already builds `catalog.models` out of `model_profile`, and
`PriceFromCost.tsx` already reads `catalog.models`. So the board gains
three fields on a shape it consumes today.

#### The seam — an addendum of 2026-08-30, BUILT 2026-08-31

⚠️ **This section is a build record.** A re-audit wrote it as a plan on
2026-08-30, and clauses 5 to 7 built it on 2026-08-31. The present tense
below describes the tree as it now stands. A 🔴 marks the state the addendum
corrected.

🔴 **Clause 5 named a seam that did not exist.** "The declare-and-prefill
seam" reads as one server-side function, and there was none. The copy is
client-side. `prefillFrom` fills the form boxes, and `declareBodies` returns
TWO bodies. Nothing on the server copies a feed row onto a profile row.

⚠️ **The two bodies go to two DIFFERENT routes.** `FeedAvailable.tsx:52`
posts the capability body to `POST /catalog/capabilities`.
`FeedAvailable.tsx:61` then posts the profile body to
`POST /catalog/profiles`, which stays the only profile write. ONLY the profile
body carries the three per-unit fields. *(This read "Both post to
`POST /catalog/profiles`" until 2026-08-30, and that was wrong.)*

🔴 **And nothing wrote the three profile columns.** `ProfileRequest` named
ten fields, and the `set_model_profile` INSERT named the same ten. Neither
carried a per-unit price.

**Clause 6 closed this on 2026-08-31.** Both now carry thirteen.
`ProfileRequest` also sets `extra="forbid"`, so a misnamed price answers 422
instead of a silent 200. *(This read "nothing writes the three profile
columns" until 2026-08-31.)*

**The answer: NO new route.** A second door onto `model_profile` is the
CLAUDE.md §5 defect. `POST /catalog/profiles` stays the one write.

**The ×60 runs ONCE, and it runs in the FEED READ projection.** `_FEED_COLS`
gains the three per-unit columns. The projection that builds each feed row
serves `vendor_per_minute_usd` **already converted**. `_per_minute_wire`
reads `vendor_per_second_usd`, multiplies by `Decimal(60)`, and serializes
the result as a string. The other two fields need no conversion, so they
cross verbatim.

⚠️ **The browser copies numbers, and it converts none of them.** That is why
the multiply belongs in the read. A conversion in TypeScript is a float
conversion, and a float rewrites the number it copies.

⚠️ **A converted price that the PROFILE column cannot hold serves NULL**
*(added 2026-08-31, from a review probe)*. `feed._per_unit` admits any value
below `1E8` per second, so ×60 reaches `6E9`, and
`model_profile.vendor_per_minute_usd` is `NUMERIC(18, 10)` with eight digits
in front of the point. That number gave the console a value whose only use is
the copy button. The copy then took an unhandled psycopg `DataError` — a
measured **500**.

The read now applies the parser's own rule: unknown beats poisoned. A dash is
honest, and a 500 on a button is not.

⚠️ **Money on this wire is FIXED-POINT, never E-notation** *(added
2026-08-31)*. `str(Decimal)` goes scientific below `1e-6`, and these columns
are `NUMERIC(18, 10)` precisely so a cheap model fits. An operator cannot
read `6.0E-9` in a form box, and the console POSTs that box back verbatim.
Both projections format with `f`.

⚠️ **The BROWSER has the same rule, and it needed the same fix** *(added
2026-08-31, from a review probe)*. `String(n)` in TypeScript also goes
exponential below `1e-6`, so the vendor-cost box read `3e-7` and a drift line
read `$3e-10` even with the wire correct. `fixedDecimal` in `pricing.ts` is
the ONE plain-digits renderer, and `driftFor`, `vendorUsdBox` and
`roundCredits` all come to it. `roundCredits` held the only earlier copy of
that expansion, so it now calls the shared one instead of keeping a second.

**The write is a plain pass-through.** `ProfileRequest` gains three optional
`Decimal` fields. The `set_model_profile` INSERT gains the three columns in
its column list, in its VALUES list, and in its `ON CONFLICT DO UPDATE SET`
list. The profile form gains three boxes. No maths happens on this path.

⚠️ **`ProfileRequest` sets `extra="forbid"`** *(added 2026-08-31, from a
review probe)*. Pydantic ignores an unknown key by default, so a POST
carrying `vendor_per_second_usd` answered **200 and stored nothing**. That is
the exact confusion this feature invites, because the feed table holds a
per-second column and the profile holds a per-minute one. A silent success is
the worst shape that failure could take. The misnamed price now answers 422
and names the field. The idiom matches the five request models already in
`main.py`, and the console sends only known fields.

⚠️ **The three fields bound BOTH ends of the column, and each end mirrors
the ingest rule** *(added 2026-08-31, from a review probe)*. The write stays
a pass-through, because neither rule changes a number. Each one refuses one.

| End | The rule on the WRITE | The matching ingest rule |
|---|---|---|
| Ceiling | `lt=_PER_UNIT_MAX` (`1E8`). A hand-typed `100000000` answers 422 instead of reaching the psycopg 500 it used to | `feed._UNIT_MAX` answers NULL |
| Floor | A NONZERO price that quantizes to zero at scale 10 answers 422, and the message offers `0` as the way forward | `feed._per_unit` answers NULL |

The two sides differ on the ANSWER and agree on the JUDGEMENT. A price
outside what the column holds is not a price. The feed is a cache, so it may
say "unknown". A person typing into a form gets told, because they can fix
it. Zero stays legal on both sides, because a free model is real.

🔎 **A consistency finding for the board, and this slice does NOT fix it.**
The older money columns on this same table carry `ge=0` and no upper bound:
`vendor_input_per_1m_usd`, `vendor_output_per_1m_usd` and
`vendor_cached_input_per_1m_usd`. A large enough hand-typed value on one of
those still reaches Postgres and answers a 500. H-78 scoped the three NEW
fields. The same guard on the older three is a separate ticket.

| Profile column | Wire field | Where the value comes from |
|---|---|---|
| `vendor_per_minute_usd` | `vendor_per_minute_usd` | The feed read, already ×60 |
| `vendor_per_character_usd` | `vendor_per_character_usd` | The feed read, verbatim |
| `vendor_per_image_usd` | `vendor_per_image_usd` | The feed read, verbatim |

**The frontend types gain three fields EACH, in two different spellings.**
`WireFeedModel` (`read.ts:103`) mirrors the wire, so it gains
`vendor_per_minute_usd`, `vendor_per_character_usd` and
`vendor_per_image_usd` — snake_case, exactly what the server sends.
`FeedModel` (`contract.ts:227-251`) is the console's own shape, so it gains
`perMinuteUsd`, `perCharacterUsd` and `perImageUsd`. The `feedModel` mapper
(`read.ts:280-294`) maps one half onto the other, beside the three token
prices it maps today. All six fields are `string | null`, because that is the
money rule on this wire.

`prefillFrom` (`feed.ts:73`) copies the camelCase fields into the form boxes.
`declareBodies` (`feed.ts:95`) copies them into the profile body, back under
their snake_case wire names.

**Drift covers the three per-unit fields, and this section says so on
purpose.** `driftFor` and `fillCount` (`feed.ts:39-69`) each gain the three
fields. The compare is DIRECT, and the client converts nothing, because the
feed read already serves per-minute. So `driftFor` holds a profile per-minute
price against a feed per-minute price. Both sides speak the PROFILE unit, and
that is what makes the compare correct.

⚠️ **Name the unit in the drift label.** `driftFor` returns "per 1M in" today.
The three new labels read "per minute", "per character" and "per image". A
drift row with no unit invites the seconds-against-minutes mistake this whole
section exists to prevent.

⚠️ **The three per-unit pairs compare RELATIVELY, and the token pairs do
not** *(added 2026-08-31, from a review probe)*. `driftFor` used one absolute
epsilon of `1e-9`, which is dollar-scale. These columns are
`NUMERIC(18, 10)` exactly so a tiny price fits. So a vendor could DOUBLE a
price from `3e-10` to `6e-10` and the board still reported no drift. The gap
fell under the epsilon.

Each per-unit pair now flags a difference above one part in a million, at any
size. Two zeros stay equal. The per-million-token pairs keep the absolute
rule unchanged, because a dollar-scale price is never small enough to hide a
move.

#### Non-goals — four, each named

- **`music` gets no data from this source.** litellm has no `music` mode.
  The `music` task row that `015_tier_pricing.sql` created stays in
  `task_catalog`, and `tier-music` stays on the slate. A tier with no cost
  source is honest. A parse rule for a mode that does not exist is not.
- **`video_generation` waits for a Router verb.** The litellm map names the
  mode `video_generation`. It carries `output_cost_per_second` on 13
  entries and `output_cost_per_video_per_second` on 12. `MODE_MAP` in
  `feed.py` does not map it. A mapping needs a sixth verb in
  `KNOWN_INVOCATIONS` (`catalog.py:26`), which holds five today.
  **`check_invocation` (`catalog.py:100`) is the refuser**, and it rejects a
  video capability until that verb lands. *(This named
  `015_tier_pricing.sql` until 2026-08-30. Line `015:63` is a COMMENT about
  the refusal. It enforces nothing.)* This slice adds no verb. The
  follow-up rides with **H-46** (the Router's non-chat endpoints, shape
  decided by D61.1) and with the G-1 line above.
- **A size-keyed image row informs, and nobody can declare it.** The
  litellm map keys many image entries by size and quality, such as
  `1024-x-1024/dall-e-2`. `feed.py` normalises that key to
  `openai/1024-x-1024/dall-e-2`. No Router grammar and no `tier_binding`
  can use that id. Rows of that shape sit in the table today. This slice
  records the structural gap and changes nothing. A parse rule that lifts
  the size out of the key is a separate ticket.
- **The Router stays token-only in this slice.** No per-second,
  per-character or per-image cost maths lands in the Router.
  `usage_event.provider_cost_usd` keeps its token maths. Nothing needs the
  change yet, because **H-46** has built no non-chat endpoint. So no
  non-chat call can reach the meter.

#### Done when — one clause per artefact

1. **The migration.** `019` adds the three feed columns and the three
   profile columns named above. Every new column is nullable. Each table's
   CHECK gains one `>= 0` clause per new column.
2. **The number.** An agent lists `infra/customer_console/` at build time.
   The merge re-checks it (R1).
3. **`feed.py` parses.** `FeedRow` carries the three new fields.
   `parse_feed` fills them per the table above. `transcribe` reads
   `input_cost_per_second` alone. The upsert writes all three columns.
4. **`feed.py` refuses garbage the same way.** A negative, a NaN, an
   Infinity or a non-number leaves the field NULL. That is `_per_1m`'s
   rule today.
5. **The FEED READ converts once** *(rewritten 2026-08-30 — this clause named
   a seam that does not exist)*. `_FEED_COLS` (`main.py:1821-1826`) carries
   the three per-unit columns. The projection multiplies the per-second price
   by `Decimal(60)` and serves `vendor_per_minute_usd`. The other two cross
   verbatim. No other caller multiplies by 60, and the browser converts
   nothing.
6. **The PROFILE WRITE passes through.** `ProfileRequest` (`main.py:2238`)
   and the `set_model_profile` INSERT (`main.py:2270-2348`) carry the three
   fields as optional `Decimal` values. The route runs no conversion. No new
   route touches `model_profile`. `GET /catalog/models` sends the profile
   block's three fields as strings, which is the money-as-strings rule.
7. **The board reads the PROFILE, and drift covers the three.**
   `CatalogModel` gains `perMinuteUsd`, `perCharacterUsd` and `perImageUsd`.
   Each one reads the profile and nothing else. `PriceFromCost.tsx` fills the
   vendor-cost box for an `image`, `transcribe` or `speak` job.

   **Name BOTH halves of the frontend, because they do not share a spelling.**
   `WireFeedModel` (`read.ts:103`) gains `vendor_per_minute_usd`,
   `vendor_per_character_usd` and `vendor_per_image_usd`, which is the wire
   spelling. `FeedModel` (`contract.ts:227-251`) gains `perMinuteUsd`,
   `perCharacterUsd` and `perImageUsd`, which is the console spelling.
   `read.ts:280-294` maps between them, and all six fields are
   `string | null`. `prefillFrom` and `declareBodies` copy them. `driftFor`
   and `fillCount` (`feed.ts:39-69`) compare them in PROFILE units, with no
   client-side conversion.
8. **The non-goals hold.** `MODE_MAP` gains no entry. `KNOWN_INVOCATIONS`
   gains no verb. No migration drops the `music` task.

#### Fences (R7)

| Rule | Fence |
|---|---|
| A per-unit vendor cost parses in the vendor's unit and declares in the task's unit | `test_customer_console_vendor_feed.py` — a per-second feed price declares as ×60 per-minute on the profile, Decimal-exact |
| `transcribe` never sums the two per-second fields | `test_customer_console_vendor_feed.py` — `whisper-1` parses to `0.0001`, not `0.0002` |
| An image entry prefers the output field | `test_customer_console_vendor_feed.py` — an entry carrying both fields takes `output_cost_per_image` |
| A pixel-priced image model declares no cost | `test_customer_console_vendor_feed.py` — an `azure/*/gpt-image-1` entry leaves the per-image column NULL |
| A small per-character price survives the round trip | `test_customer_console_vendor_feed.py` — `0.000015` reads back exact |
| The board reads the profile, never the feed | `read.test.ts` — `THE BOARD READS THE PROFILE, NEVER THE FEED`: a feed row with a cost and no profile row yields no cost |
| The FEED READ is the only price ×60 | `test_customer_console_vendor_feed.py` — `test_the_feed_read_serves_transcription_PER_MINUTE`, plus `test_only_the_feed_read_multiplies_a_PRICE_by_sixty`, which names both legal sites |
| The profile write converts nothing | `test_customer_console_model_profile.py` — `test_the_per_unit_prices_read_back_BYTE_IDENTICAL`: a posted per-minute price reads back unchanged |
| The wire sends the three as strings | `test_customer_console_model_profile.py` — `test_the_catalog_read_sends_the_three_as_STRINGS` |
| Drift compares in PROFILE units | `feed.test.ts` — an equal per-minute pair reports no drift, and a source-text assert proves no client code multiplies by 60 |
| A converted price the profile cannot hold serves NULL | `test_customer_console_vendor_feed.py::test_a_per_second_price_that_x60_CANNOT_FIT_serves_null` — a 99000000/s feed row reads as unknown, and the copy that follows it cannot 500 |
| Money on the wire is fixed-point | `test_customer_console_vendor_feed.py::test_a_tiny_per_unit_price_crosses_as_FIXED_POINT` — a sub-1e-6 price carries no `E` |
| A misnamed per-unit price is refused, never swallowed | `test_customer_console_model_profile.py::test_a_MISNAMED_per_unit_price_is_refused_not_swallowed` — `vendor_per_second_usd` answers 422 |
| Drift sees a change at any price size | `feed.test.ts` — a per-character price doubling from 3e-10 reports drift, which the old absolute epsilon hid |
| Each ×60 scan catches every spelling it claims to | `test_customer_console_vendor_feed.py::test_the_sixty_fence_catches_every_spelling_it_claims_to` and its `feed.test.ts` twin — both self-check against the smuggles that beat the first version, and the TS twin covers `read.ts` and `priceboard.ts` too |
| A hand-typed price the column cannot hold is refused | `test_customer_console_model_profile.py::test_a_HAND_TYPED_price_too_big_for_the_column_is_422` — `100000000` on each of the three fields |
| A price too small to store never lands as free | `test_customer_console_model_profile.py::test_a_price_too_SMALL_for_the_column_is_422_not_a_silent_zero` — and its two partners prove `0` itself and `0.0000000001` still save |
| The browser shows plain digits, never an exponent | `pricing.test.ts` — `fixedDecimal(3e-7)` is `"0.0000003"`. `priceboard.test.ts` and `feed.test.ts` pin the box and the drift line |
| The board's per-unit half reads the profile through a PURE function | `feed.test.ts` — `PriceFromCost reads the RECORDED cost through priceboard.ts`, plus `priceboard.test.ts` for `recordedVendorUsd` and `vendorUsdBox` |

**Verification:** `uv run pytest tests/unit/test_customer_console_vendor_feed.py
tests/unit/test_customer_console_model_profile.py` against a real Postgres
(R8). Frontend: `npx vitest run` in `workbench/operator_console`.

### 6A.12 Tier pricing and the tier slate (D67, 2026-08-30)

**Owner decision, 2026-08-30.** The customer pays for the tier they picked.
The serving model decides our cost, never their price. And the tier board
shows every capability we intend to sell, empty slots included.

| Piece | Where | What it does |
|---|---|---|
| `tier_catalog` | migration `015` | The registry. Eleven tiers ship. An empty tier now exists |
| `tier_rate_card` | migration `015` | What a customer pays per `(tier, task)`. INSERT-only, G-4 modes |
| `video`, `music` tasks | migration `015` | Priced in seconds. No Router verb serves them yet, on purpose |
| `tier-decide` and the `decide` task | migration `033`, planned | CP-13a (§6A.14). Hidden from customers. Priced in tokens. Ships unpriced |
| `resolve_tier_rate` + `_rate_completion` | Console | The meter rates the TIER. `served_rank` still records the model |
| `POST /catalog/tier-rates` | Console | The write. Admin plus an elevation window |
| `POST /catalog/rates` | Console | **410.** The model card is read-only history (R6 keeps the table) |
| `/pricing` cockpit | operator console | Set a price, see the margin against the chain's first model. Moved off `/tiers` 2026-08-30 |
| `tier_catalog.task` | migration `016` | D68: the tier's ONE kind of job. Binding and rate writes refuse a mismatch |
| The grouped board | operator console | Chat bands, then one tier per capability. No job dropdown - the tier's name answers it |

Three rules bind it. A rate needs a registered tier, so the Console refuses
a price for a ghost. An unpriced tier bills zero loudly and keeps the usage
row. A future `effective_from` does not bill until its date arrives.

**Verification:** `uv run pytest tests/unit/test_customer_console_tier_pricing.py`
against a real Postgres (R8). Frontend: `npx vitest run` in
`workbench/operator_console`.

### 6A.13 The credit's own price (migration `017`, the second half of H-42)

Customers buy credits in rupees. Calls burn credits per the tier card
(§6A.12). Before `017` the rupee side lived nowhere, so each operator
typed their own conversion and read different margins. The `credit_price`
table is the single saved answer.

| Piece | Where | What it does |
|---|---|---|
| `credit_price` | migration `017` | One ruling row: `inr_per_credit`, plus the `usd_to_inr` planning rate. INSERT-only |
| `POST /catalog/credit-price` | Console | The write. Admin plus an elevation window. The migration seeds no row |
| `GET /catalog/models` | Console | Carries the ruling row as `credit_price`, money as strings |
| "What a credit costs" panel | operator console | `/pricing` shows the frame, seeds the margin cockpit, converts a transfer |
| "The price list" panel | operator console | One row per slate tier: the in-force price in its own unit, and in rupees |
| "Price from cost" panel | operator console | One margin knob. Suggested charge = the first model's cost / (1 - margin). Apply writes the card |

Two rules bind it. **Billing never reads the table** - a call bills
credits, and the tier card owns how many. The fence is
`test_customer_console_credit_price.py::test_billing_never_reads_the_credit_price`.
And the number stays the owner's act (H-42), so the migration seeds
nothing.

**Verification:** `uv run pytest tests/unit/test_customer_console_credit_price.py`
against a real Postgres (R8).

### 6A.14 The `decide` task — System One decisions through the Router (CP-13, D75) — CP-13a BUILT 2026-09-23 · CP-13b BUILT 2026-09-23 · CP-13c BUILT 2026-09-24 · CP-13d BUILT 2026-09-24 · CP-13h BUILT 2026-09-24 · `native_gemini` BUILT dark 2026-12-15 (task 6347) · `native_gemini_decisions` BUILT dark 2026-12-16 (task 6360) · CP-13e to CP-13g SPEC ONLY

✅ **CP-13h is BUILT, on branch `cp13-aimlapi`.** TypeSafe paused signups, so
`native_aimlapi` reaches the same Jev through the AI/ML API reseller. The
subsection "CP-13h" below holds the facts, the design and the fences.

✅ **`native_gemini` is BUILT and dark (task 6347, 2026-12-15).** It is the
second `decide` vendor, beside Jev, and Aroh and Metorite share it. The
handler sends one Gemini `generateContent` call for each question, with the
key in `x-goog-api-key`. It asks for one `text/x.enum` label at temperature 0,
with logprobs. It answers in the Jev shape. Its probability is the model's raw
logprob of the first token, and it is not calibrated. With no logprobs, the
label gets 1.0 and `handlers.gemini_uncalibrated` logs it. A failure after one
paid answer is terminal, so a failover never pays twice. That error carries
the paid usage, and the door writes one `usage_event` row for it through
`_record_completion`. So the spend cap sees every paid token. Only a 2xx
counts as paid. The handler refuses a label set that the enum cannot hold
before any call: no label, a blank label, or two labels that are the same
after the trim. Nothing binds it. An eval against Jev must pass before an
operator binds `tier-decide` to a `gemini/` model. The fences are
`tests/unit/test_customer_console_decide_gemini.py` and `TestGeminiEndToEnd`
in `tests/unit/test_customer_console_decide.py`.

Verification for `native_gemini`. Start the database first, as for CP-13a.

```bash
uv run pytest tests/unit/test_customer_console_decide.py \
  tests/unit/test_customer_console_decide_gemini.py \
  tests/unit/test_operator_console_vendor_slugs.py \
  tests/unit/test_operator_console_invocations.py \
  tests/unit/test_provider_registry.py -q -rs
cd workbench/operator_console && npx tsc --noEmit \
  && npx vitest run src/lib/invocation.test.ts src/lib/vocabulary.test.ts
```

✅ **`native_gemini_decisions` is BUILT and dark (task 6360, 2026-12-16).**
It calls the Gemini Decisions API (`POST /v1beta/decisions`). On Aroh's
`tier-decide` it is planned first, and Jev is the backup (Ishaan,
2026-12-16). `native_gemini` refuses a `gemini-decision-*` id. The operator binds
`gemini/gemini-decision-2` or `gemini/gemini-decision-1`. The handler sends
ONE call for every question, with the key in `x-goog-api-key`. The meter
reads `usage.total_input_tokens`, and the output is 0.

The request sends the shared input once. Each question goes under a
positional key (`q0`, `q1`), so a caller id never travels. A boolean goes as
`noul`, with `true_description` and `false_description`. A choice sends the
caller's own option keys. A score sends an ordered array of levels. The
answers come back in the Jev shape through `_answer`, and a score keeps the
Jev meaning.

The handler refuses a request that the vendor cannot hold before any call,
and the refusal is not terminal. These are the cases: no question or more
than 1000, and fewer than 2 or more than 255 options. An option key that is
empty or longer than 128 characters is refused too. So are a blank score
level, an empty input, and a model id that is not `gemini-decision-*`.

A 429 or a 5xx carries its status, so the walk can fail over. A 400 safety
block is terminal, and its reason names the code from a closed list. The
vendor message never travels. A paid 2xx that the handler cannot read is
terminal, and the door meters its paid tokens through `_record_paid_failure`.

The prefix `gemini` now names two `decide` verbs, so
`handlers.native_verb_for("gemini", "decide")` ties to neither. The declared
verb stands, and each handler's `model_refusal` judges the model id. Nothing
binds it and nothing prices it. An eval against Jev must pass before an
operator binds it. The fences are
`tests/unit/test_customer_console_decide_gemini_decisions.py` and
`TestGeminiDecisionsEndToEnd` in `tests/unit/test_customer_console_decide.py`.

Verification for `native_gemini_decisions`. Start the database first, as
for CP-13a.

```bash
uv run pytest tests/unit/test_customer_console_decide.py \
  tests/unit/test_customer_console_decide_gemini.py \
  tests/unit/test_customer_console_decide_gemini_decisions.py \
  tests/unit/test_operator_console_invocations.py \
  tests/unit/test_provider_registry.py -q -rs
cd workbench/operator_console && npx tsc --noEmit \
  && npx vitest run src/lib/invocation.test.ts src/lib/vocabulary.test.ts
```

✅ **CP-13a is BUILT and on main.** Migration `033` seeds
the task and the hidden tier. `handlers.py` holds the handler table, and
`POST /v1/decide` serves on `ServingCaller`. The fence is
`tests/unit/test_customer_console_decide.py`. The door ships dark, because
nothing binds `tier-decide` and nobody has installed a key.

✅ **CP-13b is BUILT and on main.** The seven UI vocabularies
know `decide`, `/providers` carries a TypeSafe guide, and `/tiers` carries
"Try a decision" on the `tier-decide` card. The "As built" note under CP-13b
names the route and its fences.

✅ **CP-13c is BUILT and on main.** The tenant client
`decide_on_console` and the facade `acb_llm.decide` ship dark behind
`DECIDE_ENABLED`. The "As built" note under CP-13c names the fences.

✅ **CP-13d is BUILT and on main (#444).** The `decide` tool is in
the core floor of every MAF agent. Since H-165 (2026-11-05) it sends the
session-proven member only, and the "As built" note under CP-13d says why.

**CP-13e to CP-13g are not built.** Owner directive, 2026-09-23:

> *"Let's go with Jev. Build out the operator console for it first, and then we
> will figure out how to make changes in the app to [use] this in the best
> way possible. Possibly this can be one of the sub agents that is called to
> decision making fast by the main chat. Certain features like email triage,
> ticketing etc can use this tier."*

The owner chose the vendor. **D75** in `work_plan.md` §3 records the choice
and the design. Each clause marked *(agent default)* is an agent answer that
the owner may overrule. Re-verify every anchor at dispatch. The anchors were
measured at `ddd2d6ad`.

**Order of work.** The Router and the Operator Console come first (CP-13a to
CP-13c). The app layer comes second (CP-13d to CP-13g). The app half is a
plan. The owner said it is still open, so each app slice gets its own audit
before it is built.

#### What Jev is — the facts the design rests on

TypeSafe AI sells Jev as a "System One" model. It returns a typed decision
and a calibrated probability. It never returns free text. Sources:
[the launch post](https://typesafe.ai/blog/introducing-system-one-models-and-jev),
[the API reference](https://docs.typesafe.ai/api.md),
[the models page](https://docs.typesafe.ai/models.md) and
[the legal page](https://docs.typesafe.ai/legal.md). Read on 2026-09-23.

| Fact | Value |
|---|---|
| Endpoint | `POST https://api.typesafe.ai/v1/systemone`, with `Authorization: Bearer <key>` |
| Request | `state` (string, object or array), `model`, and `questions`, a map keyed by an id the caller picks |
| Question types | `choice` (up to 255 options in `criteria`), `score` (2 to 10 ordered levels) and `noul` (yes or no) |
| Answer | `choice` with `probabilities` and `confidence` · `score` with `legend`, `probabilities` and `confidence` · `noul` as one probability from 0 to 1 |
| Usage | `usage.input_tokens` and `usage.output_tokens` on every response |
| Price | USD 0.042 for each million input tokens. Output tokens are free |
| Speed | The vendor states 70 to 500 ms end to end. We have not measured it |
| Window | 64k tokens for each request. 32k for `state` plus the longest question |
| Models | `jev-1.13.0` is the pinned id. `jev-latest` and `jev-preview` are aliases that move |
| Streaming | None |
| Errors | 401 key, 422 validation, 429 rate limit, 529 overloaded |
| Language | English is where the vendor says accuracy is best |
| Data | The vendor says it does not train on user data. A DPA exists. Zero retention is for enterprise customers only, on request. The region is not stated |
| litellm | **Proxy-only** pass-through. No SDK verb exists, and D58 rejects the Proxy |

#### Question conventions — how a caller asks System One (vendored 2026-10-02)

Sources, read on 2026-10-02: [the API reference](https://docs.typesafe.ai/api.md), [how to build with System One](https://docs.typesafe.ai/concepts/how-to-build-with-system-one.md), [confidence](https://docs.typesafe.ai/confidence.md) and [state](https://docs.typesafe.ai/concepts/state.md). Read them again before you build a new adopter.

| Vendor fact | What a caller does |
|---|---|
| Atomic questions are "the most important concept" | Ask about one property in each question. Split a complex question into narrow ones |
| Many narrow questions about one state run in parallel | Put them in one request. The Router takes 16 or fewer (clause 13). Split a longer list into requests that run at the same time |
| `choice` gives one answer, and its options exclude each other | Use `choice` only when two options cannot both be true. For labels that can overlap, ask one boolean for each |
| The model does not see option keys | An opaque key such as `r0` is safe. Never name a key in the instructions. Name the meaning |
| The criteria of `noul` are optional `true` and `false` descriptions | Our `boolean` maps to it (clause 4). Put the rubric in the criteria |
| State holds facts, the content to evaluate | Put no persona, no command and no question in the state. Use an object with named fields |
| Instructions can name a state field by its path in backticks | Write `` `email.subject` `` in the instructions. Never copy the value |
| Instructions can be an object, with question and guidance fields | Our wire takes a string (`DecideQuestion.instructions`). Write one question line, then a "Guidance:" block |
| The confidence of `choice` and `score` is the concentration of the distribution | Log the confidence, and the margin of the top two probabilities |
| `noul` has no confidence | Put a threshold on the probability. Its distance from a coin toss is the absolute value of 2p − 1 |
| Thresholds are found by test, for each action, by its stakes | Set a higher threshold for an action that moves or hides data. Tune each one in a shadow window |
| Send a low confidence to a fallback | Each adopter decides this in its own audit. Email has no fallback (D-EM-8) |

⚠️ **The last row is why this ticket builds the handler seam.** litellm
cannot call Jev from the SDK, and `_litellm_call` (`router.py:629-650`) can
call only a litellm verb. So Jev is the first native model the Router serves.
§6A.10b clause 7 said the seam lands with its first caller, and this is that
caller.

#### Fourteen clauses

1. **`decide` is a TASK, not a chat tier** (D60.1). The output is a typed
   decision, not text, so it is a different kind of job. D60.6 then keeps
   degradation inside the task. A `decide` call never falls back to a chat
   model at the Router. D60.7 makes an unbound `decide` call a 400.
2. **One tier, `tier-decide`, and the customer does not see it**
   *(agent default)*. `tier_catalog` gains the row with `task = 'decide'`
   (D68) and `customer_visible = FALSE`, like `tier-stt` and `tier-embed`.
   The app picks the task, and a member never picks a decision model. Add
   `tier-decide-fast` later only when a second vendor gives a real choice.
3. **The Router door is `POST /v1/decide`, and it needs an amendment to
   D61.1.** D61.1 says a door copies an OpenAI shape. **No OpenAI shape
   exists for a decision.** So this door takes a Metorite shape, modelled on
   the only one on the market. It is ours, so a second vendor can serve it.
   The next section gives the wire contract.
   ⚠️ **The amendment is PROPOSED, and the owner must acknowledge it.** An
   agent does not reopen a decision (CLAUDE.md §5). The owner chose the
   vendor, and the vendor has no OpenAI shape, so the amendment follows. But
   the words of D61.1 change only on the owner's word. H-166 asks for it.
4. **Our wire says `boolean`, and the vendor says `noul`** *(agent default)*.
   The handler maps the three question types. The vendor's word must not
   reach 30 call sites. A second vendor then costs one handler and no
   caller change.
5. **The handler seam from §6A.10b is built here, with Jev as its first
   value.** `customer_console/handlers.py` holds the table. The first native
   invocation is **`native_typesafe`**. It replaces §6A.10b clause 3's
   `native_assemblyai` as the first value, because Jev is the first native
   caller. `native_typesafe` goes in `KNOWN_INVOCATIONS` (`catalog.py:26-32`)
   and in `SERVING_INVOCATIONS` (`router.py:605-612`). The handler calls
   `httpx` directly. It does not import the vendor SDK, which keeps one
   dependency out of the Console.
6. **The model id is `typesafe/jev-1.13.0`, pinned.** The prefix before the
   slash names the credential. `_chain_credentials` (`main.py:6349`) splits
   on it and finds the `provider_credential` row where `provider =
   'typesafe'`. We pin the version because the vendor says aliases move,
   and a confidence threshold is tuned against one version. An operator
   moves to a new version by inserting a new binding. That is the ordinary
   write, and it is effective-dated.
7. **The key lives in `provider_credential`, and never in an env file.**
   The Router reads no provider env vars. An operator installs it on
   `/providers`. The provider name is free text
   (`provider_keys.py`, `^[a-z0-9][a-z0-9_.-]{1,39}$`), so nothing needs a
   code change. **Installing the real key is the owner's act** (§6.0 B1).
8. **Metering uses the `tokens` unit, and input maps to `prompt_tokens`.**
   `_record_completion` (`main.py:6045`) flags a token call that reports
   zero prompt tokens as `usage_unreadable` and bills zero
   (`main.py:6155`). So the handler writes `usage.input_tokens` into
   `prompt_tokens`, and `usage.output_tokens` into `completion_tokens`.
   `usage_event.task` is `decide`.
   ⚠️ **The door passes `quantity=None`.** A quantity sends
   `_record_completion` down the per-unit branch. The unit `tokens` has no
   `_PER_UNIT_COLUMNS` entry, so the cost is NULL and the `usage_unreadable`
   guard never runs. So for `decide`, `ProviderResult` carries the token
   usage as `ExtractedUsage`, and it carries no quantity. This amends
   §6A.10b clause 2 for a token task.
9. **"Output is free" means ZERO in the profile, never NULL.**
   `vendor_cost_usd` returns None when completion tokens are above zero and
   the output price is NULL (`router.py:748-750`). So the `model_profile`
   row carries `vendor_output_per_1m_usd = 0`. The operator types this row by
   hand, because TypeSafe is not in litellm's price feed (`feed.py`).
10. **The migration prices nothing.** `test_the_rate_card_ships_unpriced`
    and `test_the_slate_ships_unpriced` fail on any seeded price, and that is
    correct. The `(tier-decide, decide)` rate stays `unpriced` until the owner
    prices it (H-42). An unpriced tier bills zero loudly and keeps the usage
    row (§6A.12).
11. **The spend check matches the other non-chat doors.** The door calls
    `_spend_refusal` (`main.py:1172`), as transcribe, image and speak do. It
    places no credit hold, because a decision costs a fraction of a paisa.
    Revisit this if one request can carry a large `state`.
12. **No fallback chain at launch, and a failure goes through the ONE
    mapping.** The chain holds one step. `_upstream_refusal`
    (`main.py:6320`) is the one mapping for every serving door, and `decide`
    uses it as it stands. A vendor 429 stays a 429. A vendor 529 or 401
    becomes a 502. The CALLER owns what happens next, and the app layer
    below says what each caller does.
    ⚠️ **The handler raises an error that carries `status_code`.**
    `walk_chain` reads `exc.status_code` (`router.py:1243`). A raw
    `httpx.HTTPStatusError` has no such attribute, so every vendor error
    becomes a status of None and then a 502. The 429 is lost.
13. **The Router validates the request before it spends.** At most 255
    options in a `choice`. From 2 to 10 levels in a `score`. At most 16
    questions in one request *(agent default. The vendor states no limit)*.
    `state` PLUS the longest question at most 32k tokens, estimated as
    characters divided by 4. A question counts its instructions, its
    criterion keys and its criterion descriptions. One `instructions` field
    takes at most 4000 characters, one criterion description at most 4000,
    and one criterion key at most 200 *(agent defaults)*.
    A breach is a 400 that names the rule. The vendor never sees it.
    *(Widened 2026-09-23 after review. The first build counted `state`
    alone, and the vendor's window counts both.)*
14. **Streaming is FALSE on the capability row** (D60.9). The door returns
    one JSON body.

#### The wire contract — `POST /v1/decide`

The door takes **`ServingCaller`** (`auth.py:929`), as the chat door does
since #403 (H-152 slice 1). It is NOT `KeyCaller`, which takes the
organization key only.

- **The deployment arm is the one a shared box uses.** A `cc_depl_` key with
  the serve capability names the box. The Console derives the organization
  from `X-CC-Member` through `deployment_visible_orgs`. On that arm
  `X-CC-Member` is **required**, and the caller makes no tenant claim (R11).
- **A deleted organization is not a second choice** (task 6641). Each door that
  uses `auth._caller_for_member` drops it before the count. When one live
  organization is left, that one pays. Two that can sign in answer 409. A
  member who is `removed` or `suspended` in the one that is left gets 403.
  Fence: `tests/unit/test_router_deployment_arm.py`.
- **The organization arm still works**, for a box with one tenant.
- `X-CC-Agent`, `X-CC-Module` and `X-CC-Run` work as they do on chat.

⚠️ **Why this matters.** A door on the organization key alone copies H-152's
defect. A shared box holds one organization key, so every tenant after the
first gets `DecideUnavailable` and falls back to the LLM without a sound.

```json
{
  "tier": "tier-decide",
  "state": "From: ...\nSubject: ...\n\nBody, clipped by the caller",
  "questions": {
    "cold": {
      "type": "boolean",
      "instructions": "Is this an unsolicited sales email from a stranger?",
      "criteria": {"true": "a cold pitch", "false": "anything else"}
    },
    "rule": {
      "type": "choice",
      "instructions": "Which rule fits this email best?",
      "criteria": {"needs_reply": "...", "fyi": "...", "none": "no rule fits"}
    }
  }
}
```

```json
{
  "tier": "tier-decide",
  "answers": {
    "cold": {"type": "boolean", "probability": 0.93},
    "rule": {"type": "choice", "choice": "fyi",
             "probabilities": {"needs_reply": 0.08, "fyi": 0.87, "none": 0.05},
             "confidence": 0.81}
  },
  "usage": {"input_tokens": 312, "output_tokens": 4},
  "request_id": "..."
}
```

Three rules bind the shape:

- **The response names the tier and never the model** (D32.7, D66). The model
  goes into `usage_event.model` for the operator, and it never reaches the
  caller.
- **A `score` answer returns `score`, `level`, `probabilities` and
  `confidence`, with ONE meaning for every vendor** *(CP-13h, 2026-09-24)*.
  `score` is the 0-based level POSITION in the caller's order, and it can
  be fractional (1.3). `level` is the caller's key of the nearest position,
  rounded half up and clamped to the range. `probabilities` are keyed by the
  caller's level keys. A position out of range keeps its raw value, clamps
  its `level`, and logs `handlers.score_out_of_range`. The vendor's `legend`
  field stays inside the handler. So a failover to a second vendor never
  changes what a score means.
- **The caller names the task by the door it calls** (D61.3). The Router
  never looks at the body to decide the task.

#### CP-13a · The task, the handler and the door (Console service)

One migration, one module and one route. Take the migration number at build
time and check it again at merge (R1). The next free number on
`infra/customer_console/` is **033** at `ddd2d6ad`.

| # | Artefact | Where |
|---|---|---|
| 1 | Seed `task_catalog` `('decide', 'Decide', 'tokens')` | migration `033` |
| 2 | Seed `tier_catalog` `('tier-decide', task 'decide', customer_visible FALSE)` | migration `033` |
| 3 | Add `native_typesafe` to `KNOWN_INVOCATIONS` and `SERVING_INVOCATIONS` | `catalog.py`, `router.py` |
| 4 | `handlers.py`: the handler table, the `TypeSafeHandler`, and `ProviderResult` | new Console module |
| 5 | The default provider call sends a native invocation to the handler table, and a litellm verb to `_litellm_call` as today. The dispatch goes INSIDE `_PROVIDER_CALL[0]`, never in front of `call_provider` (`router.py:661`), so a test fake set by `set_provider_call` (`:656`) still sees every call | `router.py` |
| 6 | `POST /v1/decide` on `_serving_prelude` (`main.py:7550` at `3aad7aad`, and `main.py::_serving_prelude` after the build), with `ServingCaller` | `main.py` |
| 7 | Request validation from clause 13 | `main.py` or a `decide.py` beside it |

📌 **As built, 2026-09-23.** Each artefact landed where the table says.
Validation and the request body live in `customer_console/decide.py`. Six
facts the table did not state:

- **The request needs one or more questions.** An empty map is a 400 that
  names the rule, beside clause 13's four limits. An empty request buys a
  vendor round trip and no answer.
- **The handler takes the TYPE from our question, and never from the
  vendor's answer.** So `noul` cannot reach a caller. Each answer is built
  from named fields, so `legend` and the echoed model id stay in the handler.
- **The fence carries a vendor body that we built from the API REFERENCE.**
  No key exists yet. The handler reads `answers` keyed by question id and `usage`
  with `input_tokens` and `output_tokens`. The live check below proves that
  shape against the vendor.
- **A fourth fence changed.** `_CAPABILITY_GATED_ROUTES` in
  `test_customer_console_resolve.py` gains `/v1/decide` on `serve`, as the
  other four serving doors carry it.
- **The capability write pairs the verb with the task.**
  `catalog.check_invocation_for_task` refuses a `native_*` verb on any task
  but `decide`. It also refuses `decide` with any verb that is not
  `native_*`. `POST /catalog/capabilities` answers 400 and names the rule.
  Without it, `(model, decide, acompletion)` would answer 502 on the first
  customer call.
  📌 **VOX-2 changed the first half on 2026-11-08.** From that date, each
  `native_*` verb serves the ONE task of its handler. `native_sarvam` and `native_assemblyai` serve `transcribe`, and a
  System One verb still serves `decide` only. `decide` still takes a native
  verb only (`catalog.NATIVE_ONLY_TASKS`). §6A.10a holds the transcribe half.
- **A 200 that the handler cannot read STOPS the chain.** The vendor has
  already charged for it, so a second step would pay a second vendor for the
  same request. The handler raises `NativeProviderError` with
  `terminal=True`, and `walk_chain` stops on it. The caller reads 502, and
  the door writes no usage row. So the handler logs
  `handlers.vendor_unreadable` at ERROR, with the upstream status, the
  organization id and the request id. The log never holds the body or the
  key. The door mints the request id before the call, so the alarm and any
  usage row name the same request. `DecidePayload.api_key` carries
  `repr=False`.

⚠️ **The migration seeds NO `model_capability`, `model_profile`,
`tier_binding` or rate row.** Those are operator writes, and the operator
makes them in CP-13b. A seeded binding would serve the day the key goes in.
The operator must make that choice.

⚠️ **Three fences break by design. Update each one in the same PR.**

1. `test_the_eight_tasks_are_seeded` (`test_customer_console_tasks.py:87-91`)
   becomes nine. The build renamed it `test_the_nine_tasks_are_seeded`.
2. The `body["tasks"]` set in `test_customer_console_catalog.py:337-339`
   gains `decide`.
3. `METERING_EXEMPTION` in `test_customer_console_payments.py` holds an exact
   route set, and `len == 9` (`:969`). The new door reaches
   `store.add_credit` and `store.release_hold`, because it meters through
   `record_usage`. So the fence over the call graph goes red. Add the route
   by name with its two edges (add_credit and release_hold). The set then
   holds 11 edges, so raise the count to 11. §9 item 6 records the rule.

Two fences stay green, and each one needs a reason to stay so:

- The `SERVING_INVOCATIONS < KNOWN_INVOCATIONS` check
  (`test_customer_console_tasks.py:1883`) stays strict, because
  `aembedding` is in the second set only. Add `native_typesafe` to both.
- `test_the_slate_ships_unpriced` (`test_customer_console_tier_pricing.py`)
  reads the `SLATE` only, and it does not see `tier-decide`. The fence that
  sees a seeded price for it is `test_the_rate_card_ships_unpriced`
  (`test_customer_console_sql.py:163`).

The `MODE_MAP` check in `test_customer_console_vendor_feed.py` does not
change, because the litellm feed never names TypeSafe.

#### CP-13b · The Operator Console learns the task

The owner asked for this first. It is the smallest useful slice: an operator
can declare Jev, bind it, test it and see what it costs, all without a code
change after this one.

**Seven UI vocabularies are hardcoded, and each one misses `decide` today.**
Add the task to each one. Do not add an eighth.

| Vocabulary | File |
|---|---|
| `VERBS` (the invocation dropdown) | `src/app/models/DeclareModel.tsx:17-23` |
| `TASK_KIND` | `src/lib/fallback.ts:~28-34` |
| `KIND_FROM_TASK` | `src/lib/read.ts:~188-195` |
| `ModelKind` and `MODEL_KINDS` | `src/lib/contract.ts:~64-75` |
| `VendorJob` | `src/lib/providerGuides.ts:40` |
| `ROUTED_TODAY` | `src/lib/providerGuides.ts:290`. It holds `["chat", "vision"]` today. Without `decide`, `/providers` tells the operator that nothing TypeSafe does reaches a customer |
| `SectionKey` | `src/lib/providerGuides.ts:307`. Choose the section the TypeSafe guide sits in |

Each path sits under `workbench/operator_console/`.

The streaming default in `src/lib/feed.ts:247` is an inline expression,
`f.task === "chat" || f.task === "speak"`. It stays as it is, because
`decide` does not stream.

**The operator's path, once CP-13a and CP-13b are merged:**

1. `/providers`: install the platform credential with provider `typesafe`.
   **Owner act** (§6.0 B1).
2. `/models`: declare `typesafe/jev-1.13.0` for task `decide` with
   invocation `native_typesafe` and streaming off.
3. `/models`: fill the profile by hand. Input USD 0.042 for each million.
   Output **0**, not blank (clause 9). Window 64000.
4. `/tiers`: bind `tier-decide` to the one-step chain.
5. `/pricing`: price `(tier-decide, decide)`. **Owner act** (H-42).

**Three additions to the Console pages** *(agent default)*:

- **A provider guide for TypeSafe** in `src/lib/providerGuides.ts`. It says where
  to get the key, and that the vendor is proxy-only in litellm.
- **A "Try a decision" panel on `/tiers`**, on the `tier-decide` card. The
  operator types a state and one question. It shows the answer, the
  latency, the vendor's token counts and the vendor cost. This is how an
  operator proves a binding works before an app depends on it.
  ⚠️ **It does NOT call the door, and it writes NO `usage_event` row**
  *(agent default)*. No platform organization and no platform key exist.
  `usage_event.organization_id` is `NOT NULL` and references a real
  organization (`001_customer_console.sql:256`). So a test through the door
  lands in a customer's usage, and it draws that customer's credits once
  H-42 prices the card. The operator route resolves the `tier-decide` chain
  and calls the handler directly with the platform credential. It is `admin`
  only. It writes one `control_audit` row, and that row names the operator,
  the tokens and the cost.
  **Fence:** `test_customer_console_decide.py` asserts that the operator test
  route leaves `usage_event` unchanged.
  ⚠️ **The operator route needs a `MATRIX` row at `admin` rank**
  (`customer_console/operator_roles.py:89`). The matrix fails closed on a
  route it does not hold, so without the row every operator gets a 403.
  **Fence:** add the route to `_PROBES` in `tests/unit/test_operator_roles.py`.
  Then `test_each_matrix_cell` proves that `viewer` and `editor` get 403, and
  that `admin` does not.
- ⛔ **OUT OF SCOPE: "the `/usage` page splits by task".** A decision row
  would count calls and input tokens, and never a completion count. The spec
  names no endpoint and no fence for it yet. It stays out of CP-13b until a
  spec names both.

**As built (CP-13b, 2026-09-23).**

- **The route is `POST /catalog/decide/try`** in
  `customer_console/main.py`. It takes a state and questions, and never a
  tier. It tries `tier-decide` only.
- **The same rules as the door.** The route builds a `DecideRequest`, and
  `decide_refusal` judges it. A clause-13 breach is a 400 before the chain
  resolves. An unbound tier is a 400 that names `tier_unknown`.
- **The platform key only.** The route reads the credential with no
  organization, so a BYOK key is never spent. No key is a 503 that names the
  vendor and nothing secret. `TestTryADecision` fences both cases.
- **The call goes through `router.call_provider`**, inside `call_chain`. A
  test fake set by `set_provider_call` sees it. A vendor failure maps through
  `_upstream_refusal`.
- **One `control_audit` row, action `catalog.decide_try`, for each call
  that reached the vendor.** The row has no organization. It names the
  operator, the model, both token counts, the vendor cost, the latency and
  the outcome: `served`, `upstream_failed` or `unreadable`. A failed call
  gets its row too, because the vendor may have charged for it. The write
  never raises, so a database error cannot turn a served answer into a 500.
  The route writes no `usage_event` row.
- **A failover during a try logs `router.failover`**, the same line the
  doors write.
- **The `MATRIX` row is `("POST", "/catalog/decide/try")` at `admin`, with
  no elevation window.** The call spends our key, and it changes nothing a
  customer runs on or pays.
- **Three fences moved on purpose.** `_PROBES` in `test_operator_roles.py`
  gained the route. `NOT_COMMERCIAL` in `test_customer_console_catalog.py`
  gained it, because it writes no catalog row.
  `test_operator_console_vendor_slugs.py` exempts `typesafe` by name, because
  litellm has no provider id for it. A second test fails if litellm learns it.
- **The verb list on the page is a mirror.** `src/lib/invocation.ts` copies
  three constants from `catalog.py`. `test_operator_console_invocations.py`
  fails when the copies differ.
  📌 VOX-2 (2026-11-08) added two more copies: `NATIVE_ONLY_TASKS`, and
  `NATIVE_TASK_OF`, the task of each native verb. The same test reads both.
  `/providers` gained a minimal `sarvam` card, and VOX-4 owns its full text.
  📌 VOX-6 (2026-11-08) added `native_assemblyai` to the three mirrors and
  to the `assemblyai` card. `test_operator_console_vendor_slugs.py` lets that
  slug stay native while litellm lists it, because litellm cannot call it.
- **The declare form follows the pairing rule.** `src/lib/invocation.ts`
  mirrors `check_invocation_for_task`, so `/models` offers only
  `native_typesafe` for `decide`, and never offers it for another job.
- **The TypeSafe guide sits in a new "Decisions" section on `/providers`.**
- `METERING_EXEMPTION` and `_CAPABILITY_GATED_ROUTES` did not change. The
  route reaches no credit write, and a deployment key meets 401 on it.

**VOX-4 (2026-11-08): two more tries, by the same rule.** Spec:
`projects_ai_chat.md` §31.5.

- **The routes are `POST /catalog/transcribe/try` and `POST /catalog/vision/try`.**
  Both take a multipart `file`. The vision route also takes a `question` of up
  to 500 characters. Neither takes a tier. They try `tier-stt` on task
  `transcribe` and `tier-vision` on task `vision`.
- **The metering rule is the one above.** The platform key only, a call
  through `router.call_chain`, and no `usage_event` row. One `control_audit`
  row for each call that reached the vendor, with the action
  `catalog.transcribe_try` or `catalog.vision_try`. The outcome is `served`,
  `upstream_failed` or `unreadable`. `_audit_try` writes it, and it never raises.
- **The speech route uses the door's helpers.** `_transcribe_attempts` picks the
  steps. `_transcribe_kwargs` builds the call. `wav.py` measures a WAV clip
  from its bytes, so a WAV clip answers the length that the Console measured.
  A try takes 10 MB and 60 seconds. A try takes WAV only, and a clip that is
  not WAV gets a 415 before the chain resolves.
- **The vision route sends one chat call with one image part.** The door serves
  `vision` with the chat verb. The route reads the format from the first
  bytes (`image_sniff.py`) and decodes no pixel. It takes 4 MB. The system text
  is the text of `analyze_image` in VOX-3.
- **A vendor failure shows the vendor's words.** The door never echoes them.
  A try does, because the operator needs them to fix a key. The Console removes
  every credential it read and any text shaped like a key, and it cuts the text
  to 300 characters. The status still goes through `_upstream_refusal`.
  Since task 2428, `_try_provider_text` removes the key plain, URL-encoded,
  form-encoded and JSON-escaped. It also removes a base64 run that holds the
  key at any offset, as in a Basic header. A letters-only key under 8
  characters stays where a letter touches both of its ends, so "tabcdef" stays
  readable. The scrub does not find a double encoding, lowercase hex, or base64
  of an encoded key. It also misses base64 broken across lines, and a short
  key that a vendor joins to letters on both ends.
- **The `MATRIX` rows are `admin`, with no elevation window.** `_PROBES` in
  `test_operator_roles.py` and `NOT_COMMERCIAL` in `test_customer_console_catalog.py`
  gained both routes. The suite is `test_customer_console_try_voice.py`.

#### CP-13c · The tenant client

The tenant gateway reaches the Router for chat only today. A search for
`v1/audio` or `v1/images` outside `customer_console` finds nothing. So
`decide` needs its own client.

- **`decide_on_console`** in `acb_auth/console_resolve.py`, beside
  `chat_completion_on_console`. **It uses the chat client's credential path
  exactly.** H-152's tenant slice (#406) made `router_is_wired()` accept
  either credential. So the client gates on `router_is_wired()`, takes
  `kind, key = router_credential()` and sends `_attribution_headers()`. A
  box on the per-box deployment key sends that key and `X-CC-Member`. The
  client refuses a deployment key with no member locally, and sends no
  request.
- **One tenant facade, `acb_llm.decide(...)`**. Every app caller goes
  through it. It takes typed question objects and returns typed answers. It
  never returns a raw dict. **This is the ONE seam** (CLAUDE.md §4). A
  second decide client in an app is a defect.
- **There is NO local path, and that is on purpose.** litellm cannot call
  Jev from the SDK. So a tenant that is not wired to the Router gets
  `DecideUnavailable`, and the caller does what the next section says.
- **The master switch is `DECIDE_ENABLED`, default OFF.** It is a per-box
  setting in `acb_common/settings.py`, beside `router_serving_enabled`
  (`:268`). While it is off, the facade raises `DecideUnavailable` without a
  network call.
  🔴 **This flag is OWNER-ONLY, and the §3a dev window does not open it.**
  CLAUDE.md §3a rule 3 says that third parties still stop an agent. It is
  the one switch between every tenant's content and TypeSafe. It
  covers the chat tool (CP-13d) and the app slices. So until the
  owner answers residency (§9 item 8), no agent sets it on a live box.

**As built (CP-13c, 2026-09-24).**

- `decide_on_console` POSTs our wire body `{tier: "tier-decide", state,
  questions}` to `{base}/v1/decide`. It has no retry, because the Console
  meters each call. Its timeout is 10 s, not the 120 s of a completion. The
  vendor states 70 to 500 ms, and the caller has a fallback path.
- The outage line is the chat client's line, with no 501 carve-out. A
  decision never streams, so every 5xx is an outage. A 401, 408 or 429 is an
  outage too.
- `packages/acb_llm/acb_llm/decide.py` holds `decide()`, three question
  types (`BooleanQuestion`, `ChoiceQuestion`, `ScoreQuestion`) and three
  answer types (`BooleanAnswer`, `ChoiceAnswer`, `ScoreAnswer`). It returns a
  read-only `Decision`, and never a raw dict.
- **The mapping of each answer.**
  - The switch off gives `DecideUnavailable("disabled")` before any import
    or I/O.
  - An unwired box, a deployment key with no member, a transport error, a
    5xx, 401, 408 or 429 gives `DecideUnavailable`. The caller takes its old
    path.
  - A 402 gives `DecideUnavailable("insufficient_credits")`, and a 403 gives
    `DecideUnavailable("forbidden")`. A feature degrades and does not crash.
  - An unbound `tier-decide` gives `DecideUnavailable("tier_unknown")`. That
    is the production state until an operator binds the tier. The decide
    door answers 400 with `detail = {"reason": "tier_unknown", "error": ...}`,
    and the facade reads the code, never the sentence. A bound tier with no
    key answers 503, so both gaps now fall back.
  - Every other 400, and a 422, gives `DecideRequestInvalid`. The decide
    door gives a clause-13 breach the code `{"reason": "invalid_request",
    "error": ...}`. It is a caller bug, and a silent fallback would hide it.
    The exception message holds the status and the reason code only. The
    Console's `detail` can quote tenant text, so it rides on `.detail`, and
    `str()` and `repr()` leave it out.
  - Any other status, a 404 for example, gives `DecideUnavailable`.
  - A question id that is not a `str` is a `TypeError` before any request.
- 🔴 **The rule for each adopting caller.** Catch `DecideUnavailable` and
  take the old path. Let `DecideRequestInvalid` surface as a bug. Do not
  catch `DecideError` to fall back on both.
- Only the decide door sends the structured `detail`. `_serving_prelude`
  takes `structured_refusal=True` from that door only, so the image and
  speak doors keep their plain-sentence 400.
- The facade copies none of clause 13's limits. The Console is the ONE
  validator.
- `packages/acb_llm/pyproject.toml` now declares `acb-auth`. Without it, the
  root venv passes the import and an image breaks on it. `acb_auth` does
  not import `acb_llm`, so there is no cycle.
- `test_console_dependency_boundary.py` now names SEVEN importers of
  `console_resolve`. `acb_llm/decide.py` is the seventh, with its argument
  beside the name. `test_the_decide_facade_touches_only_the_decide_client`
  narrows it to `decide_on_console` and `ConsoleRouterUnavailable`.
- Fences: `tests/unit/test_acb_llm_decide.py` (hermetic, because no SQL runs
  on this path) and `tests/unit/test_console_dependency_boundary.py`.

#### CP-13d · The main chat gets a `decide` tool — not a sub-agent — BUILT 2026-09-24

📌 **D90 (decided 2026-10-06) changes the engine of this tool.** The tool keeps its name. For an agent in `AI_TIER_ROUTING`, it runs an MAF agent on `tier-fast` and says `open_world=False`. `ai_tier_routing.md` §6 owns that design.

The owner asked for "one of the sub agents that is called to decision making
fast by the main chat". **The measured answer is a TOOL with that job, and
not an agent.**

- **Why not an agent.** Every registered agent runs as a full sub-agent turn
  with an SSE relay (`orchestrator/agents.py:363-381`). That costs seconds,
  not 70 to 500 ms. It also uses one of the two depth levels
  (`agent_tools.py:44`).
- **What it is.** A platform function tool, `decide`, in `acb_skills`. It is
  registered in `_collect_injectable_platform_tools`
  (`orchestrator/_tool_injection.py:495-650`) and in
  `_CORE_STANDARD_TOOL_NAMES` (`:41-65`). It needs entries in
  `acb_skills/tool_annotations.py` and `addendum.py`, as every platform tool
  does. It also joins the core family in `acb_skills/skill_families.py`,
  which `test_skills_registry.py::test_core_family_is_exactly_the_floor`
  fences. `manifest.py` needs no change. Every MAF agent then gets it, the
  orchestrator included.
- **The identity seam.** The tool calls `acb_llm.decide`, and it reads the
  member from `acb_skills.memory_tools._get_memory_user_id()`, with
  `member_proven=False`. It reads `agent` and `run_id` from
  `acb_common.get_run_context()`. `orchestrator.executor._bind_run_identity`
  (`executor.py:1893-1915`) binds both for each run. On a deployment-key box
  with an empty member, the tool returns a fixed "unavailable" text.
- ⚠️ **R11 caveat.** On the deployment arm, `X-CC-Member` selects the
  tenant. So a reviewer must confirm that each run's `user_email` comes from
  the server, and not from request input, before the tool relies on it.
- **What the tool is for.** The model asks it a question it would otherwise
  answer by guessing. "Which of these 12 projects does this belong to?" "Is
  this message urgent?" The tool returns the pick and the confidence, and the
  model acts on them.
- **The tool is not how the chat chooses an agent.** The orchestrator's own
  tool choice picks the agent today (`agents.py:310-405`). A `decide` router
  in front of it is a different change, and it waits for evidence.
- `agent_architecture.md` §8 records this as the fourth delegation mode.
- ⚠️ **Four fences change.** `test_tool_schema_diet.py:223` requires
  `CORE_SCHEMA_CEILINGS` to equal `_CORE_STANDARD_TOOL_NAMES`, so `decide`
  needs a ceiling there. The same file pins each tool's parameters in
  `CALL_CONTRACTS`, so `decide` needs a contract there too.
  `test_core_tool_floor.py` is the floor fence, and it must hold `decide`.
  `test_skills_registry.py` holds the core family.
- ⚠️ **The schema ratchet is tight.** `CORE_SCHEMA_TOTAL_CEILING` is 9000
  tokens, and the core floor measured 8744 on 2026-09-24. That leaves 256
  tokens for the `decide` schema, or the build must trim another tool.
- 🔴 **The tool sends whatever the model puts in `state`.** That is tenant
  content, so the residency gate covers this slice on a real tenant, as it
  covers CP-13e to CP-13g.

**As built (CP-13d, 2026-09-24).**

- **The tool is `acb_skills/decide_tools.py::decide`.** Its signature is
  `decide(question, context, kind="yes_no", options="")`. `kind` is `yes_no`,
  `choice` or `score`. `options` holds one option on each line, and a JSON
  list or a `|` list also works.
- **The tool calls `acb_llm.decide` only.** It never imports the Console
  client, and `test_decide_tool.py` fails if its source names the client.
- **The model reads one short line.** A yes-or-no answer reads
  `yes (p=0.93)`. A choice reads `beta (confidence 0.81; next: gamma 0.12)`.
  A score reads `high (confidence 0.64)`.
- **Light checks come first, and they make no call.** A choice needs 2 or more
  different options. A score needs 2 to 10 levels. The Console stays the one
  validator of clause 13.
- **Three outcomes give fixed text.** `DecideUnavailable` gives "decide is not
  available right now". `DecideRequestInvalid` gives a "could not use that
  question" text, so the model can retry with a smaller request. Any other
  error gives the unavailable text, and the agent loop never sees an exception.
- **The logs hold no tenant text.** A refused request logs
  `decide_tool.request_invalid` at WARNING with the status and the reason code
  only. The tool never logs `context`, the question or the options.
- **The schema costs 181 tokens.** The core floor went from 8744 to 8925 tokens,
  so the total ceiling of 9000 did not move. `CORE_SCHEMA_CEILINGS` gives
  `decide` a ceiling of 200.
- **The flag gates the tool AND the prompt.** `decide_tools.decide_tool_enabled`
  is the one switch. While `DECIDE_ENABLED` is off, the injection chain does not
  inject `decide`, and `addendum.rendered_parts` does not render its sections.
  So a box with the flag off pays no tokens for it, and the prompt never names
  a tool the agent does not hold. The floor still NAMES `decide`, so the core
  family and the floor stay equal. The registry fences run with the flag on
  (`tests/unit/_decide_flag.py`), and `test_decide_tool.py` fences the off state.
- **The tool logs an import failure.** A missing `acb_llm` logs
  `decide_tool.import_failed` at WARNING, so a packaging defect does not read
  as the flag. `packages/acb_skills/pyproject.toml` now declares `acb-common`
  and `acb-llm`.
- **The fences that moved.** `CALL_CONTRACTS` pins the four parameters and has
  no member field. The core family holds 20 tools, so
  `test_skills_registry.py` and `test_integrations_skills_route.py` count 20.
  The addendum has a full "Fast decisions" section and a compact line.
- 🔴 **The R11 finding: the tool sends the PROVEN member only.** Each run's member comes
  from `event_payload["user_email"]` or `["user_id"]`. `executor._payload_user`
  reads it, and `_bind_run_identity` binds it for the run.
  - Server-bound paths. The email chat (`email/automation/chat.py`) and email
    drafting set the member from the session or the account owner. A
    workflow run, scheduled runs too, binds a verified billing member from
    our tables (`_workflow_billing_member`, `job_member_scope`, H-152). A
    Projects agent dispatch inherits that binding. A sub-agent from
    `call_agent` inherits its parent's binding.
  - Caller-chosen paths. Since H-337 (2026-10-30), `POST /agent/run/stream`,
    `POST /agent/run` and `POST /agent/run/async` drop a signed-in member's
    body claim (`_drop_identity_claims` in `routes/agent.py`). The two sync
    doors keep a claim of the member's own address, set to the session's
    address. A service caller keeps its claim. `POST /agent/webhook/{source}` puts the
    signed sender's payload under one key (task 7476). Since H-438 (2026-11-07, task 1127), `POST /pull`
    calls the same helper before its Mem0 read.
  - The Control Plane chat proxy builds its own payload with no member, so a
    browser cannot choose one. Since H-337 the three `/agent/run*` doors take
    a signed-in member from the session (`session_user`), not from the body.
    A service caller and the webhook door still name a member by claim, and
    that claim stays unverified.
  - In a shared room only the memory id is the room compartment
    (`room:<thread>`). The run's `user` is the signed-in poster.
  - On the deployment arm `X-CC-Member` selects the tenant. So the tool sends
    a member only when the run binding proves it (H-165, 2026-11-05). Only a
    server-side fact binds `member_verified="1"` (H-73): a signed-in session,
    or a member from our own tables. `job_member_scope`, a workflow run and
    the WhatsApp link bind the second kind. A request body never sets it.
    `decide_tools._proven_member` reads it through
    `write_artifact._verified_member`. It also needs an "@" in the user. Every
    other path sends `member=None, member_proven=False`. The tool never reads
    the memory user id, which can be a `room:` id or a claim.
  - The result: an org-key box serves, because its key names the organization.
    A deployment-key box serves a proven member. With no proven member it
    refuses in the client with no request, and the tool gives the unavailable
    text. `agent` and `run_id` still come from
    `get_run_context()`, because they only attribute a call.
  - The routed completions hold the same line. The executor still binds a
    payload claim as the run-context `user` (`_corr_user` in `executor.py`),
    with no proof flag. `acb_llm/routed.py::_attribution` sets
    `member_proven` only for a verified binding (H-73). On the deployment arm
    `console_resolve._require_proven_member_on_deployment` refuses an unproven
    member in the client. The Console refuses it too
    (`customer_console/auth.py`). So a claim cannot select the tenant.
  - **Severity: a defence-in-depth P2** (the reviewer, 2026-09-24). Only a
    holder of the internal bearer or the webhook HMAC secret can reach it.
    Both can already assert any identity (`acb_auth/deps.py`, branch 1b). The
    browser path, the Control Plane chat proxy, cannot name a member.
  - H-337 closed the three `/agent/run*` doors, and H-165 Slice A made the
    tool send the proven member. H-165 Slice B (2026-11-05) closed the
    webhook door: `_webhook_run_payload` keeps the words of the sender under
    `event_data`, so a webhook run has no member. Fence: `test_webhook_run_memberless.py`.
- Fences: `tests/unit/test_decide_tool.py` (hermetic, because no SQL runs on
  this path), `test_core_tool_floor.py::test_floor_includes_decide` and
  `test_tool_schema_diet.py`.

#### CP-13h · Jev through the AI/ML API reseller (D75 amendment, 2026-09-24)

**Why.** TypeSafe has paused signups, so the owner cannot get a direct key.
On 2026-09-24 the owner chose to reach the SAME Jev through the reseller AI/ML
API. D75 clause 8 in `work_plan.md` records the amendment. CP-13a to CP-13d
change in no other way.

**The vendor facts.** Source: [the reseller's Jev page](https://docs.aimlapi.com/api-references/decision-models/typesafe/jev),
read on 2026-09-24.

| Fact | Value |
|---|---|
| Endpoint | `POST https://api.aimlapi.com/v1/decisions`, with `Authorization: Bearer <key>` |
| Request | `model`, `state` and `questions`, the System One body |
| Model id | `typesafe/jev`, the only value the schema allows. The response names a dated version, for example `typesafe/jev-1.13-20260917` |
| Score levels | An ordered ARRAY of level descriptions, lowest first |
| Answer | `noul` as `{"type": "noul", "noul": 0.96}`. `choice` with `confidence` and `probabilities`. `score` as a level index that can be fractional (1.3), with `confidence`, `legend` and index-keyed `probabilities` |
| Usage | `usage.input_tokens` and `usage.output_tokens`, and `meta.usage.usd_spent`, the charge in USD |
| Window | 32k tokens. Text only. No streaming |
| Price | The model page publishes no token rate. The reseller reports its charge on each call |

**The design, as built.**

1. **One wire class, two instances.** `handlers.SystemOneHandler` speaks the
   System One body. Each instance names its credential prefix, its host, its
   path and whether it reads a vendor cost.
   `TypeSafeHandler` and `AimlApiHandler` are two configured instances.
   A third reseller is a third instance, and never a second wire class.
2. **The model id.** The operator binds `aimlapi/typesafe/jev`. The Router
   splits on the FIRST slash, so `aimlapi` names the `provider_credential`
   row. `_vendor_model` strips only the handler's own prefix. The reseller
   sees `typesafe/jev`.
   🔴 **The prefix and the verb must name the same vendor** (review P1-2).
   The prefix picks the key, and the verb picks the host. So a mismatch would
   post one vendor's key to the other. Three layers refuse it. The handler
   refuses before any network call, with a non-terminal error and the log
   line `handlers.model_prefix_mismatch`, which never names the key.
   `catalog.check_model_for_invocation` refuses the declare with a 400 that
   names both vendors. It reads the verb-to-vendor map from
   `handlers.NATIVE_HANDLERS`. The Operator Console declare form picks the
   native verb from the model prefix (`invocation.ts` `NATIVE_PROVIDER`).
3. **The cost.** The handler reads `meta.usage.usd_spent` into
   `ExtractedUsage.vendor_reported_cost_usd`. `router.reported_cost_usd` is
   the one parse, shared with the litellm path. A bool, a negative, NaN or
   a non-number reads as None. A missing cost never fails a served call.
   `_record_completion` then writes `cost_source = 'vendor'`.
   ⚠️ **A ceiling of USD 1000 for each call** (review P2).
   `usage_event.provider_cost_usd` is NUMERIC(14, 8), so a larger figure
   would fail the INSERT and lose the usage row. Above the ceiling the parse
   answers None and logs `router.reported_cost_above_ceiling`. The meter
   then uses its computed cost.
4. **Score levels go out as an array, for BOTH vendors.** TypeSafe's own
   API reference and the reseller's page both document an ordered array,
   read on 2026-09-24. The handler sends the level descriptions in the order
   the caller gave them, and a blank description sends its key. CP-13a sent
   a map, which the vendor would refuse with a 422. No live key existed, so
   no call ever failed.
5. **ONE score meaning, for both handlers** (review P1-1). The wire contract
   above defines it: `score` is the position, `level` is the nearest caller
   key, and the probabilities use the caller's level keys. CP-13a refused a
   float score, and that was a TERMINAL 502 after the vendor had charged us.
   The handler, `acb_llm.decide` (`ScoreAnswer.level`) and the `decide`
   tool now all read a fractional position. The tool prints
   `Frustrated (position 1.3, confidence 0.55)`.
6. **The `noul` field reads, for both handlers.** Both vendors document the
   boolean answer as `{"noul": 0.96}`. CP-13a read only a bare number or a
   `probability` field. It now reads `noul` first.
7. **Both invocation sets hold `native_aimlapi`.** `check_invocation_for_task`
   treats every `native_*` verb as `decide` only, so it needed no change.
8. **Try a decision works unchanged, and it shows the vendor cost.** The
   route prefers `vendor_reported_cost_usd` over the profile arithmetic, and
   its audit row names `cost_source`.
9. **The Operator Console.** `VERBS` gains `native_aimlapi`. `/providers`
   gains an `aimlapi` guide under Decisions. litellm knows the reseller as
   `aiml` and not as `aimlapi`, so the vendor-slug fence reads its exemption
   from `handlers.native_vendors()`.

**Fences.** `tests/unit/test_customer_console_decide.py`:

- The documented reseller body goes in through `httpx.MockTransport`, and our
  shape comes out. No `noul`, `legend`, `typesafe`, `jev`, `meta` or
  `credits_used` reaches the output body.
- The request goes to `https://api.aimlapi.com/v1/decisions` with the bearer
  key and `model: "typesafe/jev"`. The score levels go as an array.
- Usage gives 403 prompt tokens and 73 completion tokens. The vendor cost is
  `Decimal("0.0000235")`.
- R8: a call through `POST /v1/decide` writes one `usage_event` row with
  `provider_cost_usd` 0.0000235 and `cost_source = 'vendor'`.
- A fractional score reads for both handlers, with its `level` rounded half
  up and clamped. An out-of-range position logs once. `native_typesafe`
  sends score levels as an array and reads no vendor cost.
- The documented score goes through the Console door, then `acb_llm.decide`,
  then the tool formatter, and each layer reads the same meaning.
- A mismatched prefix makes ZERO network calls. The declare refuses it with
  a 400, and an old mismatched row answers 502 with no vendor request.
- A reported cost above USD 1000 reads as None, and the usage row keeps the
  computed cost.
- The error mapping matches TypeSafe. A 401 and a 5xx become 502, a 429 stays
  429, and an unreadable 200 is terminal.
- Try a decision on the reseller shows 0.0000235, and the seam fake sees
  `native_aimlapi`.

Also `test_acb_llm_decide.py`, `test_decide_tool.py`,
`test_operator_console_invocations.py` (it pins `NATIVE_PROVIDER` to the
handler table), `test_operator_console_vendor_slugs.py`, and the vitest cases
in `workbench/operator_console/src/lib/`.

**Owner gates.**

- **Opening the AI/ML API account** is an external commercial account. That
  is §8 gate 3's class, and it is the owner's act.
- **Installing its key** on `/providers` with provider id `aimlapi` is §6.0
  B1.
- **AI/ML API is a SECOND sub-processor**, in front of TypeSafe. A decision
  now passes through two third parties. The residency answer in §9 item 8
  must cover both. Until it does, `decide` stays off real tenant content.

#### CP-13i · The dated model id in the operator log (WS-31, 2026-10-02)

The handler reads the `model` field of the answer from the vendor. The door logs it with the `request_id` for the operator. The body to the tenant still names no model (D66). Fence: a recorded reseller body with `typesafe/jev-1.13-20260917` gives that id in the log, and not in the body. This is WS-31 work, and it is AGENT-SAFE.

#### CP-13e to CP-13g · The app layer adopts it, one feature at a time

This half is a plan, and the owner said so. Every slice below needs its own
audit before it is built. The order comes from a survey of every
classifier-shaped LLM call in the tree.

**Four rules bind every adoption:**

1. **Shadow first, then switch.** A feature first runs `decide` BESIDE its
   current LLM call, logs both answers, and acts on the old one. It switches
   only after a measured agreement rate on Fracktal's own data. The vendor's
   numbers are not evidence.
2. **Confidence-gated escalation, not a blind swap.** When `decide` returns a
   confidence under the feature's threshold, the feature calls its current
   LLM path. This is the vendor's own
   [confidence routing](https://docs.typesafe.ai/patterns/confidence-routing.md)
   pattern. The cheap model answers the easy cases, and the LLM answers the
   hard ones.
3. **`DecideUnavailable` falls back to the feature's current LLM path.** This
   is not the fallback D57.7 forbids. D57.7 forbids a routed CHAT call that
   silently runs on local litellm. Here the feature chooses its own older
   method, and it logs `decide.fallback` with the reason.
4. **One mode per feature: `off`, `shadow` or `on`.** A small registry,
   `gateway/decide_features.py`, holds the modes *(agent default)*. H-44's
   feature-to-tier registry absorbs it when H-44 is built. It is not a second
   vocabulary. It holds a mode, and it holds no tier.

**Email amends rules 2 and 3** (D-EM-7 and D-EM-8, 2026-10-02). In `on`, email triage has no LLM path. A threshold decides, and a missing answer leaves the email undecided. Rules 1 and 4 still bind email. Every other adopter keeps all four rules.

**CP-13e · Email triage, the booleans and the small choices.** These are the
clean cases.

| Order | Call | File | Now | Shape |
|---|---|---|---|---|
| 1 | Cold-email check | `email/automation/senders.py:1209` | `tier-fast` | boolean |
| 2 | Auto-learn "pin this sender" | `email/automation/learning.py:47` | `tier-balanced` | boolean. The prompt asks for 90% sure, which is a threshold on a calibrated probability |
| 3 | Thread status | `email/automation/replyzero.py:288` | `tier-balanced`, then `tier-powerful` | choice of 3 or 4. The largest cost saving |
| 4 | Rule classifier | `email/automation/engine.py:284` | the account's `rule_model` | choice of the enabled instruction rules, plus none |

> The anchors and the "Now" column above date from 2026-09-23. `email_app_master_plan.md` §10.4.8 holds the current ones.

⚠️ **The rule classifier has NO cap on the number of rules.** A user can
write more than 20, and decision models lose accuracy as options grow. The
slice must measure accuracy against the rule count. Email asks one boolean for each rule. So the rule count grows no choice except `best`, which only ranks (D-EM-7).

⚠️ **`decide` feeds the ONE classifier.** `email_app_master_plan.md` §2 says
every label is a projection of the rules pipeline, never a parallel
classifier. So `decide` replaces the AI step inside that pipeline. It does not
add a second one.

➡️ **The build contract for CP-13e is `email_app_master_plan.md` §10.4.4** (2026-10-02).

**CP-13f · The inline gates.**

| Call | File | Shape | Why it is a separate slice |
|---|---|---|---|
| Commitment gate | `tasks/capture_email.py:1005` | boolean | It runs while the user waits after a send. Split the gate from the draft: `decide` asks "is there a commitment", and the LLM drafts only on yes. It stays a WS-18/WS-39 slice, and EM-T16 does not take it |
| Meeting copilot "act or stay silent" | `notes/copilot.py:191` | boolean with a 0.6 threshold today | It runs on every transcript window of a live meeting. The Router hop adds latency, so measure the full round trip first |
| Draft consult plan | `email/automation/drafting.py:1125` | choice of 7, plus 2 booleans | The question text stays with the LLM. WS-17 EM-T16 PR-D owns this row as `email.draft_consult` (`email_app_master_plan.md` §10.4.17) |

**CP-13g · The Tasks decisions.** `tasks/ai.py:1320` (context and energy) and
`tasks/ai.py:661` (clarify). Both mix decisions with drafted text, so the
slice SPLITS each call. It does not swap it. Two calls exceed 20 options:
parent match (`ai.py:1091`, up to 41) and capture dedup (`ai.py:1671`, up to
80). Each one needs a shortlist step first, or it stays on the LLM.

**New uses, not migrations.** These have no LLM classifier today:

- **Ticketing.** No ticketing app exists in the tree.
  `future_modules_roadmap.md` §3 holds it, and "AI ticket assignment" there
  builds on `decide`. The nearest live surface is the Projects intake queue
  (`routes/projects/intake.py`), where accept, decline and duplicate are
  manual today.
- **A `decide` node for Workflows** (`workflows/engine/handlers.py`), where
  classification is a 600-second agent node today.
- **`ai.decide` in the custom-apps bridge**, beside `ai.complete`
  (`ccBridge.ts:477-489`).
- **WhatsApp intent**, which is regex with 7 labels today
  (`whatsapp/automation/intent.py:32`).

⚠️ **CRM auto-lead must NOT use it on message content.** D-CRM-12 keeps
auto-lead sender-based, and it never reads the body. A content-based
"is this a sales inquiry?" decision reverses that privacy rule. That is the
owner's call, not a slice.

#### Owner gates — build the code, and stop at these

| Gate | What it blocks | Registry |
|---|---|---|
| Open the TypeSafe account and accept its terms | Any live call | `work_plan.md` §6.1 WS-31 (i). Any external commercial account is an owner act |
| Install the real key on `/providers` | Any live call, "Try a decision" included | §6.1 WS-31 (i) and §6.0 B1 |
| **Tenant content goes to a new sub-processor** | Every call through `acb_llm.decide` on a real tenant: the chat tool, every app slice, and shadow mode | §6.1 WS-31 (i). D19.6 promises India-only residency, and the vendor states no region |
| Set `DECIDE_ENABLED` on a live box | Every tenant call | §6.1 WS-31 (i). Owner-only, and the §3a window does not open it |
| Price `(tier-decide, decide)` | Billing. The call serves unpriced until then | H-42 |
| Acknowledge the D61.1 amendment | The words of D61.1. The build does not wait | Clause 3. H-166 asks |

⚠️ **Shadow mode sends tenant content too.** So the residency gate
blocks shadow mode on a real tenant as well. The build of CP-13a to CP-13d
uses a test key and made-up data. That needs no gate.
"Try a decision" with the real key sends only what the operator types, so it
needs the key and not the residency answer.

#### Done when — one clause per artefact

| # | Artefact | Fence (R7) |
|---|---|---|
| 1 | ✅ `decide` is a task, and `tier-decide` is hidden | `test_customer_console_tasks.py` — nine tasks. `test_customer_console_decide.py` — `tier-decide` has `customer_visible` FALSE |
| 2 | ✅ The migration prices nothing | `test_customer_console_sql.py::test_the_rate_card_ships_unpriced` — unchanged, still green. It is the fence that sees `tier-decide` |
| 3 | ✅ `handlers.py` imports no tenant package | `test_customer_console_decide.py` — no import under `packages/acb_*` |
| 4 | ✅ `native_typesafe` is in both invocation sets, and a typo is refused | `test_customer_console_decide.py` — both sets, and the capability write refuses a typo |
| 5 | ✅ The handler maps `boolean` to `noul` and back, and never leaks `noul` or `legend` | `test_customer_console_decide.py` (new) — a recorded vendor response in, our shape out |
| 6 | ✅ Input tokens land in `prompt_tokens`, and a zero output price costs zero | `test_customer_console_decide.py` — the `usage_event` row and `vendor_cost_usd` |
| 7 | ✅ Clause 13's limits refuse before the vendor call | `test_customer_console_decide.py` — the fake vendor records no call |
| 8 | ✅ A vendor 429 stays 429, and a 529 becomes 502, through `_upstream_refusal` | `test_customer_console_decide.py` — the handler's error carries `status_code` |
| 9 | ✅ The response never names the model | `test_customer_console_decide.py` — no `jev` in the body |
| 10 | ✅ The litellm family serves as it does today | `test_customer_console_tasks.py` — `atranscription` still serves `tier-stt` |
| 11 | ✅ The seven UI vocabularies know `decide` | `vitest` in `workbench/operator_console` — `src/lib/vocabulary.test.ts`, one case for each map. The verb and task pair is in the same file, and the Try panel is in `src/lib/decide.test.ts` |
| 12 | ✅ The facade raises `DecideUnavailable` with the switch off, and makes no call | `tests/unit/test_acb_llm_decide.py::test_switch_off_raises_disabled_and_makes_NO_call`, and the same file for each status mapping |
| 13 | ✅ The chat tool is in the core floor for every MAF agent | `test_core_tool_floor.py` and `test_tool_schema_diet.py` — both hold `decide`. `test_decide_tool.py` holds the outcomes and the identity rule |
| 14 | ✅ The door takes the deployment key, and it needs `X-CC-Member` on that arm | `test_customer_console_decide.py` — a `cc_depl_` call without the header is refused |
| 15 | ✅ The new door is a named metering exemption | `test_customer_console_payments.py` — `METERING_EXEMPTION` holds 11 edges (add_credit and release_hold) |
| 16 | ✅ "Try a decision" writes no `usage_event` row | `test_customer_console_decide.py::TestTryADecision` — the row count does not change, and one `control_audit` row names the operator |

⚠️ **R8: fence 6 needs a real database.** The `usage_event` write is SQL, and
a hermetic fake agrees with any SQL it is given.

**Verification, slice by slice.** Rows 1 to 10, 14 and 15 are CP-13a.
Rows 11 and 16 are CP-13b. Rows 12 and 13 are CP-13c and CP-13d.

CP-13a. Start the database first, and confirm that no suite skips.

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_decide.py \
  tests/unit/test_customer_console_catalog.py \
  tests/unit/test_customer_console_tasks.py \
  tests/unit/test_customer_console_tier_pricing.py \
  tests/unit/test_customer_console_sql.py \
  tests/unit/test_customer_console_payments.py \
  tests/unit/test_customer_console_router.py \
  tests/unit/test_customer_console_resolve.py \
  tests/unit/test_handoff_queue.py -q -rs
```

CP-13b adds the operator pages.

```bash
cd workbench/operator_console && npx tsc --noEmit && npx vitest run
```

CP-13c and CP-13d add the tenant facade and the chat tool. CP-13c creates
`test_acb_llm_decide.py`. The other two suites exist, and they gain the
`decide` tool in CP-13d.

```bash
uv run pytest tests/unit/test_acb_llm_decide.py \
  tests/unit/test_decide_tool.py \
  tests/unit/test_core_tool_floor.py \
  tests/unit/test_tool_schema_diet.py -q
```

CP-13c alone. The Console suite needs the database, as for CP-13a. The ruff
line names only the files CP-13c changed. `console_resolve.py:1477` has an
older SIM105 finding, so a ruff run over the whole package is not green.

```bash
uv run pytest tests/unit/test_acb_llm_decide.py \
  tests/unit/test_console_router_client.py \
  tests/unit/test_router_deployment_arm.py \
  tests/unit/test_console_dependency_boundary.py \
  tests/unit/test_customer_console_decide.py \
  tests/unit/test_customer_console_tasks.py \
  tests/unit/test_handoff_queue.py -q -rs
uv run ruff check packages/acb_llm/acb_llm/decide.py \
  packages/acb_llm/acb_llm/__init__.py \
  packages/acb_common/acb_common/settings.py \
  apps/services/customer_console/customer_console/main.py \
  tests/unit/test_acb_llm_decide.py \
  tests/unit/test_console_dependency_boundary.py \
  tests/unit/test_customer_console_decide.py
```

**The live check, in two steps.**

1. **After the owner installs the key.** Use "Try a decision" on `/tiers`.
   The panel must show a non-zero input token count. The vendor cost must
   equal input tokens × 0.042 / 1,000,000, rounded to 8 places, because
   `vendor_cost_usd` quantizes. A green panel with zero input tokens is the
   metering fault from clause 8, and not a success. The `control_audit` row
   must name the operator.
2. **After the owner answers residency and sets `DECIDE_ENABLED`.** The first
   real tenant call must write a `usage_event` row with task `decide`, a
   non-zero `prompt_tokens`, and the same cost rule.

### Summary — what this means for starting work

| Ticket | Blocked by anything above? |
|---|---|
| **CP-10 slice 1** (provider-key write path) | **No.** Start today |
| **CP-11** (the serving hop, chat) | **No.** Chat is 96 of 110 measured call sites |
| **CP-10 slice 2** (the access model) | **Decide G-3, G-4, G-5 inside it** — all three are decisions, not research |
| **The multimodal promise** (image / speak) | ~~Yes — G-1 and G-2~~ → ✅ **both answered by D61.1/D61.2.** It is now build work, not design work |
| Everything else | ✅ G-6 and G-7 answered, and each is one column. **G-8 deferred with a named trigger**, which is a decision rather than an omission |
| **CP-13a to CP-13d** (the `decide` task, §6A.14) | **No, for the build.** Use a test key. The residency answer (§9 item 8) blocks every real-tenant call, the chat tool included |

### 6A.15 DSML — DeepSeek's text tool calls — BUILT, live, no flag (#851, #1027, #1047)

**What it is.** DeepSeek sometimes writes its own tool-call markup into
`content`, where an OpenAI client expects `tool_calls`. The markup uses the
fullwidth bar U+FF5C, as in `<｜DSML｜invoke name="update_task">`.
`customer_console/dsml.py` reads that markup on `/v1/chat/completions` and
turns it into real tool calls. It reads the buffered path and the streamed
path. The Router owns this, because every chat completion crosses it.

**The marker is tolerant (owner report, 2026-10-17).** A chat about
outstanding payments showed `<｜｜DSML｜｜tool_calls>` to the member. That
marker has TWO bars on each side. The parser knew only the one-bar form, so
the text passed through and the two `crm_aggregate` calls never ran. Nobody
could read the exact code points, so the parser now reads these forms:

- One to three bars on each side of `DSML`, in any mix. A bar is U+FF5C,
  `|`, U+2502, U+2223 or U+FFE8.
- Up to two spaces or tabs after the `<` or `</`, and around each bar.
- No space between the last bar and the tag name. `<｜DSML｜ is odd` stays
  text.
- `DSML` is case-sensitive.

One grammar in `dsml.py` gives the marker regex, the holdback regex and the
longest marker (26 characters). The input taint check reads the same forms,
also when an encoder escaped the bar or a tab. A first tag gets
`MAX_FIRST_TAG` characters, plus the characters its marker adds to the
one-bar form.

**DeepSeek V3's token format never runs.** DeepSeek V3 and R1 can write
`<｜tool▁calls▁begin｜> … <｜tool▁calls▁end｜>`, where ▁ is U+2581. The Router
removes such a region from the shown text and logs `foreign_format`. The
region never runs, even when the request offered the tool. A fenced region is
a quote and stays visible. The stream and the buffered path use the same
machine for it. The renderer (`dsmlMarkup.ts`) hides the same forms in a
stored message.

**The parser's contract.**

1. **A stream never runs a call that a whole feed does not run.** A stream
   runs the same calls, shows the same text and logs the same drop lines as a
   whole feed. The three `_TAG_HEAD_RE` cases below are the known exceptions.
2. **The stream is linear in the reply length.** Each delta reads its own text
   once. It reads at most 40 characters again for each delta. That is the
   longest closing tag up to the end of its name, with the longest marker.
3. **A closing tag may hold any amount of whitespace before its `>`.** The
   closer regexes read `\s*` with no cap, as the block regex does. The stream
   keeps a closing tag that has its name and waits for its `>`
   (`_Region.waiting`). The next delta continues from the end of the text.
4. **A whole feed never shows markup outside a code fence to the member.** A
   stream holds the same rule, except in the three cases below.

**The known gap: a first tag cut before its `>` (H-323).** `_TAG_HEAD_RE`
decides whether an open first tag can still become a tag. It refuses a `/`
or a `'` before the `>`. When a delta ends there, `_not_a_tag` releases the
region as text. A whole feed reads the complete tag, so it never takes that
path. Three cases, measured on 2026-10-15:

| Case | Deltas | Whole feed | Stream |
|---|---|---|---|
| A | `On it. </｜DSML｜invoke/`, then `>` | Shows `On it. `, logs `stray_tag` | Shows the raw tag to the member |
| B | `<｜DSML｜invoke name='create_task'`, then `>` and the rest | Hides the tag, logs `malformed_invoke`, runs nothing | Shows the raw tag, logs `stray_tag`, runs nothing |
| C | A good block, then `</｜DSML｜calls` and a newline and `/`, then `>` | Runs the call, logs `stray_tag` | Shows the raw tag, logs `not_trailing`, runs nothing |

**The gap fails closed for calls.** In each case the stream runs the same
calls or fewer, and never more. All three cases show raw markup to the member.

**The drop rules.** A call runs only when all five rules hold:

1. The request offered the tool.
2. No input message holds DSML.
3. The block is outside a code fence.
4. The block is the trailing content.
5. The block parses.

Each block that does not run logs `router.dsml_dropped` with one `dsml_reason`.

| `dsml_reason` | What happened |
|---|---|
| `undeclared_tool` | The request did not offer the tool |
| `echoed_input` | An input message holds DSML, so the answer may echo it |
| `fenced` | The block is in a code fence. It stays visible as a quote |
| `not_trailing` | Prose comes after the block |
| `unterminated_block` | The text ends before the closing tag |
| `stray_tag`, `malformed_block`, `malformed_invoke`, `block_without_invoke` | The markup does not parse |
| `block_holds_text_outside_invokes` | The block holds text between its invokes. The invokes still run |
| `parallel_disabled` | `parallel_tool_calls=false` keeps only the first call |
| `foreign_format` | A DeepSeek V3 token region. The Router removes it, and it never runs |

Two more log lines mark a failure that keeps the text. The buffered path logs
`router.dsml_normalise_failed` and returns the response as it came. The stream
logs `router.dsml_chunk_unreadable` and sends a minimal copy of the chunk.

**The PRs.**

- **#851** added the parser and its five rules (2026-10-11).
- **#1027** (`d359553`) made `DsmlStream.feed` linear. A 400 KB call in
  one-character deltas went from 18.9 s to 0.96 s.
- **#1047** found a closing tag with a long run of whitespace that a delta
  cut. Before it, the stream logged `unterminated_block` and ran nothing,
  where a whole feed ran the call.
- **This PR** made the marker tolerant and added `foreign_format`
  (2026-10-17).

**The fences.** The Router's fences are in
`tests/unit/test_router_dsml_tool_calls.py`.

- `TestTheOwnersDoubleBarText` holds the owner's text of 2026-10-17. It runs
  the two calls on the buffered path, in one-character deltas and in byte
  frames.
- `TestTheHoldback` checks that `_MARK_PREFIX_RE` takes exactly the prefixes
  of a marker, and pins `_MAX_MARK` and `_CLOSE_LOOKBACK`.
- `TestDeepSeekV3TokensNeverRun` holds the V3 format.
- `dsmlMarkup.test.ts` holds the renderer to the same forms.

- `TestTheChunkingNeverChangesTheAnswer` feeds real-shaped replies whole, at
  every cut, one character at a time, and in random chunks.
- `test_the_LIMITS_give_the_same_answer_as_before` pins `_HEAD` and
  `_CLOSE_LOOKBACK`. A lookback below 21 fails 22 tests.
- `TestALongClosingTagIsFoundAtEveryCut` cuts closing tags with 0 to 200
  whitespace characters at every position.
- Five linear fences count the characters that the stream gives its regexes,
  and they read no clock. Two of them hold a closing tag open with 200 KB of
  whitespace.

### 6A.16 CP-EMB · the embedding door — BUILT (2026-10-17)

**Status:** BUILT 2026-10-17 on branch `console-embed-door`. Anchors
verified against the code on 2026-10-17. Board row `WS-31`. Owner directive
of 2026-10-16.

**Built as.**

- The route is `main.py::embeddings`, with `EmbeddingRequest` and
  `EMBED_TASK`. It takes at most 128 texts, each 1 to 32,000 characters.
  `dimensions` and `encoding_format` are a 422.
- `router.litellm_target` holds the rewrite, and `router.embedding_vectors`
  reads the answer. An answer it cannot read is a 502 after the row.
- The migration is `037_embed_door.sql`. It seeds the binding with
  `effective_from = now()` at the first deploy.
- The client is `console_resolve.embeddings_on_console`, the eleventh
  caller that `test_console_dependency_boundary.py` admits.
- `kb_index/embed.py` sends the member that the run context holds. A
  deployment-key box with no proven member sends nothing, and the caller
  reads `None`.

**The problem, in one line.** Production makes no vectors.
`gateway/kb_index/embed.py` posts to the gateway's own `/v1/embeddings`.
That route calls OpenAI with `OPENAI_API_KEY`, and production has no such key.
So Knowledge search (WS-61) and CRM note search (CRM-Q27) both fail to embed.

**The owner's call (2026-10-16).** Embeddings go through the AI/ML API
account that Jev already uses (CP-13h, credential provider `aimlapi`). AI/ML
API serves `text-embedding-3-small` at 1,536 dimensions, at an
OpenAI-shaped `POST https://api.aimlapi.com/v1/embeddings`. This call is the
commercial choice §6A.10c clause 4 keeps for the owner, so this ticket may
seed the binding.

**Scope.** Five items, and nothing else.

1. **The door.** `aembedding` joins `router.SERVING_INVOCATIONS`. A new route,
   `POST /v1/embeddings`, takes a TIER in `model` and resolves the `embed`
   task. It uses `_serving_prelude`, so the auth, the org, the member rules
   and the three walls are those of the image, speak and decide doors. It
   reads the stored provider credential, and never an environment key. It
   answers OpenAI-shaped vectors, and the answer names the tier and never the
   model (D32.7).
2. **The vendor host.** litellm knows no `aimlapi` provider for embeddings.
   So the door sends `aimlapi/<model>` to litellm as `openai/<model>`, with
   the host `https://api.aimlapi.com/v1`. `router.litellm_target` holds that
   one rewrite, and the door is its only caller.
3. **The meter.** Each served call writes one `usage_event` row with the
   tokens the vendor reported, through `_record_completion`. The
   `(tier-embed, embed)` card is `absorbed` (D19.2, G-4), so the call draws
   no credit.
4. **The seed.** The next free migration on the Console ladder seeds three
   rows: the `tier-embed` binding to `aimlapi/text-embedding-3-small`, its
   `model_capability` row with `aembedding`, and the `absorbed` tier card.
   Each INSERT is guarded, so a replay changes nothing and never revives a
   row the operator removed. Production gets the rows on deploy.
5. **The client.** `kb_index/embed.py` posts to the Router door through the
   one Console client, `acb_auth.console_resolve`. The function stays
   `embed(texts, *, org, timeout)`, with 64-text batches and 1,536
   dimensions. The member comes from the run context, as `acb_llm.routed`
   reads it. No session stays open across the call.

**Non-goals.**

- The other embedding writers (`email_embeddings.py`, `wa_embeddings.py`,
  `capability.py`, mem0) stay on the gateway's own `/v1/embeddings`. WS-45 S5
  item 2 moves them, one at a time. Task 6801 moved `capability.py` and mem0.
- `infra/litellm/config.yaml` keeps its `text-embedding-3-small` route. This
  ticket marks it unused by `kb_index` and deletes nothing.
- No change to the balance wall. See the owner question below.
- No chat or other task on an `aimlapi/` model through litellm.

**Done when.** Each item names its fence (R7).

| # | Done when | Fence |
|---|---|---|
| 1 | `aembedding` is in `SERVING_INVOCATIONS`, and the set stays inside `KNOWN_INVOCATIONS` | `test_customer_console_embed.py::test_aembedding_is_a_serving_verb` and `test_customer_console_tasks.py::test_the_operator_vocabulary_is_wider_than_the_serving_one` |
| 2 | A served call answers one vector for each input, in order, and names the tier | `test_customer_console_embed.py::TestTheDoorServes` |
| 3 | A bare model id, or an unbound tier, is a 400 with one `tier_unknown` refusal row | `test_customer_console_embed.py::TestTheDoorRefuses` |
| 4 | The vendor call carries the stored `aimlapi` secret, `openai/<model>` and the AI/ML API host, and never an environment key | `test_customer_console_embed.py::test_the_vendor_call_uses_the_stored_credential` |
| 5 | A served call writes one row with its tokens, `unit` `tokens` and 0 credits, and draws no ledger line | `test_customer_console_embed.py::TestTheMeterRecordsAndDrawsNothing` |
| 6 | The ladder seeds the binding, the capability and the `absorbed` card, and a replay adds nothing | `test_customer_console_embed.py::TestTheSeed` |
| 7 | A deployment-key call names its tenant through a proven member, as every door does | `test_customer_console_embed.py::test_the_deployment_key_serves_a_proven_member` |
| 8 | `embed()` posts to the Console door with the run's member, in batches of 64 | `test_kb_chunk.py::test_embed_posts_to_the_console_door` and `::test_embed_sends_64_texts_at_most` |
| 9 | A refusal, an outage, a timeout or an unwired box gives `[None] * len(texts)`, and never raises | `test_kb_chunk.py::test_every_failure_is_none_and_never_raises` |
| 10 | The names the callers import stay: `BATCH`, `EMBED_DIMS`, `vector_literal`, `QUERY_EMBED_TIMEOUT_S` and the signature of `embed` | `test_kb_chunk.py::test_the_names_the_callers_import_stay` |
| 11 | The route joins `METERING_EXEMPTION` with two edges | `test_customer_console_payments.py` |

**Files.**

- `apps/services/customer_console/customer_console/router.py`
- `apps/services/customer_console/customer_console/main.py`
- `infra/customer_console/<next free number>_embed_door.sql`
- `packages/acb_auth/acb_auth/console_resolve.py`
- `apps/services/gateway/gateway/kb_index/embed.py`
- `infra/litellm/config.yaml` (one comment line)
- Tests: `test_customer_console_embed.py` (new), `test_customer_console_tasks.py`,
  `test_customer_console_decide.py`, `test_customer_console_payments.py`,
  `test_customer_console_tier_pricing.py`, `test_kb_chunk.py`,
  `test_kb_one_index.py`

**Verify.** The Console suites are R8, so start a database first.

```bash
bash scripts/dev_db.sh
eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_customer_console_embed.py \
  tests/unit/test_customer_console_tasks.py \
  tests/unit/test_customer_console_tier_pricing.py \
  tests/unit/test_customer_console_payments.py \
  tests/unit/test_customer_console_resolve.py \
  tests/unit/test_kb_chunk.py tests/unit/test_kb_one_index.py \
  tests/unit/test_kb_search_r8.py \
  tests/unit/test_console_dependency_boundary.py -q
```

**Gate.** 🟢 AGENT-SAFE to build. The owner made the commercial call on
2026-10-16. The `aimlapi` key is already on the Console (CP-13h). The deploy
and the first live call follow the dev-phase window (root `CLAUDE.md` §3a).

**Size.** Small. One route, one migration of three INSERTs, one client
function, and one changed post in the gateway.

**Owner decision (2026-10-17): the balance wall stays.** With
`CUSTOMER_CONSOLE_SPEND_GATE` on, an org at zero credits gets a 402 on this
door too, and its index degrades. The owner accepts this. A zero-credit org
gets no embeddings, and the premium features of a zero-credit org are decided
later. The door keeps the shared prelude. A page saved during the refusal
keeps NULL vectors until its next edit.

### 6A.17 Sampling values per step — BUILT (task 2450)

The Router runs litellm with no `drop_params`. A step whose model refuses a sampling value would answer 400 for the whole request.

- Measured on 2026-11-08, litellm 1.103.0: `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5` and `claude-opus-4-8` refuse `temperature=0.2`. The error reads "Only temperature=1 is supported."
- `claude-sonnet-4-6` and `claude-haiku-4-5` take the value.
- Metorite sends `temperature=0.2` by default, so Claude 5.5 failed on every chat tier and on `tier-vision`.
- `reasoning.sampling_params_for(kwargs, model)` drops `temperature`, `top_p` and `top_k` for a refusing step. It keeps `temperature` when the value is 1.
- For an Anthropic model, it asks litellm's own rule, `AnthropicModelInfo._supports_sampling_params`. For any provider, it also honours `supports_sampling_params: false` in `litellm.model_cost`.
- A model that litellm cannot place keeps its values. The function never sets `drop_params`.
- The last wall is a version rule. A Claude id at version 5 or later, or a Fable or Mythos id, takes no sampling value. It covers a Claude id that is newer than the litellm map, for example `claude-sonnet-5-6`. Claude 5 and later accept only `temperature=1`, so the drop is always safe for them.
- The chat `_kwargs_for` calls it for each step, beside `reasoning_params_for` (task 1128). A chain with Claude 5.5 first and Gemini second gives each step its own body. The stream path and the image path use the same `_kwargs_for`.
- A drop writes one INFO line, `router.sampling_params_dropped`, with the model and the dropped names. It never logs message content.
- The line fires once per pair of model and dropped names in each process, so a busy chat writes no line per call. A set of at most 256 pairs holds the memory.
- A test fails when litellm renames `_supports_sampling_params`, because the import guard would hide the rename.
- Fences: `test_customer_console_sampling_params.py` and `test_customer_console_router.py::TestSamplingPerStep` (R8).

### 6A.17a A billing refusal reads as a 402 — BUILT (task 3681, AO-1)

The 402 rule of 2026-09-29 says an empty vendor account falls over to the next
vendor. On 2026-11-17 the Anthropic account ran empty. Anthropic answered
HTTP 400, not 402, so the walk stopped and the DeepSeek steps never ran.

- `router.effective_status(exc, vendor)` gives the status that the walk reads.
  It gives 402 for a 400, 403 or 429 whose message holds a phrase that
  `BILLING_PHRASES` lists for THAT vendor. Any other error keeps its status.
- The phrases are whole vendor sentences, scoped by vendor. Anthropic has "credit
  balance is too low" and "you have reached your specified api usage limits".
  OpenAI has "exceeded your current quota". Gemini sends that sentence on a
  per-minute 429, so it never lifts there. No bare word such as "billing"
  appears, because a vendor 400 can quote the request back.
- `walk_chain` calls the function in one place. `on_refusal` gets 402, so
  `provider_balance` shows the vendor `out` with cause `payment`.
- A vendor with no balance probe (Anthropic, OpenAI) clears a 402 or a 401 when
  a call it served is newer than the refusal. A vendor with a probe keeps the
  probe rule.
- Native handlers send fixed text and are never lifted. Their own status holds.
- The refusal log line adds the hint `billing` when the status is 402. The
  message is matched and never logged, stored or returned.

### 6A.17b An empty vendor account tells the operator's admins — BUILT, dark (task 3683, AO-2)

On 2026-11-17 the Anthropic account ran empty, and nobody knew for more than
2 hours. AO-1 shows the vendor `out`, but only on a panel that nobody watched.
The owner chose the channel on 2026-11-18: a Metorite notification, the bell
and a phone push.

**The direction.** The Console judges, and the gateway tells. The gateway
reads the Console through the one Console client, because every arrow between
the planes runs from the box to the Console (`placed_orgs` says why). The
Console calls no box.

- **The door.** `POST /registry/providers/health` takes the deployment key
  with the `serve` capability. A box that holds `serve` sends its chat through
  the Router, so it may ask if the Router's vendors serve. No new capability.
  The operator arm gets 400.
- **The answer.** One row for each live platform credential, with four keys:
  `provider`, `label`, `signal` and `days_left`. The label is the display name
  of `provider_registry`. `provider_balance.alert_signal` gives the signal.
  No reason, no probe error and no balance cross, so no vendor text reaches the
  box.
- **The signals.** `out` and `low` are the statuses of the same name.
  `serving` is `ok`, or `unknown` with a served call newer than the last
  refusal. A vendor with no probe never reads `ok`. `clear` is `unknown` with
  no such call. `other` is `refusing`, `rate_limited` or `probe_failed`.
- **The client.** `console_resolve.provider_health_on_console` keeps only the
  four keys, in a closed shape. It drops a row with an unknown signal.
- **The job.** `gateway/provider_alerts.py` adds a seed hook to the job queue.
  For each org that `PROVIDER_ALERT_ORGS` lists, the detached job
  `provider_alerts.check` reads the door once in each 15-minute bucket.
- **When it sends.** A change into `out` or `low` sends that alert. `serving`
  after `out` or `low` sends one "serves again". `clear` and `other` send
  nothing and keep the alert.
- **Once an hour.** Before a send, the job claims
  `key("provider_alerts", "slot", <vendor>, <state>)` with `SET NX EX 3600`.
  A failed claim sends nothing and keeps the old state, so the alert goes when
  the hour ends, if the state still holds.
- **A restart.** The last alert sent for each vendor stays in the tenant Redis
  of the org, `key("provider_alerts", "sent")`, with no TTL. A new process
  reads it and finds no change.
- **A vendor that leaves the answer.** When the Console stops listing a vendor
  (its credential was revoked), the next pass drops it from the stored state
  and sends nothing. Its bell row goes. An empty answer drops every vendor.
- **Who hears it.** The active members of the listed org who pass the shell's
  admin test (`admin:members:read`). The `owner`, `admin` and `manager` roles
  hold it. The member list is `kb_access.resolve.load_members` in
  `tenant_session(org)`. Each grant comes from `resolve_access_in_org` in
  strict mode. The org comes from the flag and the job worker, never from
  request input. `OPERATOR_ORG_ID` is not read: the flag is the one config.
- **A read fault.** The job reads the admins before it claims a slot or
  writes a state. A fault there stops the pass, and the next bucket tries
  again. A Redis fault after a slot claim can delay that alert by an hour.
  The worker gives each job one try (`max_attempts=1`), because the job sends.
- **The bell.** The needs source `providers` (`routes/shell/needs.py`, kind
  `provider_alert`) reads the stored state. It shows each vendor that is `out`
  or `low`, and each "serves again" for 24 hours. The row links to the
  provider page of the Operator Console. It writes no table.
- **The push.** `push.sender.send_to_member`, one tag for each vendor, when
  `WEB_PUSH_ENABLED` is on and the keys are set. The push opens the app,
  because the sender takes an app path only.
- **The words.** "Anthropic is out of credit." with "The chat now uses the
  next model in the chain. Top up the Anthropic account." Then "DeepSeek
  credit is low: about 2.5 days left." A recovery from `out` says "Anthropic
  serves again." A recovery from `low` says "DeepSeek has credit again.",
  because a vendor that was low never stopped serving.

**The flag.** `PROVIDER_ALERT_ORGS` lists the org ids whose admins hear the
alert. Empty is the default, and it sends nothing. The reader refuses `*`, and
`env_guard.PLATFORM_ENV_PREFIXES` names `PROVIDER_ALERT_`, so a tenant cannot set
it. A SIGHUP
reload applies a change. To turn it on, the box needs `JOB_QUEUE` on, and its
deployment key needs `serve`.

**Fences.** `test_provider_alerts.py` and `test_provider_balance.py`.
`test_console_dependency_boundary.py` admits the one new client.

### 6A.17c The sandbox meter doors — SBX-7a BUILT, dark (task 3806). Not used in the mode `included` (task 5511, 2026-12-06)

`agent_sandbox.md` §12.9 owns the design of SBX-7. This section owns the two
Console routes. Sandbox time is AI work, so it meters through the one usage
ledger. The gateway cannot use `POST /usage/record`, because that door takes
the Internal token of the Router only.

- **The key.** Both doors take a deployment key with the capability
  `sandbox_meter` (`auth.SANDBOX_METER_CAPABILITY`), through
  `deployment_or_operator`. It goes on a key of its own. A key without it is
  403. An org key and the Internal token are 401. The operator arm is 403.
- **The org.** The member and the proof are the headers `X-CC-Member` and
  `X-CC-Member-Proven`, as on the Router door. `auth._caller_for_member`
  derives the org at the admit, the same helper as the Router door. The
  record reads the org from the hold. The body never names an org: an extra
  field is 422.
- **`POST /sandbox/steps/admit`.** The body is `kind` (`build`, `run` or
  `compute`), an optional `run_id` and `budget_s` (1 to 3,600). The door
  reads the card `(tier-sandbox, sandbox)`. With no card in effect, an
  `unpriced` card or a unit that is not `seconds`, it answers 409
  `sandbox_unpriced` and writes nothing. Then it runs `_spend_refusal`, also
  with `CUSTOMER_CONSOLE_SPEND_GATE` off. Then it holds the price of
  `budget_s` plus 60 seconds. It answers `request_id`
  (`sbx-<kind>-<uuid4>`), `organization_id`, `organization_slug` and
  `hold_credits`.
- **`POST /sandbox/steps/record`.** The body is `request_id`, `kind`,
  `seconds` (0 to 3,660) and `outcome`. It has no `run_id`. The door prices
  the step with `credits.sandbox_step_credits`: `floor_charge(seconds x
  rate)`. The bill is never more than the hold of the same `request_id`.
  `store.record_usage` writes the row (task `sandbox`, unit `seconds`), the
  draw and the release in one transaction. A replay draws nothing and
  answers the first figure (`store.usage_billed`).
- **The step row decides the record.** The admit writes one `sandbox_step`
  row (migration 039) with the org, the box, the member and the run. The
  record reads them with `store.sandbox_step`, and applies no lifecycle or
  seat gate again. The key must hold `sandbox_meter`, and the member must be
  proven. With no row, a key of another box or another member, the record
  answers 409 `sandbox_no_admit` and writes nothing.
- **The hold lives as long as the step.** The sweeper frees a sandbox hold
  only after `SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS` (6,060 s). When the
  sweeper freed it first, the record bills no more than the balance, under
  the lock of the org row. The record releases the hold before it draws, so
  a sweep in between cannot go unseen.
- **The refusals.** A 402 or a 403 of the cap writes one refusal row through
  `_raise_spend_refusal`. A 409 writes only the log line.
- **The log lines** are `sandbox.meter.admit`, `sandbox.meter.record` and
  `sandbox.meter.refused`. They hold the org, the kind, the seconds, the
  outcome and the reason, and never a secret. The fields are in the text, as
  `key=value`. The refusal is WARNING, so it reaches the journal. The admit
  and the record are INFO, and plain uvicorn shows no Console INFO line.
- **The migration.** Console migration 039 seeds the task and the hidden
  tier, and no rate row. It creates the table `sandbox_step`. The price is the owner's act (SBX-G6).

**Dark by construction.** No key holds `sandbox_meter` until the owner mints
one (O-b, §8 gate 7). **Fences.** `test_customer_console_sandbox_meter.py`
(R8), `test_customer_console_sql.py::TestTheSandboxTask` (R8) and
`test_customer_console_resolve.py`.

**Not used in the mode `included` (task 5511, 2026-12-06).** The owner said on
2026-12-06: "sandbox is part of everyones subscription. only the AI usage is
mirrored". So the gateway setting `sandbox_meter_mode` has a third value,
`included`. In that mode the gateway calls neither door, the sandbox card
`(tier-sandbox, sandbox)` is not read, and no `sandbox_step` row is written.
The doors and the card stay as they are, for the mode `on`.
`agent_sandbox.md` §12.9 decision 9 owns the rule.

### 6A.17d The tier window read — BUILT, no flag (task 5883, 2026-12-10)

**Why.** The Router picks the model of a tier from its own chain. The box
budgets each prompt, so it must know the window of the tier. Before this door
the box read a stale tier map of its own (`acb_llm.client._TIER_MODEL`).
Measured on production, 2026-12-10: the Router served `tier-balanced` from
Claude Sonnet 5.5 with a 1,000,000-token window, and the box budgeted it at
131,072 tokens. The owner asked for the full window of the served model.

**The door.** `POST /v1/tiers/windows`, with an empty body. It answers
`{"task": "chat", "tiers": {<tier>: {"models", "context_window",
"max_output", "partial", "unprofiled"}}}`.

- `router.tier_windows` reads the live chain of each chat tier through
  `router.resolve_chain`, so the newest set, the tombstone and a future date
  apply as they apply when the Router serves.
- `context_window` is the LEAST `model_profile.context_window` over the whole
  chain, because a failover step can serve the call. `max_output` follows the
  same rule.
- A step with no profile window is left out of the minimum, the tier says
  `partial: true`, and `unprofiled` names the model. The box then takes
  litellm's window for that model, or 128,000 tokens, into the minimum. It
  logs `model_limits.router_tier_partial` once for each model.
- A tier with no known window is left out. The box never puts an empty table
  over a good one.

**The credential.** The credential that the box presents to the Router: an
organization key with `can_use_ai`, or a deployment key with `serve`
(`auth.router_reader`). It takes no member, because the answer names no
organization. The door refuses an operator token. The route reads only. It writes no
usage row and no refusal row.

**The reader.** `acb_llm.model_limits` is the one reader on the box, through
`routed.router_tier_windows`. The gateway reads the door once at the start,
with a timeout of 3 seconds, and then a daemon thread reads it every 5
minutes, or every 30 seconds until the first good read. A failed read keeps
the last good table. Before the first good read,
the old path answers and `model_limits.router_tiers_cold` logs once. With
routing on, `get_limits` answers a tier with the source `router`, and an
`ACB_LIMITS__<ALIAS>__*` override still wins.

**Fences.** `tests/unit/test_router_tier_windows_r8.py` (R8) holds the chain
minimum, the live set, the tombstone and the door's credential.
`tests/unit/test_router_tier_limits.py` holds the box side.

### 6A.18 Model setup in one step (MS) — MS-1 BUILT, MS-2 BUILT, MS-3 AND MS-4 SPEC ONLY (2026-11-09, Metorite epic task 2458)

**Gate: AGENT-SAFE to build.** MS-1 and MS-2 are HIGH tier, because they write credentials and tier chains. The owner approved the preview and all six owner calls on 2026-11-09. The Opus review ran on 2026-11-09 (owner call 6). Its verdict was "GO after spec edits", and this text holds those edits.

**Slice tasks:** MS-1 is task 2481, MS-2 is task 2482, MS-3 is task 2483 and MS-4 is task 2484. MS-5 stays closed (owner call 4).

**Status, 2026-11-09:** MS-1 merged as `43f5659d5` (task 2481). MS-2 is built on branch `mt-3d9687ea-ms2` (task 2482), and it waits for review and merge. MS-3 and MS-4 are spec only. "MS-1 as built" and "MS-2 as built" below the slice table list what each build changed in this text.

#### The problem, with the production facts

The owner said on 2026-11-08 that model setup is confusing. The owner had to learn the provider prefix, the verb and the model grammar. The console accepted every wrong value. Read through the operator API at 23:00 UTC on 2026-11-08:

- The Sarvam key sits under `sarvam.ai`. The Router finds a key by the exact prefix of the model id (`router.py` `provider = :provider`, and the speech door splits the id at the first `/`). The prefix of `sarvam.ai/saaras:v4` is `sarvam.ai`, so this key matches that id. The Router never applies an alias.
- The owner declared `sarvam.ai/saaras:v4` with `acompletion`. That is a chat verb on a speech model, and this is the fault. The id has no mode, and the Sarvam handler needs `sarvam/saaras:v4/translit`. The prefix of that id is `sarvam`, so it needs a key under `sarvam`, and none exists.
- `assemblyai/nano` and `assemblyai/best` are async v2 models on `atranscription`. The door cannot call them. `MAX_CHAIN_ATTEMPTS` is 3, so the whole `tier-stt` chain of 3 steps cannot serve a request.
- The only working path was set by an agent. `tier-vision` points at `anthropic/claude-haiku-4-5`.

Four facts cause this. Each is a gap in the Console, not an owner error:

1. Two spellings name one provider, and nothing joins them.
2. Declare checks the shape of the verb, not whether the pair is callable for that job.
3. Nothing lists the models a provider offers, so the owner types ids from memory.
4. Nothing proves the setup works until a customer call fails.

#### The design, in five rules

1. **One registry, in the Console.** The new file is `customer_console/provider_registry.py`. It holds, for each provider, the id, the aliases, the key page URL and the key check. It also holds the curated models. The operator console reads it through `GET /catalog/providers`. No second TypeScript copy exists. `providerGuides.ts` folds into it in MS-4.
2. **Connect is one call.** The operator gives a provider and a key. The Console does the rest.
3. **Set up is one call.** The operator picks models, and the Console declares, tries and binds them. It binds only a model that passed its Try.
4. **Health is a list.** Every entry that cannot work shows with a reason and a fix.
5. **The words on screen are jobs.** The screen says "Speech to text", "Image understanding" and "Chat". It never says a verb, a prefix or a model grammar. The raw forms stay under "Advanced".

⚠️ **Every key goes through the Console.** No tenant service and no script takes a provider key directly. The Console writes the credential through the existing path (`POST /providers/credentials`, Fernet at rest, insert only). The new routes call the same store function. They add no second write path (R5, one DB seam).

#### The jobs

| Job (on screen) | `task` | Verbs it may take |
|---|---|---|
| Chat | `chat` | `acompletion` |
| Image understanding | `vision` (tier `tier-vision`) | `acompletion` |
| Speech to text | `transcribe` | `atranscription`, `native_sarvam`, `native_assemblyai` |
| Speech out | `speak` | `aspeech` |
| Image creation | `image` | `aimage_generation` |
| Embeddings | `embed` | `aembedding` |
| Decisions | `decide` | `native_typesafe`, `native_aimlapi` |

The registry stores the job and the verb for each model. The operator never chooses a verb in the new flow.

⚠️ **Image understanding is the task `vision`, not `chat`.** Migration 016 maps `tier-vision` to `vision`, and the image door serves that task. A chat tier reads an image only when `model_profile.reads_images` is true. MS does not write `model_profile`.

#### The registry schema

```python
@dataclass(frozen=True)
class RegistryModel:
    id: str            # the exact Console id, for example "sarvam/saaras:v4/translit"
    label: str         # "Saaras v4, Roman script"
    job: str           # a task slug, or "vision"
    invocation: str    # a member of KNOWN_INVOCATIONS
    streams: bool
    languages: tuple[str, ...]
    price_hint: str    # "about INR 0.49 per minute", from the vendor feed when it has the model
    recommended_for: tuple[str, ...]   # jobs this model is the default for
    retires: date | None
    verified: bool     # False for a (K) item the build could not confirm. Never shown as a badge

@dataclass(frozen=True)
class RegistryProvider:
    id: str                       # the litellm provider id, or a native vendor id
    label: str
    aliases: tuple[str, ...]
    key_url: str
    key_check: KeyCheck           # a list-models call, or one cheap call
    models: tuple[RegistryModel, ...]
```

**Alias rule.** `normalise(provider)` lowercases the text, strips spaces, and looks it up in the alias table. `sarvam.ai` becomes `sarvam`. `assembly.ai` becomes `assemblyai`. `google` becomes `gemini`. `claude` becomes `anthropic`. An unknown value passes through unchanged, so the "Something else" card still works. Fence: a test checks that every registry id is a litellm provider or a native vendor, and that no alias collides.

⚠️ **An alias applies only in the Console's own write paths:** the connect id, the H2 fix and H6. The Router never applies an alias, and MS does not change that. A model id and its key must carry the same exact provider string. So an alias can never make the key of one provider serve the model of another.

#### The first providers and models

(K) means the item comes from model knowledge, not from a fetched document. The build must verify each (K) item with the live list, and must drop an item it cannot confirm where a list exists. For a provider with no list, the item stays and the screen says so once (see the status rules). Source: the research file of 2026-11-08 (task 2458 comments).

| Provider | Job: model id (verb) | Note |
|---|---|---|
| `sarvam` | Speech to text: `sarvam/saaras:v4/translit` (`native_sarvam`), recommended. Also `sarvam/saaras:v4/codemix` and `sarvam/saaras:v3/translit` | About INR 0.49 per minute. No list call, so the key check is one tiny request |
| `sarvam` | Chat: `sarvam/sarvam-105b` (`acompletion`) (K) | litellm `openai_like`, base `https://api.sarvam.ai/v1`. ⚠️ Connect stores no `api_base` for Sarvam. The speech handler adds `/speech-to-text` to the host, so a stored `/v1` base breaks speech |
| `sarvam` | Speech out: `bulbul:v4-flash`, `bulbul:v3` | No handler. Shown as "coming" until MS-5 |
| `assemblyai` | Speech to text: `assemblyai/universal-3-5-pro/en` (`native_assemblyai`), recommended. Also `assemblyai/universal-3-5-pro/hi,en`, which writes Hindi in Devanagari script | Key check: `GET /v2/transcript?limit=1` (K). Async models are not offered |
| `anthropic` | Chat and Image understanding: `anthropic/claude-haiku-5-5` (cheap, recommended), `claude-sonnet-5-5`, `claude-opus-5-5` (`acompletion`) | $0.10 and $0.50, $2 and $10, $4 and $20 per million tokens. List call `GET /v1/models` (K) |
| `gemini` | Chat and Image understanding: `gemini/gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-pro-preview` (K) | `gemini-2.5-*` ids retire on 2026-12-01 |
| `gemini` | Image creation: `gemini/gemini-3.1-flash-image` (K). Embeddings: `gemini/gemini-embedding-2` (K). Speech out: `gemini/gemini-3.8-flash-tts` (K) | |
| `openai` | Speech to text: `openai/gpt-4o-transcribe`, `openai/whisper-1` (K). Speech out: `openai/tts-1` (K). Chat ids: verify with the live list | |
| `groq` | Speech to text: `groq/whisper-large-v3-turbo` (K), about $0.04 per hour. Chat: `groq/openai/gpt-oss-120b` (K) | The id has two slashes. The registry removes the need to type it |
| `deepseek` | Chat: `deepseek/deepseek-flash`, `deepseek/deepseek-v4-pro` (K) | No stable vision model |
| `elevenlabs` | Speech to text: `elevenlabs/scribe_v2` (K). Speech out: `eleven_flash_v2_5` (K) | Speech out needs a voice id. Not offered until the voice setting exists |
| `deepgram` | Speech to text: `deepgram/nova-3` (K) | Aura speech out is not offered. Key check: `GET /v1/projects`, because `GET /v1/models` answers with no key |
| `mistral`, `openrouter` | Chat (K) | `openrouter/<vendor>/<model>` |

A Claude 5 model takes only `temperature=1`. Section 6A.17 handles it in the Router. The registry needs no note for it.

#### API shapes

All routes are staff-gated. The write routes need the same `admin` role and elevation as `POST /providers/credentials`.

**`GET /catalog/providers`** returns the registry. Per provider, it adds `connected: bool` and the label of the live credential.

**`POST /catalog/providers/{id}/connect`** takes `{ "secret": "...", "label": "...", "org_slug": null }`.

1. It normalises `id`. An id that is not in the registry after `normalise` returns 400 and names the closest registry id. The "Something else" card uses the raw install path (`POST /providers/credentials`), which takes any id.
2. It runs the key check live, with a 10 second limit. A bad key returns 400 with the vendor's words. The Console stores nothing. The vendor's words go through `_try_provider_text` first, so no part of the key comes back.
3. It stores the credential through the existing write path.
4. It returns `{ provider, rotated, models: [...] }`. Each model carries `job`, `label`, `price_hint`, `recommended_for` and `status`.

⚠️ **Connect takes no `api_base`.** The key-check host comes from the registry only, so no operator input steers the check to another host.

⚠️ **A connect with `org_slug` stores a key for that one org, and ends at the Key step.** Tier chains are platform-wide (`tier_binding` has no org column), and every Try reads platform keys only. So adopt, `connected`, the fix rule and H8 count platform rows only (`organization_id IS NULL`).

`status` is `known` for a curated model, shown as "Known to Metorite". When a list exists, the live list must show the model, or the status is `gone` and the model stays hidden. A live list proves that a model exists. It does not prove that the verb can call it (AssemblyAI showed this). Only a passed Try proves that. A live model that the registry does not know comes back as `{ id, status: "unknown" }`, shown as "Not in Metorite's list yet". The operator can adopt it only through "Advanced". No status says "not checked".

A provider with no list call has `no_list: true` in its registry entry. Sarvam and AssemblyAI are two. The response carries it, and the Models step says once under its title: "Sarvam publishes no model list. Metorite checks the key with one short test call."

The response never holds the key. The audit row records the provider and the label only, as `provider.credential.install` does.

**`POST /catalog/providers/{id}/adopt`** takes `{ "models": [{ "id": "...", "tiers": ["tier-stt"] }], "dry_run": false }`. For each picked model:

1. It declares the capability with the registry's verb and `streams`. It calls `check_invocation_for_task` and `check_model_for_invocation`, so the same checks bind.
2. **It tries the new model alone, before any bind,** with the platform key. The Try does not walk the chain. When the new model fails, no old step answers in its place, so a pass proves the new model. The Try of Speech to text sends a WAV of 3 seconds, and the Try of Image understanding sends one image. Both are built in code ("MS-2 as built"). Chat uses a one-line prompt.
3. **It binds only a model whose Try passed.** For each tier named, it writes the whole chain in one insert at one `effective_from`. The new model goes first. The old steps stay after it. A model whose Try failed stays declared and unbound, and the result says why.
4. It returns `{ declared, bound, tries: [{ job, model, ok, said, error }] }`. `model` is the model that answered. `said` holds the first 80 characters of the answer. `error` holds the vendor's words.

Why the Try comes first: a 400 or a 404 is terminal in the Router. A bad first step with one of those statuses stops the walk, so the whole tier fails for every org.

**The Try helpers.** The existing tries walk the chain (`main.py` `_try_chain`). MS-2 adds a separate single-model Try (`main.py` `_try_one`), and the VOX-4 tries still walk the chain. Chat, image creation, embeddings and speech out have no Try today. MS-2 adds one for each job it offers, by the CP-13b rule: the platform key, an audit row, and no `usage_event` row. A job with no Try is not offered in the connect flow.

**The window.** `MAX_CHAIN_ATTEMPTS` is 3. The doors count the 3 tries after they drop the steps that have no key, no capability, or a WAV-only verb on a non-WAV clip. The chat door and the vision door drop a step for a missing key only, because they call `acompletion` with or without a capability row. When a prepend pushes a working step to position 4 or below in that count, the result says so by name.

**One writer at a time.** Adopt, a fix and Undo each read a chain and then write it. Each one takes `pg_advisory_xact_lock` on `(tier, task)` first, so two writes to one chain cannot lose one.

**Undo.** Undo writes the chain from before the adopt back as a new row (section 6A.5, insert only). It writes only when the newest chain row still carries the `effective_from` that the adopt wrote. When a later write moved the chain, Undo returns 409 and changes nothing. A declare is an upsert of the `(model, task)` row (`main.py` declare route), so Undo restores a chain, never a verb. `dry_run` returns what the call would write and runs no write.

**`GET /catalog/health`** returns `{ entries, chains }`. Each entry holds `kind`, `rules`, `tier`, `task`, `job`, `rank`, `model`, `model_label`, `invocation`, `reason`, `fix` and `help`. `fix` is `null` or `{ action, model, invocation, label, same_as }`, and `action` is `replace` or `remove`. Each `chains` line is one chain with an entry (rule H5). It holds the entry count, `window_blocked`, the banner text and the H5 fix.

**`POST /catalog/health/fix`** takes `{ entries: [{ tier, task, model }] }`. Each entry must name `model`. A `model` of `null` selects the H5 chain fix, and only when that line has a fix. It writes each fix as a new declare and a new chain row. The Console judges each chain again under its lock, and it never takes a fix from the request. A stale entry answers 409. An entry with no fix answers 400.

#### Health rules

Each rule maps to one reason in plain words and, where the registry knows it, one fix.

| Rule | Reason shown | Fix |
|---|---|---|
| H1. The verb does not fit the job, by the jobs table above (`vision` included) | "This model needs a different call type for Speech to text" | The registry verb for the model |
| H2. The provider id is neither a native vendor nor a litellm provider | "No key or handler matches 'sarvam.ai'" | The alias target, for example `sarvam` |
| H3. `native_verb_for(prefix, task)` (`handlers.py`) names a native verb, and the declared verb differs | "This model needs Metorite's own handler" | That native verb. `sarvam/sarvam-105b` on `chat` gets no H3, because no native verb serves chat |
| H4. A model id lacks its mode, or fails `native_model_refusal` | "Saaras needs a mode" | The registry default, for example `/translit` |
| H5. The first 3 steps of a chain cannot serve the job, counted as the doors count them (see "The window") | "3 entries on Speech to text cannot work" | Drop the dead steps, and move the first working step to the front. A second entry with the same fix shows as "Remove: same as the fix above" |
| H6. A credential sits under an alias | "The key is saved as 'sarvam.ai'" | When a live platform key already sits under `sarvam`, revoke the alias row only. Otherwise run the key check on the old secret, then copy the secret and its org scope to a new row under `sarvam`, write the audit row, and revoke the alias row. The fix never revokes a fresh key |
| H7. A model has a `retires` date within 30 days, or past | "This model retires on 2026-12-01" | The registry successor |
| H8. A bound model has no live credential | "No key for 'groq'" | Open "Connect a provider" |

**A fix names a connected provider only.** The registry may offer a fix only when a live platform key (`organization_id IS NULL`) sits under the EXACT provider string of the fixed model id. The Router matches that string exactly, so an alias does not count here. In the production state of 2026-11-08 the platform keys are `anthropic`, `assemblyai`, `deepseek`, `sarvam.ai` and `aimlapi`. So `assemblyai/best` never gets a Groq fix. If no connected provider has a fix, the entry shows "Connect a provider to fix this" (H8). Two entries that map to the same fix count as one fix. The second shows "Remove: same as the fix above", and its button removes the entry.

**The Sarvam case.** The fix of `sarvam.ai/saaras:v4` is `sarvam/saaras:v4/translit`. Its prefix is `sarvam`, and no key sits under `sarvam`. So the entry shows the H6 reason, "The key is saved as 'sarvam.ai'", and holds its model fix until the key sits under `sarvam`. MS-1 shows this reason. MS-2 adds the H6 fix button. Until then the operator can connect Sarvam again.

**The order of fixes.** Each fix gives a model id and a verb. The fixes compose in this order: H2 (the provider), then H4 (the id and its mode), then H1 and H3 (the verb). So `sarvam.ai/saaras:v4` on `acompletion` becomes `sarvam/saaras:v4/translit` on `native_sarvam` in one fix. `assemblyai/nano` fails `native_model_refusal`, so H4 gives the registry default `assemblyai/universal-3-5-pro/en`, and H3 then gives `native_assemblyai`. When the chain already has the fixed model, the entry is a remove: "Remove: the chain already has this model". A fix never writes a second copy of a model.

This section absorbs the guards of task 2457. H1 to H4 also run at declare time and bind time. The Console refuses a bad pair, and the 400 body carries the reason and the fix. Today it refuses the shape only.

⚠️ **A chain write is a new row, never an update** (section 6A.5). A declare is an upsert of the `(model, task)` row. A fix writes a new model id where it can, so the old declare stays as it was. "Fix all" runs in one transaction for each tier, so a half-fixed chain never serves. Today the declare route and the bind route each open their own transaction. MS-1 moves each write into a function that takes one connection, and the routes call those functions.

#### The UI flow

The operator console is a staff tool and keeps its own look (D35.4). It reuses the tokens in `globals.css`.

1. **Providers page.** A "Connect a provider" button opens a four-step panel. The steps are Pick, Key, Models and Set up.
2. **Pick.** One card for each registry provider. Each card shows the label and the jobs it offers. A search box takes an alias.
3. **Key.** One field and one link, "Get a key at the provider page". After the operator presses Check, the panel shows "Key works" or the vendor's words.
4. **Models.** A list grouped by job. The recommended model is on. Each row shows the plain name large (for example "Sarvam Saaras v4 · Hinglish in Roman script"), the id small and grey under it, the price hint and the status chip. Each job has a switch named for its tier, for example "Use for Speech to text".

   **Connecting never replaces a working model by default.** The switch is on only when that job has no working model today. It is also on when the new model is the registry default for the job and the current chain has no working step. Otherwise it is off, and a note says what serves the job now, for example "Chat already works with DeepSeek". In the demo state, Sarvam turns on Speech to text and leaves Chat off. `adopt` applies the same rule when a caller sends no `tiers` for a model.
5. **Set up.** A summary, then the button. The result shows one line for each job, with a tick or a cross and the provider's words.
6. **Tiers page.** A health banner shows the count, for example "3 entries on Speech to text cannot work". It lists each entry with its plain name large, the id small under it, and the plain reason. "Fix" repairs one entry. "Fix all" repairs the list.
7. **Advanced.** The raw declare form and the raw bind form move under "Advanced". They keep working and keep their checks.

The preview file is `workbench/control_plane/ux-shots/ms-connect/index.html`. It is not in git.

#### Slices

| Slice | Content | Tier | Done when | Fence (R7) |
|---|---|---|---|---|
| **MS-1** (task 2481) | `provider_registry.py`, the alias table, `GET /catalog/providers`, `GET /catalog/health`, `POST /catalog/health/fix`, rules H1 to H5 and H8, the H6 reason (no button), the fix order, the exact-key rule, the per-tier lock, and the declare and bind writes moved into functions that take one connection | HIGH | The production state of 2026-11-08 gives three Speech to text entries. `assemblyai/nano` gets the fix `assemblyai/universal-3-5-pro/en` on `native_assemblyai`. `assemblyai/best` shows "Remove: same as the fix above". `sarvam.ai/saaras:v4` shows the H6 reason and no model fix. `anthropic/claude-haiku-4-5` on `tier-vision` gives no entry | `test_provider_registry.py` (ids, aliases and verbs against `KNOWN_INVOCATIONS`) and `test_catalog_health_r8.py` (R8, real database) |
| **MS-2** (task 2482) | `connect` and `adopt`, the live key check, the single-model Try before the bind, the new Try helpers, Undo with its 409, rules H6 (the button) and H7, the declare-time and bind-time guards | HIGH | A fake key returns 400 and stores nothing. On the dev stack with a mocked vendor, adopt declares, tries and then binds. A failed Try binds nothing. Undo restores the old chain, and returns 409 after a later write. A connect with `org_slug` binds nothing | `test_catalog_connect_adopt_r8.py` (R8). A fence asserts that no response, log line or audit row holds the key |
| **MS-3** (task 2483) | Operator console UI: the connect panel, the health banner, "Advanced" | STANDARD | The owner approved the preview on 2026-11-09. The owner runs Flow 1 on the dev stack | `vitest` for the flow state machine. A fence that no string on the page holds `acompletion`, `atranscription` or `native_` outside "Advanced" |
| **MS-4** (task 2484) | Fold `providerGuides.ts` into the registry. The page reads `GET /catalog/providers` | LOW | `providerGuides.ts` is gone. `test_operator_console_vendor_slugs.py` reads the registry | The same slug test, pointed at the registry |
| **MS-5** (closed, owner call 4) | A Sarvam speech-out handler, `native_sarvam_tts`, for `bulbul` | HIGH | Only if the owner wants speech out. A Try plays 2 seconds of Hindi audio | `test_handlers_sarvam_tts.py` |

#### MS-1 as built (2026-11-09, task 2481)

The build is on branch `mt-312becee-ms1`. Its fences are `tests/unit/test_provider_registry.py` and `tests/unit/test_catalog_health_r8.py` (R8). Both are in the must-run lists of `pr-check.yml` and `deploy.yml`, and the first is a safety fence in `tests/fences.json`. The build changed this text in these places:

- **H4.** An id with no mode works by itself, because the Sarvam handler adds `translit`. So it makes no entry alone. A fix still writes the registry id that names the mode. Only a provider with a default mode gets this step, so an AssemblyAI id with no languages keeps its meaning.
- **H2.** `sarvam` is not in `litellm.provider_list`. litellm loads it from its OpenAI-like `providers.json`. The registry reads both lists, then the native vendors.
- **H5 is a chain line, not a step entry.** The done-when asks for three Speech to text entries, so H5 adds no fourth one. It gives the banner text and, when a working step sits past the window, the chain of working steps.
- **The reason an entry shows.** It is the first rule in the fix order, then H8. When the exact-key rule blocks a fix, the entry shows H6 if a platform key sits under an alias, and H8 if not.
- **A fix writes the working steps first.** A 400 is terminal in the Router, so a dead first step stops the walk. The dead steps that the operator did not pick stay after the working ones. The H5 chain fix drops them.
- **A fix never writes a chain in which no step works.** It answers 400, "No entry on this job can work. Connect a provider first.", and it writes nothing.
- **`model` is a required field of a fix entry.** `model: null` names the H5 chain line, and it is legal only when that line has a fix. An entry with no fix answers 400.
- **The chain lock.** A bind, an unbind and a fix take `pg_advisory_xact_lock` on `(tier, task)`. A fix waits 5 seconds for it, then answers 409. A deadlock (40P01) and a serialization failure (40001) answer 409 too. A chain and a tombstone take their date from `clock_timestamp()` after the lock. An unbind and a fix read the chain at `statement_timestamp()`. With `now()`, a writer that waited would date its write before the chain it waited for. The first MS-1 build left `now()` in the unbind, and the verifier proved that a bind queued ahead of it stayed on the air. A source fence now refuses `now()` in any `INSERT INTO tier_binding` in `main.py`.
- **The AssemblyAI default is `assemblyai/universal-3-5-pro/en`, not `hi,en`.** Owner call 1 named `hi,en`. On production on 2026-11-09, at about 07:02 UTC, `/catalog/transcribe/try` sent an 8 second English clip. `hi,en` answered in Devanagari script. `/en`, and the id with no languages, answered in clean English in about 1.2 seconds. Production `tier-stt` is now `[assemblyai/universal-3-5-pro/en]`. The change follows that evidence. `hi,en` stays in the registry, with a label that says it writes Hindi in Devanagari script.
- **The alias rule has a fence.** `test_provider_registry.py::test_the_router_never_applies_an_alias` fails when `router.py` imports the registry or calls `normalise`.
- **The registry.** Mistral and OpenRouter carry no model, because this section names no model id for them. The live list at connect time (MS-2) adds them. Speech-out items with no handler are not in the registry.
- **No flag.** The VOX-4 tries shipped with a matrix row and no flag. MS-1 does the same: two VIEWER reads, and a fix with the bind's gate (ADMIN and a window).

**Deferred to MS-2** (MS-2 built each item but the last. "MS-2 as built" says how):

- The H6 button, H7, and the declare-time and bind-time guards.
- A credential entry for a key under an alias that no chain uses.
- ⚠️ **A fix can move BYOK customers to a platform key.** Health counts platform keys only. So a step that only a customer's own key (BYOK) serves is a dead step to it. A fix that drops or moves that step sends those customers to a platform key. MS-2 must show that before the write.
- `providerGuides.ts` still tells the operator to declare `hi,en` for AssemblyAI. MS-4 folds that file into the registry, which holds `/en`.

#### MS-2 as built (2026-11-09, task 2482)

The build is on branch `mt-3d9687ea-ms2`. Its fence is `tests/unit/test_catalog_connect_adopt_r8.py` (R8), in `r8.must_run` of `tests/fences.json`, which both workflows read (CIV-33c-2). The build changed this text in these places:

- **The routes.** Connect is `POST /catalog/providers/{id}/connect`, and adopt is `POST /catalog/providers/{id}/adopt`. Undo is `POST /catalog/adopt/undo`. The H6 button is `POST /catalog/health/fix-key`. Each one is ADMIN with a window in the matrix. No flag gates them, as MS-1 shipped.
- **One credential writer.** `main._store_credential` rotates and inserts a key. `POST /providers/credentials` and connect call it. The H6 fix does not call it, because it revokes the live row of the same provider first.
- **The key check.** `customer_console/key_check.py` sends the key to the registry URL only, follows no redirect, and stops after 10 seconds. Each `KeyCheck` now names how the key travels (`auth`), the fixed headers, the method and the place of the model ids in a list. The Anthropic and Gemini list URLs ask for the whole list. A list that cannot be read gives no statuses, so the curated models stay `known`.
- **A key that is not ASCII.** An HTTP header cannot carry it, so the key check refuses it before it sends a request. Connect and the H6 fix then answer 400 with fixed words, and they store nothing. Before this guard, httpx raised an error that connect did not catch, and connect answered 500.
- **A key with a control character** (PR 2818 review, P3b). The key check refuses NUL, each other character below 0x20, and DEL (0x7f), with fixed words. No request goes out. These characters pass the whitespace rule of `provider_keys.check_secret`.
- **No key check uses a public URL** (PR 2818 review, P1). The first build checked a Deepgram key at `GET /v1/models`. That list answers 200 for any key, so connect stored a bad key and revoked the live one. Deepgram now checks at `GET /v1/projects`, a `call` check, as OpenRouter does. `provider_registry.PUBLIC_URLS` names the known open URLs, and `test_provider_registry.py` refuses a key check that uses one. The set holds the known cases only. The other `verified=False` checks are not proven to need a key. The Sarvam check is a paid speech call with the key header, so it cannot pass with no key.
- **The Try media are built in code, not recorded.** `customer_console/try_media.py` builds a 3 second WAV of soft tones and a red square on a white PNG. The build could not record or synthesise speech. A readable answer proves the key, the id, the verb and the handler, and a transcript can be empty. The Sarvam key check sends the same clip.
- **The Try is a separate helper.** `main._try_one` calls one model through `router.call_chain`, with the platform key. It writes one audit row (`catalog.chat_try`, `catalog.vision_try` or `catalog.transcribe_try`, with `via: adopt`) and no `usage_event` row. The VOX-4 try routes still walk the chain. `provider_registry.TRY_JOBS` holds Chat, Image understanding and Speech to text. Image creation, embeddings and speech out have no Try, so adopt refuses them.
- **The Try shows its cost** (owner call 3, PR 2818 review, P2a). A chat Try and a vision Try record `input_tokens`, `output_tokens` and `vendor_cost_usd` on their audit row, as `try_vision` does. The cost is the vendor's own figure, or the profile prices. Each Try in the adopt answer carries `usage` and `vendor_cost_usd`. The answer adds `tries_cost_usd`, the sum of the known costs, and `tries_unpriced`, the count of served Tries with no known cost. An unknown cost is null and never zero. A Speech to text Try records its `seconds`, as the VOX-4 Try does, and its cost stays null. The dry run calls no vendor, so each Try shows the registry `price_hint` in its place.
- **At most 6 Tries in one adopt** (`main._ADOPT_TRIES_MAX`). Each Try is a paid call. Six covers every Try job of every provider today (Anthropic has three models for Chat and Image understanding). A larger pick answers 400 before any declare, and the dry run answers the same 400.
- **Connect answers more than the spec named.** Each model carries `offered` and `why_not`. A curated model that a live list does not show comes back with `status: gone` and `offered: false`, and the screen hides it. `jobs` holds the default switch of each job, and `note` holds the sentence of a provider with no list. A retiring model is never in the list.
- **The adopt body.** Each pick names a registry model, and `tiers` names the tiers to bind. The task of a tier comes from `tier_catalog`. With no `tiers`, a job gets its tier only when it has one registered tier and no working step in the window. Chat has four tiers, so it gets no default. The answer names each skipped job with the reason, and `undo` names each chain it wrote. A model that a live list no longer shows fails its Try, so adopt binds nothing for it.
- **Undo.** The newest set, staged sets included, must carry the date that the adopt wrote, or Undo answers 409. All the named chains change, or none. A chain that had no set before the adopt gets a tombstone.
- **Undo reverts an adopt only** (PR 2818 review, P3a). The date alone names any chain write. So the adopt's `catalog.binding` audit row now carries the `effective_from` it wrote. Undo looks for that row (`store.adopt_wrote_chain`, `via: adopt`). A bind, a fix or an earlier Undo at that date answers 409 with fixed words. They start "The newest change to tier-stt is not an adopt". Other chain writes keep their audit row as it was.
- **The guards.** `catalog_health.pair_refusal` runs H1 to H4 on one pair. The declare runs it after its own checks, and before the database opens, for a job that the jobs table knows (task 2511). Adopt, connect, Undo and the key fix refuse a bad body before the database opens too. A chain write runs it on the steps that the write ADDS. A step that is on the air already stays. So the operator can still reorder a chain with an old dead step, and the health list names that step. The 400 detail is one sentence with the reason and the fix, because the operator console reads `detail` as text. H8 never refuses, because a key can come after the declare.
- **A task with no jobs-table row is not judged** (PR 2818 review, P2b). `video` and `music` have no row in `JOB_VERBS`, so H1 refused every verb for them. `pair_refusal` now returns no refusal for such a task. The declare, the bind and the chain write call it, so all three accept those tasks again. ⚠️ The health list (`_verb_rules`, MS-1) still gives H1 for a step on such a task. That is open, and this slice does not change it.
- **H6.** `GET /catalog/health` adds `keys`: one entry for each live platform key under an alias, whether a chain uses it or not. An alias that litellm or a handler can call is never moved. A step entry with the H6 reason now says "Move the key to 'sarvam' to fix this".
- **H7.** The registry gives each model a `successor`. The three Gemini 2.5 ids are in the registry as (K) items that retire on 2026-12-01. A retiring step still works, so the window counts it, and a fix keeps it as a working step. When every entry of a chain is H7, the banner says "1 entry on Chat retires soon".
- **BYOK before the write.** An H8 entry carries `byok_orgs`, the count of organizations with their own live key under that exact prefix, and `byok_note`. A chain line carries `byok`. The fix answer and its audit row carry `byok`, the steps the fix moved those customers off.
- **The partial echo.** `_try_provider_text` now removes a masked key (`sk-proj-****abcd`) and any run of text that shares 8 or more characters with a key.
- **The two P3 notes of the MS-1 verifier.** A fix answer and its audit row no longer name a model as removed when the chain keeps it. `test_catalog_health_r8.py` now holds an R8 test of the read side of the unbind race.
- **The older suites.** Their made-up vendors (`test/`, `vendor/`, `e2e<run>/`) fail H2 now. `tests/unit/_customer_console_ladder.py::callable_test_vendors` lets one suite name them as callable for one test.

**Left for MS-3:** the connect panel, the health banner, the H6 button and the BYOK note on screen, and "Advanced". The panel must hide a model with `status: gone`.

#### Owner calls

**ANSWERED 2026-11-09 on task 2458:** the owner approved all six recommendations. So the defaults are as in call 1, adopt prepends, the Try runs with its cost shown, MS-5 stays closed, and "Fix all" needs elevation. Call 6 ran on 2026-11-09, because Opus was available again.

1. **Defaults by job.** The spec proposes Speech to text `sarvam/saaras:v4/translit`, with `assemblyai/universal-3-5-pro/hi,en` second and `groq/whisper-large-v3-turbo` third. Chat and Image understanding use `anthropic/claude-haiku-5-5`. Is that the order the owner wants? *(MS-1, 2026-11-09: the second default is now `assemblyai/universal-3-5-pro/en`, from production evidence. "MS-1 as built" records it.)*
2. **Adopt prepends or replaces.** The spec proposes prepend, with the old steps kept behind. "Replace the chain" is a checkbox. The owner may want replace as the default.
3. **Do the Try calls cost money?** Each adopt spends a few cents. The spec proposes to run them and show the cost before the button. The owner may want an off switch.
4. **Is Sarvam speech out wanted (MS-5)?** If not, the slice stays closed.
5. **Does "Fix all" need an elevation window?** The spec proposes yes, as bind does today.
6. **Opus review.** Run an Opus review of this section after 2026-11-12, before MS-1 starts.

## 6B. CP-11 in detail — credits, keys, and the hop that makes them real

**Written 2026-08-26 on owner directive:** *"The next main task is assigning AI credits and
managing AI API keys through the Operator Console. Ensure all documentation is ready so the
app can sync with the console and access AI features via the configured models."*

**Every path, line number and count below was measured against the tree on 2026-08-26.**
Re-verify at dispatch (R4).

### 6B.1 What of the three already exists — read this first

| The ask | State | Where |
|---|---|---|
| **Assign AI credits from the Operator Console** | ✅ **BUILT, end to end** | `Actions.tsx::CreditsPanel` (`:354`) → `POST /api/operator/credits` → `console.ts::grantCredits` → Console `POST /credits/grant` (`main.py:2608`) → append-only `credit_ledger`. Balance rendered at `page.tsx:229`; `GET /credits/balance` exists; `ActivatePanel` can grant at activation |
| **Manage provider API keys (ours)** | 🔴 **`provider_credential` has zero writers** | **CP-10 slice 1** |
| **Manage organization LLM keys (theirs)** | 🟡 **route exists, no UI** | `POST /keys` (`main.py:2645`, `Operator`-gated, token returned once). `console.ts` has no `issueKey`; there is no keys page. **CP-11 slice 1** |
| **The app actually uses any of it** | 🔴 **nothing calls the Router** | **CP-11 slices 2–3** |

⚠️ **An agent asked to "build AI credit assignment" must stop at row 1.** It is built. The
gap around credits is not the grant — it is that **nothing draws credits down yet**, which
is D57.4 clause 5 and is gated on pricing the card (owner, D19.2) and flipping
`CUSTOMER_CONSOLE_SPEND_GATE` (owner, §6).

### 6B.2 Two credentials called "AI API keys", and they are not the same thing

This is the single most confusable pair in the system, so it is tabulated rather than
described:

| | **Provider key** | **Organization key** |
|---|---|---|
| Whose | **Ours** — the DeepSeek / Anthropic / Groq account | **Theirs** — one per customer organization |
| Table | `provider_credential` (Console) | `llm_api_key` (Console) |
| Looks like | the vendor's own secret | `cc_live_a8f3…` |
| Who mints | nobody yet — **CP-10 s1** | `POST /keys`, `Operator`-gated — **exists** |
| Storage | Fernet ciphertext | **hash only** — the token is returned exactly once and is not recoverable |
| Presented by | the Router, to the vendor | the tenant deployment, to the Router |
| Blast radius if leaked | our whole vendor bill | one organization's AI spend |
| Gate | §6 (e)/(f) | §8 gate 6 / §6 (e) |

⚠️ **And a third, already in the tree, which is neither:** `CUSTOMER_CONSOLE_DEPLOYMENT_KEY`
(`cc_depl_`, capability `{resolve}`) — the box's credential for *asking the registry about
people*. `packages/acb_common/acb_common/settings.py:163-171` argues at length why these
carry deliberately different env names: *"reusing one name for two credentials is how a box
presents the wrong one and gets a 401 nobody can explain."* **CP-11's new setting joins
that file and obeys that rule.**

### 6B.3 The hop, and exactly where it goes

```
BEFORE (today)                          AFTER (CP-11, behind a flag)

agent / Copilot SDK                     agent / Copilot SDK
      │                                       │
      ▼                                       ▼
gateway /v1/chat/completions            gateway /v1/chat/completions
      │  v1_compat.py                         │  v1_compat.py
      │  _ensure_keys_loaded()                ├── flag OFF → unchanged, local litellm
      ▼                                       └── flag ON  → HTTPS + cc_live_ key
litellm.acompletion(...)                            │
      │  tenant-local provider_keys                 ▼
      ▼                                     Console POST /v1/chat/completions
   the vendor                                     │  KeyCaller → organization
                                                  ├─ resolve_tier      → model
                                                  ├─ provider_credential → secret
                                                  ├─ _spend_refusal (if gate on) → 402
                                                  ├─ litellm.acompletion(...)
                                                  └─ record_usage → usage_event
                                                                    + credit_ledger
                                                        │
                                                        ▼
                                                     the vendor
```

**The three things this buys, and each is already a recorded requirement:**

1. **The operator's configuration reaches the product** — a tier re-point changes the next
   call with no tenant deploy (CP-5's acceptance clause).
2. **The call is metered where we can trust it** — D32.1's whole argument for moving the
   meter out of the tenant box: *"a meter the metered party hosts is a suggestion."*
3. **The call carries a tenant.** See 6B.6 — this is the part that surprised us.

### 6B.4 Slices

| # | Slice | Reuse |
|---|---|---|
| **1** | **Operator key issuance UI** — a keys panel on the customer page: mint, list by prefix, revoke. ⚠️ **The token is shown exactly once** and the UI must say so at the moment it is shown, not in a tooltip | `POST /keys` exists; add one `export const issueKey` to `console.ts` beside `grantCredits`, one `proxyToConsole` route, one panel beside `CreditsPanel`. **No new backend** |
| **2** | **The gateway setting + the client** — `customer_console_org_key` in `acb_common.settings`, and one function that POSTs to the Console Router | The naming argument is already written at `settings.py:163-171`. `console_resolve.py` is the existing pattern for an outward Console call with retries and fail-closed semantics — **follow it, do not author a second HTTP client** |
| **3** | **`v1_compat.py` routes through the Router behind `ROUTER_SERVING_ENABLED`** (default OFF — the flag §6 (d) has been waiting for) | The route keeps its request/response translation; only the *destination* changes. ⚠️ Streaming is the sharp edge — see 6B.5 |
| **4** | **The tier-repoint proof** — a test that changes `tier_binding` and asserts the next tenant call gets the new model, with no restart | This is CP-5's acceptance clause, provable for the first time once slice 3 exists |
| **5** | **Per-member caps (CP-7)** — a policy against the org pool, never a sub-wallet; default on exhaustion is **degrade to `tier-fast`**, not block | D32.8 + `member_ai_cap` already exists in the Console schema |

### 6B.5 Four things that will go wrong if they are not decided in the slice

1. **Streaming.** ✅ **ANSWERED, in two slices.** Slice 3 took the second
   option and refused to route a stream, because CP-4b was unbuilt. That kept
   streaming on the local path, where nobody meters it. **CP-4b landed
   2026-08-27**, and **CP-11 slice 5** removed the refusal the same day. A
   stream is now routed and metered like any other call. ⚠️ Do not re-add a
   local-stream arm as a safety measure. A stream on the local path is a
   stream nobody bills, and silently de-streaming a chat UI stays forbidden.
2. **Latency.** One more network hop per call, on the interactive path. Measure it in
   slice 3 and record the number; if the Console is on the same box (D47) it is a
   loopback and the answer is "negligible" — but that is a measurement, not an assumption,
   and it changes the day the Console moves off the box (D47 clause 4).
3. **`_ensure_keys_loaded()`** — `v1_compat.py:18` imports it from `acb_llm.client`. Under
   the flag it must **not** run for Router-served calls: loading tenant-local provider
   keys for a call that will be served by our account is the process-global injection
   (§6 (f)) doing work it does not need to do.
4. **The `X-CC-*` attribution headers.** `X-CC-Member` / `X-CC-Agent` / `X-CC-Module` /
   `X-CC-Run` are the Console's wire identifiers (CP-5's disambiguation note). They are
   what makes `usage_event` answer *"which member burned this"*. **Populating them is
   slice 3's job**, not a later nicety — an unattributed usage row cannot become a
   per-member cap (CP-7) or a usage statement (SC-4f).

### 6B.6 The dividend that changes an owner-gated item

`work_plan.md` §6 (f) records, as an H4 finding: *"the live `/v1/chat/completions` path
CANNOT be tenant-threaded — `require_llm_api_auth` is a pure token check binding no
identity (`current_tenant()` None by construction)."*

**Routing outward inverts that.** The `cc_live_` key **is** the organization identity, and
`KeyCaller` resolves it Console-side, so a Router-served call knows its tenant where the
local call cannot.

⚠️ **This does not close §6 (f), and claiming it does would be wrong.** The local path
survives (BYOK, flag-off, Console-unreachable), and `configure_litellm`'s process-global
injection is untouched. What changes is narrower and worth having: **the path we serve
production traffic on stops being the one that cannot name its tenant.** Recorded here so
the two statements are not read as contradicting each other.

🆕 **2026-11-22 (task 625):** task 625 removed `configure_litellm`, and the local path
takes its key per call (D58.2). With BYOK off, that key is the platform key. With BYOK
on, it is the bound organization's stored key. §6 (f) stays open, because the `/v1` door
still binds no tenant (task 569).

🆕 **2026-11-30 (task 4382, H-43b):** the first-boot seed is gone. It copied the
operator's env keys into the store of the sole organization. With BYOK on, that copy
won over a rotated platform key. The Models page also showed a key that the
organization never brought. `provider_key` keeps a miss for
60 s per `(org, provider)`. Fences: `tests/unit/test_llm_call_credentials.py` and
`tests/unit/test_provider_key_r8.py`.

### 6B.7 Failure semantics — decided now (D57.7)

> **A Router call that fails because the Console is unreachable FAILS. It does not fall
> back to the local litellm path.**

A silent fallback would serve traffic on tenant-local keys, at tenant-local models,
**unmetered** — and nobody would learn it happened. That is the "four deploys reported
success while shipping nothing" shape applied to billing.

⚠️ **BYOK is not a fallback and must not be implemented as one.** A BYOK organization is
routed to its own credential **by configuration** (`provider_credential` with a non-NULL
`organization_id`, which `router.py:165` already prefers), deliberately — not by a failure
path. The two must not share code, or the first outage silently reclassifies every
customer as BYOK.

**Flag-off is a supported state, not a degraded one.** With `ROUTER_SERVING_ENABLED` unset
the deployment behaves byte-identically to today, which is what makes slice 3 safe to
merge before the owner is ready to flip anything.

### 6B.8 Verification

```bash
# Console router + credits, R8 against a real Postgres
uv run pytest tests/unit/test_customer_console_router.py \
              tests/unit/test_customer_console_credits.py -q

# The flag must be OFF by default and byte-identical when off
uv run pytest tests/unit/test_v1_router_serving.py -q     # created with slice 3

# Operator console
cd workbench/operator_console && npx tsc --noEmit && npx vitest run

# The unpriced fence still passes — CP-11 serves calls; it does not price them
uv run pytest tests/unit/test_customer_console_sql.py \
              -k test_the_rate_card_ships_unpriced -q
```

⚠️ Never run `tests/unit/` as a bare directory (CLAUDE.md §6) — name the files.

## 7. Verification

```bash
# Customer Console. ⚠️ These need a REAL Postgres or they SKIP THEMSELVES (R8) —
# a skipped R8 test proves nothing:
#   export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1/cc_platform
uv run pytest tests/unit/test_customer_console_seats.py tests/unit/test_customer_console_credits.py \
              tests/unit/test_customer_console_keys.py tests/unit/test_customer_console_sql.py \
              tests/unit/test_customer_console_api.py tests/unit/test_customer_console_key_auth.py \
              tests/unit/test_customer_console_router.py tests/unit/test_customer_console_lifecycle.py \
              tests/unit/test_customer_console_resolve.py \
              tests/unit/test_customer_console_payments.py \
              tests/unit/test_customer_console_operator_list.py \
              tests/unit/test_customer_console_member_write.py \
              tests/unit/test_console_domain_join_r8.py \
              tests/unit/test_console_domain_join.py \
              tests/unit/test_customer_console_seat_overview.py \
              tests/unit/test_customer_console_tasks.py \
              tests/unit/test_customer_console_catalog.py \
              tests/unit/test_customer_console_decide.py \
              tests/unit/test_customer_console_billing_reads.py \
              tests/unit/test_customer_console_billing_checkout.py \n              tests/unit/test_customer_console_aroh_app.py
# The `_aroh_app.py` line is CP-APP (task 1105, 2026-10-30): the Aroh app and
# "Connect Aroh", with its `pr-check.yml` entry.
# The `_billing_reads.py` line is H-152's billing suite, added 2026-09-28 in
# the PR that created it. It proves each `billing_read` door answers what its
# organization-key twin answers, and that org A never reads org B.
# The `_billing_checkout.py` line is its checkout twin, on `billing_purchase`.
# The `_decide.py` line is CP-13a's suite (§6A.14), added 2026-09-23 in the PR
# that created it, with its `pr-check.yml` entry.
# ⚠️ The `_tasks.py` and `_catalog.py` lines joined this block on 2026-08-30.
# `pr-check.yml:345-346` had run both since CP-10 slice 2, and this hand-list
# did not name them — so the workflow and the spec disagreed. §6A.10a clause 8
# owns the pair, and §6A.10b's fences read the second one.
# ⚠️ The `_seat_overview.py` line is CP-2h slice 1's suite (the D-SEAT-4
# deployment-key seat READ `POST /registry/seats/overview`), added 2026-08-24 IN
# THE PR THAT CREATED IT, with `pr-check.yml`'s skip-guard entry (the hand-list
# went 9 -> 10). It proves the read is byte-identical to `GET /me/seats` +
# `GET /me/members` for the same org (the ONE seat vocabulary, D32.5), that org
# A's actor can never read org B and that a key placed on another box resolves
# nobody here, the `seat_admin` capability gate (a `cc_live_` org key is 401),
# the role gate (an active plain `member` is 403), R11 (`org_slug` is 400, never
# ignored), that a `deleted` org is refused while a `suspended` one can still
# see what it holds, and that the read allocates nothing. It reads this file and
# the workflow and fails if its own name is dropped from either.
# ⚠️ The `_member_write.py` line is CP-2f's suite (the Console member-add door
# `POST /registry/members` and D50.3's `invited -> active` promotion), added
# 2026-08-24 IN THE PR THAT CREATED IT, with `pr-check.yml`'s skip-guard entry
# (the hand-list went 8 -> 9). It proves the `member_admin` capability gate, the
# R11 derivation (no `org_slug`, one byte-identical 403 across the three
# negatives), that an invited member becomes visible to `GET /me/members` AND
# seat-assignable where `_seat_admin_target` previously 404'd, that the invite
# burns no Core seat, that the write is create-only, and that the promotion is
# guarded to `invited` alone. It reads this file and the workflow and fails if
# its own name is dropped from either.
# ⚠️ The `_payments.py` line is CP-9 + SC-4g's suite, added 2026-08-18 IN THE PR
# THAT CREATED IT, together with `pr-check.yml`'s skip-guard entry (the Console
# hand-list went 6 -> 7). It needs no Razorpay account: the seam runs against
# `payments.FakeProvider`, which signs with the REAL HMAC-SHA256 algorithm, so
# only the network is fake. It reads this file and the workflow and fails if
# its own name is dropped from either.
# ⚠️ The `_operator_list.py` line is CP-8 slice 1's suite (the cross-org
# customer list, `GET /orgs`), added 2026-08-22 IN THE PR THAT CREATED IT, with
# `pr-check.yml`'s skip-guard entry (the hand-list went 7 -> 8). It proves the
# read is Operator-only (a cc_live_ customer key is 401), that its seat grid is
# byte-identical to `GET /billing/summary`'s (the ONE seat vocabulary), and that
# MRR is paise and zero unless the subscription is active. It reads this file
# and the workflow and fails if its own name is dropped from either.

# CP-2b DEPLOYMENT half (added 2026-08-18 with the B3 answer, §6(i);
# the VARIABLE NAME corrected the same day with the B-a answer).
# ⚠️ A SECOND, DIFFERENT database: the tenant one, on an image that HAS pgvector
# (infra/postgres/01_schema.sql:5-6 needs uuid-ossp AND vector). The suite builds
# its schema from infra/postgres/ via tests/unit/_tenant_ladder.py and gates on
# TENANT_LADDER_DATABASE_URL *as pytest was launched with it* (the snapshot line
# beside tests/conftest.py:16).
#
# ⚠️⚠️ THIS EXPORT IS NOT `DATABASE_URL`, AND THE TWO MUST NOT BE MERGED.
# Setting DATABASE_URL for a `tests/unit/` run arms test_tenant_coverage.py's two
# DB-gated tests (:208-238, :241-258), which fail by construction against a
# freshly-replayed ladder: one demands FORCE-RLS policies that live only in
# infra/postgres/generated/04_policies.sql (never replayed — that file's own
# header, :19-22), the other demands a non-superuser app role. Both are
# WS-29 MT-1b/MT-1c's gates, not CP-2b's. See §6(i)(2).
#   export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1/acb_tenant
uv run pytest tests/unit/test_deployment_resolve_cache.py

# CP-2c slice 2 — the self-serve signup route + the Console-provision client
# (added 2026-08-20 IN THE PR THAT CREATED IT, together with pr-check.yml's
# skip-guard entry). ⚠️ Needs BOTH databases: the tenant ladder (the two-org
# classification + the step-1 backstop writes-nothing) and the Console ladder
# (GST lands on the org row; the deployment-key arm is idempotent on the slug).
# The route unit tests take neither (fakes) and always run; a DB-gated class
# skips with the standard message, which pr-check's two greps catch.
#   export CUSTOMER_CONSOLE_DATABASE_URL=postgresql+psycopg://cc:cc@127.0.0.1/cc_platform
#   export TENANT_LADDER_DATABASE_URL=postgresql+psycopg://acb:acb@127.0.0.1/acb_tenant
uv run pytest tests/unit/test_signup_provision_route.py -rs

# CP-2b's structural fences. Deliberately NEED NO DATABASE, so they must never
# move into the suite above — folded in, they would skip with it, which is the
# CP-3 disarmed-gate failure this ticket is built to avoid.
# test_signin_resolve_route.py is the ROUTE's own suite (finding F5's fence, a
# P0): it opens no session on purpose, and it is the only thing in the tree that
# tests POST /signin/resolve at all:
uv run pytest tests/unit/test_console_dependency_boundary.py \
              tests/unit/test_signin_resolve_route.py

# The seam and tenancy ratchets this must not regress. ⚠️ test_tenant_coverage.py
# keeps its OWN DSN discipline: its source-level tests always run, and its two
# DB-gated tests answer to DATABASE_URL and SKIP without one — which is what they
# do in CI today and what this ticket leaves untouched. Do not export
# TENANT_LADDER_DATABASE_URL as DATABASE_URL to "make them run": they need a
# database with 04_policies.sql promoted and a non-superuser role, i.e. MT-1b/1c.
uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py

# The LLM choke point (existing suites that MUST stay green through the rework)
uv run pytest tests/unit/test_v1_compat_telemetry.py tests/unit/test_v1_compat_max_tokens.py \
              tests/unit/test_llm_usage_telemetry.py tests/unit/test_model_limits.py \
              tests/unit/test_byok_default.py

# Frontend — carries CP-2b's signIn-callback and refusal-copy fences
# (workbench/control_plane/src/app/signin/signin.test.ts)
cd workbench/control_plane && npx tsc --noEmit && npx vitest run
```

**R8 binds CP-2, CP-2b, CP-3, CP-4b, CP-6 and CP-9 specifically** — their subject is
queries, migrations and predicates, so they are run against a real Postgres before
they are believed. *(CP-9 added 2026-08-18 with the payment seam: its subject is a
CHECK-constrained state machine, a `UNIQUE` idempotency key and a fulfilment
**transaction** — the exact class a hermetic fake agrees with. Its suite
`tests/unit/test_customer_console_payments.py` joins the command block above and
`pr-check.yml`'s hand-maintained skip-guard list **in the PR that creates it**,
as CP-2b's did; that list discovers nothing.)* *(CP-2b and CP-4b added 2026-08-18: both of their done-when
lists already mandate R8 in their own words — CP-2b clause 10 and CP-4b's
metering clause — so this line was simply behind them.)* CP-2b's new suite
`tests/unit/test_customer_console_resolve.py` joined the command block **in the
PR that created it**, together with `pr-check.yml`'s skip-guard entry.
⚠️ **CP-2b binds R8 against TWO databases, and the second one does not exist in
the `test` job yet** *(recorded 2026-08-18 with the B3 answer; the variable name
and the image corrected the same day with B-a/B-b)*. The Console half runs on
`CUSTOMER_CONSOLE_DATABASE_URL`; the deployment half's projection, `resolved_at`
clock, `registry_status` and `registry_capabilities` columns live in the
**tenant** database and answer to **`TENANT_LADDER_DATABASE_URL`** —
deliberately **not** `DATABASE_URL`, because `pr-check.yml:157` runs the whole
`tests/unit/` directory and `DATABASE_URL` there would arm
`test_tenant_coverage.py`'s two DB-gated tests, which fail by construction on a
freshly-replayed ladder (§6(i)(2) names both and why each is WS-29's problem).
`pr-check.yml`'s `test` job provisions one Postgres service (`:113`, image
`postgres:16`) and exports one DSN (`:127`). A tenant-side R8 suite merged
before the second service exists would skip in CI and report green. The build
slice adds the service — on **`pgvector/pgvector:pg16`**, because
`infra/postgres/01_schema.sql:5-6` needs the `vector` extension and the
`migrations` job (`:235-291`) already uses that image for the same file — the
DSN, the reachability assertion and the skip-guard entry **in the same PR as the
suite**; clause 10 mandates it.
**R1: migration numbers are taken at build time** — list the owning directory
(`infra/customer_console/` for a Customer Console migration, `infra/postgres/`
for a tenant one) and re-check at merge. *(The absolute that stood here, "highest
on disk at authoring was 170", was stale within days and is exactly the citation
class R1 exists to stop; corrected to the procedure 2026-08-18.)*

## 8. Gate labels

**🟢 AGENT-SAFE — all of §6.** Building every table, endpoint, fence and console
surface, against fixtures.

**🔴 OWNER-GATE — refuse by name, build the thing and hand it over:**
1. **Splitting `GATEWAY_INTERNAL_TOKEN` from `LITELLM_MASTER_KEY`** (§4.3) — a
   credential rotation via redeploy. Existing gate, work_plan §6.
2. **Deploying the Customer Console anywhere**, and any VPS reach.
3. **Live Razorpay credentials**, and any real payment configuration — **CP-9**
   *(re-pointed 2026-08-18: this gate said CP-8, which is the Operator Console)*.
   ⚠️ **Extended the same day: CREATING the Razorpay account is owner-side even
   in TEST mode**, and so is writing test-mode keys into CI or any deployment's
   env. Any external commercial account is the owner's act
   (`customer_console_infrastructure.md` §5 item 5, §7). The consequence is
   stated in CP-9 §9.7 rather than left to be discovered: an agent builds the
   whole seam against the fake provider and **cannot** run WS-30 SC-4g clause
   2's test-mode capture rehearsal — it is scripted and handed over.
4. **Editing any live organization's entitlements, seats or credit balance** — same
   gate the Subscription Console's fulfilment already carries.
5. **Flipping CP-4's Router flag ON for a real customer**, and the §5.1 pooled cutover.
   ⚠️ *That flag does not exist in code (CP-4's 2026-08-18 amendment); the gate is
   correct and currently ungrounded — it binds the first caller ticket.*
6. **Issuing a production `cc_live_` key to a real organization.**
7. **Issuing a `cc_depl_` deployment key and setting it in a live deployment's
   env** (CP-2b, added 2026-08-18) — a credential issuance *and* a deployment env
   write. Minting keys against fixtures is AGENT-SAFE; a real one is not.
   **Added 2026-10-30 (CP-APP): the "Connect Aroh" doors under
   `/apps/connection` mint and revoke the Aroh box key from the Operator
   Console.** The owner presses the button: it needs `admin`, an elevation
   window and the typed name `aroh`. An agent tests it against a mock hub and
   never presses it on a live Console.
   **And, extended 2026-08-18 by the F1 repair: setting
   `CUSTOMER_CONSOLE_RESOLVE_ENABLED=true` on a live deployment.** It is the
   Next-side switch that arms the sign-in hop, and turning it on converts every
   Console/gateway outage into a sign-in refusal (by design — §6(g)), so it is
   a deliberate availability trade nobody but the owner may take. *Declaring
   the flag, defaulting it OFF and testing both positions is AGENT-SAFE;
   writing it into a running box is not.*
8. **Setting `SELF_SERVE_SIGNUP_ENABLED=true` on a live deployment, and
   expanding a real deployment key's capability set beyond `{resolve}`**
   (CP-2c, added 2026-08-19 by D46). The flag opens organization creation to
   the public internet; the capability growth is gate 7's issuance class
   applied to a wider credential. Building the flow against fixtures, minting
   `{resolve, provision}` keys in tests, and fencing both flag positions is
   AGENT-SAFE. **Added 2026-12-27 (SGN-4b):** `domain_join` is in this class.
   A name in `deploy/gcp/cc_key.sh` or in `AROH_CAPABILITIES` is a grant too.
   ⚠️ On Aroh the word that the owner added can go away with no signal.
   `cc_key.sh` mints a new key from its own list when sign-up goes off, when
   the live key lacks a word of that list, or when the key file is lost. Each
   join then answers `unavailable`, and the owner adds the word again.
9. **The `decide` vendor account, its live key, and the first real tenant
   content sent to it** (CP-13, added 2026-09-23 by D75). The vendor is
   TypeSafe, directly or through AI/ML API *(widened 2026-09-24 by CP-13h)*.
   Opening either account is gate 3's class, an external commercial account.
   Installing the key is §6.0 B1. Sending tenant content to a new
   sub-processor is a new class. D19.6 promises India-only residency, and
   neither vendor states a region. Setting
   `DECIDE_ENABLED` on a live box is this gate too, and the §3a dev window
   does not open it. Building CP-13 against a test key and made-up data is
   AGENT-SAFE. `work_plan.md` §6.1 WS-31 (i) registers this gate.

*All nine are registered in `work_plan.md` §6 (seven as of 2026-08-18, the
eighth as §6(h) on 2026-08-19, the ninth as §6.1 WS-31 (i) on 2026-09-23). A
gate that lives only in a spec is a gate the dispatch board cannot enforce.*

## 9. Open owner inputs

Everything needed to build §6 is decided. Most of these are commercial and none
blocks a §6 build (6 is an authorization ratification; **7 — the item-(h)
surface transport — is RESOLVED 2026-08-21 to the gateway tier**, below, and now
gates only how WS-30 wires it, not whether):

1. **Seat price for the AI-only shape** — if an organization may buy AI credits
   without Center packages, that SKU is not in D23/D24's ladder. Assumed **no**
   until stated: credits are an add-on to a subscription, not a standalone product.
2. **Trial credits** — how many credits a trial organization starts with, and
   whether they survive conversion to paid.
3. **Auto-top-up default** — §3.3 says it is the default for paid plans; the trigger
   threshold and the top-up amount are unset.
4. **The credit-pack ladder** *(added 2026-08-18 with CP-9)* — WS-30 SC-4a
   assumes "a short ladder of pre-priced packs" and **no such ladder exists
   anywhere**: `plan_catalog.kind` admits only `core|center|addon|bundle`
   (`001_customer_console.sql:144`) and `002_seed_catalog.sql` seeds no pack.
   D19.2 fixes the ₹10 credit **unit**, not a pack price. Pricing the ladder is
   an owner act (§8 gate 4). **This one BLOCKS the pack half of SC-4a** — which
   is why CP-9 §9.1 scopes the launch checkout to the seeded subscription ladder
   and SC-4a's pack clauses are deferred rather than built against a guess.
5. **The Razorpay account itself, test AND live** *(added 2026-08-18)* — §8 gate
   3. Not commercial-only: **it blocks the capture rehearsal**, so it is the one
   item on this list that gates an acceptance clause (SC-4g clause 2) rather
   than a price.
6. **Ratify or overrule the `METERING_EXEMPTION`** *(added 2026-08-18 with
   CP-9's finding F4 — the one item here that is not commercial)*. §9.3(4) says
   **exactly one** edge may be allow-listed; the build needed a **second**, for
   CP-6's pre-existing metering draw on the organization-key Router route
   (`chat_completions → store.record_usage → store.add_credit`, shipped
   2026-08-12), and exempted it **by name** in its own constant with its own
   count-and-contents fence rather than narrowing the fence or growing the list
   the ticket counts. Independent verification judged the deviation **sound and
   minimal** and still recorded it here, because a deviation an agent declares
   is not a rule an agent may change: the owner either ratifies it (and §9.3(4)
   is amended to read "one carve-out plus one named pre-existing exemption") or
   overrules it, in which case the draw moves behind the internal token — which
   is what `/usage/record` had to become after verification minted 100,000
   credits through it. `test_the_metering_exemption_is_still_needed_and_still_that_shape`
   goes red the day the draw moves, so the exemption is deleted rather than
   inherited either way.

   ⚠️ **The exemption grew to TWO ROUTES on 2026-08-31, and the owner has
   still not ratified it.** H-46 built `POST /v1/audio/transcriptions`, and
   §6A.10a clause 4 and clause 10 both send it through `store.record_usage`.
   So the constant now names `chat_completions` and `audio_transcriptions`.
   **This is the same argument on a second door, and it is NOT a third
   argument.** Both routes take a customer key, and our own infrastructure
   decides both amounts. So what the owner ratifies or overrules is the
   RULE, not the count. An amended §9.3(4) should read "one carve-out plus
   the Router's own serving routes". The image endpoint and the speak
   endpoint will each add one more.
7. ✅ **RESOLVED 2026-08-21 (owner call) — the GATEWAY TIER carries the customer
   seat WRITE; the deployment key stays gateway-side.** *(Opened 2026-08-21 with
   WS-31 `ws-31-seat-assign`; not commercial, and it gates the WS-30 "manage
   seats" surface, not the WS-31 backend door — which shipped dark and fully
   fenced regardless.)* Item (h) sites the write on a **deployment-key
   `seat_admin` door** because that is the only customer credential from which the
   Console can itself authorise "admin, not any member" (the org key is *the org*,
   with no member — §6(h) crux). But the deployment key is **fenced out of the
   Next/browser tier by name** (`gateway.test.ts:232` / §6(f): *"read on the
   GATEWAY and never in Next"*), and "manage seats" is a Next billing-settings
   surface — so a browser action cannot present the key.

   **The resolution (option (a), chosen):** route the browser action through the
   **gateway tier**, where the deployment key already lives and already speaks to
   the Console at sign-in resolve. The shape, mirroring the CP-2c signup hop
   (`routes/signup.py`, which already reaches `console_resolve` with a
   session-only identity):
   - the seats panel calls a **Next hop** (`app/api/**`) that forwards the
     assign/release with the **SESSION identity only** — the browser names no org
     and no actor (R11); the hop reaches the gateway through the existing
     BFF-internal bearer seam (`lib/gateway.ts` — `gatewayHeaders` /
     `requireIdentity`, so the internal bearer never travels without an identity),
     and holds **no** deployment key, so `gateway.test.ts:232` stays green;
   - a **gateway seat-admin proxy route** (posture copied from `routes/signup.py`:
     BFF-internal bearer, NOT in `PUBLIC_ROUTES`, session email via
     `get_current_user` which labels and never binds) attaches the **deployment
     key** (which must carry `seat_admin`) and the **acting `actor_email` = the
     authenticated session email**, then calls the Console `POST /registry/seats`
     (+ `/registry/seats/release`) through the **one** Console client
     (`acb_auth/console_resolve.py` — no second gateway→Console client, root
     `CLAUDE.md` §5);
   - the **admin gate stays CONSOLE-side**: `_seat_admin_for_deployment`
     (`main.py:1509`) derives the org from `deployment_visible_orgs(deployment_id,
     actor_email)` and refuses any `actor_email` that is not an **active
     owner/admin** in that org's `org_membership` — so the gateway is a thin
     authenticated proxy that supplies the credential and the acting identity, and
     the money-adjacent authorisation lands where it always did.

   **The rejected alternative — option (b), a dedicated member-authenticated
   Console credential** (a real new auth primitive, entangled with the
   still-unbuilt invite/sign-in leg, so a browser→Next→Console write could carry a
   trusted member identity). Rejected as the default because it funds a **new
   credential and its issuance/rotation surface** to obtain an actor identity the
   gateway tier already holds for free at sign-in resolve — the deployment key is
   already the credential that resolves a *member*, and reusing it costs no new
   auth primitive. It remains the owner's fallback if the gateway is ever to be
   removed from the seat-write path. The earlier **third** option — an org-key
   `POST /me/seats` write with the admin gate pushed entirely into Next — stays
   recorded in §6(h) and rejected there: it needs a fourth carve-out to CP-3's
   org-key entitlement fence (the `METERING_EXEMPTION` shape of ratification, §9
   residual 6) and it cannot enforce the admin axis console-side at all.

   **Inherited residual, stated not hidden** (the same one `routes/signin.py` and
   `routes/signup.py` carry): a holder of the **internal token alone** can assert
   any `X-User-Email`, so it can drive a seat write for an arbitrary `actor_email`
   using this box's deployment key. It is **narrower** here than at sign-in,
   because the Console's own admin gate admits only an `actor_email` that is an
   active owner/admin of a placed org — the attacker can act as a real admin, not
   mint one — and the write is capped and idempotent. Narrowed further by §4.3's
   `GATEWAY_INTERNAL_TOKEN` / `LITELLM_MASTER_KEY` split (§8 gate 1). Accepted and
   recorded, unchanged by this resolution.

   The transport clause, its two-slice split (slice 1 = the gateway proxy + Next
   hop; slice 2 = the assign/release UI), the concrete transport done-whens and
   the named R7 fences live in **`subscription_console.md` SC-2**. **What stays
   OWNER-GATE and is NOT unlocked by this call:** granting `seat_admin` to the
   REAL gateway deployment key (§8 gate 8's capability-growth class), setting the
   deployment key/URL in a live env (§8 gate 7), the live seat write against a
   real customer org (§8 gate 4), and deploying the Console (§8 gate 2). BUILDING
   the transport against a **test** `seat_admin` key / fixtures, dark by
   construction, is AGENT-SAFE.
8. **Three answers for the `decide` task** *(added 2026-09-23 with CP-13,
   D75)*. None of them blocks CP-13a to CP-13d against a test key.
   - **Residency.** D19.6 promises India-only data at launch. TypeSafe states
     no region. Choose one: amend D19.6 for AI sub-processors, get a region
     and zero retention in writing from TypeSafe, or keep `decide` off real
     tenant content. This one BLOCKS every real-tenant call, the chat tool
     included. *(Widened 2026-09-24 by CP-13h.)* A call on `native_aimlapi`
     passes through AI/ML API first, and then TypeSafe. So the answer must
     cover BOTH sub-processors. A region in writing from TypeSafe alone does
     not open the reseller path.
   - **The price of `(tier-decide, decide)`.** It is H-42's act, with one new
     fact. At USD 0.042 for each million input tokens, the charge is almost
     all margin floor (`credit_pricing.md` §5.4 `MIN_CHARGE`). Decide whether
     a decision draws credits at all, or is absorbed like `embed` (G-4).
   - **The `METERING_EXEMPTION`, item 6 above.** `/v1/decide` meters through
     `store.record_usage` as the other doors do. It is the same rule on one
     more door, and not a new argument.

## 10. References

**Binding:** `saas_multitenancy.md` (§0.9.2 the plane definitions · §3 metering,
now amended by D32.1 · §4 billing · §5.1 silo phasing · §6 blockers) ·
`work_plan.md` §1 (R1–R8) and §3 (D15, D19, D22, D23, D24, **D32**) ·
`subscription_console.md` (WS-30 — the customer-facing client of this service) ·
`department_centers.md` Phase E (WS-16 — per-member caps, same mechanism) ·
`engineering_practice.md` (R6/R7/R8) · `user_management_contract.md` R11/R3.

**Code anchors, verified 2026-08-12** — re-verify at dispatch, never trust from
authoring time: `apps/services/gateway/gateway/routes/v1_compat.py:417`
(`_handle_chat_completions`), `:168` (`_fit_context_window`), `:56`
(`_clamp_max_tokens`) · `packages/acb_llm/acb_llm/client.py:86` (`_TIER_ALIAS_MAP`),
`:517` (`_compute_cost`), `:552` (`_emit_usage`) ·
`apps/services/orchestrator/orchestrator/_model_resolution.py:35`
(`_byok_default_model`) · `packages/acb_llm/acb_llm/key_store.py` (`ProviderKeyStore`,
already `(organization_id, provider)`) · `packages/acb_auth/acb_auth/deps.py`
(`require_llm_api_auth` — the box-wide token CP-3 replaces) ·
`infra/postgres/159_control_plane.sql` (the projection target).
