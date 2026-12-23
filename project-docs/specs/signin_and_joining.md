# Sign-in and joining: a person signs in and lands in the right company (WS-SGN)

**Status: PROPOSED, 2026-12-23. No slice is built. Verified against code on
2026-12-23, at `origin/main` `880e935bcd`.** Ishaan asked for this plan on
2026-12-23 (task 6610), after a live Aroh customer could not get in (task
6592). §6 holds five questions that wait for an answer. A slice that depends
on a question does not start before its answer.

**What this spec owns.** What happens between "Continue with Google" and the
first screen of the right company. It owns the landing decision, join by
domain, the seat rule at the join, and what an operator may do to a member.
It applies to Metorite and to Aroh with one code path.

**What it does not own.** It cites these specs and adds nothing to them.

| Topic | Owner |
|---|---|
| One person in many companies, the session claim, the signup screen | `seat_plans.md` §8a (PLN-26 to PLN-29), `saas_multitenancy.md` MT-1k |
| The Console registry, the resolve, the signup form, the seat counts | `customer_console.md` (CP-2a to CP-2j) |
| The first hour after the landing | `onboarding.md` |
| The invite runbook and the request queue | `colleague_onboarding.md` §2 and §6 |
| Who a platform operator is | `operator_identity_and_access.md` |
| The identity rules of every app | `user_management_contract.md` |

**The intent page** is `research/signin_2026-12/README.md` (D265). The vendor
research with its sources is `research/signin_2026-12/vendors.md`.

---

## 1. Scope and non-goals

**In scope.**

1. One landing decision at sign-in, the same on each deployment.
2. Join by email domain, with a proof from the identity provider.
3. An invite for a person with another domain (D50 stays).
4. Five seats for each new company, and a clear state at the seat limit.
5. A customer that an operator makes: the owner and the colleagues get in with no operator act on a member.
6. A paused or removed member sees a true screen.
7. The account key of a person (the provider's own id), as a later rung.

**Non-goals.**

1. No change of production data. No backfill, no reseed, no delete, no move of an org. Each slice changes code and adds schema only.
2. No domain row for a company that exists today. Its owner turns the join on in Settings, as a product act.
3. No SAML, and no SCIM. §8 names SCIM as a later rung.
4. No change to staff sign-in on the operator console (D64, D70, D71).
5. No subdomain per company (D51).
6. No accept token in a mail (D50.1).
7. No second member writer, no second Console client, no second session idiom.

---

## 2. What other products do

`research/signin_2026-12/vendors.md` holds the detail and the source pages.
The plan relies on these facts.

| Fact | Source | Where the plan uses it |
|---|---|---|
| Slack and Notion let a person with an approved domain join. Notion gives the member role | Slack and Notion help pages | §3.2, the role of a joiner |
| Notion accepts a domain when a member already has an address of it. DNS proof is for SAML only | Notion help | §4.2, the first claim |
| Atlassian and Notion bind one proved domain to one organization | Vendor help | §3.6 |
| Atlassian refuses a public mail domain | Atlassian support | §3.7 |
| Google: key an account on `sub`. Only `hd` proves a Workspace account | Google OpenID Connect | §4.3, §8 rung 4 |
| Microsoft: key an account on `tid` and `oid`. Never authorize on `email`. `xms_edov` proves the domain | Microsoft Entra | §4.3, §8 rung 4 |
| Auth.js does not link accounts by address by default | Auth.js | §4.3 |
| Linear invites a guest by hand, also with SCIM | Linear docs | §3.3 |
| No vendor page states what happens at the seat limit | The research note, §2 | §3.2. The rule is our own (D-SEAT-2) |

SCIM lets a company directory make, change and remove members. It needs SAML
first. It is rung 7.

---

## 3. The target flows

One rule holds in each flow: **the server decides where a person lands, from
the verified sign-in only.** No screen asks the person to say which company
they belong to, and no request field names an org (R11).

### 3.0 The landing decision

After the identity provider answers, the gateway returns one landing. It tests
these cases in this order and stops at the first match.

| # | The person | The landing |
|---|---|---|
| 1 | Holds one active membership | The company opens |
| 2 | Holds an invited membership | The membership becomes active (D50.3). The company opens |
| 3 | Holds a suspended membership | The paused screen (§3.5) |
| 4 | Holds a removed membership, and no other | The removed screen (§3.5) |
| 5 | Proved an address at a domain that one company claimed, with the join on | The person becomes a member (§3.2). The company opens |
| 6 | The same as 5, and the company has no free seat | The person becomes a member and sees the waiting card (§3.2) |
| 7 | No match, and signup is open | The new company form (§3.1) |
| 8 | No match, and signup is closed | The no-company screen of `navigation_shell.md` (task 6025) |

Several active memberships follow `seat_plans.md` §8a.6: the default company
opens, else the last used one. That needs PLN-26 and PLN-27. Until they land,
the tenant plane holds one person row for each address, so case 5 never runs
for a person of case 1.

### 3.1 The founder of a new company

1. Priya opens the sign-in page and presses **Continue with Google**.
2. The landing is case 7. She sees "Create your company", with her address shown.
3. She types the company name. The form keeps today's fields (CP-2c).
4. The company gets **5 seats**, and Priya holds the first one, as the owner.
5. Her address is `priya@acmelabs.com`, and `acmelabs.com` is not a public mail domain. So the company claims the domain. The form says: "Anyone who signs in with an @acmelabs.com address joins Acme Labs as a member." One switch turns it off. §6 question 1 decides the default of that switch.
6. She lands in My Day, and onboarding starts (`onboarding.md` §4).

A founder with `priya@gmail.com` gets the same flow with no domain line.

### 3.2 A colleague with the company domain

1. Arjun opens the sign-in page and presses **Continue with Google**, as `arjun@acmelabs.com`.
2. The landing is case 5. Nobody invited him, and nobody approves him.
3. He becomes a member with the **member** role, never admin or owner.
4. He takes a seat, and the company opens. A short line says "You joined Acme Labs, because you signed in with an @acmelabs.com address."
5. Each owner and admin gets one notice: "Arjun joined by the company domain." The Members list marks the row "Joined by domain". An admin can remove him there.

**At the seat limit (case 6).** The sixth person still becomes a member, and
sees one card: "Acme Labs has no free seat. We told your admin." The card
holds no app around it. Each owner and admin sees "1 person waits for a seat",
with **Add seats** and **Free a seat**.

When a seat is free, the person who waited longest gets it, and the company
opens at their next request. Nobody buys a seat by code (D19.3). This is
D-SEAT-2 of `customer_console.md` CP-2h.

### 3.3 A colleague with another domain

1. Priya invites `meera@partnerfirm.com` from Settings.
2. Meera gets a notification mail with a link to the sign-in page. The mail holds no token (D50.1).
3. Meera signs in with that address. The landing is case 2, and the company opens.
4. A person with another domain and no invite gets case 7 or 8. They never see that Acme Labs exists.

### 3.4 A customer that an operator makes

1. An operator opens the operator console and makes the customer: name, slug, the owner's address, the deployment. The seat field starts at 5.
2. One act writes the Console org and the company in the app. The owner is an invited member with the owner role. The company claims the owner's domain, by the rule of §3.1 step 5.
3. The owner signs in. The landing is case 2.
4. Each colleague signs in. The landing is case 5.
5. **The operator makes no member.** The customer page shows who joined and who waits, read-only. It holds no "Assign seat to a person" and no "Make owner" (§6 question 4).

### 3.5 A paused or removed member

| The state | What the person sees | What the person can do |
|---|---|---|
| Suspended | "Your access to Acme Labs is paused. Ask an admin of Acme Labs." | Sign in with another address. Sign out |
| Removed | "You are no longer a member of Acme Labs." | The same, and "Create a new company" when signup is open |

- Neither screen says "Create my company" as its first act, and neither says "I was invited".
- The domain never brings a suspended or removed person back. Only an admin does, with the acts of today.
- A removed person loses the app within 60 seconds on each open session. Today that holds in one process only (§5, G14). Rung 7 closes it.

### 3.6 A person whose domain matches two companies

A domain belongs to **one** company at a time. The database refuses a second
claim. So case 5 has at most one match.

- The first company that claims a domain holds it. A later founder with the same domain makes a company with no domain line, and sees: "Another company already uses @acmelabs.com. Ask its admin for an invite, or go on with your own company."
- That line is shown only to a person who proved an address at that domain. It names no company.
- A real admin who wants the domain back proves it by DNS. That is rung 6.
- A person who holds memberships in two companies is the case of `seat_plans.md` §8a.6, not of this section.

### 3.7 A public mail domain

- `gmail.com`, `outlook.com`, `yahoo.com` and the rest of the list never claim a company, and never match one.
- The list has one home in code (today `_PUBLIC_MAIL_DOMAINS`, `packages/acb_auth/acb_auth/access.py:509`). A claim and a match both read it.
- A second guard needs no list. A Google account of a consumer has no `hd`, and a personal Microsoft account has the consumer tenant id. Strict proof (§4.3) refuses both.
- A person with a public address joins a company by invite only (§3.3).

---

## 4. The design

### 4.1 One landing seam

- **One function decides.** `resolve_landing` in `packages/acb_auth/acb_auth/`, called only from `POST /signin/resolve` (`apps/services/gateway/gateway/routes/signin.py`). It returns one of the eight cases of §3.0.
- **The control plane always calls it.** Today `auth.ts:368` skips the call when `CUSTOMER_CONSOLE_RESOLVE_ENABLED` is not `true`. A new deployment flag, `SIGNIN_LANDING_ENABLED`, makes the call on each sign-in. It is OFF by default.
- **The tenant half does not need the Console.** Cases 1 to 4 read the tenant plane. So an invited person gets in on a box whose Console resolve is off.
- **The Console half keeps its client.** Seats and the registry mirror go through `acb_auth/console_resolve.py` only.
- **One alias function.** Today only three operator doors read `GATEWAY_OPERATOR_ORG_ALIASES` (`routes/operator.py:241-294`). The landing, the bootstrap sweep and the doors call one shared function, so a Console slug maps to one tenant org on each path.
- **`GET /auth/me` returns the state.** A new field `membership_state` holds `none`, `invited`, `suspended`, `removed` or `waiting_seat`. `AccessGate` picks the screen from it. `no_membership` stays for old clients (R6).

### 4.2 The domain claim

- **One table in the tenant plane**, `organization_domain`. It holds the org, the domain in lower case, the join mode (`auto` or `off`) and the proof (`founder_address` or `dns`). It also holds who set the row, and when.
- **A unique index on the domain** gives "one domain, one company".
- **RLS binds it** like each tenant table (R5a). The landing runs before a tenant is bound, so it reads through one fenced `SECURITY DEFINER` function. That function takes a domain and returns an org id and the join mode, and nothing else. D264 is the model.
- **The old column stays.** `organization.domain` (`infra/postgres/130_org_access_control.sql:41`) is read today by `_organization_for_email` (`access.py:521`). That reader moves to the new table. The column is dropped in a later release (R6).
- **Who may claim.** An owner claims only the domain of the address that the owner signed in with. The server takes it from the session, never from a field (R3). A public domain is refused. A claimed domain is refused.
- **Settings → Organisation** gets one control: "Who can join", with the domain, the switch, and the list of people who joined by domain.

### 4.3 The proof of an address

The control plane sends the gateway the claims of the signed ID token: the
provider, `email_verified`, `hd`, `tid`, `xms_edov` and the provider's own id.
They come from the provider's token inside the `signIn` callback, never from
the browser. The gateway decides.

| Proof mode | Google | Microsoft | Email code |
|---|---|---|---|
| `verified_address` | `email_verified` is true | `xms_edov` is true | The code matched |
| `directory` | `hd` equals the domain | `xms_edov` is true, and `tid` is not the consumer tenant | Never |

- The mode is a setting of each company. §6 question 2 decides the default.
- Microsoft sign-in asks for `xms_edov` in each mode. An `email` claim without it never joins a company (the nOAuth attack).
- `allowDangerousEmailAccountLinking` stays unset.
- Rung 4 stores the provider's own id (`sub`, or `tid` with `oid`) for each person, and refuses an address that arrives under a new id.

### 4.4 The member write

- **`provision_member` writes the member** (`apps/services/gateway/gateway/routes/admin/_common.py:712`), with status `active` and the role `member`. The landing adds one caller. It adds no writer.
- **A guard in the SQL.** The join runs only when the person holds no row in that org. A `suspended` or `removed` row is never changed. `provision_member` already refuses `removed` to `active` (`_common.py:642-649`).
- **The Console mirror** uses `invite_member_on_console`, then the resolve allocates the Core seat, as for an invite (D50.2, D32.5).
- **A record.** Each join writes one audit row with the proof mode, the provider and the domain. It holds no token.
- **A rule that an admin set.** `building_blocks.md` §4.9 says a member write always asks. Here the owner of the company set a standing rule, and the join carries it out with the lowest role. §6 question 5 asks the owner of Metorite to record that exception.

### 4.5 Seats

- **Five seats for each new company**, on both arms. Today the defaults are 1 (`settings.py:1264`), 1 (`customer_console/main.py:505`), 25 on Aroh (`deploy/gcp/env/app.env.template:148-150`) and 5 in the operator form (`NewCustomer.tsx:56`).
- **A company that exists keeps its count.** No slice writes a grant for it.
- **The hard cap stays (D19.3).** At the limit the Console answers 409, and the landing returns case 6. No code buys a seat.
- **The waiting card** builds the open slices of CP-2h (D-SEAT-1, D-SEAT-2, D-SEAT-5). This spec adds the join by domain as one more source of a waiting person.

### 4.6 The operator console

- **Create a customer writes both planes.** Task 6592 builds the gateway door `POST /internal/operator/organizations/{slug}/provision`, over `provision_local_organization`. SGN-8 calls it from the create act, so nothing waits for the sweep. The sweep stays as the repair.
- **The Console provision gets two checks** that it lacks (`customer_console/main.py:5827-6039`): it refuses a `deleted` or `cancelled` org, and it seats the owner through `decide_assignment`.
- **The hand doors go OFF.** `member_add` and `member_make_owner` become opt-in acts that no deployment names. Assign seat stops adding a member. The code stays for one release as a repair path, then a later slice removes it.
- **A named operator for each act.** On Aroh each operator act uses the shared break-glass token, which has no rank (`customer_console/auth.py:492-518`). SGN-10 turns on operator identity there, so purge can be on with a rank check.

### 4.7 Both products, one path

Aroh is a brand layer (Ishaan, 2026-12-12). The landing, the domain claim and
the seat rule hold no `BRAND` test. `arohLook()` changes the skin of the
screens only. The fence of task 6217 covers a new fork.

---

## 5. The gaps against today's code

Each anchor was read at `880e935bcd` on 2026-12-23. Check each one again at
dispatch. Paths: `cp/` is `workbench/control_plane/src/`, `gw/` is
`apps/services/gateway/gateway/`, `cc/` is
`apps/services/customer_console/customer_console/`, `auth/` is
`packages/acb_auth/acb_auth/`.

| # | Today | Anchor | The target | Slice |
|---|---|---|---|---|
| G1 | The sign-in callback skips the resolve when its flag is off. Aroh sets it to `false` | `cp/auth.ts:368`, `deploy/gcp/env/workbench.env.local.template:54` | Each sign-in gets a landing | SGN-1 |
| G2 | One call site promotes an invited member, after a Console admit only | `gw/routes/signin.py:128-145`, `auth/access.py:1151-1160` | The tenant half runs with no Console | SGN-1 |
| G3 | The identity leg reads active rows only. An invited, suspended or removed person reads as "no company" | `auth/access.py:1487-1497`, `gw/routes/admin/me.py:365-370` | `/auth/me` returns `membership_state` | SGN-2 |
| G4 | The no-company screen offers "Create my company" and "I was invited" to each of those people | `cp/components/onboarding/NoMembership.tsx:450`, `:532`, `cp/components/AccessGate.tsx:67-75` | One true screen for each state | SGN-2 |
| G5 | At the seat limit the person reads "Ask your admin for an invite" | `auth/console_resolve.py:2551-2571`, `cp/app/signin/errorCopy.ts:86-87` | The waiting card | SGN-2, SGN-7 |
| G6 | The Console resolve does not read the membership status. It admits a removed member | `cc/store.py:2499-2503`, `cc/main.py:6786-6818` | The landing reads the status first | SGN-1 |
| G7 | No code reads `hd` or `tid`. The one domain reader files a request and makes no member | `auth/access.py:483-487`, `:521-562` | Join by domain | SGN-3, SGN-4 |
| G8 | `organization.domain` is plain text, with no proof. Signup and the sweep never set it | `infra/postgres/130_org_access_control.sql:41`, `packages/acb_common/acb_common/provisioning.py:172` | `organization_domain`, set at creation | SGN-3, SGN-5 |
| G9 | The session token keeps the address and the provider only | `cp/auth.ts:444-457` | The claims reach the gateway, and rung 4 stores the key | SGN-4, rung 4 |
| G10 | The Microsoft domain check is off unless a variable is set | `cp/lib/entraEmailVerified.ts:28`, `:58-66` | On for each join | SGN-4 |
| G11 | A new company gets 1 seat (Metorite), 25 (Aroh), or 5 only in the operator form | `packages/acb_common/acb_common/settings.py:1264`, `cc/main.py:505`, `workbench/operator_console/src/app/NewCustomer.tsx:56` | 5 on each path | SGN-6 |
| G12 | The operator create writes the Console only. The sweep makes the org and its owner, later | `workbench/operator_console/src/app/api/operator/provision/route.ts`, `auth/console_resolve.py:1778-1920` | One act, both planes | SGN-8 |
| G13 | The Console provision has no lifecycle check and no cap check for the owner | `cc/main.py:6033-6039`, `cc/store.py:152-157` | Both checks | SGN-8 |
| G14 | Assign seat on Aroh makes a member by hand. Make owner gives a role by hand | `workbench/operator_console/src/app/api/operator/seats/route.ts:118-171`, `gw/routes/operator.py:611-716`, `:834` | OFF, then removed | SGN-9 |
| G15 | Break-glass has no rank, and on Aroh it is the only operator path | `cc/auth.py:492-518`, `workbench/operator_console/src/lib/makeOwner.ts:80` | A named operator | SGN-10 |
| G16 | A `deleted` org is terminal. Purge is off on Aroh | `cc/lifecycle.py:162-172`, `gw/routes/operator.py:186-205` | Purge with a rank check | SGN-10 |
| G17 | The alias map is read by three operator doors only | `gw/routes/operator.py:241-294`, `auth/console_resolve.py:2066` | One alias function | SGN-1 |
| G18 | One address holds one person row | `infra/postgres/162_app_user_email_case.sql:41-42` | PLN-26 (not this spec) | Rung 5 |
| G19 | More than one company gives the refusal `WorkspaceChooserRequired` | `auth/console_resolve.py:2585-2590` | PLN-27 (not this spec) | Rung 5 |
| G20 | A removal ends the access cache of one process only. The session token is not revoked | `auth/access.py:162`, `gw/routes/admin/members.py:479`, `cp/auth.ts:247` | Each process, within 60 seconds | Rung 7 |
| G21 | The owner bootstrap sets a row to `active` with no guard on the status | `auth/access.py:2156-2190` | A guard to `invited` only | SGN-1 |

**Member writes outside `provision_member` today.** The landing must not add
one. The list at `880e935bcd`: `_BOOTSTRAP_OWNER_SQL` (`auth/access.py:2156`),
`_PROMOTE_APP_USER_SQL` (`auth/access.py:1151`), the status PATCH
(`gw/routes/admin/members.py:411-419`), `remove_member_rows`
(`members.py:571-581`), and the owner insert of
`infra/postgres/201_provision_org_owner_tenancy.sql:126`. SGN-4 adds a fence
that counts them, so a new one fails the test.

---

## 6. The decisions, and five questions

### 6.1 What the plan keeps

| Decision | Its words | The plan |
|---|---|---|
| D12 | "Visibility is private → Center → org, plus ad-hoc groups by invite" | Keep. A joiner gets the member role and no group |
| D15 | "The tenant boundary is a ROW, not a deployment." | Keep. The domain table has RLS, and the lookup is one fenced function |
| D19.3 | "Hard cap: assigning beyond `seats_purchased` is blocked with a buy-more prompt — purchase is always an explicit act." | Keep. The join never buys a seat |
| D32.5 | "a seat is consumed at first successful sign-in resolution, not at invitation" | Keep. The join is a sign-in |
| D50 | "no accept-token, ever." "first sign-in auto-activates an `invited` member, guarded to `invited` ONLY." | Keep. SGN-1 makes D50.3 true on each box |
| D51 | "`app.<domain>` is the only product hostname." "multi-org is a SESSION-CLAIM choice, later." | Keep |
| D64, D70, D71 | Staff sign in through one directory, by the `hd` claim, with a registry mode | Keep. SGN-10 turns the built mode on for Aroh |
| D72 | "Operator elevation is OFF by default. Role alone decides" | Keep |
| D123 item 3 | "Ten users per organization is a soft cap that matches `MAX_TEAM_SIZE`." | Keep. Five is the start, and ten stays the most at signup |
| D152 item 8 | "One person may belong to many organizations, and may create more." | Keep. Rung 5 is PLN-26 to PLN-29 |
| D190.5, D265 | The board holds the state. Each feature has an intent page | Keep |
| D204 point 9 | "The seat tiers are final" | Keep. The five seats are `core` seats, on trial |
| D218 | A dark slice merges on green, and the preview gates the flip | Keep |
| D243 | Ishaan's fleet merges at each tier, and the quality gates stay | Keep |
| D269, D270 | Aroh production releases with no slot. Ishaan approves its deploy acts | Keep. Each Aroh flip names Ishaan |

### 6.2 What the plan proposes to change

Ishaan decides for Aroh. A change that binds Metorite also needs the owner,
Vijay. Each row is one question on task 6610.

| # | The rule of today | The proposal | Who |
|---|---|---|---|
| Q1 | D-OB-7: "Join before create is OFF until an org admin turns it on." `seat_plans.md` §8a.1 rule 7: "The match uses the exact address, never the domain." OB-22 sends a request to a queue | A person who proved an address at a claimed domain joins at once, as a member. For a NEW company the join is ON, and the founder can turn it off on the form. A company that exists keeps it OFF until its owner turns it on | Ishaan for Aroh. Vijay for Metorite |
| Q2 | No rule exists. D70.3 warns, for staff: "a domain match alone admits anybody who receives mail at a staff domain." | The default proof mode is `verified_address`. A company can choose `directory`. The reason: a customer org is one tenant, the role is member, and many small companies hold no Google Workspace | Ishaan for Aroh. Vijay for Metorite |
| Q3 | CP-2c: "The self-serve seat bound is TEN." Metorite starts a signup with 1 seat, and Aroh with 25 (task 6341) | Each new company starts with 5 seats, on both products and both arms. At the limit, D-SEAT-2: the person joins and waits for a seat | Ishaan for Aroh. Vijay for Metorite |
| Q4 | Tasks 6348 and 6438: an operator assigns a seat that makes a member, and makes an owner. `launch_surface.md` §7: "we are not adding a door that creates people inside a customer's organization." | After rung 3 proves the flow, both doors go OFF on each deployment, and a later slice removes them | Ishaan |
| Q5 | `building_blocks.md` §4.9: a member or role write is one of "the four acts that always ask" | Record one exception: a join by a domain that the owner of the company turned on, with the member role, with a notice to each admin | Vijay |

The plan does not change D-OB-7 or §8a.1 rule 7 in this pull request. The
slice that builds the join amends them, after the answer.

---

## 7. Flags

Each flag is OFF by default. A merge is not a flip (D218). Each flag gets a
dated flip task on the day its slice ships (D265 rule C).

| Flag | Kind | What it gates | Who decides the flip |
|---|---|---|---|
| `SIGNIN_LANDING_ENABLED` | Deployment | The landing call on each sign-in, and `membership_state` screens | Ishaan for Aroh. The owner for Metorite |
| `DOMAIN_JOIN_ORGS` | Per org, in `flag_registry.py` | The domain control in Settings, and case 5 | The same |
| `SIGNUP_DOMAIN_CLAIM_ENABLED` | Deployment | The domain line on the new company form and on the operator create | The same |
| `SEAT_WAITING_ORGS` | Per org, in `flag_registry.py` | The waiting card and the admin's count | The same |
| `OPERATOR_PROVISION_BOTH_PLANES` | Operator console | The create act calls the gateway door | Ishaan |

The seat default of SGN-6 is a setting, not a flag. `GATEWAY_OPERATOR_ACTS`
exists and holds the hand doors of SGN-9.

---

## 8. The slices

Each slice is AGENT-SAFE to build. A flip on production is not part of a
slice. A migration takes the next free number at build time (R1), and each
one only adds (R6). "R8" means that the test runs on a real database.

### Rung 0: what is broken on production today

Rung 0 has no demo task. Each slice posts its evidence on its own task.

| Slice | What a person gets | Tier | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|
| **SGN-1** | An invited person gets in at the first sign-in, on each deployment | HIGH | With the flag on and the Console resolve off, an invited member becomes active and the company opens. A suspended or removed row does not change. A Console slug with an alias maps to its tenant org on the landing, the sweep and the doors. The owner bootstrap changes an `invited` row only. With the flag off, sign-in does not change | `tests/unit/test_signin_landing_r8.py` (new, R8), `tests/unit/test_invited_member_promotion.py`, `tests/unit/test_operator_org_alias.py` | `SIGNIN_LANDING_ENABLED` | None |
| **SGN-2** | A paused, removed or waiting person reads a true screen | STANDARD | `/auth/me` returns `membership_state`. `AccessGate` shows one screen for each state, in both brands. A suspended or removed person sees no "I was invited" act. The seat-limit refusal no longer says "ask for an invite". Captures in light and dark, at 390 px and 1280 px | `tests/unit/test_no_membership.py`, `cp/components/onboarding/noMembership.test.tsx`, `noMembershipChooser.aroh.test.tsx` | `SIGNIN_LANDING_ENABLED` | None |

Task 6592 owns the per-org provision door. It is rung 0 work of its own task.

### Rung 1: a colleague with the company domain signs in and is in

Demo: on one pilot company, a second person with the company domain presses
Continue with Google and lands in the company, with no invite.

| Slice | What a person gets | Tier | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|
| **SGN-3** | An owner turns on "anyone at my domain can join" | HIGH | The table exists with RLS and a unique domain. The lookup function returns an org id and a mode only. The owner claims only the domain of the session address. A public domain and a claimed domain are refused. `_organization_for_email` reads the new table. Two orgs on a real database cannot hold one domain | `tests/unit/test_organization_domain_r8.py` (new, R8), `tests/unit/test_tenant_coverage.py`, `tests/unit/test_signin_requests.py` | `DOMAIN_JOIN_ORGS` | One: `organization_domain` and its function |
| **SGN-4** | A person with that domain becomes a member at sign-in | HIGH | Case 5 holds for Google, Microsoft and the email code, by the proof mode. A Microsoft token with no `xms_edov` never joins. The claims come from the ID token, and a request field is ignored. The role is `member`. A suspended or removed row never changes. Each admin gets one notice, and one audit row exists. The count of member writers outside `provision_member` does not grow | `tests/unit/test_domain_join_r8.py` (new, R8, with mutation testing), `tests/unit/test_member_writers.py` (new, structural), `cp/lib/entraEmailVerified.test.ts` | `DOMAIN_JOIN_ORGS` | None |
| **SGN-5** | A new company claims its founder's domain at creation | STANDARD | The signup form shows the domain line and its switch for a non-public address. Signup, the operator create and the sweep pass the domain. A taken domain gives the line of §3.6 and names no company. Captures in both brands | `tests/unit/test_signup_provision_route.py`, `cp/app/signup/signup.test.ts`, `tests/unit/test_console_bootstrap.py` | `SIGNUP_DOMAIN_CLAIM_ENABLED` | None |

### Rung 2: five seats, and the sixth person waits with a clear card

Demo: a company with 5 seats and 5 members. A sixth person signs in, sees the
card, the admin frees a seat, and the company opens for the sixth person.

| Slice | What a person gets | Tier | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|
| **SGN-6** | Each new company starts with 5 seats | HIGH | Signup, the Console provision and the operator form each give 5 with no input. Aroh and Metorite give the same number. A company that exists keeps its grants. The team size field still accepts up to the bound | `tests/unit/test_signup_provision_route.py`, `tests/unit/test_aroh_self_signup.py`, `tests/unit/test_customer_console_lifecycle.py` | None (a setting) | None |
| **SGN-7** | At the limit, the person waits and the admin sees it | HIGH | A 409 `seat_cap_exceeded` at the landing gives case 6 and never a refusal. The card shows in both brands. Each owner and admin sees the count, Add seats and Free a seat. A freed seat goes to the longest wait. No code writes a grant | `tests/unit/test_seat_waiting_r8.py` (new, R8), `tests/unit/test_customer_console_seats.py` | `SEAT_WAITING_ORGS` | One, if the wait needs a column |

### Rung 3: an operator makes a customer and touches no member

Demo: Ishaan makes a test customer on Aroh. The owner signs in, then a
colleague. No operator act names a member.

| Slice | What a person gets | Tier | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|
| **SGN-8** | The create act makes the company in the app at once | HIGH | One create writes the Console org and the tenant org, with the owner invited as owner. A second create writes nothing. A `deleted` or `cancelled` org is refused. The owner seat passes `decide_assignment`. The customer page shows who joined and who waits | `tests/unit/test_operator_provision_both_planes_r8.py` (new, R8), `tests/unit/test_customer_console_lifecycle.py`, `workbench/operator_console/src/lib/provision.test.ts` | `OPERATOR_PROVISION_BOTH_PLANES` | None |
| **SGN-9** | No operator button makes a member | HIGH | `member_add` joins `OPT_IN_ACTS`. No env template names `member_add` or `member_make_owner`. Assign seat writes a seat count only. The customer page holds no "Make owner" | `tests/unit/test_operator_door.py`, `tests/unit/test_operator_member_add.py`, `workbench/operator_console/src/lib/seatAssign.test.ts` | `GATEWAY_OPERATOR_ACTS` | None |
| **SGN-10** | Each operator act has a name and a rank | HIGH | On a box with operator identity on, a break-glass call to a member, lifecycle or purge route is refused. The Aroh templates can turn operator identity on. Purge passes the rank check | `tests/unit/test_operator_roles.py`, `tests/unit/test_operator_matrix_coverage.py`, `workbench/operator_console/src/route_gate.test.ts` | `OPERATOR_IDENTITY_ENABLED` (exists) | None |

### Later rungs, one line each

| Rung | What a person gets | Note |
|---|---|---|
| 4 | An account is tied to the provider's own id, so a changed address cannot take it | A table for the key. It reports for one release, then it refuses |
| 5 | One person opens several companies and joins a second one by domain | PLN-26 to PLN-29 of `seat_plans.md`. This spec adds only the domain offer on the screen of §8a.2 |
| 6 | A real admin proves a domain by DNS, takes it back, and stops stranger companies on it | Also the `directory` proof mode as a company setting, if Q2 leaves it out of rung 1 |
| 7 | A removed person loses each session in 60 seconds, and a directory can add and remove people (SCIM) | SCIM needs SAML first |

Plan rungs 4 to 7 again after the demo of rung 3 (playbook §6d rule 8).

---

## 9. Verification

Start the real database first. Without it the R8 tests skip, and the run reads
green.

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"

# Backend: name the files that the slice adds or changes. At most two workers.
timeout 900 uv run pytest -n 2 tests/unit/test_signin_landing_r8.py \
  tests/unit/test_invited_member_promotion.py tests/unit/test_no_membership.py

# Frontend, from workbench/control_plane.
npx tsc --noEmit && npx vitest run src/components/onboarding src/app/signin src/app/signup

# The operator console, from workbench/operator_console.
npx tsc --noEmit && npx vitest run src/lib src/app/api/operator

# This spec and its index.
timeout 300 uv run pytest tests/unit/test_index_completeness.py tests/unit/test_decision_ids.py
```

A HIGH slice also gets an Opus review on the pushed head, and a verifier that
is not the builder. A slice with a screen runs the `visual-review` skill in
both brands.

---

## 10. Risks

1. **A first employee claims the company domain.** The first founder with a domain holds it, as in Notion. The joiner role is member, and each admin gets a notice. Rung 6 lets the real admin take the domain back by DNS.
2. **A former employee still reads the mailbox.** With `verified_address`, that person can join again only if no row exists for them. A removed row blocks the join (§4.4). A company that needs more chooses `directory`.
3. **The landing sits on the sign-in path of each member.** It ships behind a deployment flag, and with the flag off the path does not change. SGN-1 has an R8 test with the flag in both positions.
4. **The lookup runs before a tenant is bound.** One function, one domain in, one org id out. `test_organization_domain_r8.py` proves that it returns no other column.
5. **Seat use grows with no admin act.** The hard cap holds, and the sixth person waits. No code buys a seat.
6. **The two planes disagree.** The join writes the tenant row first and mirrors to the Console, as the invite does. The reconciler of CP-2e stays the repair.

---

## 11. Rejected

- **Trust the email domain alone.** Microsoft's `email` claim is not proof, and an attacker can set it.
- **A domain column on the Console.** The Console has no RLS and no tenant session. The join needs the tenant plane, and `organization.domain` already lives there.
- **Ask to join as the only mode (OB-22 as written).** It keeps a person outside until an admin acts. That is the failure of 2026-12-23.
- **Admit the sixth person with no seat and no card.** It breaks D19.3.
- **Turn on the Console resolve on Aroh and stop there.** It repairs the invitee, and it leaves the alias gap, the removed member and the join by domain.
- **A second resolve for Aroh.** Two arms with different rules caused this task.
