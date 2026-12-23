# How other products let a person join a company (2026-12)

This is a research record (see `../README.md`). It owns no work and no status.
`specs/signin_and_joining.md` owns the work. An agent read each vendor page on
2026-12-23. A line marked **unverified** has no vendor page behind it.

## 1. The two models

| Model | Who uses it | The proof of the domain |
|---|---|---|
| The company proves a domain, then manages each account of it | Atlassian, Notion (Business and Enterprise), Linear (Enterprise SAML) | A DNS TXT record, a hosted file, or a connected directory |
| An admin approves a domain, and a person with that address joins | Slack, Notion | A member already has an address of that domain (Notion). Slack names no method |

## 2. What each vendor does

| Vendor | Join by domain | The proof | The role of the joiner | At the seat limit |
|---|---|---|---|---|
| Slack | Yes. An owner or admin approves domains. A person with that address joins from the sign-in page. SSO replaces it | Not stated | Not stated | Not stated. A request to join can wait for an admin |
| Notion | Yes. "Allowed email domains". Notion asks the person if they want to join | The domain must match the address of a member. DNS proof is for SAML only | Member. Owner on the Free plan | Not stated. Each joiner adds to the bill |
| Linear | Yes, with a check of the address (**unverified**: the page did not open) | DNS TXT for a SAML domain | **Unverified** | Not stated |
| Atlassian | No join by domain. A proved domain makes each account a managed account | DNS TXT, a hosted file, or a connected directory. Atlassian refuses a public domain | Not applicable | Not stated |

**No vendor page states what happens at the seat limit.** So the rule in the
spec is our own choice, and no source supports it.

Other facts that the spec uses:

- **Notion.** One email domain belongs to one organization only, after proof by DNS.
- **Notion.** A proved domain lets the owner stop other people from making a workspace with that domain.
- **Atlassian.** A proved domain loses its state 14 days after each proof token is gone.
- **Linear.** The first SAML sign-in makes the account from the directory data. Later sign-ins do not change the profile.
- **Linear.** An admin invites a guest by hand, also when SCIM is on.
- **Notion.** SCIM removes a member and ends that member's sessions. It does not delete the account.
- **SCIM** adds three things to sign-in: it makes, changes and removes members from the company directory.

## 3. What the identity providers tell an app

### 3.1 Google

- `sub` is the key of an account. It never changes and Google never gives it to a second account.
- The address can change, and it is not always unique. Do not use it as the key.
- `email_verified` says that Google checked the address.
- `hd` is the domain of a Google Workspace organization. Only an account that the Workspace admin manages has it.
- A person can make a Google account on a company address without Workspace. That account has `email_verified: true` and no `hd`.
- So the domain part of an address does not prove a company account. Only `hd` in the signed token does.
- The `hd` request parameter only changes the sign-in screen. It gives no access control.

### 3.2 Microsoft Entra

- `tid` and `oid` together are the key of an account. `oid` never changes inside one tenant.
- The `email` claim can change, and the tenant admin or the user can set it. Microsoft says: never use it to authorize.
- A sign-in that trusts `email` lets an attacker take an account. The name of this attack is nOAuth.
- `xms_edov` is true when the tenant admin proved the domain of the address. The app must ask for this claim.
- A personal Microsoft account has the tenant id `9188040d-6c67-4c5b-b112-36a304b66dad`.
- A guest in another tenant is a new user.

### 3.3 Auth.js

- Auth.js does not link two providers by the address by default. It raises `OAuthAccountNotLinked`.
- `allowDangerousEmailAccountLinking` is safe only when the provider proved the address.
- With §3.2, never set it for a Microsoft app that many tenants use.

## 4. Public mail domains

Only Atlassian states a rule: nobody can prove a public domain. The other
vendors state nothing. A product keeps its own list. `willwhite/freemail` (ISC
licence) holds free and disposable domains in separate files.
`disposable-email-domains` (CC0) holds disposable domains only. Check the date
of the last change before you copy a list.

The stronger rule needs no list: a domain counts only when the identity
provider signs it (`hd`, or `xms_edov` with `tid`). A consumer Gmail account
has no `hd`, so `gmail.com` can never match.

## 5. Sources

| Topic | Page |
|---|---|
| Atlassian, prove a domain | `https://support.atlassian.com/user-management/docs/verify-a-domain-to-manage-accounts/` |
| Atlassian, user provisioning | `https://support.atlassian.com/provisioning-users/docs/understand-user-provisioning/` |
| Notion, domain management | `https://www.notion.com/help/domain-management` |
| Notion, workspace settings | `https://www.notion.com/help/workspace-settings` |
| Notion, SCIM | `https://www.notion.com/help/provision-users-and-groups-with-scim` |
| Slack, how people join | `https://slack.com/intl/en-ie/help/articles/115004856503-Manage-how-people-join-your-workspace` |
| Slack, email domains | `https://slack.com/help/articles/115004155306-Manage-your-workspace-email-domains` |
| Slack, invite requests | `https://docs.slack.dev/admins/managing-invite-requests` |
| Linear, SAML and access control | `https://linear.app/docs/saml-and-access-control` |
| Linear, invite members | `https://linear.app/docs/invite-members` |
| Google, OpenID Connect | `https://developers.google.com/identity/openid-connect/openid-connect` |
| Microsoft, optional claims | `https://learn.microsoft.com/en-us/entra/identity-platform/optional-claims-reference` |
| Microsoft, ID token claims | `https://learn.microsoft.com/en-us/entra/identity-platform/id-token-claims-reference` |
| Microsoft, validate claims | `https://learn.microsoft.com/en-us/entra/identity-platform/claims-validation` |
| Microsoft, the nOAuth notice | `https://msrc.microsoft.com/blog/2023/06/potential-risk-of-privilege-escalation-in-azure-ad-applications` |
| Auth.js, errors | `https://authjs.dev/reference/core/errors` |
| Auth.js, account linking | `https://authjs.dev/reference/core/providers#allowdangerousemailaccountlinking` |

**Not verified on 2026-12-23.** Linear's page on allowed domains, Atlassian's
sign-up page and Microsoft's migration page did not open. No page states an
invite expiry. A slice that depends on one of these facts reads the page first.
