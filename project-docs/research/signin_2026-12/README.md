# Sign-in and joining: the intent page (2026-12)

This is the intent page of sign-in and joining (D265). It is a research record
(see `../README.md`), so it owns no work and no status.
`specs/signin_and_joining.md` owns the work. Metorite holds the state, under
task 6610 (D118).

## What a person gets

A person presses **Continue with Google** or **Continue with Microsoft**, and
the right company opens. Nobody types a company name to find it. Nobody waits
for an operator or an admin to add them by hand.

| Person | What they get |
|---|---|
| Priya, who starts a company | She signs in, names the company, and gets 5 seats. Her colleagues with the company address can join with no invite |
| Arjun, a colleague with the company address | He signs in, presses Join, and he is in, as a member. Nobody invited him and nobody approves him |
| Meera, at a partner firm | Priya invites her address. She signs in and she is in |
| The sixth person in a company of 5 seats | One clear card: no free seat, and the admin knows. The company opens when an admin adds or frees a seat |
| A person whom an admin removed | A true line: you are no longer a member. No "I was invited" button |
| An operator | Makes the customer once. Then touches no member |

## What Ishaan said

Each line is from chat, 2026-12-23, after the customer of task 6592 could not
get in.

```text
We have to redesign the entire sign-in features and operator console, both for
Metorite and Aroh. Code changes only: Metorite and Aroh both hold real customer
data. People who sign in with their accounts should be able to open at once.
We should not do manual sign-in from the backend. Build it properly, like
professional sign-in apps.
```

His six points:

1. Continue with Google or Microsoft lands the person at once in the right flow: onboarding, then their company.
2. Anyone with the company's email domain gets in at once. No manual add, person by person.
3. Each new company gets 5 seats by default.
4. The operator console is not the only way in. An operator never makes a person a member by hand.
5. Both products, one code path.
6. Code only. No change of production data without his yes.

## What went wrong on 2026-12-23

- The operator made a customer, and the app had no company for it.
- The owner signed in and saw "Create my company".
- An invited person on Aroh stays invited, because no code promotes them there.
- A seat on the Console was not a membership in the app.

The spec, §5, holds each gap with its place in the code.

## The files

| File | What it is |
|---|---|
| `vendors.md` | How Slack, Notion, Linear and Atlassian let a person join, and what Google and Microsoft tell an app. Each fact has its source page |

## The ladder

| Rung | What a person can do at the end of it |
|---|---|
| 0 | An invited person gets in at the first sign-in. A paused or removed person reads a true screen |
| 1 | A colleague with the company address signs in and is in |
| 2 | A new company has 5 seats, and the sixth person waits with a clear card |
| 3 | An operator makes a customer and touches no member |
| 4 | An account is tied to the provider's own id |
| 5 | One person opens several companies |
| 6 | A real admin proves a domain by DNS |
| 7 | A removed person loses each session at once, and a directory adds and removes people |
| 8 | Each operator act has a name and a rank |

The board holds the state of each rung (D118). Each task is under task 6610.
The slices are tasks 6614 to 6622. The demos of rungs 1 to 3 are tasks 6623 to
6625. Rungs 4 to 8 are tasks 6626 to 6630.

Each slice task and each demo task sits under task 6610. Each one starts with a
**Why** line that links this page.

## What a walk on production must show

A rung closes only after a walk with real data (D265 rule B). The person who
walks signs in with a real address, as the person in the story. That person
posts on the demo task what worked, what misled, and what is missing.
