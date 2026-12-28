# Named sign-in for the operator console: the intent page (2026-12)

<!-- ste-tier: strict -->

This is the intent page of named staff sign-in and the record of each change
(D265). It is a research record (see `../README.md`), so it owns no work and
no status. `specs/operator_signin_and_record.md` owns the work. Metorite holds
the state, under task 6967 and epic 2253 (D118).

## What a person gets

| Person | What they get |
|---|---|
| An employee of Dewin, on the Aroh console | Presses **Continue with Google** with the `@dewin.in` account. The console opens with the role that an admin gave |
| An employee of Hathi Labs, on the Metorite console | The same, with the `@hathilabs.com` account |
| A person with the right address and no row in the staff list | One true line: you are not on the staff list. No access |
| A manager who asks "who changed this price?" | Opens Team, Activity. One row shows the person, the old price, the new price, the reason and the time |
| A person who looks at a price, a tier, a key or a customer | Reads "Changed by Priya, 3 days ago" beside it. One press opens the record |
| An admin, when a person leaves | Deactivates the person in Team, Staff. Each open session of that person ends at once |
| The company, when a person uses the emergency key | An alarm, and a red line in Activity. Nobody uses the shared key without a trace |

## What Ishaan said

From chat, 2026-12-28:

```text
Once this is done, we'll have to build a sign-in system for the operator
console. How do we plan a sign-in system for the operator console so that
everybody's task is recorded: who has changed what settings, and who is
responsible for each? Right now, it is task-based. Will be changing from staff
face to user side. To my understanding, Metorite uses Hathi Labs email IDs,
while Aroh uses Dewin's email IDs.
```

**How the plan reads it.** "Task-based" is read as "token-based": one shared
staff key opens the console today. Ishaan wants each employee to be a named
user. Metorite staff sign in with `@hathilabs.com`, and Aroh staff with
`@dewin.in`. The spec states this reading, and decision 1 asks him to confirm it.

## What is wrong today

- One shared secret opens the Aroh console. The log names `breakglass` for each act.
- A price change records the tier, and not the old price or the new price.
- The door to the customer's own data gets no name of the operator.
- A use of the shared key raises no alarm that a person sees.

The spec, §2 and §4, holds each gap with its place in the code.

## The files

| File | What it is |
|---|---|
| `vendors.md` | How Stripe, Cloudflare and the Google Admin console name staff and record changes, and the public advice on an emergency path. Each fact has its source page |
| `roles_vendors.md` | How 8 vendors build admin roles: the top role, the number of top admins, a role for a part of the accounts, and the record of a role change. For §11 of the plan (OPC-ID-9) |

## The ladder

| Rung | The demo on production |
|---|---|
| A, names | Ishaan signs in to `operator.aroh.si` with Google. He adds one operator, and Activity shows his name on that row |
| B, the full record | Ishaan asks "who changed the Balanced price?". Two presses show the person, the old price and the new price |
| C, no shared key | The console app holds no shared key. A test use of the emergency key raises the alarm in less than 5 minutes |
