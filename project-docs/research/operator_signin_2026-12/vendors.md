# How other admin consoles name their staff and record each change

<!-- ste-tier: strict -->

Read on 2026-12-28 for task 6967. Each fact has its source page. A line with
**Not confirmed** has no source page that states it.

## Stripe

| Fact | Source |
|---|---|
| An administrator adds and removes team members, and changes their roles. One member can hold more than one role | <https://docs.stripe.com/get-started/account/orgs/team> |
| An administrator can make two-step sign-in mandatory for all members | <https://docs.stripe.com/get-started/account/orgs/team> |
| Single sign-on (SAML 2.0) can be mandatory for all users | <https://docs.stripe.com/get-started/account/sso> |
| The security history has a filter by date and by act. It exports to CSV | <https://docs.stripe.com/get-started/account/orgs/team> |
| The log holds sign-ins, password changes, role changes, invites and each create, update and delete of an API key. Stripe keeps it for 6 months | <https://docs.stripe.com/activity-logs> |
| The act `api_key_viewed` records that a user showed a live key | <https://docs.stripe.com/activity-logs> |
| Each entry holds the actor (the address of the user), the type, the time, the account and the details | <https://docs.stripe.com/api/v2/iam/activity-logs/object?api-version=preview> |
| Stripe shows a new live secret key one time only | <https://docs.stripe.com/keys> |

**Not confirmed:** an IP address on each entry of the security history.

## Cloudflare

| Fact | Source |
|---|---|
| An audit record holds the account, the act with its result (`success` or `failure`), the actor, the resource, the time and a record id | <https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/> |
| The actor has a type: `user`, `account` (an API token of the account), `cloudflare_admin`, `delegated_service` or `system` | <https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/> |
| The record says how the actor came in: `dash`, `api_key`, `api_token` or `oauth`. It holds the id and the name of a token | <https://developers.cloudflare.com/api/resources/accounts/subresources/logs/subresources/audit/methods/list/> |
| Cloudflare keeps the records for 18 months | <https://developers.cloudflare.com/fundamentals/account/account-security/audit-logs/> |
| The older set of records holds `OldValue` and `NewValue` | <https://developers.cloudflare.com/logs/reference/log-fields/account/audit_logs/> |
| Single sign-on binds each user of the mail domain | <https://developers.cloudflare.com/fundamentals/manage-members/dashboard-sso/> |
| For a lock-out, Cloudflare tells the customer to keep an API token ready that can turn single sign-on off | <https://developers.cloudflare.com/fundamentals/manage-members/dashboard-sso/> |

**Not confirmed:** a statement that nobody can change an audit record.

## Google Workspace, Admin console

| Fact | Source |
|---|---|
| An admin log event holds the event, the address of the actor, the date, the IP address, the setting name, the old value and the new value | <https://knowledge.workspace.google.com/admin/reports/admin-log-events> |
| Google keeps these events for 6 months. An administrator cannot delete them | <https://knowledge.workspace.google.com/admin/reports/data-retention-and-lag-times> |
| Google says: have more than one super admin, each a different person, and share no sign-in | <https://knowledge.workspace.google.com/admin/users/security-best-practices-for-administrator-accounts> |
| The `hd` parameter of the request only changes the sign-in screen. The server must check the `hd` claim of the ID token. A token with no `hd` is not an account of a Workspace | <https://developers.google.com/identity/openid-connect/openid-connect> |

## The emergency path and the record, in general

| Fact | Source |
|---|---|
| Microsoft Entra: keep 2 or more emergency accounts, raise an alert on each use, review each use, and test the accounts at least each 90 days | <https://learn.microsoft.com/en-us/entra/identity/role-based-access-control/security-emergency-access> |
| Google Cloud: plan the emergency accounts before the day that single sign-on fails | <https://docs.cloud.google.com/architecture/blueprints/security-foundations/operation-best-practices> |
| OWASP: each event records when, where, who and what, and the result | <https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html> |
| OWASP: protect a log from a change, copy it to a read-only place, and limit who reads it | <https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html> |

**Not confirmed:** a source page that says "change the emergency secret after
each use". The Entra page says to change it at intervals, and when a person
who knows it leaves.

## What the plan takes from them

1. Each person has an own sign-in. No two people share one (Google, Stripe).
2. A record names the actor and the type of the actor. A token is not a
   person, and the record says so (Cloudflare).
3. A record of a changed setting holds the old value and the new value
   (Google, Cloudflare).
4. A record holds the result. A refused act is a record too (Cloudflare, OWASP).
5. The log shows who showed or made a key (Stripe).
6. The emergency path exists before the lock-out, and each use raises an alert
   (Cloudflare, Entra).
7. Nobody edits the log from the console (Google, OWASP).
8. The vendors keep a log for 6 to 18 months. Our floor stays 12 months
   (`operator_identity_and_access.md` §7).
