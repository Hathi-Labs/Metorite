# Sign-in and joining: a person signs in and lands in the right company (WS-SGN)

**Status: ACTIVE for SGN-1 to SGN-8, 2026-12-27. SGN-9 is PROPOSED, and it
waits for Q4 of §6.2.** Ishaan approved SGN-1 on task 6614. SGN-1 is
built behind `SIGNIN_LANDING_ENABLED`. The flag is on at Aroh production since
2026-12-28 (task 6733, Ishaan's approval). Metorite has the flag off. A
flip is an owner act, after the report of §4.8. Verified against code on
2026-12-23, at `origin/main` `125d17f534`.

SGN-2 (task 6615) needs no answer. It ships dark behind the same flag.

**The owner answered Q1, Q2, Q3 and Q5 on 2026-12-27** (Vijay, epic task 6610,
09:09 UTC): "Approve all: 1A, 2A, 3A and both exceptions". §6.2 records each
answer. SGN-3 (task 6616) is the first slice that uses them.

SGN-3 is merged (pull request 5226), dark behind `DOMAIN_JOIN_ORGS`, with
migration 865, and no box has the flag on. §4.2 holds what it built. §7 holds
what must be true before the flip.

**SGN-4 is seven slices, SGN-4a to SGN-4f** (tasks 6944 to 6949 and 7269, the table in §8).
SGN-4a, the withdraw of a claim and the honest join list, is BUILT and dark
behind `DOMAIN_JOIN_ORGS` (task 6944, 2026-12-27). It has no migration.

SGN-4b, the Console door for a join by domain, is BUILT and dark (task 6945,
pull request 5235, in main as `3c175676a0`). No live key holds its capability,
and SGN-4c is its one caller.

SGN-4c, the join on the server, is BUILT and dark behind `SIGNIN_LANDING_ENABLED`
and `DOMAIN_JOIN_ORGS` (task 6946, 2026-12-28, migration 886). It builds on
SGN-4b and SGN-5. §4.4
holds what it built. The tests are `tests/unit/test_domain_join_r8.py` (R8),
`tests/unit/test_domain_join_route.py` and `tests/unit/test_member_writers.py`.

SGN-4d-1 is BUILT and dark behind the same two flags (task 7269, 2026-12-29). It
adds the list of the join screen and the proof in the session token. It has no
migration and no screen. ⚠️ The proof claim needs
`SIGNIN_LANDING_ENABLED` only, so Aroh production writes it at its next release.
The tests are `tests/unit/test_domain_join_r8.py` (R8), `cp/lib/signinJoin.test.ts`
and `cp/lib/signinClaims.test.ts`.

SGN-4d-2, the join screen, is BUILT behind the same two flags (task 6947,
2026-12-30). It has no migration. §3.2 holds what it draws. The tests are
`cp/lib/joinCompany.test.ts`, `cp/components/onboarding/joinCompany.test.tsx`,
`cp/app/signup/joinInstead.test.tsx` and `cp/e2e/join-company.spec.ts`.

⚠️ SGN-4d-2 is not fully dark with one flag. With the landing on
and `DOMAIN_JOIN_ORGS` empty, as on Aroh, no person can join, but one thing changes.
A person with no company waits for one more read before the no-company screen. A
fault of that read shows the fault screen before "Start my company".

Ishaan approved the build of SGN-8 (task 6621) on 2026-12-27. It is built dark
behind `OPERATOR_PROVISION_BOTH_PLANES`, and no box has the flag on. The checks
on the Console provision are not behind the flag (§4.6).

SGN-5 is built dark behind `SIGNUP_DOMAIN_CLAIM_ENABLED`, and no box has the
flag on. §7 holds the order of the flips. The claim is the last act of the
sign-up, in its own transaction, and only for a company that this request made.
A claim that fails leaves the company and an error line. The operator create
makes no claim. The operator types the address of the owner, and nobody proved
it, so the proof `founder_address` would be false. The owner turns the join on
in Settings. The tests are `tests/unit/test_signup_domain_r8.py` (R8),
`tests/unit/test_signup_domain_route.py`, `cp/app/signup/domainJoin.test.tsx`
and `cp/e2e/signup-domain.spec.ts`.

**SGN-6 (task 6619) is ACTIVE and built, 2026-12-27.** Vijay approved it on
2026-12-27 with 3A (Q3): 5 seats on both products. Ishaan chose 3A for Aroh on
2026-12-23. SGN-6 has no flag, so each release that holds it gives 5 seats to a
new company (§4.5).

Vijay approved SGN-7 (task 6620) on 2026-12-27, on task 6610: question 3,
"Approve all". It is built behind `SEAT_WAITING_ORGS`. On Aroh production it
is on since 2026-12-28, with the landing (task 6733). The flag does nothing until `SIGNIN_LANDING_ENABLED` is on.

Ishaan asked for this plan on 2026-12-23 (task 6610), after a live Aroh
customer could not get in (task 6592). A slice that depends on a question does
not start before its answer.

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
| Slack and Notion let a person with an approved domain join. Notion asks the person first, and gives the member role | Slack and Notion help pages | §3.2, the Join press and the role |
| Notion accepts a domain when a member already has an address of it. DNS proof is for SAML only | Notion help | §4.2, the first claim |
| Atlassian and Notion bind one domain to one organization only after a proof by DNS | Vendor help | §3.6, rung 6 |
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

Three rules hold in each flow.

1. **The server decides where a person lands, from the verified sign-in only.** No request field names an org or an address (`user_management_contract.md` R3 and R11). At the Join press the person picks one company. That choice is a lookup and not an assertion. The server makes its own list again from the address of the session. It takes a choice only from that list (R11, the second corollary).
2. **Each landing needs a proof of the address** (§4.3). That includes a member who is already active, and an invited owner.
3. **The Console gives the seat answer, as today.** The landing adds no second seat rule, and it removes none (D-SEAT-3 of CP-2h).

### 3.0 The landing decision

After the identity provider answers, the gateway returns one landing. It tests
these cases in this order and stops at the first match. "A row" is the person
row of the address in the tenant plane.

| # | The person | The landing |
|---|---|---|
| 0 | The proof of the address fails | Sign-in is refused, with the reason and the other ways to sign in |
| 1 | Holds an active row, and holds a seat or gets a free one | The company opens |
| 2 | Holds an invited row, and the company has a free seat | The row becomes active (D50.3). The company opens |
| 3 | Holds an invited or active row, and the company has no free seat for them | The row does not change. No session starts. The waiting card (§3.2) |
| 4 | Holds a suspended row | The paused screen (§3.5) |
| 5 | Holds a removed row | The removed screen (§3.5) |
| 6 | Holds no row, and proved an address at a domain that one or more companies claimed, with the join on | The join screen (§3.2) |
| 7 | Holds no row, no domain match, and signup is open | The new company form (§3.1) |
| 8 | Holds no row, no domain match, and signup is closed | The no-company screen of `navigation_shell.md` (task 6025) |

**One row for each address, until rung 5.** Today the tenant plane holds one
person row for each address (`app_user_email_lower_key`). So a person with a
row in one company gets cases 1 to 5 for that company, and never case 6 or 7.
`provision_member` and signup both refuse a second company for the address.
Rung 5 (PLN-26, PLN-27) lifts this, and then `seat_plans.md` §8a.6 picks the
company to open.

### 3.1 The founder of a new company

1. Priya opens the sign-in page and presses **Continue with Google**.
2. The landing is case 7. She sees "Create your company", with her address shown.
3. She types the company name. The form keeps today's fields (CP-2c).
4. The company gets **5 seats**, and Priya holds the first one, as the owner.
5. Her address is `priya@acmelabs.com`, and `acmelabs.com` is not a public mail domain. So the form holds one line with a switch. It says: "People with an @acmelabs.com address can join Acme Labs as members." §6 question 1 decides the default of that switch.
6. She lands in My Day, and onboarding starts (`onboarding.md` §4).

A founder with `priya@gmail.com` gets the same flow with no domain line.

### 3.2 A colleague with the company domain

1. Arjun opens the sign-in page and presses **Continue with Google**, as `arjun@acmelabs.com`.
2. The landing is case 6. He sees one screen: "You have an @acmelabs.com address", with **Join Acme Labs**, its owner's address and its member count. When signup is open, "Create a new company" is below it.
3. He presses **Join Acme Labs**. Nobody invited him, and nobody approves him.
4. He becomes a member with the **member** role, never admin or owner. He takes a seat, and the company opens.
5. Each owner and admin gets one notice: "Arjun joined by the company domain." The Members list marks the row "Joined by domain". An admin can remove him there.

**What the join screen does** (SGN-4d-2). `AccessGate` draws it only when
`/auth/me` says `membership_state: none`. With the landing off that field is null,
so no request goes out and the screen of today draws at once.

- **It reads the list once, when it opens.** It reads again only after a press. While the answer waits, it draws nothing for 300 ms, and then one line. It never draws the no-company screen first.
- **`none` and `off` give the no-company screen**, unchanged. `sign-in-again` gives the same screen with one more line (§4.3). **Check again** on it reads the access, and then the list.
- **A fault has its own screen.** It says that we could not check, and it offers **Try again**. It offers no new company. After a second fault it also offers **Continue without this check**, which opens the no-company screen. One more line there says that the company may be here already. A fault that stays must not lock a person out of the screen of today. `/signup` also opens by its address.
- **Each word of a press has its own text and one main act.** A press after a lost answer ends well, because the gateway answers with the row that the first press wrote. After `open`, the screen reads `/auth/me` again, and the company opens in the same session.
- **The sign-up form has one line, "Join instead"**, for a person whom a company lets in. It stands under the main act. A fault draws no line, and it stops no sign-up.
- ⚠️ **The app reads the access again every two minutes, and the join screen stays after a press.** `seat-waiting`, `try-again` and `ask-admin` can leave an invited row. The invited screen of §3.5 would then say "Sign in again to open it", which is false. The join screen leaves when the person becomes active, suspended or removed. A person who pressed nothing gets the invited screen. A reload forgets the press (§7).
- **A word can be about another company.** A person can hold a row in company A and press on company B. The gateway then answers for the row that the person holds. So the texts of `open`, `seat-waiting` and `try-again` name no company. The text of `ask-admin` names the owner of B, and that owner cannot help with a row in another company.

**Why one press.** Notion asks the person in the same way. The press also
stops one early claimer from taking each later colleague with no choice
(§3.6). §6 question 1 offers the choice with no press.

**At the seat limit.** The Console gives a seat at sign-in only, as today
(D32.5). With no free seat, no session starts. So the limit holds on each
surface, and not only in the shell (CP-2h). A joiner with no seat is written
as `invited`, so the Members list does not count that person as a member.

- The person sees one card on the sign-in page: "Your company has no free seat for you yet. Your admins can see that you wait." It has **Check again** and **Sign out**. For the email code it names the limit of 3 codes in an hour. One line tells a person who is the only admin to contact support.
- Each owner and admin sees "1 person waits for a seat", with **Add seats** and **Free a seat**. The row of that person says "Waits for a seat" on the Seats tab. On the Members tab it also says from when.
- After an admin adds or frees a seat, the person presses **Check again**. That runs the landing again, and the Console gives the seat.
- An admin can also give the seat by hand, with **Assign** on the Seats tab. That act is built (`gw/routes/seats.py:221`, SC-2a), and it stays.
- A member whose seat an admin released sees the same card at the next sign-in (D-SEAT-3).
- Nobody buys a seat by code (D19.3).

This changes one line of D-SEAT-2 of `customer_console.md` CP-2h. D-SEAT-2
said "admit the member" and showed the card inside the shell. The card now
holds the person at the sign-in page. The answer to §6 question 3 approved that
change.

**Four readings that SGN-7 uses.**

- **G1. Free a seat is Remove.** The Console has no Assign and no release for a Core seat, because membership is the Core seat. So **Free a seat** opens the Members tab, and the text tells the admin to remove a member who holds a seat on the same plan. Assign works for each other tier. The DELETE of a member releases the seat at the Console. A PATCH to `removed` does not.
- **G3. The card names no company and no person.** The page has no session, and anybody can type its URL. So the card holds fixed words, for each tier.
- **G4. Only a full pool gives the card.** That is the 409 `seat_cap_exceeded` of the Console. A `not_allocated` answer stays `AccessDenied`, because a free seat does not admit that person. A suspended or deleted company gives no card. A `past_due` company with a full pool gives it, because the seat is the true cause.
- **R4. The count can hold a person of another company.** On a 409 the Console names no company, so the landing cannot compare it with the company of the member row. A person whom the Console lists in another, full company then shows in this count. The report of §4.8 lists such people before a flip.

### 3.3 A colleague with another domain

1. Priya invites `meera@partnerfirm.com` from Settings.
2. Meera gets a notification mail with a link to the sign-in page. The mail holds no token (D50.1).
3. Meera signs in with that address. The landing is case 2, and the company opens.
4. A person with another domain and no invite gets case 7 or 8. They never see that Acme Labs exists.

### 3.4 A customer that an operator makes

1. An operator opens the operator console and makes the customer: name, slug, the owner's address, the deployment. The seat field starts at 5.
2. One act writes the Console org and the company in the app. The owner is an active member with the owner role, and holds a seat.
3. The owner signs in, with a proof of the address. The landing is case 1.
4. The owner turns on the join for the company domain in Settings. The operator does not set it in the create form, because nobody proved the address that the operator types (SGN-5). Each colleague then signs in and gets case 6.
5. **The operator makes no member.** The customer page shows who joined and who waits, read-only. It holds no "Assign seat to a person" and no "Make owner" (§6 question 4).

An owner whose address already holds a row in another company cannot be the
owner of a new one before rung 5. The create act refuses it, and it says why.

### 3.5 A paused or removed member

| The state | What the person sees | What the person can do |
|---|---|---|
| Suspended | "Your access to Acme Labs is paused. Ask an admin of Acme Labs." | Sign in with another address. Sign out |
| Removed | "You are no longer a member of Acme Labs." | The same |

- Neither screen shows "Create my company" or "I was invited".
- Before rung 5, a removed person cannot make or join another company with the same address, because the row still holds the address. The screen does not offer it. Rung 5 adds "Create a new company" there.
- The domain never brings a suspended or removed person back. Only an admin does, with the acts of today.
- A plus address does not get round a removal. `arjun+1@acmelabs.com` reads as `arjun@acmelabs.com` for this test (§4.4).
- A removed person loses the app within 60 seconds on each open session. Today that holds in one process only (§5, G20). Rung 7 closes it.

### 3.6 A person whose domain matches two companies

- **A claim by a founder's address is not exclusive.** Two companies can each say "people at @acmelabs.com can join". The join screen then lists each one by name, and the person picks. So the first person who signs up does not own the domain.
- The list shows only to a person who proved an address at that domain. It shows at most five companies, the one with the most members first, each with its owner's address.
- A company that is suspended, cancelled or deleted takes no place on the list. A company with no active owner takes no place either.
- **A claim that DNS proved is exclusive** (rung 6). The real admin proves the domain. Then only that company shows for the domain, and its people can join with no press.
- A person who already holds memberships in two companies is the case of `seat_plans.md` §8a.6, not of this section.

### 3.7 A public mail domain

- `gmail.com`, `outlook.com`, `yahoo.com` and each other free or disposable mail domain never claim a company, and never match one.
- **One copied list**, `packages/acb_auth/acb_auth/public_mail_domains.txt`. SGN-3 copied it on 2026-12-27 from `microlinkhq/free-email-domains` (MIT). It holds 33,580 free and disposable domains. `acb_auth/public_mail.py` is the one reader, and each claim and each join uses it.
- **The live request queue keeps the short list of 25** (`_PUBLIC_MAIL_DOMAINS` in `access.py`). The wide list names some real companies, and no flag covers the queue. First an operator compares `organization.domain` of each company with the wide list. Then the queue can use the wide list too, and the short list goes. The CLAIM arm of the queue reads the wide list since SGN-4a, so a claim never takes such a domain.
- **The list has an age.** `tests/unit/test_public_mail_domains_age.py` warns when the copy is older than 180 days. It is a process fence, so an old list never stops a repair. `scripts/refresh_public_mail_domains.py` makes a new copy.
- **The list is wide.** It holds some domains of real companies that also gave mail to the public. Such a company cannot turn the join on, and its people come by invite.
- The match is on the exact domain. A subdomain does not match its parent.
- In `directory` proof mode a second guard needs no list. A consumer Google account has no `hd`, and a personal Microsoft account has the consumer tenant id.
- A person with a public address joins a company by invite only (§3.3).

---

## 4. The design

### 4.1 One landing seam

- **One function decides.** `resolve_landing` in `packages/acb_auth/acb_auth/`, called only from `POST /signin/resolve` (`apps/services/gateway/gateway/routes/signin.py`). It returns one of the cases of §3.0. It replaces no client: it calls `resolve_for_signin` for the Console step.
- **Two steps, in this order.** The tenant step reads the person row and the domain list. The seat step calls the Console through `acb_auth/console_resolve.py` only. Each case that opens a company runs the seat step: cases 1, 2, 3 and 6.
- **Each Console answer of today still holds.** A refusal for the lifecycle of the org (suspended, unpaid, deleted) refuses the sign-in, for each case. "No free seat" gives the waiting card. An outage follows the rule of today (`console_resolve.py:2510-2571`).
- **A new answer code.** Today `resolve_for_signin` folds "no free seat" into the source `console-error` with the code `AccessDenied`, with three other answers (`console_resolve.py:2550-2571`). Its comment says that a new code is a decision for the owner. SGN-7 adds the code `seat-waiting`, for an org that `SEAT_WAITING_ORGS` lists. The landing writes the waiting row before it answers. When that write fails, the answer is `ConsoleUnavailable`, because the card must be true.
- **A gateway with no Console wiring refuses.** That is the F5 rule of today (`gw/routes/signin.py:83-126`), and it stays. One exception is new: a box with `ACB_ENV=dev` lets the tenant step decide alone. A test proves that any other value refuses. So a production box that loses its Console key admits nobody, and it logs that.
- **Aroh gets the Console step with the flag.** Today Aroh's control plane never calls the resolve (`deploy/gcp/env/workbench.env.local.template:54`). With `SIGNIN_LANDING_ENABLED` on, it does. §4.8 lists what that changes for Aroh's members.
- **One flag, read on both sides.** `SIGNIN_LANDING_ENABLED` is read by the control plane (`auth.ts`, in place of the test at `:368`) and by the gateway (`settings.py`). When only one side has it, the gateway answers the old shape and the control plane keeps the old path. The test covers the four combinations.
- **One alias function.** Today only three operator doors read `GATEWAY_OPERATOR_ORG_ALIASES` (`routes/operator.py:241-294`). The landing, the bootstrap sweep and the doors call one shared function. So the seat step asks the Console for the right org when a Console slug differs from the tenant slug.
- **`GET /auth/me` returns the state.** A new field `membership_state` holds `none`, `invited`, `suspended` or `removed`. `AccessGate` picks the screen from it. `no_membership` stays for old clients (R6). The waiting card is not in this list: it shows on the sign-in page, from the `seat-waiting` code.
- **Three readings that SGN-2 uses.** `membership_state` is null for an active member, and while the flag is off. A second field, `membership_company`, holds the name of the company for the screens of §3.5. A row that cannot be read gives a 503 for a person with no company, so nobody reads a false screen.
- **The invited screen.** An admin can invite a person whose session is already open. That person reads "You are invited to Acme Labs. Sign in again to open it." The acts are **Sign in again** and **Use another address**. The row becomes active at a sign-in only (D50.3).

- **The list route decides case 6** (SGN-4d-1). `POST /signin/companies` answers it at each read, and `resolve_landing` keeps its answers. So a session of case 7 or 8 reads the list, and a company that opens later shows with no new sign-in. A person with a member row of any status gets no list. A person whom the Console lists in a company gets none, because `may_join` refuses that person too.
- **The list is a read.** The route takes no seat, and it writes nothing on either plane. The sign-in dependency of the gateway runs before each route, and it can still file the access request of a stranger (`colleague_onboarding.md` §6). That row is older than this spec, and it stays. The resolve takes a seat, so the list asks another Console door, `POST /registry/resolve/check`. The gateway asks it only when the list holds a company. A fault of the database or the Console is a 503, and never an empty list.

**Four readings that SGN-1 uses.** The text above left four points open. The
audit of task 6614 cleared a safe reading for each one.

- **A1. The flag on one side only.** The landing call carries a marker, the object `landing`. A gateway with its flag off answers `landing: "off"`. It makes no Console call and no write. The control plane then runs its old path, with the old resolve flag and the two old proof variables. A call with no marker gets the old answer, byte for byte.
- **A2. Cases 4, 5, 7 and 8 start a session with no company.** `AccessGate` shows those screens, and it needs a session. Cases 4 and 5 make no seat step. SGN-2 gives a paused or removed person the screens of §3.5. ⚠️ Such a session stays open. When an admin makes the person active in cases 4, 5 or 8, the company opens in that session, with no Console seat step. The seat step runs at the next sign-in.
- **A3. A person with no row also gets the Console step.** A Console refusal refuses that person. An answer with no org gives case 7 or 8. The step also repairs a lost shadow row, so the landing reads the row again after it.
- **A4. The Console org is not the org of the row.** The landing refuses with `ConsoleUnavailable`, writes nothing in the tenant plane, and logs an error. The report of §4.8 lists each such member. The Console has already answered, so it may have given a seat in the other org.

**No seat is a refusal, in each form of the answer.** The Console admits a
person whose Console membership is removed or suspended, and it gives no seat
(`not_allocated`). The landing refuses that person as case 3, and it forgets an
older cached admission. When the state of the company locks seat writes, the
same word refuses nobody.

**"Open" means that the next request also works.** With `IDENTITY_CUTOVER` on,
the gate of a request reads the `org_membership` row. One failed mirror can
leave that row at `invited` for an active member. The landing repairs it with
the one promotion, and it reads that row again before it says "open".

**One gap stays.** Each table can hide a person at once: the shadow row is
lost, and the Console lists the person nowhere. That person reads as case 7,
so the sign-up form opens. A read of the hidden row needs a scan of each
tenant, or the `SECURITY DEFINER` function that §4.2 rules out. The form makes
no second company, because the database refuses an address that has one.
The same lost shadow row can hide a paused or a removed person. The seat step
then runs, and it can take a seat. No company opens, and the tenant row does
not change.

**A refusal never opens the sign-up form.** The Console can list no org for a
person who holds a row. That answer is a refusal here, and `signup_eligible` is
false. A session would open the company with no seat, because the gateway gates
each request on the row only.

### 4.2 The domain claim

- **One new table**, `organization_domain`. It holds the org, the domain in lower case, the join mode (`on` or `off`) and the proof (`founder_address` or `dns`). It holds when the row was set. The audit row holds who set it, so the table holds no address of a person.
- **Any session can read it. Only the bound tenant can write its own rows.** The landing reads the table before a tenant is bound, as `_organization_for_email` reads `organization.domain` today. So the table has row level security with two rules. SELECT is open to the app role. INSERT, UPDATE and DELETE pass only where the org of the row is the bound tenant. No database session can then write a claim for another org.
- **The generator has a class for it**, `OPEN_READ` in `scripts/gen_tenant_migration.py`. The table keeps the tenant policy of each other table, `FOR ALL` with `USING` and `WITH CHECK`. It gets one more policy, `FOR SELECT USING (true)`. Postgres joins the two with OR, so a SELECT is open and a write needs the bound tenant. A second table in the class needs its own security review, and `test_organization_domain_source.py` holds the list at one.
- **No `SECURITY DEFINER` function.** D264 allows one, for mail search, and says that another needs a new owner decision. This plan needs none.
- **One module.** Only `acb_auth/access.py` and the generator name the table. `tests/unit/test_organization_domain_source.py` fails when another product file names it. RLS does not scope a SELECT here, so each read of one company names its `organization_id`.
- **The reader for the join**, `companies_open_to_domain`, returns the id, the name, the address of one owner and the member count of each org with the join on, at most five. It applies `DOMAIN_JOIN_ORGS` in the same statement, before the limit. It raises when the database fails, because "no company" would be a wrong answer. SGN-4c calls it, only after a proof of the address.
- **The order of the list** (SGN-4a). The org with the most active members comes first, then the older claim. The count reads `org_membership`, because `app_user` is under FORCE RLS and a session with no tenant counts 0 there. An org whose `registry_status` is `suspended`, `cancelled` or `deleted` is left out, and a NULL word stays. That word is a copy and can be old, so it only shortens the list. The Console door of SGN-4b is the authority.
- **The owner on the list** (SGN-4a) is an ACTIVE owner, the oldest member row first, from one session that is bound to that org. An org with no active owner takes no place. `org_owner_of` is not this read, because it hides a fault and can name an owner who left.
- **A unique index on the domain where the proof is `dns`.** A `founder_address` claim is not unique (§3.6).
- **The old column stays.** `organization.domain` (`infra/postgres/130_org_access_control.sql:41`) is read today by `_organization_for_email` (`access.py:521`). A later release drops the column (R6).
- **The queue reader reads both.** `_organization_for_email` finds the company of a request by the claims and by `organization.domain`. It returns a company only when exactly one distinct org matches. With two, it refuses.
- **A claim that is off yields** (SGN-4a). A claim that is on and the old column are firm. A claim that is off counts only when no org is firm. So a company with the switch off keeps its queue, and it never stops the queue of another company. With no claim row the answer is that of the old column alone, so the live queue does not change. Two firm orgs still route nowhere (§10 risk 10).
- **Who may claim.** An owner claims only the domain of the address that the owner signed in with. The server takes it from the session, never from a field. A public domain is refused. The routes are GET and PUT `/admin/organization/domain-join`. They read the owner role from the database, so a wildcard permission opens nothing.
- **Off closes the company.** The switch turns off each domain of the company, not only the domain of the owner who presses it. So a later owner can close what an owner who left had opened. The proof of a claim stays.
- **Withdraw deletes each claim of the company** (SGN-4a). The route is DELETE `/admin/organization/domain-join`, with no body, for the same owner. One audit row for each domain, `org.domain_join_withdrawn`, lands in the transaction of the delete. A second withdraw changes nothing, and it is a success. The old column does not change, so a company with that column keeps its queue.
- **Settings → Organisation** gets one control: "Who can join", with the domain and the switch. "Remove domain" is there while the company holds a claim, and a confirm step says what changes. The list of people who joined by domain comes with the join, in SGN-4.
- **The answer does not tell a stranger which domains are customers.** The join screen shows only after a proof of an address at that domain. `POST /signin/resolve` accepts only the internal bearer (§4.3).

### 4.3 The proof of an address

**Where the claims come from.** The `signIn` callback of `auth.ts` reads the
claims of the provider's ID token: the provider, `email_verified`, `hd`, `tid`,
`xms_edov` and the provider's own id. It sends them to the gateway with the
internal bearer. The gateway cannot check them itself, and it trusts that
bearer (`gw/routes/signin.py:21-35`).

SGN-1 sends three of them: the provider, `email_verified` and `xms_edov`. The
slice that reads another claim adds it. For Google and Microsoft the address
is the `email` claim itself, because the proof covers that claim only.

So a fence must hold: no route of the control plane passes a browser body to
`/signin/`. SGN-1 adds that structural test. Rung 4 sends the raw ID token,
and the gateway checks its signature.

**What counts as a proof.**

| Proof mode | Google | Microsoft | Email code |
|---|---|---|---|
| `verified_address` | `email_verified` is true | `xms_edov` is true | The code matched |
| `directory` | `hd` equals the domain | `xms_edov` is true, and `tid` is not the consumer tenant | Never |

- **Each landing needs at least `verified_address`**, for each case of §3.0. Today both checks are off unless a variable is set (`cp/lib/googleEmailVerified.ts:19`, `cp/lib/entraEmailVerified.ts:28`). Without them, a Microsoft directory admin who sets a false `email` claim takes an invite, or an owner's account (the nOAuth attack).
- **The mode for a join is a setting of each company.** §6 question 2 decides the default.
- `allowDangerousEmailAccountLinking` stays unset.
- **The proof at the Join press.** `POST /signin/join` takes the same proof as the landing call, and it checks it again. The session token keeps only the address and the provider today. So SGN-4d-1 writes a proof claim into the signed token, only at a completed sign-in and only with the landing on. A server route of the workbench reads that claim, and the browser sends the chosen company only. A session with no claim reads "Sign in again".
- **The proof claim** holds the provider, `email_verified`, `xms_edov` and the time of the proof. It covers the address of the token, or it is absent. A Microsoft profile can hold no `email`, and then the token takes `user.email`, which the claims do not cover. The session answer of Auth.js never holds the proof. The token must stay in one cookie. So the `jwt` callback drops the photo that the Microsoft provider puts in it, on each call and with the landing on or off. A session that is still in chunks reads "Sign in again" at the join. No code refuses an old proof. An age limit is an open decision of the owner.
- **A session with no proof keeps the no-company screen**, and it gets one more line, "Sign in again". Such a session is older than the release, or its sign-in had the landing off. The workbench does not know `DOMAIN_JOIN_ORGS`. So for the list only, it asks the gateway with empty claims when the session has an address and no proof (SGN-4d-2). With the join off, the 404 gives `off`, and no line shows. With the join on, the gateway answers `sign-in-again` and names nobody. The press on Join still sends nothing without a proof. ⚠️ A session in chunks has no address here, so it reads the line also with the join off.
- Rung 4 stores the provider's own id (`sub`, or `tid` with `oid`) for each person, and refuses an address that arrives under a new id.

### 4.4 The member write

- **`provision_member` writes the member** (`apps/services/gateway/gateway/routes/admin/_common.py:712`), with the role `member`. The status is `active` with a seat, and `invited` with no seat. The landing adds one caller. It adds no writer.
- **A guard in the SQL.** The join runs only when the address holds no row. `provision_member` already refuses a row of another org (`_common.py:763-765`) and `removed` to `active` (`_common.py:642-649`).
- **A test against a removed or suspended person.** The server takes the plus tag off both addresses, in lower case: the joiner's, and each suspended or removed row of that company. A match gets no join: the press answers `ask-admin`. The list of companies does not apply this test, so that person can still read the name of the company. The list has a second known gap: a person whose access request an admin denied also sees the company, and the press answers `ask-admin`. A catch-all mailbox defeats this test (§10 risk 4).
- **A limit on joins.** A company accepts at most 10 joins by domain in 24 hours. The next person gets a request in the queue of `colleague_onboarding.md` §6, and an admin answers it. The limit stops one shared or catch-all mailbox from filling the seats. The count reads `app_user.joined_by` and `created_at`, under a lock on the `organization` row. The press looks for the row of the person before it counts, so a member never becomes a request. A joiner who was removed again still counts. A purge deletes the row, so a purged joiner does not count. When the Console never heard of the join either, a purge leaves no bar, and the person can join again. A removal does leave one.
- **The Console needs a new door for this join.** An invite goes to the Console with an admin as the actor (`invite_member_on_console` in `console_resolve.py`), and the Console refuses an actor who is not a member (`_admin_scheme_for_deployment` in `customer_console/main.py`). A joiner has no admin. So SGN-4b adds one Console door for a join by domain, under the deployment key. Its audit row names the kind `domain_join` and the joiner, and no stand-in actor. Without that door the joiner gets no seat.
- **That door widens what a box may do.** Today the Console derives the org from the actor, and a deployment key may not name an org (R11, `_admin_scheme_for_deployment`). For this door the gateway names the org, and the Console accepts only an org that is placed on that deployment. The door also needs a new key capability. No live key holds it until the owner adds it by hand on each box (`customer_console.md` §6). §6 question 5 asks for both.
- **The contract of that door** (SGN-4b, pull request 5235). SGN-4c holds the caller to it.
  - The door is `POST /registry/members/domain-join`, on the capability `domain_join`. `customer_console.md` §6 "The join by domain" owns its answers.
  - The door never moves a removed or suspended person back. It answers 409 with the reason `member_removed` or `member_suspended`.
  - The door takes the plus tag off both addresses, inside the one org. SGN-4c makes the same test on the tenant plane, before the first write.
  - `already` with `active` is not a yes for a person who has no tenant row.
  - For `unavailable` with the reason `unknown_org`, a later press can pass.
  - The caller requires `console_mirrored_at` or an alias before it calls.
  - The gateway calls it through `console_resolve.join_by_domain_on_console`. The answer is `added`, `already`, `refused` or `unavailable`.
  - For `unavailable` with the reason `no_console_slug`, the alias setting of the box is wrong, and a retry does not help.
- **The order of a join.** The gateway writes the row as `invited`, calls the door, and runs the seat step. With a seat, the row becomes `active` (D50.3). With no seat, it stays `invited`.
- **A record.** Each join writes one audit row with the proof mode, the provider and the domain. It holds no token. The row is `org.member_joined_by_domain`, in the transaction of the join.
- **The press** (SGN-4c). The route is `POST /signin/join`, with the chosen company, a label and the proof. With either flag off it answers 404. The answer is one word.

| The word | When |
|---|---|
| `open` | The person is in, or was in already |
| `seat-waiting` | No free seat, in a company with the waiting card (SGN-7) |
| `requested` | The limit of the day. An admin of that company sees the request |
| `ask-admin` | Only an admin can help. The word never says why. The log holds the reason |
| `try-again` | An outage. The same press can pass later |
| `not-ready` | The Console does not know the company yet. It is no fact about the person |
| `not-open` | The choice is not on the list of the server |
| `sign-in-again` | The sign-in holds no proof of the address |

- **Two landings hold one press.** The first one lets a person through only with a proof, with no row, and with no company on the Console. So a person with an invite in any company, and a person whom the Console still lists, never reaches the write. The second one is the seat step of a sign-in, so the join copies neither the seat rule nor the promotion.
- **The seat step compares the company.** The Console hides an open invitation of a person who is active in another company (task 7052). So its answer can name the other company. The landing passes the company of the member row, and an answer for another one refuses the sign-in (reading A4 of §4.1).
- **The write is new or nothing.** `provision_member` takes `joined_by`, and its INSERT then does nothing when a row exists. So an admin invite of the same moment keeps its role. For a join it accepts the status `invited` and the role `member` only.
- **One column**, `app_user.joined_by`, with the value `domain` (migration 886). `invited_by` stays empty, because nobody invited the person.
- **An address that can join** is in visible ASCII, with no dot at the end. The Console refuses an unseen character. This rule is stricter, so a letter of another script never passes as a removed person. For another address the press answers `ask-admin`, and the list answers `none` before it reads anything.
- **A denied request blocks the join too**, with the plus tag rule. An admin of that company gave that answer.
- **The request at the limit is honest.** `requested` shows only when a pending row exists in the queue of that company. An older answer, a row in the queue of another company and a fault each read `ask-admin`.
- **A join answers the older knock.** The pending request of the person in that company becomes `approved`, decided by `system:domain-join`.
- **A door that knows the person takes the row back.** The answers are `member_removed`, `member_suspended`, and `already` with `active` while the Console still lists the person in no company. When the Console lists the person now, a sign-in in another tab finished the join first. Then the landing decides, and the row stays. An invited row would let the next sign-in open the company. So the gateway removes the row through the one removal body, and only an admin takes the person back. After an outage at the second landing the row stays `invited`. It opens the company only when the Console lists the person.
- **A sign-in finishes a join that the Console did not hear** (§10 risk 9). The landing calls the door once for each sign-in, for an `invited` row that a join wrote. It stops after 7 days. It stops too when a flag or the switch is off, or when an admin took the mailbox out.
- **The fence of the writers** is `tests/unit/test_member_writers.py`. It names each SQL writer of a member and each caller of `provision_member`.
- **A rule that an admin set.** `building_blocks.md` §4.9 says a member write always asks. Here the owner of the company set a standing rule, and the join carries it out with the lowest role. §6 question 5 asks the owner of Metorite to record that exception.

### 4.5 Seats

- **Five seats for each new company**, on both arms (built, SGN-6). Four places hold the number: `signup_default_core_seats` (`settings.py`), `ProvisionRequest.core_seats` (`customer_console/main.py`), `START_TEAM_SIZE` of both sign-up forms (`SignUpForm.tsx`) and the seat field of the operator form (`NewCustomer.tsx`). The Aroh template sets no number of its own.
- **A company that exists keeps its count.** No slice writes a grant for it. `reconcile()` sends 1 by name for a tenant row with no stored count, because that row is a company from before migration 198.
- **A founder can still ask for another number.** The team size field starts at 5, and it accepts 1 to 10. The gateway bound is 10 on Metorite and 250 on Aroh.
- **The hard cap stays (D19.3).** The Console alone gives a seat: at sign-in, or by an admin's Assign. No code buys a seat.
- **Each way to `active` meets the same gate.** An admin's status change, an approved request and a join each write a row. None of them gives a seat. The person gets the seat, or the waiting card, at the next sign-in.
- **A released seat ends entry at the next resolve (D-SEAT-3).** The plan does not change that, and it does not end an open session. The resolve cache can still admit that member for 15 minutes, and for up to 24 hours in a Console outage (`console_resolve.py:2515-2527`). With `SEAT_WAITING_ORGS` on, a 409 forgets the cached admission. So a later outage does not admit a person whom the Console refused.
- **A waiting list.** A small tenant table holds who saw the waiting card and from when. It feeds the admin's count, and it tells "waits for a seat" from "not signed in yet" on the Members list. The landing clears the row when the person gets in. It is a new table, and the member row does not change. **Built by SGN-7:** `seat_waiting` holds the org, the person, `waiting_since` and `last_seen_at`, under FORCE RLS, and no address. `packages/acb_auth/acb_auth/seat_waiting.py` is its one reader and writer. A suspend and a removal clear the row too. `GET /admin/members/waiting` gives the count from the tenant plane, because the Console refuses most admins.

### 4.6 The operator console

**SGN-8 is built (2026-12-27). These rules are the code.**

- **Create a customer writes both planes.** The create act runs five steps in this order: the door is configured, the rank, the check of the app, the Console, the app. The code is `operator_console/src/app/api/operator/provision/route.ts`. The flag is `OPERATOR_PROVISION_BOTH_PLANES`.
- **The gateway door** is `POST /internal/operator/organizations/{slug}/provision` (`gw/routes/operator.py`, `provision_company`). It reads the name and the owner from the Console, and it takes no body. It makes one company and never sweeps.
- **The door changes no company that exists.** It answers `created: false` when the Console owner is an active owner there. Else it refuses. So it cannot set a removed or suspended owner back to active.
- **The check** is the same door with `?check=true`. It runs the same SQL in a transaction that it rolls back. It is the only call that can say that an address is in another company.
- **After the Console write the answer is a 200.** It holds the minted key, which exists nowhere else. When the app does not make the company, the answer says `pending` and the reason.
- **A customer of another server** gets the Console write only, and the answer says so. The tenant door of this console reaches one gateway.
- **The sweep stays as the repair.** It shares one function with the door, `create_placed_org` (`auth/console_resolve.py`).
- **Each deployment names the new act.** `organization_provision` is an opt-in act. Aroh names it in `GATEWAY_OPERATOR_ACTS` (`deploy/gcp/env/app.env.template:124`).
- **The Console provision has its checks** (`customer_console/main.py`, `provision`). It refuses a `deleted` or `cancelled` org, and the owner seat passes `decide_assignment`. A repeat on a complete org changes nothing. By an operator it leaves one record that says so (task 7024), and by a box it leaves none. An operator cannot add a second owner by a create. These rules are not behind the flag, so both products get them at the release.
- **The customer page** shows who joined and who waits, from the billing registry. An owner reads as joined from the create, before the first sign-in.

SGN-9 is not built. Its rule stays the plan:

- **The hand doors go OFF.** SGN-9 makes `member_add` an opt-in act, as `member_make_owner` is. Aroh names both acts today (`deploy/gcp/env/app.env.template:124`), and SGN-9 takes both out of that template. §4.8 lists the effect. Assign seat stops adding a member. The code stays for one release as a repair path, then a later slice removes it.

### 4.7 Both products, one path

Aroh is a brand layer (Ishaan, 2026-12-12). The landing, the domain claim and
the seat rule hold no `BRAND` test. `arohLook()` changes the skin of the
screens only. The fence of task 6217 covers a new fork.

### 4.8 What a flag flip changes for people who exist

A merge changes nothing, because each flag is OFF. A flip on a box changes
these things for its members. So each flip names them in its question, and
waits for the person who decides (§7).

| Flip | The effect on a company that exists |
|---|---|
| `SIGNIN_LANDING_ENABLED` | Each `invited` row becomes `active` at that person's next sign-in, when the company has a free seat |
| The same, on Aroh | The Console seat step starts at each sign-in. A member with no seat takes a free one. A member with no seat, in a company with no free seat, cannot sign in. A member who holds a seat still signs in. With `SEAT_WAITING_ORGS` off for that company, the refusal says "Ask your admin for an invite". With it on, the person gets the waiting card |
| The same, on Aroh | The Console lifecycle rule starts. A company that the Console holds as suspended or deleted cannot sign in |
| The same, on Aroh | A member whom the Console lists in no org gets no company. The Console answers "no org" for that address |
| The same | A Microsoft sign-in with no `xms_edov` is refused. That person signs in with Google or the email code |
| The same, on Aroh | The first sign-in writes the Console state of the company and the end of its trial (`registry_status`, `registry_trial_ends_at`). Its admins then see `AccountStateBanner` on each page: "Free trial", "Your free trial has ended", a late payment, a suspension or a cancellation. No other member sees it, and it locks nothing |
| The same, on Aroh | A member whom the Console holds as removed or suspended is refused, although the tenant row is active |
| The same | A paused or removed person sees the new screens |
| The same | A session that was open before the flip holds no proof of its address. `/auth/me` still names the company of a paused, removed or invited row to that session. To close this, end the older sessions at the flip |
| `SEAT_WAITING_ORGS` for a company | Alone, it changes nothing for a person. With `SIGNIN_LANDING_ENABLED` on, a member with no free seat gets the waiting card. The admins see the count on the Seats tab, and the mark on the Members list. A 409 also forgets the older admission of that person, so a Console outage does not admit them |
| `DOMAIN_JOIN_ORGS` for a company | Nothing, until the owner of that company turns the join on |
| The next release after SGN-9 merges | On Aroh, the operator acts `member_add` and `member_make_owner` stop. An operator can no longer add a member or make an owner by hand |

**The order of the two seat flags.** On Aroh, `SIGNIN_LANDING_ENABLED` and
`SEAT_WAITING_ORGS` go on together, or `SEAT_WAITING_ORGS` goes on first. Never
turn `SIGNIN_LANDING_ENABLED` on alone. A member with no seat, in
a full company, would then read a refusal that names the wrong cause. To turn
them off, turn `SEAT_WAITING_ORGS` off last. The Aroh deploy refuses the
landing alone: `AROH_SIGNIN_LANDING=on` needs `AROH_SEAT_WAITING=on` (task 6956).

**No flip before the report is clean.** SGN-1 ships one read-only report,
`scripts/signin_landing_report.py`. It lists these things:

- Each member who would get the waiting card. When more members have no seat than there are free seats, the sign-in order decides. The report then lists each of them, with both counts. It counts each seat tier apart.
- Each member whom the Console does not list.
- Each member whom the Console lists in another company, or in more than one.
- Each member whose Console membership is removed or suspended, with no seat.
- Each org that the Console would refuse.
- The Console state and the end of the trial of each org, for the banner.

On Aroh, `infra.sh report signin_landing` runs it with `--counts`: counts for
each org id, and no address (`deploy/gcp/RELEASE.md` §11, task 6733).

The report stops on an app box, because the resolve takes no seat there. Before
the first flip on a box, Ishaan reads the report. He decides for each line, for
example more seats for a company. No slice changes those companies. The flip
waits for his yes.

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
| G5 | At the seat limit the person reads "Ask your admin for an invite" | `auth/console_resolve.py:2551-2571`, `cp/app/signin/errorCopy.ts:86-87` | The waiting card, from the code `seat-waiting`. Before that code, a full company and a suspended one give the same answer (`cp/auth.ts:400-410`) | SGN-7 |
| G6 | The Console resolve does not read the membership status. It admits a removed member | `cc/store.py:2499-2503`, `cc/main.py:6786-6818` | The landing reads the status first | SGN-1 |
| G7 | No code reads `hd` or `tid`. The one domain reader files a request and makes no member | `auth/access.py:483-487`, `:521-562` | Join by domain | SGN-3, SGN-4 |
| G8 | `organization.domain` is plain text, with no proof. Signup and the sweep never set it | `infra/postgres/130_org_access_control.sql:41`, `packages/acb_common/acb_common/provisioning.py:172` | `organization_domain` (built dark in SGN-3), set at creation | SGN-3, SGN-5 |
| G9 | The session token keeps the address and the provider only | `cp/auth.ts:444-457` | The claims reach the gateway, and rung 4 stores the key | SGN-4, rung 4 |
| G10 | No code compares the domain of a join with `hd` or `tid` | `cp/lib/entraEmailVerified.ts:58-66` | The `directory` proof mode | SGN-4 |
| G11 | Closed by SGN-6. A new company got 1 seat (Metorite), 25 (Aroh), or 5 only in the operator form | `packages/acb_common/acb_common/settings.py`, `cc/main.py`, `cp/app/signup/SignUpForm.tsx`, `workbench/operator_console/src/app/NewCustomer.tsx` | 5 on each path | SGN-6 |
| G12 | Closed by SGN-8, behind its flag. With the flag OFF, the operator create writes the Console only, and the sweep makes the org and its owner later | `workbench/operator_console/src/app/api/operator/provision/route.ts`, `auth/console_resolve.py`, `bootstrap_placed_orgs` | One act, both planes | SGN-8 |
| G13 | Closed by SGN-8. The Console provision had no lifecycle check and no cap check for the owner | `cc/main.py`, `_refuse_existing_org` and `_seat_the_owner` | Both checks | SGN-8 |
| G14 | Assign seat on Aroh makes a member by hand. Make owner gives a role by hand | `workbench/operator_console/src/app/api/operator/seats/route.ts:118-171`, `gw/routes/operator.py:611-716`, `:834` | OFF, then removed | SGN-9 |
| G15 | Break-glass has no rank, and on Aroh it is the only operator path | `cc/auth.py:492-518`, `workbench/operator_console/src/lib/makeOwner.ts:80` | A named operator | Rung 8 |
| G16 | A `deleted` org is terminal. Purge is off on Aroh | `cc/lifecycle.py:162-172`, `gw/routes/operator.py:186-205` | Purge with a rank check | Rung 8 |
| G17 | The alias map is read by three operator doors only | `gw/routes/operator.py:241-294`, `auth/console_resolve.py:2066` | One alias function | SGN-1 |
| G18 | One address holds one person row | `infra/postgres/162_app_user_email_case.sql:41-42` | PLN-26 (not this spec) | Rung 5 |
| G19 | More than one company gives the refusal `WorkspaceChooserRequired` | `auth/console_resolve.py:2585-2590` | PLN-27 (not this spec) | Rung 5 |
| G20 | A removal ends the access cache of one process only. The session token is not revoked | `auth/access.py:162`, `gw/routes/admin/members.py:479`, `cp/auth.ts:247` | Each process, within 60 seconds | Rung 7 |
| G21 | Both address checks are off unless a variable is set. An invite needs no proof | `cp/lib/googleEmailVerified.ts:19`, `cp/lib/entraEmailVerified.ts:28`, `cp/auth.ts:349-366` | Each landing needs a proof | SGN-1 |
| G22 | The public mail list holds 25 domains | `auth/access.py:509-518` | One copied list of free and disposable domains (built in SGN-3) | SGN-3 |
| G23 | The Console client folds "no free seat" into the source `console-error`, with three other answers | `auth/console_resolve.py:2550-2571` | The code `seat-waiting`, and the waiting card | SGN-7 |
| G24 | The Console has no door for a member write with no admin actor | `customer_console/main.py:8106-8176`, `auth/console_resolve.py:958-991` | One door for a join by domain, under the deployment key | SGN-4 |

**Writes that make a member or change a member's status, outside
`provision_member`, today.** The landing must not add one. The list at
`880e935bcd`:

- `_BOOTSTRAP_OWNER_SQL` (`auth/access.py:2156`). It sets a row to `active` with no guard on the status. This plan does not change it. It is a finding for the board.
- `_PROMOTE_APP_USER_SQL` (`auth/access.py:1151`).
- The status PATCH (`gw/routes/admin/members.py:411-419`).
- `remove_member_rows` (`gw/routes/admin/members.py:571-581`).
- The owner insert of `infra/postgres/201_provision_org_owner_tenancy.sql:126`.
- `mirror_membership_status` (`auth/access.py:988-1035`), for the shadow row.

Other statements write a name, a role or a visit stamp on a row that exists.
They make no member, so they are not in this list. SGN-4 adds a structural
test that finds each statement of the list. A new one fails the test.

---

## 6. The decisions, and five questions

### 6.1 What the plan keeps

| Decision | Its words | The plan |
|---|---|---|
| D12 | "Visibility is private → Center → org, plus ad-hoc groups by invite" | Keep. A joiner gets the member role and no group |
| D15 | "The tenant boundary is a ROW, not a deployment." | Keep. The domain table has row level security: any session reads it, and only the bound tenant writes its own rows (§4.2). No new `SECURITY DEFINER` function |
| D19.3 | "Hard cap: assigning beyond `seats_purchased` is blocked with a buy-more prompt — purchase is always an explicit act." | Keep. The join never buys a seat |
| D32.5 | "a seat is consumed at first successful sign-in resolution, not at invitation" | Keep. The join is a sign-in |
| D50 | "no accept-token, ever." "first sign-in auto-activates an `invited` member, guarded to `invited` ONLY." | Keep. SGN-1 makes D50.3 true on each box |
| D51 | "`app.<domain>` is the only product hostname." "multi-org is a SESSION-CLAIM choice, later." | Keep |
| D64, D70, D71 | Staff sign in through one directory, by the `hd` claim, with a registry mode | Keep. Rung 8 turns the built mode on for Aroh |
| D72 | "Operator elevation is OFF by default. Role alone decides" | Keep |
| D123 item 3 | "Ten users per organization is a soft cap that matches `MAX_TEAM_SIZE`." | Keep. Five is the start. The most at signup stays a setting of each deployment (10, and 250 on Aroh by task 6341) |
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
| Q1 | D-OB-7: "Join before create is OFF until an org admin turns it on", because "it reveals that an org exists, and only the org should choose that". `seat_plans.md` §8a.1 rule 7: "The match uses the exact address, never the domain." OB-22 sends a request to a queue | A person who proved an address at a claimed domain presses Join and is a member at once, with no approval. For a NEW company the switch is ON, and the founder can turn it off on the form. A company that exists keeps it OFF until its owner turns it on. **The cost:** before rung 6, any person with one mailbox at the domain can make a second company with the same name and offer the same domain (§10 risk 1). The safe choice is OB-22 as written: a request that an admin approves | Ishaan for Aroh. Vijay for Metorite |
| Q2 | No rule exists. D70.3 warns, for staff: "a domain match alone admits anybody who receives mail at a staff domain." | The default proof mode for a join is `verified_address`, with the limits of §4.4. A company can choose `directory`. The reason: the role is member, an admin sees each join, and many small companies hold no Google Workspace | Ishaan for Aroh. Vijay for Metorite |
| Q3 | CP-2c: "The self-serve seat bound is TEN." Metorite starts a signup with 1 seat, and Aroh with 25 (task 6341). D-SEAT-2: with no free seat, "admit the member" and show the card in the shell. `console_resolve.py:2550`: a new answer code is "a decision for the owner" | Each new company starts with 5 seats, on both products and both arms. At the limit, the person stays at the sign-in page with the waiting card, and no session starts. The Console client gets the code `seat-waiting`. **Answer for the seat number: 5, on both products** (3A, Vijay, 2026-12-27, task 6610) | Ishaan for Aroh. Vijay for Metorite |
| Q4 | Tasks 6348 and 6438: an operator assigns a seat that makes a member, and makes an owner. `launch_surface.md` §7: "we are not adding a door that creates people inside a customer's organization." | SGN-9 turns both doors OFF on each deployment, after the demo of SGN-8 passes. A later slice removes the code | Ishaan |
| Q5 | `building_blocks.md` §4.9: a member or role write is one of "the four acts that always ask". `customer_console.md` R11: under a deployment key "the org is DERIVED, never named" | Record one exception to each rule, for a join by a domain that the owner of the company turned on. The join writes the member role with a notice to each admin. One Console door lets the gateway name an org that is placed on its own deployment. The owner then adds the new key capability on each box by hand | Vijay. Ishaan adds the capability on Aroh |

**The answers.** Vijay, the owner, answered on epic task 6610 on 2026-12-27 at
09:09 UTC: "Approve all: 1A, 2A, 3A and both exceptions".

| # | The answer | What it says |
|---|---|---|
| Q1 | **1A, approved** | A person joins at once by the domain, with the role `member`. The join is ON for a new company. It is OFF for a company that exists, until its owner turns it on |
| Q2 | **2A, approved** | Any address that Google, Microsoft or the email code checked can join. A company takes at most 10 joins a day, and never more than its seat limit |
| Q3 | **3A, approved** | A new company starts with 5 Standard seats (tier `core`), on both products. At the limit the person gets the waiting card. Nobody buys a seat by code. A company that exists keeps its seats |
| Q4 | No answer | SGN-9 waits for Ishaan |
| Q5 | **Both exceptions approved** | `building_blocks.md` §4.9: a join by a domain that the owner of the company turned on needs no new question. `customer_console.md` R11: one Console door may name an org, and only an org on that deployment |

**Not a question, and a point for the reviewer of SGN-3.** The table
`organization_domain` is the first table that any session reads and only its
tenant writes. R5 (a) asks for a reason, and §4.2 gives it. If the reviewer of
SGN-3 refuses that class, the slice stops and asks the owner. The plan asks
for no new `SECURITY DEFINER` function (D264).

SGN-4c amends D-OB-7 (`onboarding.md` §12.10) and §8a.1 rule 7 (`seat_plans.md`)
with this answer. SGN-4b recorded the two exceptions of Q5 in
`building_blocks.md` §4.9 and `customer_console.md` §6.

---

## 7. Flags

Each flag is OFF by default. A merge is not a flip (D218). Each flag gets a
dated flip task on the day its slice ships (D265 rule C). Each flip question
names the effects of §4.8.

| Flag | Kind | What it gates | Who decides the flip |
|---|---|---|---|
| `SIGNIN_LANDING_ENABLED` | Deployment, on the control plane and the gateway | The landing call on each sign-in, the proof of the address, and the `membership_state` screens. Also one read of the join list for a person with no company, with the join off too. A fault of that read shows the fault screen before the no-company screen | Ishaan for Aroh. The owner for Metorite |
| `DOMAIN_JOIN_ORGS` | Per org, in `flag_registry.py` | The domain control in Settings, and case 6 | The same |
| `SIGNUP_DOMAIN_CLAIM_ENABLED` | Deployment, on the gateway only | The domain line on the new company form, and the claim at creation. ⚠️ **It goes on last.** The line promises a join, so SGN-4 is live, `SIGNIN_LANDING_ENABLED` is on and `DOMAIN_JOIN_ORGS` is `*`. The gateway checks the two flags. With one of them off, it offers no line and writes no claim, because no list of ids can hold a company that does not exist yet. No code checks SGN-4. ⚠️ **The seats go first too.** SGN-6 gives a new company 5 seats, so production serves SGN-6 and `SEAT_WAITING_ORGS` is `*` before this flip. Without them, a colleague with no free seat gets a plain refusal. No code checks that. ⚠️ **This flag makes risk 10 of §10 the default.** A second company on one domain claims it with no deliberate act, and the request queue of the first company then stops. The founder is not told, because the words would name another customer. Read risk 10 before the flip | The same |
| `SEAT_WAITING_ORGS` | Per org, in `flag_registry.py` | The `seat-waiting` code, the waiting card and the admin's count | The same |
| `OPERATOR_PROVISION_BOTH_PLANES` | Operator console | The create act calls the gateway door | Ishaan |

**The order of the flips.** `SIGNIN_LANDING_ENABLED` goes on before
`DOMAIN_JOIN_ORGS`, on the same box. A claim trusts the address of the session,
and only the landing refuses a sign-in with no proof of its address. SGN-4a to
SGN-4e are live first too, because the switch promises a join. No code checks this order.
So the person who flips the flag checks it. A session that opened before the
landing flip holds no such proof, so wait for the old sessions to end.

Four more conditions hold for the flip of `DOMAIN_JOIN_ORGS`.

- **The owner must decide on the age of a proof** (§4.3). Today a proof is good for as long as the session.
- **The Console runs the release of SGN-4d-1 first.** An older Console has no `POST /registry/resolve/check`, so each list that holds a company would be a 503. A list with no company asks no Console. A person whom a company lets in would then read the fault screen, and never the list.
- **The workbench runs the release of SGN-4d-2.** An older one draws no join screen, and the switch in Settings would promise a join that nobody can press.
- **`SEAT_WAITING_ORGS` lists the company first.** A join can find no free seat, and it leaves an invited row. After a reload the person reads "You are invited to Acme Labs. Sign in again to open it." That is not true while no seat is free. With the flag on, the next sign-in gives the waiting card of SGN-7, which is true and has its own **Check again**. With it off, the join answers `ask-admin`, and the next sign-in tells the person to ask an admin for an invite. The 5 seats of SGN-6 make this rare, and they do not prevent it.

The seat default of SGN-6 is a setting, not a flag. `GATEWAY_OPERATOR_ACTS`
exists and holds the hand doors of SGN-9.

---

## 8. The slices

Each slice is AGENT-SAFE to build. The owner answered Q1, Q2, Q3 and Q5 on 2026-12-27 (§6.2),
so SGN-3 to SGN-7 wait for no answer. A flip on production is not part of a
slice, and it is OWNER-GATE: Ishaan for Aroh (D270), the owner for Metorite. A
migration takes the next free number at build time (R1), and each one only
adds (R6). "R8" means that the test runs on a real database. "Needs" names
what must be true before the slice starts. Metorite holds the state of each
task (D118).

### Rung 0: what is broken on production today

Rung 0 has no demo task. Each slice posts its evidence on its own task.

| Slice | Task | What a person gets | Tier | Needs | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|---|---|
| **SGN-1** | 6614 | An invited person gets in at the first sign-in, on each deployment | HIGH | Nothing | With the flag on both sides, an invited member with a free seat becomes active, and the company opens. A suspended or removed row does not change. Each case that opens a company runs the Console seat step, and each Console refusal of today still refuses. A gateway with no Console wiring refuses, unless `ACB_ENV=dev`. A sign-in with no proof of the address is refused, for each case. A Console slug with an alias reaches its tenant org on the landing, the sweep and the doors. No control-plane route passes a browser body to `/signin/`. With the flag off on one side or both, sign-in does not change. The report of §4.8 exists, lists each member who would get the waiting card and each member whom the Console does not list, and writes nothing | `tests/unit/test_signin_landing_r8.py` (new, R8, with mutation testing), `tests/unit/test_invited_member_promotion.py`, `tests/unit/test_operator_org_alias.py`, `cp/lib/signinClaims.test.ts` (new, structural) | `SIGNIN_LANDING_ENABLED` | None |
| **SGN-2** | 6615 | A paused or removed person reads a true screen | STANDARD | SGN-1 | `/auth/me` returns `membership_state`. `AccessGate` shows one screen for each state, in both brands. A suspended or removed person sees no "I was invited" act and no "Create my company" act. Captures in light and dark, at 390 px and 1280 px | `tests/unit/test_no_membership.py`, `cp/components/onboarding/membershipState.test.tsx`, `membershipStateActs.test.tsx`, `noMembership.test.tsx`, `noMembershipChooser.aroh.test.tsx` | `SIGNIN_LANDING_ENABLED` | None |

Task 6592 owns the per-org provision door. It is rung 0 work of its own task.

### Rung 1: a colleague with the company domain signs in and is in

Demo: on one pilot company, a second person signs in with the company domain.
That person presses Join, and is in the company with no invite.

| Slice | Task | What a person gets | Tier | Needs | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|---|---|
| **SGN-3** | 6616 | An owner turns on "people at my domain can join" | HIGH | Q1, and the table class point of §6.2 | The table exists, with a unique domain only where the proof is `dns`. Only `acb_auth/access.py` names it. A session bound to org A cannot write a row of org B, and any session can read. The owner claims only the domain of the session address. A public domain is refused, from the one copied list, and a subdomain does not match. `_organization_for_email` reads the new table. Two orgs on a real database can each hold a `founder_address` claim on one domain | `tests/unit/test_organization_domain_r8.py` (new, R8), `tests/unit/test_organization_domain_source.py` (new, structural), `tests/unit/test_organization_domain_route.py`, `tests/unit/test_public_mail_domains.py`, `tests/unit/test_signin_requests.py`, `cp/app/settings/organization/whoCanJoin.test.tsx` | `DOMAIN_JOIN_ORGS` | 865: `organization_domain` |
| **SGN-4** | 6617 | A person with that domain presses Join and is a member | HIGH | SGN-1, SGN-3, Q1, Q2, Q5. For the demo, the new key capability on the box | Case 6 holds for Google, Microsoft and the email code, by the proof mode of the company. The join screen lists each company with the join on, at most five. A press makes a member with the role `member`, through `provision_member`. The Console gets the join through its new door under the deployment key, with no stand-in actor, and the joiner gets a seat at that sign-in. An address that matches a suspended or removed row, with the plus tag off both sides, gets no join. The join screen shows the owner's address and the member count of each company. Join 11 in 24 hours becomes a request. Each admin gets one notice, and one audit row exists. The structural test finds no new member writer | `tests/unit/test_domain_join_r8.py` (new, R8, with mutation testing), `tests/unit/test_member_writers.py` (new, structural), `cp/lib/entraEmailVerified.test.ts`, and the fences of each slice below | `DOMAIN_JOIN_ORGS` | One column in 4c, and one in 4f |
| **SGN-5** | 6618 | A new company offers its founder's domain at creation | STANDARD | SGN-3, Q1 | The new company form shows the domain line and its switch for a non-public address. Signup passes the switch, and the operator create makes no claim. Captures in both brands | `tests/unit/test_signup_provision_route.py`, `cp/app/signup/signup.test.ts` | `SIGNUP_DOMAIN_CLAIM_ENABLED` | None |

**SGN-4 in seven slices.** One pull request was too large to review, so the audit
of 2026-12-27 split the row. The audit of 2026-12-29 split SGN-4d in two. The
"Done when" of the row binds the seven together.

| Slice | Task | What it adds | Tier | Needs | State | Fence (R7) | Migration |
|---|---|---|---|---|---|---|---|
| **SGN-4a** | 6944 | An owner withdraws the claims. The queue ignores a rival claim that is off. The join list shows the five largest live companies, each with an active owner and a member count | HIGH | SGN-3 | BUILT, dark | `tests/unit/test_organization_domain_r8.py` (R8), `tests/unit/test_organization_domain_route.py`, `tests/unit/test_public_mail_domains.py`, `cp/app/settings/organization/whoCanJoin.test.tsx`, `cp/e2e/who-can-join.spec.ts` | None |
| **SGN-4b** | 6945 | The Console door for a join by domain | HIGH | SGN-3 | BUILT, dark (pull request 5235, in main as `3c175676a0`) | `tests/unit/test_console_domain_join_r8.py` (new, R8), `tests/unit/test_console_domain_join.py` (new) | None |
| **SGN-4c** | 6946 | The join on the server, with the limit of 10 in 24 hours. A sign-in finishes a join that the Console did not hear | HIGH | SGN-4a, SGN-4b | BUILT, dark | `tests/unit/test_domain_join_r8.py` (new, R8), `tests/unit/test_domain_join_route.py` (new), `tests/unit/test_member_writers.py` (new) | 886: `app_user.joined_by` |
| **SGN-4d-1** | 7269 | The list of case 6, the proof claim in the session token (§4.3), and the two workbench routes. No screen. **Done when:** the list names at most five companies to a person with a proof and with no company on either plane. The route takes no seat and writes nothing. The sign-in dependency can still file the access request of a stranger. Each fault is a 503. The proof covers the address of the token, and no sign-in stops because of it. The browser sends the company only | HIGH | SGN-4c | BUILT, dark | `tests/unit/test_domain_join_r8.py` (R8), `tests/unit/test_domain_join_route.py`, `tests/unit/test_customer_console_resolve.py` (R8), `cp/lib/signinClaims.test.ts`, `cp/lib/signinJoin.test.ts` (new) | None |
| **SGN-4d-2** | 6947 | The join screen, in both brands, the line for a session with no proof, and one line on the sign-up form. It adds a row to `chat_parity.py` for each of the two calls | HIGH | SGN-4d-1 | BUILT, dark | `cp/lib/joinCompany.test.ts` (new), `cp/components/onboarding/joinCompany.test.tsx` (new), `cp/app/signup/joinInstead.test.tsx` (new), `cp/e2e/join-company.spec.ts` (new), `cp/lib/signinJoin.test.ts`, `tests/unit/test_domain_join_route.py`, `tests/unit/test_chat_parity.py` | None |
| **SGN-4e** | 6948 | Each admin sees each join. It is one "Needs you" provider through `register()` in `routes/shell/needs.py`, with one stable id for each join. The bell needs a task, so it cannot carry this, and no notification table is added | STANDARD | SGN-4c | Not started | Named when it is built | None |
| **SGN-4f** | 6949 | The `directory` proof mode | HIGH | SGN-4d-2 | Not started. The demo of rung 1 does not need it | `cp/lib/entraEmailVerified.test.ts` | One: the proof mode |

### Rung 2: five seats, and the sixth person waits with a clear card

Demo: a company with 5 seats and 5 members. A sixth person signs in and sees
the card. The admin frees a seat, and the company opens for the sixth person.

| Slice | Task | What a person gets | Tier | Needs | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|---|---|
| **SGN-6** | 6619 | Each new company starts with 5 seats | HIGH | Q3 | Signup, the Console provision and the operator form each give 5 with no input. Aroh and Metorite give the same number. A company that exists keeps its grants. The team size field still accepts up to the bound of the deployment | `tests/unit/test_signup_provision_route.py`, `tests/unit/test_aroh_self_signup.py`, `tests/unit/test_customer_console_lifecycle.py` (R8), `tests/unit/test_console_bootstrap.py` (R8, `reconcile()`), `tests/unit/test_console_provision_slug_shape.py`, `cp/app/signup/signup.test.ts`, `cp/app/signup/signupFields.test.tsx`, `workbench/operator_console/src/lib/provision.test.ts` | None (a setting) | None |
| **SGN-7** | 6620 | At the limit, the person waits outside the app and the admin sees it | HIGH | SGN-1, Q3 | The Console client returns `seat-waiting` for 409 `seat_cap_exceeded`, and the three other answers stay as today. At that code no session starts, an invited row stays `invited`, and the card shows on the sign-in page in both brands. Each owner and admin sees the count, Add seats and Free a seat. After a seat is free, Check again admits the person and clears the waiting row. A member with a released seat gets the same card, after the cache time of the resolve. The Assign of the Seats tab still works, and it gives the seat to a person who waits. The "no seat is free" line shows only for the code `seat-waiting`, and never for a suspended or unpaid org. No code writes a grant | `tests/unit/test_seat_waiting_r8.py` (new, R8, with mutation testing), `tests/unit/test_customer_console_seats.py` | `SEAT_WAITING_ORGS` | One: the waiting list |

### Rung 3: an operator makes a customer and touches no member

Demo: Ishaan makes a test customer on Aroh. The owner signs in, then a
colleague. No operator act names a member.

| Slice | Task | What a person gets | Tier | Needs | Done when | Fence (R7) | Flag | Migration |
|---|---|---|---|---|---|---|---|---|
| **SGN-8** | 6621 | The create act makes the company in the app at once | HIGH | None. SGN-8 built the door | One create writes the Console org and the tenant org, with the owner active as owner. A second create changes nothing: by an operator it writes one `org.provision` record with `changed: false`, and by a box it writes none. A `deleted` or `cancelled` org is refused. The owner seat passes `decide_assignment`. An owner with a row in another company is refused with a clear reason. The Aroh template names the new act. The customer page shows who joined and who waits | `tests/unit/test_operator_provision_both_planes_r8.py` (new, R8), `tests/unit/test_customer_console_lifecycle.py`, `workbench/operator_console/src/lib/provision.test.ts` | `OPERATOR_PROVISION_BOTH_PLANES` | None |
| **SGN-9** | 6622 | No operator button makes a member | HIGH | The demo of SGN-8, Q4 | `member_add` joins `OPT_IN_ACTS`. No env template names `member_add` or `member_make_owner`. Assign seat writes a seat count only. The customer page holds no "Make owner" | `tests/unit/test_operator_door.py`, `tests/unit/test_operator_member_add.py`, `workbench/operator_console/src/lib/seatAssign.test.ts` | `GATEWAY_OPERATOR_ACTS` | None |

### Later rungs, one line each

| Rung | Task | What a person gets | Note |
|---|---|---|---|
| 4 | 6626 | An account is tied to the provider's own id, so a changed address cannot take it | The gateway checks the raw ID token. A table holds the key. It reports for one release, then it refuses |
| 5 | 6627 | One person opens several companies and joins a second one by domain | PLN-26 to PLN-29 of `seat_plans.md` own the build. This spec adds the domain offer on the screen of §8a.2, and "Create a new company" for a removed person |
| 6 | 6628 | A real admin proves a domain by DNS. Then only that company shows for the domain, and its people join with no press | Also the takeover of a `founder_address` claim. No org data moves |
| 7 | 6629 | A removed person loses each session in 60 seconds, and a directory can add and remove people (SCIM) | SCIM needs SAML first |
| 8 | 6630 | Each operator act has a name and a rank, so purge can be on with a rank check | On Aroh each operator act is break-glass today (G15, G16). `OPERATOR_IDENTITY_ENABLED` exists. `workbench/operator_console/src/lib/route_gate.test.ts` is the fence |

Plan rungs 4 to 8 again after the demo of rung 3 (playbook §6d rule 8).

**The demo tasks.** Rung 1: 6623. Rung 2: 6624. Rung 3: 6625.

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

1. **A person with one mailbox at the domain makes a false company.** A former employee, or an early one, makes "Acme Labs" first and offers the domain. A colleague who picks it is a member there, and its admin is the attacker. Before rung 5 that colleague cannot then join the real company with the same address. Five false companies push the real one off the list. Three things reduce this. The join screen shows the owner's address and the member count of each company, with the most members first. The real owner can invite a colleague, and an invite wins over the list. `directory` mode and rung 6 (DNS) close it. **This is the cost of question 1**, and the safe choice there is a request that an admin approves.
2. **A person joins the wrong company of two real ones.** The join screen names each company and its owner. An admin of the wrong one can remove the person. Before rung 5, that person then needs an invite to another address from the right company.
3. **A shared or catch-all mailbox makes many members.** Each one proves an address by a code. Four things bound the harm. They are the limit of 10 joins a day, the seat limit, the admin notice and the off switch. A company that needs more chooses `directory`.
4. **A former employee still reads the mailbox.** A removed row blocks the join, with or without a plus tag. Another case stays open. A person with no row, who still reads a mailbox of the domain, can join as a member. The admin sees the notice. `directory` mode closes this for a company with a managed directory. A catch-all mailbox also defeats the plus tag test.
5. **A free mail domain is not on the list.** Then a founder can offer it, and strangers with that domain see the company's name on the join screen. The copied list holds thousands of domains, and a test warns when the copy is older than 180 days. The owner can turn the join off.
6. **The landing sits on the sign-in path of each member.** It ships behind a flag on both sides. With the flag off the path does not change. SGN-1 has an R8 test with each combination.
7. **The flip changes who can sign in.** §4.8 lists each effect, and the report runs first.
8. **Any session can read the domain table.** It holds org ids, domains and dates, and no data of a person. A company's domain is readable with no tenant bound today too (`organization.domain`, `access.py:521`). One module reads the table, and a structural test holds that. Only the bound tenant writes its own rows.
9. **The two planes disagree.** The join writes the tenant row as `invited` first, and then calls the Console (§4.4). A failure after the first write leaves an invited row that the Console does not know. **SGN-4c closes this.** The next sign-in, or the next press, calls the door again and then asks for the seat. It makes one call for each sign-in, for 7 days (§4.4). After that an admin invites the person. The reconciler of CP-2e repairs companies and never members, so it is no help here.
10. **A second claim stops the queue of the first company.** The queue reader refuses when two companies match. An owner with an address at a rival's domain can make a claim, and the rival's queue then gets nothing. **SGN-4a closes a part of it.** An owner can withdraw a claim, and a claim that is off no longer counts against another company. **One part stays open, and it is a condition of the flip:** a rival claim that stays ON still stops the queue of the first company. So does the claim of a rival that is suspended, or whose flag went off again. With the flag off nobody can make a claim. SGN-4c changes nothing here. A join never reads the queue rule, because the person picks the company by name.

---

## 11. Rejected

- **Trust the email domain alone.** Microsoft's `email` claim is not proof, and an attacker can set it.
- **A domain column on the Console.** The Console has no RLS and no tenant session. The join needs the tenant plane, and `organization.domain` already lives there.
- **Ask to join as the only mode (OB-22 as written).** It keeps a person outside until an admin acts. That is the failure of 2026-12-23.
- **Admit the sixth person as an active member with a card over the app.** The gateway gates on the status only, so each API would serve that person. It breaks D19.3.
- **Let an active member in with no seat.** A release and a new assign would then put any number of people on 5 seats. It breaks D-SEAT-3.
- **Give a seat to the longest wait when an admin adds one.** No gateway code runs when seats are added. The person presses Check again, or an admin presses Assign.
- **One company for each domain, by the first claim.** An early employee would own the company domain, and each colleague would land in that tenant.
- **A `SECURITY DEFINER` lookup.** D264 allows one such function, for mail search.
- **Turn on the Console resolve on Aroh and stop there.** It repairs the invitee, and it leaves the alias gap, the removed member and the join by domain.
- **A second resolve for Aroh.** Two arms with different rules caused this task.
